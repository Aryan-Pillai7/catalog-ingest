# PostgreSQL storage: creates the tables and writes items in batches, only where the content hash changed.
# Everything lives in its own schema, so an existing database can be used safely.

import json
import os
from collections import Counter
from importlib.resources import files

import psycopg2
from psycopg2.extras import Json, execute_values

SCHEMA = "catalog"


def connect(schema=None):
    """Uses DATABASE_URL if set, otherwise the usual PG* variables, with postgres on localhost as the default."""
    schema = schema or os.environ.get("CATALOG_SCHEMA", SCHEMA)
    if url := os.environ.get("DATABASE_URL"):
        connection = psycopg2.connect(url, connect_timeout=10)
    else:
        connection = psycopg2.connect(
            host=os.environ.get("PGHOST", "localhost"),
            user=os.environ.get("PGUSER", "postgres"),
            dbname=os.environ.get("PGDATABASE", "postgres"),
            connect_timeout=10,
        )
    with connection, connection.cursor() as cursor:
        # Two processes creating the same tables at once would collide.
        cursor.execute("SELECT pg_advisory_xact_lock(hashtext('catalog-ingest schema'))")
        cursor.execute("SELECT quote_ident(%s)", (schema,))
        name = cursor.fetchone()[0]
        cursor.execute(f"CREATE SCHEMA IF NOT EXISTS {name}")
        cursor.execute(f"SET search_path TO {name}")
        cursor.execute(files(__package__).joinpath("schema.sql").read_text("utf-8"))
    return connection


def upsert_items(cursor, merchant_id, items):
    """Writes one batch and returns how many items were added, updated and unchanged."""
    hashes = {item.item_id: item.content_hash() for item in items}
    cursor.execute(
        "SELECT item_id, content_hash FROM items WHERE merchant_id = %s AND item_id = ANY(%s)",
        (merchant_id, list(hashes)),
    )
    stored = dict(cursor.fetchall())
    changed = [item for item in items if stored.get(item.item_id) != hashes[item.item_id]]
    counts = Counter(unchanged=len(items) - len(changed))
    if not changed:
        return counts
    updated = [item.item_id for item in changed if item.item_id in stored]
    counts.update(added=len(changed) - len(updated), updated=len(updated))

    execute_values(
        cursor,
        """INSERT INTO items (merchant_id, item_id, name, brand, category, content_hash) VALUES %s
           ON CONFLICT (merchant_id, item_id) DO UPDATE SET name = excluded.name, brand = excluded.brand,
               category = excluded.category, content_hash = excluded.content_hash, updated_at = now()""",
        [(merchant_id, i.item_id, i.name, i.brand, i.category, hashes[i.item_id]) for i in changed],
        page_size=1000,
    )
    rows = [_variant_row(merchant_id, item.item_id, variant) for item in changed for variant in item.variants]
    skus = [row[1] for row in rows]
    if updated:
        cursor.execute(
            "DELETE FROM variants WHERE merchant_id = %s AND item_id = ANY(%s) AND sku <> ALL(%s)",
            (merchant_id, updated, skus),
        )
    # An item that loses a SKU to another item is no longer what its hash says, so it is written again when next seen.
    cursor.execute(
        """UPDATE items SET content_hash = '' WHERE merchant_id = %s AND item_id <> ALL(%s) AND item_id IN
               (SELECT item_id FROM variants WHERE merchant_id = %s AND sku = ANY(%s))""",
        (merchant_id, [item.item_id for item in changed], merchant_id, skus),
    )
    execute_values(
        cursor,
        """INSERT INTO variants (merchant_id, sku, item_id, title, gtin, size_value, size_unit, price, currency,
               availability, quantity) VALUES %s
           ON CONFLICT (merchant_id, sku) DO UPDATE SET item_id = excluded.item_id, title = excluded.title,
               gtin = excluded.gtin, size_value = excluded.size_value, size_unit = excluded.size_unit,
               price = excluded.price, currency = excluded.currency, availability = excluded.availability,
               quantity = excluded.quantity""",
        rows,
        page_size=1000,
    )
    return counts


def _variant_row(merchant_id, item_id, v):
    size = (v.size.value, v.size.unit) if v.size else (None, None)
    price = (v.price.amount, v.price.currency) if v.price else (None, None)
    return (merchant_id, v.sku, item_id, v.title, v.gtin, *size, *price, v.availability, v.quantity)


def save_quarantine(cursor, run_id, rows):
    execute_values(
        cursor,
        "INSERT INTO quarantine (run_id, position, problems, raw) VALUES %s",
        [(run_id, position, Json(problems), Json(raw, dumps=_dumps)) for position, problems, raw in rows],
        page_size=1000,
    )
    cursor.execute("DELETE FROM runs WHERE started_at < now() - interval '30 days'")


def save_gaps(cursor, merchant_id, gaps):
    cursor.execute("DELETE FROM model_gaps WHERE merchant_id = %s", (merchant_id,))
    execute_values(
        cursor,
        "INSERT INTO model_gaps (merchant_id, field, kind, records, example) VALUES %s",
        [
            (merchant_id, field, kind, count, Json(example, dumps=_dumps))
            for (field, kind), (count, example) in gaps.items()
        ],
    )


def _dumps(value):
    return json.dumps(value, default=str)
