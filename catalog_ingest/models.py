# Canonical catalog model: every merchant's data ends up as items with variants, prices and availability.
# The content hash covers all of it, so a run can skip items that did not change.

import hashlib
import re
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError

from . import units

# Raise this when the model changes, so that every item is written again on the next run.
MODEL_VERSION = 1
GROUPED = re.compile(r"\d{1,3}(,\d{2,3})+(\.\d+)?")


def _money(value):
    if isinstance(value, str):
        value = re.sub(r"^(₹|rs\.?|inr)\s*", "", value.strip(), flags=re.IGNORECASE)
        if GROUPED.fullmatch(value):
            value = value.replace(",", "")
    return value


def _not_empty(values):
    if not values:
        raise PydanticCustomError("missing_value", "no variants")
    return values


def _blank_to_none(value):
    return None if isinstance(value, str) and not value.strip() else value


Text = Annotated[str, Field(min_length=1, max_length=500)]
OptionalText = Annotated[Annotated[str, Field(max_length=500)] | None, BeforeValidator(_blank_to_none)]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class Price(Model):
    amount: Annotated[Decimal, BeforeValidator(_money), Field(gt=0, max_digits=12, decimal_places=2)]
    currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")]


class Size(Model):
    value: Annotated[Decimal, Field(gt=0, lt=10**9)]
    unit: Literal["g", "ml", "piece"]

    @model_validator(mode="before")
    @classmethod
    def _parse(cls, data):
        if not isinstance(data, str):
            return data
        try:
            value, unit = units.parse(data)
        except ValueError as error:
            raise PydanticCustomError("invalid_unit", "{reason}", {"reason": str(error)}) from None
        return {"value": round(value, 3), "unit": unit}


class Variant(Model):
    sku: Text
    title: OptionalText = None
    gtin: Annotated[Annotated[str, Field(pattern=r"^(\d{8}|\d{12,14})$")] | None, BeforeValidator(_blank_to_none)] = (
        None
    )
    size: Annotated[Size | None, BeforeValidator(_blank_to_none)] = None
    price: Price | None = None
    availability: Literal["in_stock", "out_of_stock", "unknown"] = "unknown"
    quantity: Annotated[int, Field(ge=0, le=10**9)] | None = None


class Item(Model):
    item_id: Text
    name: Text
    brand: OptionalText = None
    category: OptionalText = None
    variants: Annotated[tuple[Variant, ...], AfterValidator(_not_empty)]

    def content_hash(self):
        parts = [MODEL_VERSION, self.item_id, self.name, self.brand, self.category]
        for v in sorted(self.variants, key=lambda v: v.sku):
            size = (f"{v.size.value:.3f}", v.size.unit) if v.size else None
            price = (f"{v.price.amount:.2f}", v.price.currency) if v.price else None
            parts.append((v.sku, v.title, v.gtin, size, price, v.availability, v.quantity))
        return hashlib.sha256(repr(parts).encode()).hexdigest()
