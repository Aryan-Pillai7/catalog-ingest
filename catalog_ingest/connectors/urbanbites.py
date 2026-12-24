# Urban Bites, the restaurants of Nilgrove Retail Group: a JSON menu with portions as variants and prices in paise.

import json
from decimal import Decimal, InvalidOperation

from .base import Connector, FeedError, RecordError, availability


class UrbanBites(Connector):
    name = "urbanbites"
    mapped = frozenset(
        {"id", "name", "section"}
        | {f"portions[].{field}" for field in ("id", "label", "size", "price_paise", "available", "servings_left")}
    )
    gap_kinds = {"modifiers": "modifier", "combo_items": "bundle"}  # noqa: RUF012

    def records(self):
        try:
            with open(self.source, encoding="utf-8-sig") as file:
                feed = json.load(file, parse_float=Decimal)
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise FeedError(f"not a readable JSON file: {error}") from error
        if not isinstance(feed, dict) or not isinstance(feed.get("menu"), list):
            raise FeedError('expected an object with a "menu" list')
        for number, dish in enumerate(feed["menu"], 1):
            yield f"menu item {number}", dish

    def to_item(self, raw):
        return {
            "item_id": raw.get("id"),
            "name": raw.get("name"),
            "brand": "Urban Bites",
            "category": raw.get("section"),
            "variants": [
                {
                    "sku": portion.get("id"),
                    "title": portion.get("label"),
                    "size": portion.get("size"),
                    "price": self.price(rupees(portion.get("price_paise"))),
                    "availability": availability(portion.get("available")),
                    "quantity": portion.get("servings_left"),
                }
                for portion in raw.get("portions") or []
            ],
        }


def rupees(paise):
    if paise in (None, ""):
        return None
    try:
        return Decimal(str(paise)) / 100
    except InvalidOperation:
        raise RecordError(f"price_paise is not a number: {paise!r}") from None
