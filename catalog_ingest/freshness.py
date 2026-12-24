# Freshness: alerts once when a merchant misses its expected window, and once more when it is back.
# The watcher checks every 5 minutes and allows 5 minutes of grace, so an alert comes at most 10 minutes late.

import json
import logging
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.request import Request, urlopen

from .pipeline import register

GRACE = timedelta(minutes=5)
ALERT_FILE = "var/alerts.jsonl"
log = logging.getLogger(__name__)


def check(connection, merchants, now=None, send=None):
    """Sends the alerts that are due and returns them. An alert that cannot be sent is tried again next time."""
    now = now or datetime.now(UTC)
    send = send or deliver
    sent = []
    for merchant in merchants:
        with connection, connection.cursor() as cursor:
            register(cursor, merchant.id)
            cursor.execute(
                """SELECT last_update_at, COALESCE(last_update_at, registered_at), late_alert_at,
                       (SELECT error FROM runs r WHERE r.merchant_id = m.merchant_id ORDER BY run_id DESC LIMIT 1)
                   FROM merchants m WHERE merchant_id = %s FOR UPDATE""",
                (merchant.id,),
            )
            updated, since, alerted, error = cursor.fetchone()
            due = since + merchant.every
            late = now > due + GRACE
            if late == bool(alerted):
                continue
            alert = {
                "merchant": merchant.id,
                "state": "late" if late else "recovered",
                "text": _text(merchant.id, late, updated, due, error),
                "at": now.isoformat(timespec="seconds"),
            }
            try:
                send(alert)
            except OSError as problem:
                log.error("Alert for %s was not sent: %s", merchant.id, problem)
                continue
            cursor.execute(
                "UPDATE merchants SET late_alert_at = %s WHERE merchant_id = %s", (now if late else None, merchant.id)
            )
            sent.append(alert)
    return sent


def _text(merchant_id, late, updated, due, error):
    if not late:
        return f"{merchant_id} is up to date again"
    last = f"last update {updated.astimezone(UTC):%d %b %H:%M} UTC" if updated else "no update yet"
    text = f"{merchant_id} is late: a feed was due by {due.astimezone(UTC):%d %b %H:%M} UTC, {last}"
    return f"{text}. Last error: {error}" if error else text


def deliver(alert):
    """Posts to ALERT_WEBHOOK if it is set (Slack and Teams read "text"), otherwise appends to a local file."""
    log.warning("ALERT %s", alert["text"])
    if url := os.environ.get("ALERT_WEBHOOK"):
        if not url.startswith(("http://", "https://")):
            raise OSError("ALERT_WEBHOOK is not a web address")
        body = json.dumps(alert).encode()
        with urlopen(Request(url, body, {"Content-Type": "application/json"}), timeout=10):  # noqa: S310
            return
    path = Path(ALERT_FILE)
    path.parent.mkdir(exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(alert) + "\n")
