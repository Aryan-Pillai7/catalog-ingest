# The adapter every merchant format implements: read raw records, then translate one record to the catalog shape.
# Fields that a connector does not list in `mapped` are reported as gaps in the catalog model.

from abc import ABC, abstractmethod
from datetime import UTC, datetime
from pathlib import Path

IN_STOCK = {"yes", "y", "true", "1", "in stock", "in_stock", "available"}
OUT_OF_STOCK = {"no", "n", "false", "0", "out of stock", "out_of_stock", "unavailable"}


class FeedError(Exception):
    """The feed as a whole cannot be used."""


class RecordError(Exception):
    """One record cannot be translated."""


class Connector(ABC):
    name: str
    price_required = True
    mapped: frozenset[str] = frozenset()
    gap_kinds: dict[str, str] = {}  # noqa: RUF012

    def __init__(self, source, currency="INR"):
        self.source = str(source)
        self.currency = currency

    @abstractmethod
    def records(self):
        """Yields (where it is in the feed, raw record as a dict)."""

    @abstractmethod
    def to_item(self, raw):
        """Translates one raw record to the fields of models.Item. Checking the values happens later."""

    @property
    def is_remote(self):
        return self.source.startswith(("http://", "https://"))

    def delivered_at(self):
        """When the merchant delivered this feed, or None if there is no file."""
        now = datetime.now(UTC)
        if self.is_remote:
            return now
        try:
            return min(now, datetime.fromtimestamp(Path(self.source).stat().st_mtime, UTC))
        except FileNotFoundError:
            return None

    def gaps(self, raw):
        """Yields (field, kind, value) for each filled field that has no place in the catalog model."""
        for field, value in self._unmapped(raw, ""):
            yield field, self.gap_kinds.get(field, "other"), value

    def _unmapped(self, value, path):
        if value in (None, "", [], {}):
            return
        if not path or any(known.startswith((f"{path}.", f"{path}[]")) for known in self.mapped):
            if isinstance(value, dict):
                for key, child in value.items():
                    yield from self._unmapped(child, f"{path}.{key}" if path else key)
                return
            if isinstance(value, list):
                for child in value:
                    yield from self._unmapped(child, f"{path}[]")
                return
        if path not in self.mapped:
            yield path, value

    def price(self, amount, currency=None):
        return None if amount in (None, "") else {"amount": amount, "currency": currency or self.currency}


def availability(value):
    text = str("" if value is None else value).strip().lower()
    if not text:
        return "unknown"
    return "in_stock" if text in IN_STOCK else "out_of_stock" if text in OUT_OF_STOCK else value
