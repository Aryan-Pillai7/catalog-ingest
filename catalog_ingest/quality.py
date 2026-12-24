# Checks one raw record: translates it, validates it and applies the data-quality rules.
# Returns either a clean item or the list of problems that sends the record to quarantine.

from pydantic import ValidationError

from .connectors import RecordError
from .models import Item


class Checker:
    def __init__(self, connector):
        self.connector = connector
        self.items = {}
        self.skus = {}

    def check(self, where, raw):
        """Returns (item, None) or (None, problems)."""
        try:
            item = Item.model_validate(self.connector.to_item(raw))
        except ValidationError as error:
            return None, [_describe(e) for e in error.errors(include_url=False)]
        except (RecordError, AttributeError, IndexError, KeyError, TypeError, ValueError) as error:
            return None, [_problem("unreadable_record", "", str(error) or type(error).__name__)]
        if problems := list(self._rules(item)):
            return None, problems
        self.items[item.item_id] = where
        self.skus |= {variant.sku: where for variant in item.variants}
        return item, None

    def _rules(self, item):
        if item.item_id in self.items:
            yield _problem("duplicate_item", "item_id", f"{item.item_id} is already used by {self.items[item.item_id]}")
        own = set()
        for number, variant in enumerate(item.variants):
            path = f"variants.{number}"
            if variant.sku in own:
                yield _problem("duplicate_sku", f"{path}.sku", f"{variant.sku} appears twice in this item")
            elif variant.sku in self.skus:
                yield _problem(
                    "duplicate_sku", f"{path}.sku", f"{variant.sku} is already used by {self.skus[variant.sku]}"
                )
            own.add(variant.sku)
            if variant.price is None and self.connector.price_required:
                yield _problem("missing_price", f"{path}.price", f"{variant.sku} has no price")


def _describe(error):
    empty = error["type"] in ("missing", "string_too_short") or error["input"] is None
    known = error["type"] in ("invalid_unit", "missing_value")
    code = error["type"] if known else "missing_value" if empty else "invalid_value"
    message = error["msg"]
    if code == "invalid_value":
        message += f" (got {str(error['input'])[:80]!r})"
    return _problem(code, ".".join(map(str, error["loc"])), message)


def _problem(code, field, message):
    return {"code": code, "field": field, "message": message}
