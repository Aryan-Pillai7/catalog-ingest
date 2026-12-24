# Reads merchants.toml: which connector each merchant uses, where its feed is and how often it should arrive.

import tomllib
from datetime import timedelta
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .connectors import CONNECTORS


class Merchant(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    connector: str
    source: str
    currency: str = "INR"
    every_minutes: Annotated[int, Field(gt=0)]
    max_bad_share: Annotated[float, Field(ge=0, le=1)] = 0.6

    @field_validator("connector")
    @classmethod
    def _known(cls, name):
        if name not in CONNECTORS:
            raise ValueError(f"unknown connector {name!r}, choose from {', '.join(sorted(CONNECTORS))}")
        return name

    @property
    def every(self):
        return timedelta(minutes=self.every_minutes)

    def open(self):
        return CONNECTORS[self.connector](self.source, self.currency)


def load(path):
    path = Path(path)
    settings = tomllib.loads(path.read_text("utf-8"))
    merchants = {}
    for merchant_id, values in settings["merchants"].items():
        merchant = Merchant(id=merchant_id, **values)
        if not merchant.source.startswith(("http://", "https://")):
            merchant.source = str(path.parent / merchant.source)
        merchants[merchant_id] = merchant
    return merchants
