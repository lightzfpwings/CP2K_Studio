"""Internationalization (i18n) and external language-pack extension manager for CP2K Studio.

Design:
- Built-in default language is always English (`en`), with zero non-English text hardcoded in core UI.
- Additional languages are loaded exclusively as external language packs (JSON files or Python
  `cp2k_studio.language_packs` entry-point plugins) from:
    1. Python entry points (`cp2k_studio.language_packs`)
    2. Project / installation-adjacent `language_packs/` directory (and `CP2K_STUDIO_LANG_DIR` env var)
    3. User extension directory (`~/.cp2k_studio/language_packs/`)
    4. Explicit `--lang-pack <file.json>` or in-app "Install Language Pack (.json)..."
- Missing keys or malformed format placeholders in any external pack gracefully fall back to English.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence

from cp2k_studio.core.i18n_defaults import (
    BUILTIN_LOCALE,
    DEFAULT_STRINGS,
    ENTRY_POINT_GROUP,
    PACK_SCHEMA_VERSION,
)


@dataclass(frozen=True)
class LanguagePack:
    """Metadata and translation mapping for a built-in or external language pack."""

    code: str
    name: str
    english_name: str
    strings: Mapping[str, str]
    version: str = "1.0.0"
    author: str = ""
    is_cjk: bool = False
    source_path: Optional[Path] = None
    builtin: bool = False

    @property
    def display_label(self) -> str:
        if self.builtin:
            return f"{self.name} (Built-in)"
        return f"{self.name} ({self.code})"


def _default_pack() -> LanguagePack:
    return LanguagePack(
        code=BUILTIN_LOCALE,
        name="English",
        english_name="English",
        strings=dict(DEFAULT_STRINGS),
        version="1.0.0",
        author="CP2K Studio",
        is_cjk=False,
        source_path=None,
        builtin=True,
    )


def _infer_is_cjk(code: str, strings: Mapping[str, str]) -> bool:
    norm = code.lower().replace("-", "_")
    if norm.startswith(("zh", "ja", "ko")):
        return True
    sample = "".join(list(strings.values())[:25])
    return any("\u3000" <= ch <= "\u9fff" or "\uac00" <= ch <= "\ud7af" for ch in sample)


def load_language_pack_file(path: Path | str) -> LanguagePack:
    """Parse and validate an external JSON language pack file."""
    target = Path(path)
    raw = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Language pack must be a JSON object: {target}")
    return load_language_pack_dict(raw, source_path=target)


def load_language_pack_dict(data: Mapping[str, Any], *, source_path: Optional[Path] = None) -> LanguagePack:
    """Validate and construct a LanguagePack from a parsed JSON dict."""
    code = str(data.get("code", "")).strip()
    if not code:
        raise ValueError("Language pack is missing required non-empty field 'code'.")
    if code.lower() == BUILTIN_LOCALE:
        raise ValueError("External language packs cannot override built-in locale code 'en'.")

    name = str(data.get("name") or code).strip()
    english_name = str(data.get("english_name") or name).strip()
    version = str(data.get("version") or "1.0.0").strip()
    author = str(data.get("author") or "").strip()

    raw_strings = data.get("strings")
    if not isinstance(raw_strings, Mapping):
        raise ValueError("Language pack is missing required object field 'strings'.")
    strings = {str(k): str(v) for k, v in raw_strings.items() if isinstance(k, str) and v is not None}

    is_cjk = bool(data["is_cjk"]) if "is_cjk" in data else _infer_is_cjk(code, strings)
    return LanguagePack(
        code=code,
        name=name,
        english_name=english_name,
        strings=strings,
        version=version,
        author=author,
        is_cjk=is_cjk,
        source_path=source_path,
        builtin=False,
    )


def default_user_packs_dir() -> Path:
    """Return the user-writable external language packs folder."""
    return Path.home() / ".cp2k_studio" / "language_packs"


def default_search_dirs() -> List[Path]:
    """Return ordered directories scanned for external language packs."""
    dirs: List[Path] = []
    # 1. Bundled frozen-app directory (PyInstaller _MEIPASS & executable-adjacent folder)
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            dirs.append(Path(meipass) / "language_packs")
        dirs.append(Path(sys.executable).resolve().parent / "language_packs")
    # 2. Adjacent repository / distribution `language_packs/` folder
    resolved = Path(__file__).resolve()
    if len(resolved.parents) > 3:
        dirs.append(resolved.parents[3] / "language_packs")
    # 3. Optional environment variable override (supports os.pathsep-separated paths)
    env_dirs = os.environ.get("CP2K_STUDIO_LANG_DIR", "").strip()
    if env_dirs:
        for part in env_dirs.split(os.pathsep):
            if part.strip():
                dirs.append(Path(part.strip()))
    # 3. User-level extension directory (highest priority)
    dirs.append(default_user_packs_dir())

    # Deduplicate preserving order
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


class LanguageManager:
    """Manages built-in English plus dynamically discovered external language packs."""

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
        self._user_packs_dir = Path(user_packs_dir) if user_packs_dir is not None else default_user_packs_dir()
        self._enable_entry_points = enable_entry_points
        self._packs: Dict[str, LanguagePack] = {BUILTIN_LOCALE: _default_pack()}
        self._current_code: str = BUILTIN_LOCALE
        self._listeners: List[Callable[[str], None]] = []
        self._load_errors: List[str] = []
        self.discover_packs()

    @property
    def user_packs_dir(self) -> Path:
        return self._user_packs_dir

    @property
    def current_code(self) -> str:
        return self._current_code

    @property
    def current_pack(self) -> LanguagePack:
        return self._packs.get(self._current_code, self._packs[BUILTIN_LOCALE])

    @property
    def is_cjk(self) -> bool:
        return self.current_pack.is_cjk

    @property
    def load_errors(self) -> List[str]:
        return list(self._load_errors)

    def add_listener(self, callback: Callable[[str], None]) -> None:
        if callback not in self._listeners:
            self._listeners.append(callback)

    def remove_listener(self, callback: Callable[[str], None]) -> None:
        if callback in self._listeners:
            self._listeners.remove(callback)

    def list_packs(self) -> List[LanguagePack]:
        """Return built-in English first, followed by external packs sorted by code."""
        builtin = self._packs[BUILTIN_LOCALE]
        externals = sorted(
            (p for code, p in self._packs.items() if code != BUILTIN_LOCALE),
            key=lambda p: p.code.lower(),
        )
        return [builtin, *externals]

    def list_external_packs(self) -> List[LanguagePack]:
        return [p for p in self.list_packs() if not p.builtin]

    def get_pack(self, code: str) -> Optional[LanguagePack]:
        if code in self._packs:
            return self._packs[code]
        norm = code.lower().replace("-", "_")
        for k, pack in self._packs.items():
            if k.lower().replace("-", "_") == norm:
                return pack
        return None

    def discover_packs(self) -> List[LanguagePack]:
        """Scan entry points and external directories for language packs."""
        packs: Dict[str, LanguagePack] = {BUILTIN_LOCALE: _default_pack()}
        errors: List[str] = []

        if self._enable_entry_points:
            for pack, err in self._discover_entry_points():
                if pack is not None:
                    packs[pack.code] = pack
                if err:
                    errors.append(err)

        dirs = (
            list(self._custom_search_dirs)
            if self._custom_search_dirs is not None
            else default_search_dirs()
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
                    pack = load_language_pack_file(json_file)
                    packs[pack.code] = pack
                except Exception as exc:
                    errors.append(f"{json_file}: {exc}")

        self._packs = packs
        self._load_errors = errors
        if self.get_pack(self._current_code) is None:
            self._current_code = BUILTIN_LOCALE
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

    def _discover_entry_points(self) -> List[tuple[Optional[LanguagePack], Optional[str]]]:
        found: List[tuple[Optional[LanguagePack], Optional[str]]] = []
        try:
            eps = metadata.entry_points(group=ENTRY_POINT_GROUP)
        except Exception:
            return found

        for ep in eps:
            try:
                provider = ep.load()
                payload = provider() if callable(provider) else provider
                if isinstance(payload, LanguagePack):
                    found.append((payload, None))
                elif isinstance(payload, (str, Path)):
                    p = Path(payload)
                    if p.is_dir():
                        for jf in self._iter_pack_files(p):
                            found.append((load_language_pack_file(jf), None))
                    else:
                        found.append((load_language_pack_file(p), None))
                elif isinstance(payload, Mapping):
                    found.append((load_language_pack_dict(payload), None))
            except Exception as exc:
                found.append((None, f"entry_point {ep.name}: {exc}"))
        return found

    def load_external_file(self, path: Path | str, *, activate: bool = False) -> LanguagePack:
        """Load a standalone external pack file into memory (e.g. via --lang-pack)."""
        pack = load_language_pack_file(path)
        self._packs[pack.code] = pack
        if activate:
            self.set_language(pack.code)
        return pack

    def install_pack_file(self, source_file: Path | str, *, activate: bool = True) -> LanguagePack:
        """Validate and copy an external JSON language pack into the user packs folder."""
        src = Path(source_file)
        pack = load_language_pack_file(src)
        self._user_packs_dir.mkdir(parents=True, exist_ok=True)
        safe_code = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in pack.code)
        dest = self._user_packs_dir / f"{safe_code}.json"
        if src.resolve() != dest.resolve():
            shutil.copy2(src, dest)
        installed = load_language_pack_file(dest)
        self._packs[installed.code] = installed
        if activate:
            self.set_language(installed.code)
        return installed

    def export_template(self, destination: Path | str) -> Path:
        """Write an up-to-date English reference template JSON for authoring new packs."""
        dest = Path(destination)
        dest.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": PACK_SCHEMA_VERSION,
            "code": "xx_YY",
            "name": "Your Language Name",
            "english_name": "Your Language (English)",
            "version": "1.0.0",
            "author": "",
            "is_cjk": False,
            "strings": dict(DEFAULT_STRINGS),
        }
        dest.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return dest

    def set_language(self, code: str) -> bool:
        """Switch active language by locale code. Returns True if found and applied."""
        pack = self.get_pack(code)
        if pack is None:
            return False
        changed = pack.code != self._current_code
        self._current_code = pack.code
        if changed:
            for cb in list(self._listeners):
                cb(self._current_code)
        return True

    def translate(self, key: str, default: Optional[str] = None, /, **kwargs: Any) -> str:
        """Translate a key using active pack with English fallback and safe formatting."""
        fallback = DEFAULT_STRINGS.get(key, default if default is not None else key)
        template = self.current_pack.strings.get(key, fallback)
        if not kwargs:
            return template
        try:
            return template.format(**kwargs)
        except Exception:
            try:
                return fallback.format(**kwargs)
            except Exception:
                return fallback


_GLOBAL_MANAGER: Optional[LanguageManager] = None


def get_language_manager() -> LanguageManager:
    global _GLOBAL_MANAGER
    if _GLOBAL_MANAGER is None:
        _GLOBAL_MANAGER = LanguageManager()
    return _GLOBAL_MANAGER


def set_language_manager(manager: LanguageManager) -> None:
    global _GLOBAL_MANAGER
    _GLOBAL_MANAGER = manager


def tr(key: str, default: Optional[str] = None, /, **kwargs: Any) -> str:
    """Module-level shorthand for translating UI strings through the active LanguageManager."""
    return get_language_manager().translate(key, default, **kwargs)
