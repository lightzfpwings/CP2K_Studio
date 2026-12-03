"""Built-in English UI string table (canonical source of truth & pack template)."""

from __future__ import annotations

from typing import Dict

from .defaults_panels import DEFAULT_PANEL_STRINGS
from .defaults_ui import DEFAULT_UI_STRINGS

BUILTIN_LOCALE = "en"
PACK_SCHEMA_VERSION = 1
ENTRY_POINT_GROUP = "cp2k_studio.language_packs"

DEFAULT_STRINGS: Dict[str, str] = {
    **DEFAULT_UI_STRINGS,
    **DEFAULT_PANEL_STRINGS,
}
