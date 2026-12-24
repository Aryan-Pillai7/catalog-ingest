# The long-running service: every 5 minutes it ingests feeds that are new and then checks freshness.
# A broken file is read once and then waits for a new delivery. A failed download is tried again next time.

import logging
import time
from datetime import UTC, datetime

import psycopg2

from . import freshness, pipeline

EVERY = 300
log = logging.getLogger(__name__)


def tick(connection, merchants, now=None, send=None):
    results = [pipeline.run(connection, merchant) for merchant in merchants if is_due(connection, merchant, now)]
    return results, freshness.check(connection, merchants, now, send)


def is_due(connection, merchant, now=None):
    with connection, connection.cursor() as cursor:
        cursor.execute("SELECT last_update_at, last_tried_at FROM merchants WHERE merchant_id = %s", (merchant.id,))
        updated, tried = cursor.fetchone() or (None, None)
    connector = merchant.open()
    if connector.is_remote:
        return updated is None or (now or datetime.now(UTC)) >= updated + merchant.every
    delivered = connector.delivered_at()
    return delivered is not None and (tried is None or delivered > tried)


def watch(connect, merchants, every=EVERY):
    connection = None
    while True:
        started = time.monotonic()
        try:
            if connection is None or connection.closed:
                connection = connect()
            for result in tick(connection, merchants)[0]:
                log.info("%s", result)
        except psycopg2.Error as error:
            log.error("PostgreSQL problem, trying again in %d s: %s", every, str(error).strip())
            if connection is not None:
                connection.close()
        except Exception:
            log.exception("The check failed, trying again in %d s", every)
        time.sleep(max(0, every - (time.monotonic() - started)))
