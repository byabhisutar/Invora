from functools import lru_cache
from pathlib import Path

import yaml

SUPPORTED = ("en", "de")
_LOCALES_DIR = Path(__file__).parent / "locales"


@lru_cache(maxsize=4)
def _table(lang: str) -> dict:
    path = _LOCALES_DIR / f"{lang}.yaml"
    return yaml.safe_load(path.read_text()) if path.is_file() else {}


def _lookup(table: dict, dotted: str):
    node = table
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node if isinstance(node, str) else None


def translate(lang: str, key: str) -> str:
    return _lookup(_table(lang), key) or _lookup(_table("en"), key) or key
