"""Internationalization (i18n) manager and external language-pack subsystem."""

from __future__ import annotations

from .defaults import BUILTIN_LOCALE, DEFAULT_STRINGS, ENTRY_POINT_GROUP, PACK_SCHEMA_VERSION
from .manager import (
    LanguageManager,
    LanguagePack,
    get_language_manager,
    load_language_pack_file,
    set_language_manager,
    tr,
)

__all__ = [
    "BUILTIN_LOCALE",
    "DEFAULT_STRINGS",
    "ENTRY_POINT_GROUP",
    "LanguageManager",
    "LanguagePack",
    "PACK_SCHEMA_VERSION",
    "get_language_manager",
    "load_language_pack_file",
    "set_language_manager",
    "tr",
]
