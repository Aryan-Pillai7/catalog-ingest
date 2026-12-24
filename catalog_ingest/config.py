# Reads merchants.toml: which connector each merchant uses, where its feed is and how often it should arrive.
# API keys are refused here. A merchant only names the environment variable that holds its key.

import re
import tomllib
from datetime import timedelta
from pathlib import Path
from typing import Annotated
from urllib.parse import parse_qsl, urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .connectors import CONNECTORS

SECRET = re.compile(r"key|token|secret|passw|signature", re.IGNORECASE)


class Merchant(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, validate_assignment=True)

    id: str
    connector: str
    source: str
    currency: str = "INR"
    api_key_env: Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]*$")] | None = None
    every_minutes: Annotated[int, Field(gt=0)]
    max_bad_share: Annotated[float, Field(ge=0, le=1)] = 0.5

    @field_validator("connector")
    @classmethod
    def _known(cls, name):
        if name not in CONNECTORS:
            raise ValueError(f"unknown connector {name!r}, choose from {', '.join(sorted(CONNECTORS))}")
        return name

    @field_validator("source")
    @classmethod
    def _no_secrets(cls, source):
        parts = urlsplit(source)
        if parts.password or any(SECRET.search(name) for name, _ in parse_qsl(parts.query)):
            raise ValueError("keep the key out of the address: put it in .env and name it in api_key_env")
        return source

    @property
    def every(self):
        return timedelta(minutes=self.every_minutes)

    def open(self):
        return CONNECTORS[self.connector](self.source, self.currency, self.api_key_env)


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
