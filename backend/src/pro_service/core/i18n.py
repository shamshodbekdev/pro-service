"""Minimal, dependency-free i18n.

Messages live in ``backend/locales/<lang>/*.json`` as nested objects and are addressed
with dotted keys (``menu.profile``). Placeholders use ``str.format`` syntax
(``{name}``). Missing keys fall back to the default language and finally to the key
itself, so a missing translation never crashes a handler.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any

from pro_service.domain.enums import Language

LOCALES_DIR = Path(__file__).resolve().parents[3] / "locales"


class _SafeDict(dict[str, Any]):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def _flatten(prefix: str, node: Mapping[str, Any], out: dict[str, str]) -> None:
    for key, value in node.items():
        full = f"{prefix}.{key}" if prefix else key
        if isinstance(value, Mapping):
            _flatten(full, value, out)
        elif isinstance(value, list):
            out[full] = "\n".join(str(v) for v in value)
        else:
            out[full] = str(value)


class Translator:
    def __init__(self, catalogs: dict[str, dict[str, str]], default: str = Language.UZ) -> None:
        self._catalogs = catalogs
        self.default = default

    @classmethod
    def load(cls, directory: Path = LOCALES_DIR, default: str = Language.UZ) -> Translator:
        catalogs: dict[str, dict[str, str]] = {}
        for lang in Language:
            flat: dict[str, str] = {}
            lang_dir = directory / lang.value
            for file in sorted(lang_dir.glob("*.json")):
                _flatten("", json.loads(file.read_text(encoding="utf-8")), flat)
            catalogs[lang.value] = flat
        return cls(catalogs, default)

    @property
    def languages(self) -> list[str]:
        return list(self._catalogs)

    def keys(self, lang: str) -> set[str]:
        return set(self._catalogs.get(lang, {}))

    def has(self, key: str, lang: str | None = None) -> bool:
        return key in self._catalogs.get(lang or self.default, {})

    def t(self, key: str, lang: str | None = None, /, **params: Any) -> str:
        catalog = self._catalogs.get(lang or self.default) or {}
        template = catalog.get(key)
        if template is None:
            template = self._catalogs.get(self.default, {}).get(key, key)
        if not params:
            return template
        return template.format_map(_SafeDict(params))

    __call__ = t


@lru_cache(maxsize=1)
def get_translator() -> Translator:
    return Translator.load()


def pick(text: Mapping[str, str] | None, lang: str, default: str = Language.UZ) -> str:
    """Pick a multilingual admin-entered value with graceful fallback."""
    if not text:
        return ""
    return text.get(lang) or text.get(default) or next((v for v in text.values() if v), "")
