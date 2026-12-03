"""Built-in Matte Ceramic atom palette, color pack model, and JSON loader."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple

BUILTIN_COLOR_PACK_ID = "default"
COLOR_PACK_SCHEMA_VERSION = 1
COLOR_ENTRY_POINT_GROUP = "cp2k_studio.color_packs"

# Built-in publication-grade matte ceramic element colors (single source of truth)
DEFAULT_ELEMENT_HEX: Dict[str, str] = {
    "H": "#F3F3EE",
    "He": "#D8EEF2",
    "Li": "#B583D6",
    "Be": "#7BB86F",
    "B": "#E29578",
    "C": "#586770",
    "N": "#4E80D1",
    "O": "#D75147",
    "F": "#4ADE80",
    "Ne": "#A8DCE8",
    "Na": "#9B7AD6",
    "Mg": "#6BB86B",
    "Al": "#A8AEB4",
    "Si": "#C8A07A",
    "P": "#E87A35",
    "S": "#DFB12F",
    "Cl": "#3EB868",
    "Ar": "#8EC9D9",
    "K": "#8B6AC9",
    "Ca": "#5EA85E",
    "Ti": "#93A0AE",
    "V": "#8B95A5",
    "Cr": "#7892B5",
    "Mn": "#9A749E",
    "Fe": "#C97538",
    "Co": "#C97A8A",
    "Ni": "#5FA572",
    "Cu": "#C67B52",
    "Zn": "#7D8597",
    "Br": "#9E5E2A",
    "Ag": "#B5BDC4",
    "I": "#9658C7",
    "Pt": "#99A4B2",
    "Au": "#D1A338",
    "Pb": "#626973",
}

DEFAULT_BOND_HEX: Dict[str, str] = {
    "light": "#A2AEB0",
    "mid": "#8E9C9F",
    "dark": "#697679",
}

DEFAULT_UNKNOWN_ELEMENT_HEX = "#AB87BA"

_HEX6_RE = re.compile(r"^#?([0-9A-Fa-f]{6})$")
_HEX3_RE = re.compile(r"^#?([0-9A-Fa-f]{3})$")


def hex_to_rgb_float(hex_str: str) -> Tuple[float, float, float]:
    h = hex_str.lstrip("#")
    return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)


def normalize_element_symbol(raw: str) -> str:
    s = str(raw).strip()
    if not s or not s.isalpha() or len(s) > 3:
        raise ValueError(f"Invalid element symbol in color pack: {raw!r}")
    return s[0].upper() + s[1:].lower()


def normalize_hex_color(raw: Any) -> str:
    """Validate and normalize a color value (`#RRGGBB`, `#RGB`, or `[r, g, b]`) to `#RRGGBB`."""
    if isinstance(raw, str):
        s = raw.strip()
        m6 = _HEX6_RE.match(s)
        if m6:
            return f"#{m6.group(1).upper()}"
        m3 = _HEX3_RE.match(s)
        if m3:
            c = m3.group(1).upper()
            return f"#{c[0]*2}{c[1]*2}{c[2]*2}"
        raise ValueError(f"Invalid hex color string: {raw!r} (expected #RRGGBB)")

    if isinstance(raw, (list, tuple)) and len(raw) == 3:
        try:
            vals = [float(x) for x in raw]
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid RGB color tuple: {raw!r}") from exc
        if all(0.0 <= v <= 1.0 for v in vals) and any(isinstance(x, float) for x in raw):
            r, g, b = [round(v * 255.0) for v in vals]
        elif all(0.0 <= v <= 255.0 for v in vals):
            r, g, b = [round(v) for v in vals]
        else:
            raise ValueError(f"RGB color components out of range: {raw!r}")
        return f"#{r:02X}{g:02X}{b:02X}"

    raise ValueError(f"Unsupported color format: {raw!r} (expected #RRGGBB or [r, g, b])")


@dataclass(frozen=True)
class ColorPack:
    """Metadata and element color overrides for an atom display color pack."""

    pack_id: str
    name: str
    colors: Dict[str, str]
    default_color: Optional[str] = None
    bond_colors: Dict[str, str] = field(default_factory=dict)
    description: str = ""
    version: str = "1.0.0"
    author: str = ""
    source_path: Optional[Path] = None
    builtin: bool = False

    @property
    def display_label(self) -> str:
        return self.name or self.pack_id


def builtin_color_pack() -> ColorPack:
    return ColorPack(
        pack_id=BUILTIN_COLOR_PACK_ID,
        name="Matte Ceramic (Built-in)",
        colors=dict(DEFAULT_ELEMENT_HEX),
        default_color=None,
        bond_colors=dict(DEFAULT_BOND_HEX),
        description="Built-in publication-grade matte ceramic element palette.",
        version="1.0.0",
        author="CP2K Studio",
        builtin=True,
    )


def load_color_pack_dict(
    data: Mapping[str, Any],
    *,
    source_path: Optional[Path] = None,
) -> ColorPack:
    """Validate and construct an external `ColorPack` from a parsed JSON mapping."""
    if not isinstance(data, Mapping):
        raise ValueError("Color pack root must be a JSON object.")

    schema_ver = data.get("schema_version", COLOR_PACK_SCHEMA_VERSION)
    if not isinstance(schema_ver, int) or schema_ver < 1:
        raise ValueError(f"Unsupported color pack schema_version: {schema_ver!r}")

    raw_id = str(data.get("id") or data.get("pack_id") or "").strip()
    if not raw_id:
        raise ValueError("Color pack is missing a non-empty 'id' field.")
    if raw_id.lower() == BUILTIN_COLOR_PACK_ID:
        raise ValueError("External color pack cannot overwrite built-in 'default' pack.")

    raw_colors = data.get("colors")
    if not isinstance(raw_colors, Mapping) or len(raw_colors) == 0:
        raise ValueError(f"Color pack '{raw_id}' must contain a non-empty 'colors' object.")

    colors: Dict[str, str] = {}
    for sym_key, color_val in raw_colors.items():
        sym = normalize_element_symbol(str(sym_key))
        colors[sym] = normalize_hex_color(color_val)

    default_color: Optional[str] = None
    if data.get("default_color") is not None:
        default_color = normalize_hex_color(data["default_color"])

    bond_colors: Dict[str, str] = {}
    raw_bonds = data.get("bond_colors")
    if raw_bonds is not None:
        if not isinstance(raw_bonds, Mapping):
            raise ValueError(f"Color pack '{raw_id}' field 'bond_colors' must be an object.")
        for stop_key in ("light", "mid", "dark"):
            if stop_key in raw_bonds and raw_bonds[stop_key] is not None:
                bond_colors[stop_key] = normalize_hex_color(raw_bonds[stop_key])

    return ColorPack(
        pack_id=raw_id,
        name=str(data.get("name") or raw_id).strip(),
        colors=colors,
        default_color=default_color,
        bond_colors=bond_colors,
        description=str(data.get("description") or "").strip(),
        version=str(data.get("version") or "1.0.0").strip(),
        author=str(data.get("author") or "").strip(),
        source_path=source_path,
        builtin=False,
    )


def load_color_pack_file(path: Path | str) -> ColorPack:
    """Load and validate an external JSON atom color pack from disk."""
    p = Path(path).resolve()
    raw = json.loads(p.read_text(encoding="utf-8"))
    return load_color_pack_dict(raw, source_path=p)
