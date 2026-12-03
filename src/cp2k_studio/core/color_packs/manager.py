"""Discovery, installation, and global runtime manager for external atom color packs."""

from __future__ import annotations

import json
import os
import shutil
import sys
from importlib import metadata
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .defaults import (
    BUILTIN_COLOR_PACK_ID,
    COLOR_ENTRY_POINT_GROUP,
    COLOR_PACK_SCHEMA_VERSION,
    DEFAULT_BOND_HEX,
    DEFAULT_ELEMENT_HEX,
    DEFAULT_UNKNOWN_ELEMENT_HEX,
    ColorPack,
    builtin_color_pack,
    hex_to_rgb_float,
    load_color_pack_dict,
    load_color_pack_file,
)


def default_user_color_packs_dir() -> Path:
    """Return the user-writable external atom color packs folder."""
    return Path.home() / ".cp2k_studio" / "color_packs"


def default_color_search_dirs() -> List[Path]:
    """Return ordered directories scanned for external atom color packs."""
    dirs: List[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        dirs.append(Path(meipass) / "color_packs")
    if getattr(sys, "frozen", False):
        dirs.append(Path(sys.executable).resolve().parent / "color_packs")
    try:
        repo_root = Path(__file__).resolve().parents[4]
        dirs.append(repo_root / "color_packs")
    except IndexError:
        pass
    env_dirs = os.environ.get("CP2K_STUDIO_COLOR_DIR", "").strip()
    if env_dirs:
        for part in env_dirs.split(os.pathsep):
            if part.strip():
                dirs.append(Path(part.strip()))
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
        self._packs: Dict[str, ColorPack] = {BUILTIN_COLOR_PACK_ID: builtin_color_pack()}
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
        packs: Dict[str, ColorPack] = {BUILTIN_COLOR_PACK_ID: builtin_color_pack()}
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
