"""External presets.ini configuration loader with layered override hierarchy.

Lookup priority (low -> high, later files override earlier entries):
1. Built-in default presets.ini bundled inside defaults/presets.ini
2. User config (~/.config/cp2k_tools/presets.ini or %APPDATA%/cp2k_tools/presets.ini)
3. Executable directory (<dir of cp2ktool(.exe/.pyz)>/presets.ini)
4. Current working directory (./presets.ini or ./cp2k_presets.ini)
5. Explicit --config <path> passed on the command line
"""

from __future__ import annotations

import configparser
import os
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from .parser import DEFAULT_PRESERVE_SECTIONS, FormatOptions


@dataclass
class PatchRule:
    """Single modification instruction parsed from presets.ini or CLI."""

    action: str  # "set" | "update" | "upsert" | "delete"
    path: str  # e.g. "FORCE_EVAL.DFT.SCF.MAX_SCF"
    value: Optional[str] = None
    source: str = ""


@dataclass
class PresetConfig:
    """Loaded and merged configuration from all discovered presets.ini layers."""

    format_options: FormatOptions = field(default_factory=FormatOptions)
    layers: Dict[str, List[PatchRule]] = field(default_factory=dict)
    loaded_sources: List[str] = field(default_factory=list)

    def get_rules(self, section_name: str) -> List[PatchRule]:
        return list(self.layers.get(section_name.lower(), []))

    def _list_by_prefix(self, prefix: str) -> List[str]:
        return sorted(name[len(prefix) :] for name in self.layers if name.startswith(prefix))

    def list_profiles(self) -> List[str]:
        return self._list_by_prefix("profile.")

    def list_tasks(self) -> List[str]:
        return self._list_by_prefix("task.")

    def list_solvers(self) -> List[str]:
        return self._list_by_prefix("solver.")

    @property
    def profiles(self) -> List[str]:
        return self.list_profiles()

    @property
    def tasks(self) -> List[str]:
        return self.list_tasks()

    @property
    def solvers(self) -> List[str]:
        return self.list_solvers()


def parse_rule_entry(raw_key: str, raw_val: Optional[str], source: str = "") -> PatchRule:
    """Parse a rule entry with optional prefix operator (~, +, -)."""
    key = raw_key.strip()
    val = raw_val.strip() if raw_val is not None else ""
    if key.startswith("-"):
        return PatchRule("delete", key[1:].strip(), None, source)
    if key.startswith("+"):
        return PatchRule("upsert", key[1:].strip(), val, source)
    if key.startswith("~"):
        return PatchRule("update", key[1:].strip(), val, source)
    return PatchRule("set", key, val, source)


def parse_cli_override(spec: str, action_hint: Optional[str] = None) -> PatchRule:
    """Parse a CLI override string such as 'MOTION.CELL_OPT.MAX_ITER=512' or '+PATH=VAL'."""
    if action_hint == "delete":
        return PatchRule("delete", spec.lstrip("-").strip(), None, "cli")
    if "=" not in spec:
        if spec.strip().startswith("-"):
            return PatchRule("delete", spec.strip()[1:].strip(), None, "cli")
        raise ValueError(f"Expected PATH=VALUE format, got: '{spec}'")
    left, right = spec.split("=", 1)
    return parse_rule_entry(left, right, source="cli")


def _parse_bool(val: str, default: bool) -> bool:
    low = val.strip().lower()
    if low in ("true", "1", "yes", "on", "t"):
        return True
    if low in ("false", "0", "no", "off", "f"):
        return False
    return default


def get_builtin_presets_text() -> str:
    """Load the default presets.ini bundled with the package (source, wheel, .pyz, PyInstaller, Nuitka)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        for rel in (
            Path("cp2k_studio") / "tools" / "defaults" / "presets.ini",
            Path("cp2k_tools") / "defaults" / "presets.ini",
        ):
            candidate = Path(meipass) / rel
            if candidate.is_file():
                return candidate.read_text(encoding="utf-8")

    pkg = f"{__package__}.defaults" if __package__ else "defaults"
    try:
        from importlib import resources as importlib_resources

        if hasattr(importlib_resources, "files"):
            return importlib_resources.files(pkg).joinpath("presets.ini").read_text(encoding="utf-8")
        return importlib_resources.read_text(pkg, "presets.ini", encoding="utf-8")
    except Exception:
        pass

    local = Path(__file__).resolve().parent / "defaults" / "presets.ini"
    if local.is_file():
        return local.read_text(encoding="utf-8-sig")

    for rel in (
        Path("cp2k_studio") / "tools" / "defaults" / "presets.ini",
        Path("cp2k_tools") / "defaults" / "presets.ini",
    ):
        exe_data = Path(sys.executable).resolve().parent / rel
        if exe_data.is_file():
            return exe_data.read_text(encoding="utf-8-sig")

    raise FileNotFoundError("Built-in defaults/presets.ini could not be located.")


def get_executable_dir() -> Path:
    """Return directory containing the executable (Nuitka onefile, PyInstaller, .pyz, or script)."""
    nuitka_bin = os.environ.get("NUITKA_ONEFILE_BINARY")
    if nuitka_bin:
        return Path(nuitka_bin).resolve().parent
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    if sys.argv and sys.argv[0]:
        argv0 = Path(sys.argv[0])
        if argv0.exists():
            return argv0.resolve().parent
        which_path = shutil.which(sys.argv[0])
        if which_path:
            return Path(which_path).resolve().parent
    return Path.cwd().resolve()


def get_user_config_path() -> Path:
    """Return platform-appropriate user-level presets.ini path."""
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / "cp2k_tools" / "presets.ini"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "cp2k_tools" / "presets.ini"
    return Path.home() / ".config" / "cp2k_tools" / "presets.ini"


def discover_config_files(explicit_config: Optional[Path] = None) -> List[Path]:
    """Return ordered list of existing external presets.ini files (low -> high priority)."""
    candidates: List[Path] = []
    seen: set = set()

    def _add(p: Optional[Path]) -> None:
        if p is None:
            return
        try:
            resolved = p.resolve()
        except OSError:
            return
        if resolved.is_file() and str(resolved) not in seen:
            seen.add(str(resolved))
            candidates.append(resolved)

    _add(get_user_config_path())
    _add(get_executable_dir() / "presets.ini")
    _add(Path.cwd() / "presets.ini")
    _add(Path.cwd() / "cp2k_presets.ini")

    if explicit_config is not None:
        if not explicit_config.is_file():
            raise FileNotFoundError(f"Config file not found: '{explicit_config}'")
        _add(explicit_config)

    return candidates


def _apply_ini_text(config: PresetConfig, text: str, source_label: str) -> None:
    """Parse one INI text layer and merge it into PresetConfig."""
    cp = configparser.ConfigParser(
        interpolation=None,
        delimiters=("=",),
        comment_prefixes=("#", ";"),
        inline_comment_prefixes=("#", ";"),
        allow_no_value=True,
    )
    cp.optionxform = str
    cp.read_string(text, source=source_label)
    config.loaded_sources.append(source_label)

    for section in cp.sections():
        sec_low = section.strip().lower()
        if sec_low == "format":
            fmt = config.format_options
            for k, v in cp.items(section):
                kl, vs = k.strip().lower(), (v or "").strip()
                if kl == "strip_comments":
                    fmt.strip_comments = _parse_bool(vs, fmt.strip_comments)
                elif kl == "strip_blank_lines":
                    fmt.strip_blank_lines = _parse_bool(vs, fmt.strip_blank_lines)
                elif kl == "indent_size":
                    try:
                        fmt.indent_size = max(0, int(vs))
                    except ValueError:
                        pass
                elif kl == "preserve_sections":
                    items = [s.strip().upper() for s in vs.split(",") if s.strip()]
                    fmt.preserve_sections = set(items) if items else set(DEFAULT_PRESERVE_SECTIONS)
                elif kl == "line_ending" and vs.lower() in ("lf", "crlf"):
                    fmt.line_ending = vs.lower()
                elif kl == "explicit_end_names":
                    fmt.explicit_end_names = _parse_bool(vs, fmt.explicit_end_names)
            continue

        existing = config.layers.setdefault(sec_low, [])
        path_index: Dict[str, int] = {r.path.upper(): i for i, r in enumerate(existing)}
        for raw_k, raw_v in cp.items(section):
            rule = parse_rule_entry(raw_k, raw_v, source=f"{sec_low} ({source_label})")
            key_upper = rule.path.upper()
            if key_upper in path_index:
                existing[path_index[key_upper]] = rule
            else:
                path_index[key_upper] = len(existing)
                existing.append(rule)


def load_presets(
    explicit_config: Optional[Path] = None,
    no_default_discovery: bool = False,
) -> PresetConfig:
    """Load built-in defaults and overlay discovered/explicit external presets.ini files."""
    cfg = PresetConfig()
    _apply_ini_text(cfg, get_builtin_presets_text(), source_label="<builtin:presets.ini>")

    if no_default_discovery:
        if explicit_config is not None:
            if not explicit_config.is_file():
                raise FileNotFoundError(f"Config file not found: '{explicit_config}'")
            _apply_ini_text(cfg, explicit_config.read_text(encoding="utf-8-sig"), str(explicit_config.resolve()))
        return cfg

    for path in discover_config_files(explicit_config=explicit_config):
        _apply_ini_text(cfg, path.read_text(encoding="utf-8-sig"), str(path))
    return cfg
