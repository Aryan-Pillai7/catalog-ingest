# One run for one merchant: read, check, quarantine, upsert. The catalog changes in one transaction,
# so a feed that breaks half way leaves the previous catalog untouched. Every run is recorded.

import logging
from collections import Counter
from dataclasses import dataclass, field

import psycopg2

from . import secrets, store
from .connectors import FeedError
from .quality import Checker

BATCH = 1000
log = logging.getLogger(__name__)


@dataclass
class Result:
    merchant_id: str
    status: str = "ok"
    error: str | None = None
    counts: Counter = field(default_factory=Counter)

    def __str__(self):
        c = self.counts
        text = (
            f"{self.merchant_id:<15}{self.status:<8}{c['records']:>6} read {c['added']:>6} added "
            f"{c['updated']:>6} updated {c['unchanged']:>6} unchanged {c['quarantined']:>5} quarantined"
        )
        return f"{text}\n  {self.error}" if self.error else text


def run(connection, merchant):
    """Never raises for a bad feed. Losing the database does raise, since no merchant can run without it."""
    result = Result(merchant.id)
    connector = merchant.open()
    delivered_at = connector.delivered_at()
    with connection, connection.cursor() as cursor:
        register(cursor, merchant.id)
        cursor.execute("SELECT pg_try_advisory_lock(hashtext(%s), hashtext(current_schema()))", (merchant.id,))
        if not cursor.fetchone()[0]:
            result.status, result.error = "skipped", "another run for this merchant is in progress"
            return result
        # Holding the lock means that a run still marked as running was killed.
        cursor.execute(
            "UPDATE runs SET status = 'failed', error = 'interrupted', finished_at = now() "
            "WHERE merchant_id = %s AND status = 'running'",
            (merchant.id,),
        )
        cursor.execute("INSERT INTO runs (merchant_id) VALUES (%s) RETURNING run_id", (merchant.id,))
        run_id = cursor.fetchone()[0]
    try:
        _run(connection, merchant, connector, delivered_at, run_id, result)
    finally:
        if not connection.closed:
            with connection, connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(hashtext(%s), hashtext(current_schema()))", (merchant.id,))
    return result


def _run(connection, merchant, connector, delivered_at, run_id, result):
    quarantined, gaps = [], {}
    try:
        with connection, connection.cursor() as cursor:
            _ingest(cursor, merchant, connector, result.counts, quarantined, gaps)
            store.save_gaps(cursor, merchant.id, gaps)
            cursor.execute(
                "UPDATE merchants SET last_update_at = GREATEST(last_update_at, %s) WHERE merchant_id = %s",
                (delivered_at, merchant.id),
            )
    except (psycopg2.OperationalError, psycopg2.InterfaceError):
        raise
    except Exception as error:
        result.status = "failed"
        if isinstance(error, FeedError):
            result.error = str(error)
        elif isinstance(error, FileNotFoundError):
            result.error = f"feed not found: {connector.source}"
        else:
            result.error = f"{type(error).__name__}: {error}"
            log.exception("Unexpected error in %s", merchant.id)
        result.error = secrets.redact(result.error)
        # The transaction was rolled back, so nothing was written.
        for name in ("added", "updated", "unchanged"):
            result.counts[name] = 0
    c = result.counts
    with connection, connection.cursor() as cursor:
        store.save_quarantine(cursor, run_id, quarantined)
        cursor.execute(
            "UPDATE runs SET finished_at = clock_timestamp(), status = %s, error = %s, records = %s, added = %s, "
            "updated = %s, unchanged = %s, quarantined = %s WHERE run_id = %s",
            (
                result.status,
                result.error,
                c["records"],
                c["added"],
                c["updated"],
                c["unchanged"],
                c["quarantined"],
                run_id,
            ),
        )
        cursor.execute(
            "UPDATE merchants SET last_tried_at = GREATEST(last_tried_at, %s) WHERE merchant_id = %s",
            (delivered_at, merchant.id),
        )


def _ingest(cursor, merchant, connector, counts, quarantined, gaps):
    checker = Checker(connector)
    batch = []
    for position, record in connector.records():
        counts["records"] += 1
        raw = clean(record)
        item, problems = checker.check(position, raw)
        if problems:
            counts["quarantined"] += 1
            quarantined.append((position, problems, raw))
            continue
        for name, kind, value in {gap[0]: gap for gap in connector.gaps(raw)}.values():
            count, example = gaps.get((name, kind), (0, value))
            gaps[name, kind] = (count + 1, example)
        batch.append(item)
        if len(batch) == BATCH:
            counts.update(store.upsert_items(cursor, merchant.id, batch))
            batch = []
    if batch:
        counts.update(store.upsert_items(cursor, merchant.id, batch))
    if not counts["records"]:
        raise FeedError("the feed is empty")
    if counts["quarantined"] > merchant.max_bad_share * counts["records"]:
        raise FeedError(
            f"{counts['quarantined']} of {counts['records']} records are bad, so the format has probably changed"
        )


def clean(value):
    """Removes characters that PostgreSQL cannot store: null bytes and half emoji."""
    if isinstance(value, str):
        return value.replace("\0", "").encode("utf-8", "ignore").decode()
    if isinstance(value, dict):
        return {clean(key): clean(child) for key, child in value.items()}
    if isinstance(value, list):
        return [clean(child) for child in value]
    return value


def register(cursor, merchant_id):
    cursor.execute("INSERT INTO merchants (merchant_id) VALUES (%s) ON CONFLICT DO NOTHING", (merchant_id,))
