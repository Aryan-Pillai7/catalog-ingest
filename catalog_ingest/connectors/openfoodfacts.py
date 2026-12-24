# Open Food Facts, a public product database: reads its live search API page by page, or a saved API response.
# It has no prices or stock, so items arrive without them and stay marked "unknown".

import json
import time
from decimal import Decimal
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

from ..units import packs
from .base import Connector, FeedError

FIELDS = "code,product_name,brands,categories,quantity,packaging,nutriscore_grade,serving_size"
USER_AGENT = "catalog-ingest/0.1 (https://github.com/Aryan-Pillai7/catalog-ingest)"
PAGE_SIZE = 100
MAX_PAGES = 10
PAUSE = 7  # The API allows 10 searches a minute.
RETRIES = 3


class OpenFoodFacts(Connector):
    name = "openfoodfacts"
    price_required = False
    mapped = frozenset({"code", "product_name", "brands", "categories", "quantity"})

    def records(self):
        seen = set()
        for page in self._pages() if self.is_remote else [self._file()]:
            if not isinstance(page, dict) or not isinstance(page.get("products"), list):
                raise FeedError('expected an object with a "products" list')
            for product in page["products"]:
                code = product.get("code") if isinstance(product, dict) else None
                # Products can move between pages while they are being read.
                if self.is_remote and code in seen:
                    continue
                seen.add(code)
                yield f"product {code}", product

    def to_item(self, raw):
        code = raw.get("code")
        quantity = raw.get("quantity") or ""
        return {
            "item_id": code,
            "name": raw.get("product_name"),
            "brand": first(raw.get("brands")),
            "category": first(raw.get("categories")),
            "variants": [
                {
                    "sku": code,
                    "gtin": code if len(code or "") in (8, 12, 13, 14) else None,
                    "size": quantity.strip(" ,.-"),
                }
            ],
        }

    def gaps(self, raw):
        yield from super().gaps(raw)
        if packs(raw.get("quantity")) > 1:
            yield "quantity", "multi-pack", raw["quantity"]

    def _file(self):
        try:
            with open(self.source, encoding="utf-8") as file:
                return json.load(file, parse_float=Decimal)
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise FeedError(f"not a readable JSON file: {error}") from error

    def _pages(self):
        for number in range(1, MAX_PAGES + 1):
            if number > 1:
                time.sleep(PAUSE)
            page = self._get(number)
            yield page
            if number * PAGE_SIZE >= int(page.get("count") or 0):
                return

    def _get(self, number):
        url = urlsplit(self.source)
        query = dict(parse_qsl(url.query)) | {"fields": FIELDS, "page_size": PAGE_SIZE, "page": number}
        address = urlunsplit(url._replace(query=urlencode(query)))
        request = Request(address, headers={"User-Agent": USER_AGENT})  # noqa: S310
        for attempt in range(1, RETRIES + 1):
            try:
                with urlopen(request, timeout=30) as response:  # noqa: S310
                    return json.load(response, parse_float=Decimal)
            except (OSError, HTTPException, ValueError) as error:
                refused = isinstance(error, HTTPError) and error.code < 500 and error.code != 429
                if refused or attempt == RETRIES:
                    raise FeedError(f"page {number} failed: {error}") from error
                time.sleep(PAUSE * attempt)


def first(names):
    return (names or "").split(",")[0]
