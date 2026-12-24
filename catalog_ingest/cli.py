# Command line: run feeds, watch for new and late ones, and read the quarantine and model gap reports.

import argparse
import csv
import getpass
import logging
import os
import sys
from pathlib import Path

import psycopg2

from . import config, freshness, pipeline, secrets, store, watcher


def main(argv=None):
    parser = argparse.ArgumentParser(prog="catalog-ingest", description="Many merchant feeds in, one catalog out.")
    parser.add_argument("--config", default="merchants.toml", help="default: merchants.toml")
    commands = parser.add_subparsers(dest="command", required=True)

    command = commands.add_parser("run", help="ingest all merchants, or only the ones named")
    command.add_argument("merchants", nargs="*")
    command.add_argument("--source", help="read this file or address instead, for one merchant")
    command.set_defaults(action=run)

    command = commands.add_parser("watch", help="ingest new feeds and alert about late ones, every 5 minutes")
    command.set_defaults(action=watch)

    command = commands.add_parser("check", help="alert about late merchants once, for use with a scheduler")
    command.set_defaults(action=check)

    command = commands.add_parser("status", help="show the last run and last update of each merchant")
    command.set_defaults(action=status)

    command = commands.add_parser("quarantine", help="show the bad records of each merchant's latest run")
    command.add_argument("merchants", nargs="*")
    command.add_argument("--csv", metavar="FILE", help="write the report to a file to send to the partner")
    command.set_defaults(action=quarantine)

    command = commands.add_parser("gaps", help="show partner fields that do not fit the catalog model")
    command.set_defaults(action=gaps)

    args = parser.parse_args(argv)
    secrets.load_env(Path(args.config).parent / ".env")
    handler = logging.StreamHandler()
    handler.setFormatter(secrets.RedactingFormatter("%(asctime)s %(levelname)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    # Windows terminals cannot show every character of a product name.
    sys.stdout.reconfigure(errors="replace")
    try:
        merchants = config.load(args.config)
    except (OSError, ValueError, KeyError) as error:
        parser.error(f"cannot use {args.config}: {error}")
    if unknown := set(getattr(args, "merchants", [])) - set(merchants):
        parser.error(f"unknown merchant: {', '.join(sorted(unknown))}. Known: {', '.join(merchants)}")
    if getattr(args, "source", None) and len(args.merchants) != 1:
        parser.error("--source needs exactly one merchant")
    try:
        return args.action(args, merchants)
    except psycopg2.OperationalError as error:
        print(secrets.redact(f"PostgreSQL is not reachable: {str(error).strip()}"), file=sys.stderr)
        return 2


def connect():
    """Asks for the password once if the server wants one and none was given."""
    try:
        return store.connect()
    except psycopg2.OperationalError as error:
        if "no password supplied" not in str(error) or not sys.stdin.isatty():
            raise
        os.environ["PGPASSWORD"] = getpass.getpass("PostgreSQL password: ")
        return store.connect()


def run(args, merchants):
    connection = connect()
    failed = False
    for merchant in [merchants[name] for name in args.merchants] or merchants.values():
        if args.source:
            # The key belongs to the configured address, so it is not sent to this one.
            merchant.api_key_env = None
            try:
                merchant.source = args.source
            except ValueError as error:
                print(f"cannot use this source: {error}", file=sys.stderr)
                return 1
        result = pipeline.run(connection, merchant)
        failed |= result.status != "ok"
        print(result, flush=True)
    return int(failed)


def watch(args, merchants):
    connect().close()  # Asks for the password and fails early.
    try:
        watcher.watch(store.connect, list(merchants.values()))
    except KeyboardInterrupt:
        return 0


def check(args, merchants):
    alerts = freshness.check(connect(), merchants.values())
    print("\n".join(alert["text"] for alert in alerts) or "No new alerts")
    return 0


def status(args, merchants):
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(
            """SELECT m.merchant_id, m.last_update_at, r.status, r.error, r.records, r.quarantined,
                      (SELECT count(*) FROM items i WHERE i.merchant_id = m.merchant_id)
               FROM merchants m LEFT JOIN LATERAL
                   (SELECT * FROM runs WHERE merchant_id = m.merchant_id ORDER BY run_id DESC LIMIT 1) r ON true
               ORDER BY m.merchant_id"""
        )
        print(f"{'merchant':<15}{'last update':<18}{'last run':<10}{'read':>7}{'bad':>6}{'in catalog':>12}")
        for merchant_id, updated, state, error, records, bad, items in cursor:
            when = f"{updated.astimezone():%d %b %Y %H:%M}" if updated else "never"
            print(f"{merchant_id:<15}{when:<18}{state or '-':<10}{records or 0:>7}{bad or 0:>6}{items:>12}")
            if error:
                print(f"  {error}")
    return 0


def quarantine(args, merchants):
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(
            """SELECT r.merchant_id, q.position, p->>'code', p->>'field', p->>'message'
               FROM (SELECT merchant_id, max(run_id) AS run_id FROM runs GROUP BY merchant_id) r
               JOIN quarantine q USING (run_id) CROSS JOIN jsonb_array_elements(q.problems) p
               WHERE r.merchant_id = ANY(%s) ORDER BY 1, q.ctid""",
            (args.merchants or list(merchants),),
        )
        rows = cursor.fetchall()
    if args.csv:
        Path(args.csv).parent.mkdir(parents=True, exist_ok=True)
        with open(args.csv, "w", encoding="utf-8-sig", newline="") as file:
            csv.writer(file).writerows([("merchant", "position", "problem", "field", "details"), *rows])
        print(f"{len(rows)} problems written to {args.csv}")
        return 0
    for merchant_id, position, code, field, message in rows:
        print(f"{merchant_id:<15}{position:<23}{code:<18}{field}: {message}")
    print(f"{len(rows)} problems")
    return 0


def gaps(args, merchants):
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT kind, merchant_id, field, records, example::text FROM model_gaps ORDER BY 1, 4 DESC, 2, 3"
        )
        print(f"{'kind':<12}{'merchant':<15}{'field':<20}{'records':>8}  example")
        for kind, merchant_id, field, records, example in cursor:
            print(f"{kind:<12}{merchant_id:<15}{field:<20}{records:>8}  {example[:60]}")
    return 0
