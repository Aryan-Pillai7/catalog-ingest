# Keeps secrets out of sight: reads them from the environment or a private .env file, never from settings,
# and hides their values in logs, run records and alerts.

import logging
import os
from pathlib import Path

HIDDEN = "[hidden]"
_names = {"PGPASSWORD", "DATABASE_URL", "ALERT_WEBHOOK"}


def load_env(path):
    """Reads NAME=value lines. Variables that are already set win."""
    path = Path(path)
    if not path.is_file():
        return
    for line in path.read_text("utf-8-sig").splitlines():
        name, found, value = line.partition("=")
        if found and not line.lstrip().startswith("#"):
            os.environ.setdefault(name.strip(), value.strip().strip("\"'"))


def get(name):
    """Returns the secret or None, and hides it from output from now on."""
    _names.add(name)
    return os.environ.get(name) or None


def redact(text):
    values = {os.environ.get(name, "") for name in _names}
    # Longest first, so that a secret inside another one leaves nothing behind. Very short ones would hide normal words.
    for value in sorted((v for v in values if len(v) >= 4), key=len, reverse=True):
        text = text.replace(value, HIDDEN)
    return text


class RedactingFormatter(logging.Formatter):
    def format(self, record):
        return redact(super().format(record))
