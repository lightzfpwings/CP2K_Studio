"""External atom color-pack extension system for CP2K Studio."""

from __future__ import annotations

from .defaults import (
    BUILTIN_COLOR_PACK_ID,
    COLOR_ENTRY_POINT_GROUP,
    COLOR_PACK_SCHEMA_VERSION,
    DEFAULT_BOND_HEX,
    DEFAULT_ELEMENT_HEX,
    DEFAULT_UNKNOWN_ELEMENT_HEX,
    ColorPack,
    hex_to_rgb_float,
    load_color_pack_dict,
    load_color_pack_file,
    normalize_element_symbol,
    normalize_hex_color,
)
from .manager import (
    ColorPackManager,
    default_color_search_dirs,
    default_user_color_packs_dir,
    get_color_pack_manager,
    set_color_pack_manager,
)

__all__ = [
    "BUILTIN_COLOR_PACK_ID",
    "COLOR_ENTRY_POINT_GROUP",
    "COLOR_PACK_SCHEMA_VERSION",
    "DEFAULT_BOND_HEX",
    "DEFAULT_ELEMENT_HEX",
    "DEFAULT_UNKNOWN_ELEMENT_HEX",
    "ColorPack",
    "ColorPackManager",
    "default_color_search_dirs",
    "default_user_color_packs_dir",
    "get_color_pack_manager",
    "hex_to_rgb_float",
    "load_color_pack_dict",
    "load_color_pack_file",
    "normalize_element_symbol",
    "normalize_hex_color",
    "set_color_pack_manager",
]
