# FreshMart, the grocery chain of Nilgrove Retail Group: CSV with one row per variant.
# Rows with the same product_id form one item.

import csv
import io

from ..units import packs
from .base import Connector, FeedError, RecordError, availability

REQUIRED = {"product_id", "sku", "name", "size", "price", "in_stock"}


class FreshMart(Connector):
    name = "freshmart"
    mapped = frozenset(
        f"rows[].{column}"
        for column in ("product_id", "sku", "name", "brand", "category", "variant", "size", "barcode", "price",
                       "in_stock")
    )  # fmt: skip
    gap_kinds = {"rows[].free_with": "bundle"}  # noqa: RUF012

    def records(self):
        products = {}
        try:
            with self.open_feed() as feed, io.TextIOWrapper(feed, "utf-8-sig", newline="") as file:
                reader = csv.DictReader(file)
                if missing := REQUIRED - set(reader.fieldnames or ()):
                    raise FeedError(f"missing columns: {', '.join(sorted(missing))}")
                for row in reader:
                    key = row["product_id"] or f"line {reader.line_num}"
                    products.setdefault(key, (f"line {reader.line_num}", []))[1].append(row)
        except (csv.Error, UnicodeDecodeError) as error:
            raise FeedError(f"not a readable CSV file: {error}") from error
        for where, rows in products.values():
            yield where, {"rows": rows}

    def to_item(self, raw):
        rows = raw["rows"]
        if any(None in row for row in rows):
            raise RecordError("a row has more values than the header has columns")
        first = rows[0]
        return {
            "item_id": first["product_id"],
            "name": first["name"],
            "brand": first.get("brand"),
            "category": first.get("category"),
            "variants": [
                {
                    "sku": row["sku"],
                    "title": row.get("variant"),
                    "gtin": row.get("barcode"),
                    "size": row["size"],
                    "price": self.price(row["price"]),
                    "availability": availability(row["in_stock"]),
                }
                for row in rows
            ],
        }

    def gaps(self, raw):
        yield from super().gaps(raw)
        for row in raw["rows"]:
            if packs(row.get("size")) > 1:
                yield "rows[].size", "multi-pack", row["size"]
