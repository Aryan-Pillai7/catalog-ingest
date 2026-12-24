# Stockwell, the wholesaler of Nilgrove Retail Group: XML with one or more offers per product, stock counts and case sizes.
# Python's own parser neither loads external entities nor expands entity bombs.

import xml.etree.ElementTree as ET

from .base import Connector, FeedError


class Stockwell(Connector):
    name = "stockwell"
    mapped = frozenset(
        {"@id", "title", "manufacturer", "category"}
        | {f"offer[].{field}" for field in ("@sku", "@gtin", "net.#text", "net.@unit", "price.#text",
                                            "price.@currency", "stock")}
    )  # fmt: skip
    gap_kinds = {"offer[].case": "multi-pack"}  # noqa: RUF012

    def records(self):
        try:
            with self.open_feed() as file:
                events = ET.iterparse(file, events=("start", "end"))  # noqa: S314
                _, root = next(events)
                number = 0
                for event, element in events:
                    if event == "end" and element.tag == "product":
                        number += 1
                        yield f"product {number}", to_dict(element)
                        root.clear()
        except ET.ParseError as error:
            raise FeedError(f"not a readable XML file: {error}") from error

    def to_item(self, raw):
        return {
            "item_id": raw.get("@id"),
            "name": raw.get("title"),
            "brand": raw.get("manufacturer"),
            "category": raw.get("category"),
            "variants": [self._variant(offer) for offer in raw.get("offer", [])],
        }

    def _variant(self, offer):
        net, price, stock = offer.get("net", {}), offer.get("price", {}), offer.get("stock")
        return {
            "sku": offer.get("@sku"),
            "gtin": offer.get("@gtin"),
            "size": f"{net.get('#text', '')} {net.get('@unit', '')}",
            "price": self.price(price.get("#text"), price.get("@currency")),
            "availability": "unknown" if stock is None else "out_of_stock" if stock == "0" else "in_stock",
            "quantity": stock,
        }


def to_dict(element):
    """Attributes become "@name". Text is "#text" when there are attributes too. Offers are always a list."""
    result = {f"@{name}": value for name, value in element.attrib.items()}
    for child in element:
        if child.tag == "offer":
            result.setdefault("offer", []).append(to_dict(child))
        else:
            result[child.tag] = to_dict(child)
    text = (element.text or "").strip()
    if element.tag in ("net", "price") or (result and text):
        return result | {"#text": text}
    return result or text or None
