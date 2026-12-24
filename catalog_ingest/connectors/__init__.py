# Finds every connector in this folder. Adding a file with a Connector class is enough to support a new format.

from importlib import import_module
from pkgutil import iter_modules

from .base import Connector, FeedError, RecordError

__all__ = ["CONNECTORS", "Connector", "FeedError", "RecordError"]

for _module in iter_modules(__path__):
    import_module(f"{__name__}.{_module.name}")

CONNECTORS = {cls.name: cls for cls in Connector.__subclasses__()}
