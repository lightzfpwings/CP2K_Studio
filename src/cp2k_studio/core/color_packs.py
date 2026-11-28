"""External atom color-pack extension system for CP2K Studio.

Design:
- Built-in core ships ONLY with the default Matte Ceramic element palette (`default`).
- Additional atom color schemes are downloaded and loaded exclusively as external color packs
  (standalone `.json` files or Python `cp2k_studio.color_packs` entry-point plugins) from:
    1. Python entry points (`cp2k_studio.color_packs`)
    2. Project / installation-adjacent `color_packs/` directory (and `CP2K_STUDIO_COLOR_DIR` env var)
    3. User extension directory (`~/.cp2k_studio/color_packs/`)
    4. Explicit CLI `--color-pack <file.json>` or in-app `View -> Atom Colors -> Install Color Pack (.json)...`
- Partial packs that override only a subset of elements gracefully fall back to the built-in
  Matte Ceramic palette for any omitted elements.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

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


def _builtin_pack() -> ColorPack:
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

    name = str(data.get("name") or raw_id).strip()
    description = str(data.get("description") or "").strip()
    version = str(data.get("version") or "1.0.0").strip()
    author = str(data.get("author") or "").strip()

    return ColorPack(
        pack_id=raw_id,
        name=name,
        colors=colors,
        default_color=default_color,
        bond_colors=bond_colors,
        description=description,
        version=version,
        author=author,
        source_path=source_path,
        builtin=False,
    )


def load_color_pack_file(path: Path | str) -> ColorPack:
    """Load and validate an external JSON atom color pack from disk."""
    p = Path(path).resolve()
    raw = json.loads(p.read_text(encoding="utf-8"))
    return load_color_pack_dict(raw, source_path=p)


def default_user_color_packs_dir() -> Path:
    """Return the user-writable external atom color packs folder."""
    return Path.home() / ".cp2k_studio" / "color_packs"


def default_color_search_dirs() -> List[Path]:
    """Return ordered directories scanned for external atom color packs."""
    dirs: List[Path] = []
    # 1. Bundled or executable-adjacent `color_packs/` (supports PyInstaller frozen builds)
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        dirs.append(Path(meipass) / "color_packs")
    if getattr(sys, "frozen", False):
        dirs.append(Path(sys.executable).resolve().parent / "color_packs")
    # 2. Adjacent repository / distribution `color_packs/` folder (user drop-in)
    try:
        repo_root = Path(__file__).resolve().parents[3]
        dirs.append(repo_root / "color_packs")
    except IndexError:
        pass
    # 3. Optional environment variable override (os.pathsep-separated paths)
    env_dirs = os.environ.get("CP2K_STUDIO_COLOR_DIR", "").strip()
    if env_dirs:
        for part in env_dirs.split(os.pathsep):
            if part.strip():
                dirs.append(Path(part.strip()))
    # 4. User-level extension directory (highest priority)
    dirs.append(default_user_color_packs_dir())

    seen: set[Path] = set()
    unique: List[Path] = []
    for d in dirs:
        try:
            key = d.resolve()
        except OSError:
            key = d
        if key not in seen:
            seen.add(key)
            unique.append(d)
    return unique


class ColorPackManager:
    """Manages built-in Matte Ceramic palette plus dynamically discovered external color packs."""

    def __init__(
        self,
        *,
        search_dirs: Optional[Sequence[Path | str]] = None,
        user_packs_dir: Optional[Path | str] = None,
        enable_entry_points: bool = True,
    ) -> None:
        self._custom_search_dirs: Optional[List[Path]] = (
            [Path(p) for p in search_dirs] if search_dirs is not None else None
        )
        self._user_packs_dir = (
            Path(user_packs_dir) if user_packs_dir is not None else default_user_color_packs_dir()
        )
        self._enable_entry_points = enable_entry_points
        self._packs: Dict[str, ColorPack] = {BUILTIN_COLOR_PACK_ID: _builtin_pack()}
        self._current_id: str = BUILTIN_COLOR_PACK_ID
        self._listeners: List[Callable[[str], None]] = []
        self._load_errors: List[str] = []
        self.discover_packs()

    @property
    def user_packs_dir(self) -> Path:
        return self._user_packs_dir

    @property
    def current_id(self) -> str:
        return self._current_id

    @property
    def current_pack(self) -> ColorPack:
        return self._packs.get(self._current_id, self._packs[BUILTIN_COLOR_PACK_ID])

    @property
    def load_errors(self) -> List[str]:
        return list(self._load_errors)

    def add_listener(self, callback: Callable[[str], None]) -> None:
        if callback not in self._listeners:
            self._listeners.append(callback)

    def remove_listener(self, callback: Callable[[str], None]) -> None:
        if callback in self._listeners:
            self._listeners.remove(callback)

    def list_packs(self) -> List[ColorPack]:
        """Return built-in default pack first, followed by external packs sorted by id."""
        builtin = self._packs[BUILTIN_COLOR_PACK_ID]
        externals = sorted(
            (p for pid, p in self._packs.items() if pid != BUILTIN_COLOR_PACK_ID),
            key=lambda p: p.pack_id.lower(),
        )
        return [builtin, *externals]

    def list_external_packs(self) -> List[ColorPack]:
        return [p for p in self.list_packs() if not p.builtin]

    def get_pack(self, pack_id: str) -> Optional[ColorPack]:
        if pack_id in self._packs:
            return self._packs[pack_id]
        norm = pack_id.lower().replace("-", "_")
        for k, pack in self._packs.items():
            if k.lower().replace("-", "_") == norm:
                return pack
        return None

    def discover_packs(self) -> List[ColorPack]:
        """Scan Python entry points and external directories for atom color packs."""
        packs: Dict[str, ColorPack] = {BUILTIN_COLOR_PACK_ID: _builtin_pack()}
        errors: List[str] = []

        if self._enable_entry_points:
            for pack, err in self._discover_entry_points():
                if pack is not None:
                    packs[pack.pack_id] = pack
                if err:
                    errors.append(err)

        dirs = (
            list(self._custom_search_dirs)
            if self._custom_search_dirs is not None
            else default_color_search_dirs()
        )
        if self._user_packs_dir not in dirs:
            dirs.append(self._user_packs_dir)

        for folder in dirs:
            try:
                if not folder.is_dir():
                    continue
                pack_files = list(self._iter_pack_files(folder))
            except OSError:
                continue
            for json_file in pack_files:
                try:
                    pack = load_color_pack_file(json_file)
                    packs[pack.pack_id] = pack
                except Exception as exc:
                    errors.append(f"{json_file}: {exc}")

        self._packs = packs
        self._load_errors = errors
        if self.get_pack(self._current_id) is None:
            self._current_id = BUILTIN_COLOR_PACK_ID
        return self.list_packs()

    @staticmethod
    def _iter_pack_files(folder: Path) -> Iterable[Path]:
        """Yield top-level *.json packs and <subdir>/pack.json packs in deterministic order."""
        candidates: List[Path] = []
        for entry in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
            if entry.is_file() and entry.suffix.lower() == ".json":
                if entry.name.lower().endswith("template.json"):
                    continue
                candidates.append(entry)
            elif entry.is_dir():
                manifest = entry / "pack.json"
                if manifest.is_file():
                    candidates.append(manifest)
        return candidates

    def _discover_entry_points(self) -> List[tuple[Optional[ColorPack], Optional[str]]]:
        found: List[tuple[Optional[ColorPack], Optional[str]]] = []
        try:
            eps = metadata.entry_points(group=COLOR_ENTRY_POINT_GROUP)
        except Exception:
            return found

        for ep in eps:
            try:
                provider = ep.load()
                payload = provider() if callable(provider) else provider
                if isinstance(payload, ColorPack):
                    found.append((payload, None))
                elif isinstance(payload, (str, Path)):
                    p = Path(payload)
                    if p.is_dir():
                        for jf in self._iter_pack_files(p):
                            found.append((load_color_pack_file(jf), None))
                    else:
                        found.append((load_color_pack_file(p), None))
                elif isinstance(payload, Mapping):
                    found.append((load_color_pack_dict(payload), None))
            except Exception as exc:
                found.append((None, f"entry_point {ep.name}: {exc}"))
        return found

    def load_external_file(self, path: Path | str, *, activate: bool = False) -> ColorPack:
        """Load a standalone external color pack JSON into memory (e.g. via --color-pack)."""
        pack = load_color_pack_file(path)
        self._packs[pack.pack_id] = pack
        if activate:
            self.set_color_pack(pack.pack_id)
        return pack

    def install_pack_file(self, source_file: Path | str, *, activate: bool = True) -> ColorPack:
        """Validate and copy a downloaded JSON color pack into the user color_packs folder."""
        src = Path(source_file)
        pack = load_color_pack_file(src)
        self._user_packs_dir.mkdir(parents=True, exist_ok=True)
        safe_id = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in pack.pack_id)
        dest = self._user_packs_dir / f"{safe_id}.json"
        if src.resolve() != dest.resolve():
            shutil.copy2(src, dest)
        installed = load_color_pack_file(dest)
        self._packs[installed.pack_id] = installed
        if activate:
            self.set_color_pack(installed.pack_id)
        return installed

    def export_template(self, destination: Path | str) -> Path:
        """Write an up-to-date reference JSON template for authoring external color packs."""
        dest = Path(destination)
        dest.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": COLOR_PACK_SCHEMA_VERSION,
            "id": "my_custom_colors",
            "name": "My Custom Atom Colors",
            "description": "Custom element color scheme for CP2K Studio",
            "version": "1.0.0",
            "author": "",
            "colors": dict(DEFAULT_ELEMENT_HEX),
            "default_color": DEFAULT_UNKNOWN_ELEMENT_HEX,
            "bond_colors": dict(DEFAULT_BOND_HEX),
        }
        dest.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return dest

    def set_color_pack(self, pack_id: str) -> bool:
        """Switch active atom color pack by id. Returns True if found and applied."""
        pack = self.get_pack(pack_id)
        if pack is None:
            return False
        changed = pack.pack_id != self._current_id
        self._current_id = pack.pack_id
        if changed:
            for cb in list(self._listeners):
                cb(self._current_id)
        return True

    def resolve_element_hex(self, symbol: str) -> Optional[str]:
        """Resolve element display hex color via active pack with built-in Matte fallback."""
        pack = self.current_pack
        if symbol in pack.colors:
            return pack.colors[symbol]
        if symbol in DEFAULT_ELEMENT_HEX:
            return DEFAULT_ELEMENT_HEX[symbol]
        if pack.default_color is not None:
            return pack.default_color
        return None

    def resolve_element_rgb(self, symbol: str) -> Optional[Tuple[float, float, float]]:
        hex_col = self.resolve_element_hex(symbol)
        if hex_col is None:
            return None
        return hex_to_rgb_float(hex_col)

    def resolve_bond_hex(self) -> Tuple[str, str, str]:
        """Return `(light, mid, dark)` hex colors for ball-and-stick bond cylinders."""
        bc = self.current_pack.bond_colors
        return (
            bc.get("light", DEFAULT_BOND_HEX["light"]),
            bc.get("mid", DEFAULT_BOND_HEX["mid"]),
            bc.get("dark", DEFAULT_BOND_HEX["dark"]),
        )


_GLOBAL_COLOR_MANAGER: Optional[ColorPackManager] = None


def get_color_pack_manager() -> ColorPackManager:
    global _GLOBAL_COLOR_MANAGER
    if _GLOBAL_COLOR_MANAGER is None:
        _GLOBAL_COLOR_MANAGER = ColorPackManager()
    return _GLOBAL_COLOR_MANAGER


def set_color_pack_manager(manager: ColorPackManager) -> None:
    global _GLOBAL_COLOR_MANAGER
    _GLOBAL_COLOR_MANAGER = manager
