"""CP2K parameter specification dataclass and standard library filenames."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Optional, Tuple

from cp2k_studio.core.i18n import get_language_manager

ParamKind = Literal["enum", "bool", "int", "float", "sci", "string"]


@dataclass(frozen=True)
class ParamSpec:
    """Metadata for a single CP2K input keyword aligned with the official CP2K manual."""

    section_path: str  # Canonical normalized section path, e.g. "FORCE_EVAL.DFT.SCF.OT"
    keyword: str  # Uppercase CP2K keyword name, e.g. "PRECONDITIONER"
    kind: ParamKind
    default: str  # Official CP2K manual default value (human-readable, with unit if applicable)
    options: Tuple[str, ...] = ()
    unit: str = ""
    min_val: Optional[float] = None
    max_val: Optional[float] = None
    step: float = 1.0
    decimals: int = 2
    desc_en: str = ""
    desc_zh: str = ""

    @property
    def full_path(self) -> str:
        return f"{self.section_path}.{self.keyword}"

    def description(self, *, is_cjk: Optional[bool] = None) -> str:
        cjk = get_language_manager().is_cjk if is_cjk is None else is_cjk
        return self.desc_zh if (cjk and self.desc_zh) else self.desc_en

    def default_value_token(self) -> str:
        """Return the bare value token (without trailing unit note) suitable for pre-filling controls."""
        raw = self.default.strip()
        if not raw or raw.lower().startswith("none"):
            return ""
        return raw.split()[0]

    def format_tooltip(self, *, is_cjk: Optional[bool] = None) -> str:
        cjk = get_language_manager().is_cjk if is_cjk is None else is_cjk
        desc = self.description(is_cjk=cjk)
        if cjk:
            lines = [f"CP2K 参数: {self.full_path}", f"CP2K 默认值: {self.default}"]
        else:
            lines = [f"CP2K Keyword: {self.full_path}", f"CP2K Default: {self.default}"]
        if desc:
            lines.append(desc)
        return "\n".join(lines)


# Standard CP2K library filenames (selectable in Basis & Potential tab & Advanced Inspector)
BASIS_SET_FILE_OPTIONS: Tuple[str, ...] = (
    "BASIS_MOLOPT",
    "BASIS_MOLOPT_UCL",
    "BASIS_MOLOPT_UZH",
    "GTH_BASIS_SETS",
    "ALL_BASIS_SETS",
    "EMSL_BASIS_SETS",
    "BASIS_SET",
)

POTENTIAL_FILE_OPTIONS: Tuple[str, ...] = (
    "GTH_POTENTIALS",
    "POTENTIAL_UZH",
    "ALL_POTENTIALS",
    "POTENTIAL",
)
