# Measures 50,000 items, 12,500 per format with 1 in 100 bad: first load, nothing changed, 1 in 100 prices changed.
# Works in its own schema and a temporary folder, both removed at the end.

import json
import os
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
os.environ["CATALOG_SCHEMA"] = "catalog_benchmark"

from catalog_ingest import cli, config, pipeline

EACH = 12_500


def price(n, changed):
    return "" if n % 100 == 7 else f"{10 + n % 900 + (changed and n % 100 == 3)}.50"


def write_feeds(folder, changed):
    numbers = range(EACH)
    rows = [f"F{n},F{n}-1,Product {n},Brand {n % 50},Grocery,500 g,{price(n, changed)},yes" for n in numbers]
    header = "product_id,sku,name,brand,category,size,price,in_stock"
    (folder / "freshmart.csv").write_text("\n".join([header, *rows]))
    menu = [
        {"id": f"U{n}", "name": f"Dish {n}", "section": "Mains", "portions": [
            {"id": f"U{n}-1", "price_paise": price(n, changed).replace(".", ""), "available": True}]}
        for n in numbers
    ]  # fmt: skip
    (folder / "urbanbites.json").write_text(json.dumps({"menu": menu}))
    products = (
        f'<product id="S{n}"><title>Goods {n}</title><offer sku="S{n}-1"><net unit="kg">2</net>'
        f"<price>{price(n, changed)}</price><stock>{n % 40}</stock></offer></product>"
        for n in numbers
    )
    (folder / "stockwell.xml").write_text(f"<catalog>{''.join(products)}</catalog>")
    foods = [
        {"code": f"{n:013}", "product_name": f"Food {n}{'*' if changed and n % 100 == 3 else ''}",
         "quantity": "250" if n % 100 == 7 else "250 g"}
        for n in numbers
    ]  # fmt: skip
    (folder / "openfoodfacts.json").write_text(json.dumps({"products": foods}))


def main():
    connection = cli.connect()
    try:
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            merchants = [
                config.Merchant(id=connector, connector=connector, source=str(folder / file), every_minutes=60)
                for connector, file in (
                    ("freshmart", "freshmart.csv"),
                    ("urbanbites", "urbanbites.json"),
                    ("stockwell", "stockwell.xml"),
                    ("openfoodfacts", "openfoodfacts.json"),
                )
            ]
            print(f"{'run':<20}{'seconds':>8}{'read':>8}{'added':>8}{'updated':>9}{'unchanged':>11}{'bad':>6}")
            for title, changed in (("first load", False), ("nothing changed", False), ("1% changed", True)):
                write_feeds(folder, changed)
                started = time.perf_counter()
                c = Counter()
                for merchant in merchants:
                    result = pipeline.run(connection, merchant)
                    assert result.status == "ok", result
                    c.update(result.counts)
                seconds = time.perf_counter() - started
                print(
                    f"{title:<20}{seconds:>8.1f}{c['records']:>8}{c['added']:>8}{c['updated']:>9}"
                    f"{c['unchanged']:>11}{c['quarantined']:>6}"
                )
    finally:
        connection.rollback()
        with connection, connection.cursor() as cursor:
            cursor.execute("DROP SCHEMA catalog_benchmark CASCADE")
        connection.close()


if __name__ == "__main__":
    main()
