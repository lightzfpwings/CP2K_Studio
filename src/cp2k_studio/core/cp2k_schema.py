"""CP2K 2026 official manual parameter registry, enums, defaults, and basis/potential presets.

Provides a pure-Python schema catalog aligned with `manual.cp2k.org` so both:
1. Curated Calculation Setup tabs (Tabs 1–4) expose selectable enum dropdowns, numeric-only
   inputs, and official CP2K manual default tooltips.
2. The Advanced AST Inspector (Tab 5) renders type-appropriate widgets (non-editable dropdowns
   for enums/booleans, spinboxes for integers/floats, numeric preset combos for tolerances) and
   live CP2K default-value hints.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Dict, List, Literal, Optional, Tuple
from typing import Dict, List, Optional, Tuple

from cp2k_studio.core.schema_specs import (
    BASIS_SET_FILE_OPTIONS,
    CP2K_PARAM_SPECS,
    POTENTIAL_FILE_OPTIONS,
    ParamKind,
    ParamSpec,
)
from cp2k_studio.core.structure_bridge import _DEFAULT_GTH_Q

_SPEC_BY_FULL_PATH: Dict[str, ParamSpec] = {}
_SPECS_BY_SECTION: Dict[str, List[ParamSpec]] = {}
for _spec in CP2K_PARAM_SPECS:
    _SPEC_BY_FULL_PATH[_spec.full_path] = _spec
    _SPECS_BY_SECTION.setdefault(_spec.section_path, []).append(_spec)


_SPEC_ALIASES: Dict[str, str] = {
    "GLOBAL.PROJECT_NAME": "GLOBAL.PROJECT",
    "GLOBAL.IOLEVEL": "GLOBAL.PRINT_LEVEL",
    "FORCE_EVAL.DFT.LSD": "FORCE_EVAL.DFT.UKS",
    "FORCE_EVAL.DFT.UNRESTRICTED_KOHN_SHAM": "FORCE_EVAL.DFT.UKS",
    "FORCE_EVAL.DFT.SPIN_POLARIZED": "FORCE_EVAL.DFT.UKS",
    "FORCE_EVAL.DFT.MULTIP": "FORCE_EVAL.DFT.MULTIPLICITY",
    "FORCE_EVAL.DFT.POISSON.PSOLVER": "FORCE_EVAL.DFT.POISSON.POISSON_SOLVER",
    "FORCE_EVAL.DFT.POISSON.POISSON": "FORCE_EVAL.DFT.POISSON.POISSON_SOLVER",
    "FORCE_EVAL.DFT.MGRID.RELATIVE_CUTOFF": "FORCE_EVAL.DFT.MGRID.REL_CUTOFF",
    "FORCE_EVAL.DFT.QS.INTERPOLATION": "FORCE_EVAL.DFT.QS.EXTRAPOLATION",
    "FORCE_EVAL.DFT.QS.WF_INTERPOLATION": "FORCE_EVAL.DFT.QS.EXTRAPOLATION",
    "MOTION.MD.TEMP_TOLERANCE": "MOTION.MD.TEMP_TOL",
    "MOTION.MD.TEMPERATURE_TOLERANCE": "MOTION.MD.TEMP_TOL",
}
_BRACKET_RE = re.compile(r"\[[^\]]*\]")


@lru_cache(maxsize=512)
def normalize_section_path(section_path: str) -> str:
    """Strip section parameters like `KIND[O]` -> `KIND` and uppercase segments."""
    cleaned = _BRACKET_RE.sub("", section_path or "")
    parts = [seg.strip().upper() for seg in cleaned.split(".") if seg.strip()]
    return ".".join(parts)


@lru_cache(maxsize=1024)
def lookup_param_spec(section_path: str, keyword: str) -> Optional[ParamSpec]:
    """Look up an official CP2K manual ParamSpec by section path and keyword."""
    norm_sec = normalize_section_path(section_path)
    kw = (keyword or "").strip().upper()
    if not norm_sec or not kw:
        return None
    full = f"{norm_sec}.{kw}"
    spec = _SPEC_BY_FULL_PATH.get(full)
    if spec is not None:
        return spec
    target = _SPEC_ALIASES.get(full)
    return _SPEC_BY_FULL_PATH.get(target) if target else None


@lru_cache(maxsize=512)
def get_param_spec(full_path: str) -> Optional[ParamSpec]:
    """Look up a ParamSpec by dot-separated full path (e.g. `FORCE_EVAL.DFT.MGRID.CUTOFF`)."""
    if "." not in full_path:
        return None
    sec, _, kw = full_path.rpartition(".")
    return lookup_param_spec(sec, kw)


def list_section_param_specs(section_path: str) -> List[ParamSpec]:
    """Return all official CP2K manual ParamSpecs registered under `section_path`."""
    norm_sec = normalize_section_path(section_path)
    return list(_SPECS_BY_SECTION.get(norm_sec, ()))


def list_all_schema_sections() -> List[str]:
    """Return all canonical CP2K section paths in logical declaration order."""
    return list(_SPECS_BY_SECTION.keys())


def is_equal_to_cp2k_default(spec: ParamSpec, raw_value: str) -> bool:
    """Return True if `raw_value` semantically equals `spec.default` per CP2K conventions."""
    val = (raw_value or "").strip()
    def_tok = spec.default_value_token()
    if not def_tok:
        return not val
    if not val:
        return True

    if spec.kind == "bool":
        def _b(s: str) -> Optional[bool]:
            u = s.strip().upper()
            if u in ("T", "TRUE", ".TRUE.", "YES", "ON", "1"):
                return True
            if u in ("F", "FALSE", ".FALSE.", "NO", "OFF", "0"):
                return False
            return None

        bv, bd = _b(val), _b(def_tok)
        return bv is not None and bd is not None and bv == bd

    if spec.kind in ("int", "float", "sci"):
        try:
            fv = float(val.split()[0].replace("D", "E").replace("d", "e"))
            fd = float(def_tok.replace("D", "E").replace("d", "e"))
            if abs(fd) < 1e-18:
                return abs(fv) < 1e-18
            return abs(fv - fd) <= max(1e-12, abs(fd) * 1e-6)
        except (ValueError, IndexError):
            return val.upper() == def_tok.upper()

    if spec.kind == "enum":
        vu = val.upper()
        du = def_tok.upper()
        if vu == du:
            return True
        from cp2k_studio.core.cp2k_abbreviations import apply_cp2k_abbreviations

        # Handle equivalent enum abbreviations (e.g. CG == CONJUGATE_GRADIENT, MT == MARTYNA_TUCKERMAN)
        pair_map = {
            ("CG", "CONJUGATE_GRADIENT"),
            ("SD", "STEEPEST_DESCENT"),
            ("MT", "MARTYNA_TUCKERMAN"),
            ("GEO_OPT", "GEOMETRY_OPTIMIZATION"),
            ("MD", "MOLECULAR_DYNAMICS"),
            ("MC", "MONTECARLO"),
            ("WFN_OPT", "WAVEFUNCTION_OPTIMIZATION"),
            ("ENERGY_FORCE", "ENERGY_AND_FORCES"),
            ("QS", "QUICKSTEP"),
            ("SL", "SCALAPACK"),
        }
        return (vu, du) in pair_map or (du, vu) in pair_map

    return val.strip().upper() == spec.default.strip().upper()


def _element_from_kind(kind_label: str) -> str:
    raw = re.sub(r"[^A-Za-z].*$", "", (kind_label or "").strip())
    if not raw:
        return ""
    return raw[0].upper() + raw[1:].lower()


def suggest_basis_sets(kind_label: str, current_value: str = "") -> List[str]:
    """Return selectable CP2K MOLOPT / GTH basis set options for a given element/kind."""
    sym = _element_from_kind(kind_label)
    q = _DEFAULT_GTH_Q.get(sym)
    choices: List[str] = []
    if current_value and current_value.strip():
        choices.append(current_value.strip())
    if q is not None:
        candidates = [
            f"DZVP-MOLOPT-SR-GTH-q{q}",
            f"SZV-MOLOPT-SR-GTH-q{q}",
            f"DZVP-MOLOPT-GTH-q{q}",
            f"TZVP-MOLOPT-GTH-q{q}",
            f"TZV2P-MOLOPT-GTH-q{q}",
            f"TZV2PX-MOLOPT-GTH-q{q}",
            f"TZVP-MOLOPT-SR-GTH-q{q}",
        ]
    else:
        candidates = []
    candidates.extend(
        [
            "DZVP-MOLOPT-SR-GTH",
            "SZV-MOLOPT-SR-GTH",
            "DZVP-MOLOPT-GTH",
            "TZVP-MOLOPT-GTH",
            "TZV2P-MOLOPT-GTH",
            "TZV2PX-MOLOPT-GTH",
            "DZVP-GTH-PBE",
            "TZVP-GTH-PBE",
            "6-31G*",
        ]
    )
    for c in candidates:
        if c not in choices:
            choices.append(c)
    return choices


def suggest_potentials(kind_label: str, xc_name: str = "PBE", current_value: str = "") -> List[str]:
    """Return selectable CP2K GTH / ALL pseudopotential options for a given element/kind."""
    sym = _element_from_kind(kind_label)
    q = _DEFAULT_GTH_Q.get(sym)
    xc_family = (xc_name or "PBE").strip().upper()
    if xc_family in ("REVPBE", "PBESOL", "PBE0", "HSE06", "SCAN"):
        xc_family = "PBE"
    elif xc_family in ("B3LYP", "OLYP"):
        xc_family = "BLYP"
    elif xc_family == "LDA":
        xc_family = "PADE"

    families: List[str] = [xc_family]
    for fam in ("PBE", "BLYP", "BP", "PADE", "HCTH120"):
        if fam not in families:
            families.append(fam)

    choices: List[str] = []
    if current_value and current_value.strip():
        choices.append(current_value.strip())
    if q is not None:
        for fam in families:
            cand = f"GTH-{fam}-q{q}"
            if cand not in choices:
                choices.append(cand)
    for fam in families:
        cand = f"GTH-{fam}"
        if cand not in choices:
            choices.append(cand)
    if "ALL" not in choices:
        choices.append("ALL")
    return choices
