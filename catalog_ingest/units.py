# Sizes: reads text such as "1.5 kg" or "6 x 330 ml" and converts it to grams, millilitres or pieces.

import re
from decimal import Decimal

UNITS = {
    "mg": ("g", "0.001"), "g": ("g", 1), "gm": ("g", 1), "gms": ("g", 1), "gram": ("g", 1), "grams": ("g", 1),
    "kg": ("g", 1000), "kgs": ("g", 1000), "oz": ("g", "28.349523"), "lb": ("g", "453.59237"),
    "ml": ("ml", 1), "cl": ("ml", 10), "l": ("ml", 1000), "ltr": ("ml", 1000), "litre": ("ml", 1000),
    "litres": ("ml", 1000),
    "piece": ("piece", 1), "pieces": ("piece", 1), "pc": ("piece", 1), "pcs": ("piece", 1), "each": ("piece", 1),
}  # fmt: skip

SIZE = re.compile(r"(?:(\d+)\s*[x×*]\s*)?(\d+(?:\.\d+)?)\s*([a-z]*)\.?", re.IGNORECASE)


def parse(text):
    """Returns the total amount and its base unit. Raises ValueError with a readable reason."""
    match = SIZE.fullmatch(text.strip())
    if not match:
        raise ValueError(f"cannot read the size {text!r}")
    packs, amount, unit = match.groups()
    if not unit:
        raise ValueError(f"size {text!r} has no unit")
    if unit.lower() not in UNITS:
        raise ValueError(f"unknown unit {unit!r}")
    base, factor = UNITS[unit.lower()]
    return int(packs or 1) * Decimal(amount) * Decimal(factor), base


def packs(text):
    match = SIZE.fullmatch((text or "").strip())
    return int(match[1]) if match and match[1] else 1
