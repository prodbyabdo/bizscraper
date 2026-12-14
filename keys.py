"""
keys.py - reads API keys from .env (no extra packages needed).

    from keys import key
    serper = key("SERPER_API_KEY")      # "" when not set

Falls back to real environment variables.
"""
import os
import re
from pathlib import Path

_ENV = Path(__file__).parent / ".env"
_values: dict[str, str] = {}

if _ENV.exists():
    for line in _ENV.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\s*([A-Z0-9_]+)\s*=\s*([^#\s]*)", line)
        if m and m.group(2):
            _values[m.group(1)] = m.group(2).strip().strip('"').strip("'")


def key(name: str) -> str:
    if _values.get(name):
        return _values[name]
    return os.environ.get(name, "")


def available(*names: str) -> bool:
    return all(key(n) for n in names)
