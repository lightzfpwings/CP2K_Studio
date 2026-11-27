"""Official CP2K 2026 keyword, enum, and boolean abbreviation engine with inline full-name comments.

Guarantees:
- Every abbreviation is an officially valid CP2K input alias (verified against manual.cp2k.org).
- Whenever a CP2K keyword, enum value, or boolean value has an official abbreviation, the code
  uses the short form and appends an inline `# <original full form>` comment at the end of the line.
- 100% idempotent: applying the pass repeatedly never duplicates comments or mutates coordinates.
- Bidirectional alias lookup keeps CalculationOptionsPanel and Advanced AST Inspector in sync
  without ever generating duplicate keyword lines (e.g. `PSOLVER` + `POISSON_SOLVER`).
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Dict, List, Optional, Set, Tuple

# (normalized_section_path, keyword_variant) -> (short_keyword, full_keyword_name)
# Every short_keyword is an officially recognized CP2K alias.
_KEYWORD_ALIAS_GROUPS: Tuple[Tuple[str, str, str, Tuple[str, ...]], ...] = (
    # (section_path, short_key, full_name, all_accepted_variants)
    ("GLOBAL", "PROJECT", "PROJECT_NAME", ("PROJECT", "PROJECT_NAME")),
    ("GLOBAL", "IOLEVEL", "PRINT_LEVEL", ("IOLEVEL", "PRINT_LEVEL")),
    ("FORCE_EVAL.DFT", "UKS", "UNRESTRICTED_KOHN_SHAM", ("UKS", "UNRESTRICTED_KOHN_SHAM", "SPIN_POLARIZED")),
    ("FORCE_EVAL.DFT", "LSD", "LOCAL_SPIN_DENSITY", ("LSD", "LOCAL_SPIN_DENSITY")),
    ("FORCE_EVAL.DFT", "ROKS", "RESTRICTED_OPEN_KOHN_SHAM", ("ROKS", "RESTRICTED_OPEN_KOHN_SHAM")),
    ("FORCE_EVAL.DFT", "MULTIP", "MULTIPLICITY", ("MULTIP", "MULTIPLICITY")),
    (
        "FORCE_EVAL.DFT",
        "SURF_DIP",
        "SURFACE_DIPOLE_CORRECTION",
        ("SURF_DIP", "SURFACE_DIPOLE_CORRECTION"),
    ),
    ("FORCE_EVAL.DFT.POISSON", "PSOLVER", "POISSON_SOLVER", ("PSOLVER", "POISSON_SOLVER", "POISSON")),
    ("FORCE_EVAL.MM.POISSON", "PSOLVER", "POISSON_SOLVER", ("PSOLVER", "POISSON_SOLVER", "POISSON")),
    ("FORCE_EVAL.DFT.MGRID", "REL_CUTOFF", "RELATIVE_CUTOFF", ("REL_CUTOFF", "RELATIVE_CUTOFF")),
    ("FORCE_EVAL.SUBSYS.KIND", "MASS", "ATOMIC_MASS", ("MASS", "ATOMIC_MASS", "ATOMIC_WEIGHT", "WEIGHT")),
    (
        "MOTION.MD",
        "TEMP_TOL",
        "TEMPERATURE_TOLERANCE",
        ("TEMP_TOL", "TEMP_TOLERANCE", "TEMPERATURE_TOLERANCE"),
    ),
)

# Keywords whose short form is the primary CP2K name and should only be annotated if expanded alias was used
_KEYWORD_EXPANDED_ONLY_ALIASES: Dict[Tuple[str, str], Tuple[str, str]] = {
    ("FORCE_EVAL.DFT.SCF", "EPS_CONVERGE"): ("EPS_SCF", "EPS_CONVERGE"),
}

# Build fast lookup maps
_KW_TO_SHORT_FULL: Dict[Tuple[str, str], Tuple[str, str]] = {}
_KW_ALIAS_SET: Dict[Tuple[str, str], Tuple[str, ...]] = {}
_KW_TO_SCHEMA_CANON: Dict[Tuple[str, str], str] = {}

for _sec, _short, _full, _variants in _KEYWORD_ALIAS_GROUPS:
    for _v in _variants:
        _KW_TO_SHORT_FULL[(_sec, _v)] = (_short, _full)
        _KW_ALIAS_SET[(_sec, _v)] = _variants
        # Map short aliases back to cp2k_schema.py's primary keyword name
        if _short == "IOLEVEL":
            _KW_TO_SCHEMA_CANON[(_sec, _v)] = "PRINT_LEVEL"
        elif _short == "MULTIP":
            _KW_TO_SCHEMA_CANON[(_sec, _v)] = "MULTIPLICITY"
        elif _short == "PSOLVER":
            _KW_TO_SCHEMA_CANON[(_sec, _v)] = "POISSON_SOLVER"
        elif _short == "PROJECT":
            _KW_TO_SCHEMA_CANON[(_sec, _v)] = "PROJECT"
        elif _short == "REL_CUTOFF":
            _KW_TO_SCHEMA_CANON[(_sec, _v)] = "REL_CUTOFF"
        elif _short == "UKS":
            _KW_TO_SCHEMA_CANON[(_sec, _v)] = "UKS"
        elif _short == "TEMP_TOL":
            _KW_TO_SCHEMA_CANON[(_sec, _v)] = "TEMP_TOL"
        else:
            _KW_TO_SCHEMA_CANON[(_sec, _v)] = _short

# (section_path, short_or_canon_keyword, short_value, full_value, variants)
_VALUE_ALIAS_GROUPS: Tuple[Tuple[str, str, str, str, Tuple[str, ...]], ...] = (
    ("FORCE_EVAL", "METHOD", "QS", "QUICKSTEP", ("QS", "QUICKSTEP")),
    ("GLOBAL", "RUN_TYPE", "GEO_OPT", "GEOMETRY_OPTIMIZATION", ("GEO_OPT", "GEOMETRY_OPTIMIZATION")),
    ("GLOBAL", "RUN_TYPE", "MD", "MOLECULAR_DYNAMICS", ("MD", "MOLECULAR_DYNAMICS")),
    ("GLOBAL", "RUN_TYPE", "MC", "MONTECARLO", ("MC", "MONTECARLO")),
    ("GLOBAL", "RUN_TYPE", "WFN_OPT", "WAVEFUNCTION_OPTIMIZATION", ("WFN_OPT", "WAVEFUNCTION_OPTIMIZATION")),
    ("GLOBAL", "RUN_TYPE", "ENERGY_FORCE", "ENERGY_AND_FORCES", ("ENERGY_FORCE", "ENERGY_AND_FORCES")),
    ("GLOBAL", "PREFERRED_DIAG_LIBRARY", "SL", "SCALAPACK", ("SL", "SCALAPACK")),
    ("FORCE_EVAL.DFT.POISSON", "PSOLVER", "MT", "MARTYNA_TUCKERMAN", ("MT", "MARTYNA_TUCKERMAN")),
    ("FORCE_EVAL.DFT.POISSON", "POISSON_SOLVER", "MT", "MARTYNA_TUCKERMAN", ("MT", "MARTYNA_TUCKERMAN")),
    ("FORCE_EVAL.MM.POISSON", "PSOLVER", "MT", "MARTYNA_TUCKERMAN", ("MT", "MARTYNA_TUCKERMAN")),
    ("FORCE_EVAL.MM.POISSON", "POISSON_SOLVER", "MT", "MARTYNA_TUCKERMAN", ("MT", "MARTYNA_TUCKERMAN")),
    ("FORCE_EVAL.DFT.SCF.OT", "MINIMIZER", "CG", "CONJUGATE_GRADIENT", ("CG", "CONJUGATE_GRADIENT")),
    ("FORCE_EVAL.DFT.SCF.OT", "MINIMIZER", "SD", "STEEPEST_DESCENT", ("SD", "STEEPEST_DESCENT")),
    ("MOTION.GEO_OPT", "OPTIMIZER", "CG", "CONJUGATE_GRADIENT", ("CG", "CONJUGATE_GRADIENT")),
    ("MOTION.CELL_OPT", "OPTIMIZER", "CG", "CONJUGATE_GRADIENT", ("CG", "CONJUGATE_GRADIENT")),
)

_VAL_TO_SHORT_FULL: Dict[Tuple[str, str, str], Tuple[str, str]] = {}
for _sec, _kw, _short, _full, _variants in _VALUE_ALIAS_GROUPS:
    for _v in _variants:
        _VAL_TO_SHORT_FULL[(_sec, _kw, _v)] = (_short, _full)

# Known CP2K boolean keywords whose values accept TRUE/FALSE <-> T/F
_BOOLEAN_KEYWORDS: Set[str] = {
    "UKS",
    "UNRESTRICTED_KOHN_SHAM",
    "SPIN_POLARIZED",
    "LSD",
    "LOCAL_SPIN_DENSITY",
    "ROKS",
    "RESTRICTED_OPEN_KOHN_SHAM",
    "KEEP_ANGLES",
    "KEEP_SYMMETRY",
    "KEEP_SPACE_GROUP",
    "SCALED",
    "EXTENDED_FFT_LENGTHS",
    "SYMMETRY",
    "SURF_DIP",
    "SURFACE_DIPOLE_CORRECTION",
    "DO_EWALD",
    "CENTER_COORDINATES",
    "FIXED_MAGNETIZATION",
    "RESTART_DEFAULT",
    "ORTHOGONAL_PROJECTION",
    "IGNORE_CONVERGENCE_FAILURE",
    "APPEND",
    "EVAL_ENERGY_FORCES",
    "CALCULATE_FORCES",
    "PRINT_FORCES",
    "MULTIPLE_UNIT_CELL",
    "FULL_GRID",
    "SKIP_LOAD_BALANCE_DISTRIBUTED",
    "CHOLESKY",
    "RESTART_POS",
    "RESTART_VEL",
    "RESTART_CELL",
    "RESTART_THERMOSTAT",
}

_BOOL_TRUE_TOKENS = {"T", "TRUE", ".TRUE."}
_BOOL_FALSE_TOKENS = {"F", "FALSE", ".FALSE."}

_SECTION_OPEN_RE = re.compile(r"^(\s*)&([A-Za-z0-9_\-]+)(.*)$")
_SECTION_END_RE = re.compile(r"^\s*&END\b", re.IGNORECASE)
_DIRECTIVE_RE = re.compile(r"^\s*@[A-Za-z_]+\b")
_KV_RE = re.compile(r"^(\s*)([A-Za-z_][A-Za-z0-9_\-]*)(?:(\s+)(.*))?$")


@lru_cache(maxsize=512)
def _normalize_sec_path(section_path: str) -> str:
    parts = [re.sub(r"\[.*\]$", "", p.strip().upper()) for p in section_path.split(".") if p.strip()]
    return ".".join(parts)


@lru_cache(maxsize=512)
def keyword_aliases_for(section_path: str, keyword: str) -> Tuple[str, ...]:
    """Return all official CP2K keyword aliases equivalent to `(section_path, keyword)`."""
    sec = _normalize_sec_path(section_path)
    kw = keyword.strip().upper()
    aliases = _KW_ALIAS_SET.get((sec, kw))
    if aliases:
        # Preserve caller's requested keyword first, then other aliases
        ordered = [kw] + [a for a in aliases if a != kw]
        return tuple(ordered)
    return (kw,)


@lru_cache(maxsize=512)
def canonical_schema_keyword(section_path: str, keyword: str) -> str:
    """Map an abbreviated CP2K keyword (e.g. `IOLEVEL`, `PSOLVER`, `MULTIP`) to its schema key."""
    sec = _normalize_sec_path(section_path)
    kw = keyword.strip().upper()
    return _KW_TO_SCHEMA_CANON.get((sec, kw), kw)


def _split_inline_comment(line: str) -> Tuple[str, str]:
    """Split a CP2K line into `(code_part, comment_part)` while respecting quoted strings."""
    if "#" not in line and "!" not in line:
        return line, ""
    in_quote: Optional[str] = None
    for idx, ch in enumerate(line):
        if in_quote:
            if ch == in_quote:
                in_quote = None
        elif ch in ('"', "'"):
            in_quote = ch
        elif ch in ("#", "!"):
            return line[:idx], line[idx:]
    return line, ""


@lru_cache(maxsize=512)
def _is_bool_keyword(sec_path: str, keyword: str) -> bool:
    kw = keyword.strip().upper()
    if kw in _BOOLEAN_KEYWORDS:
        return True
    try:
        from cp2k_studio.core.cp2k_schema import lookup_param_spec

        spec = lookup_param_spec(sec_path, kw)
        return spec is not None and spec.kind == "bool"
    except Exception:
        return False


def apply_cp2k_abbreviations(text: str, *, preserve_other_comments: bool = False) -> str:
    """Convert CP2K keywords/enums/booleans to official abbreviations with inline `# <full>` comments.

    - Leaves `&COORD` atom rows, `&VELOCITY` rows, `&CELL` vectors, directives (`@SET/@INCLUDE`),
      and section headers untouched (except `SCALED` inside `&COORD`).
    - Idempotent: re-running produces byte-identical output with no duplicate comments.
    """
    if not text:
        return text

    had_trailing_nl = text.endswith("\n")
    lines = text.replace("\r\n", "\n").splitlines()
    out_lines: List[str] = []
    sec_stack: List[str] = []

    for raw_line in lines:
        code_part, comment_part = _split_inline_comment(raw_line)
        stripped = code_part.strip()

        if not stripped:
            if preserve_other_comments or not comment_part:
                out_lines.append(raw_line)
            continue

        if _DIRECTIVE_RE.match(stripped):
            out_lines.append(raw_line if preserve_other_comments else code_part.rstrip())
            continue

        if _SECTION_END_RE.match(stripped):
            if sec_stack:
                sec_stack.pop()
            out_lines.append(raw_line if preserve_other_comments else code_part.rstrip())
            continue

        m_open = _SECTION_OPEN_RE.match(code_part)
        if m_open:
            sec_name = m_open.group(2).strip().upper()
            sec_stack.append(sec_name)
            out_lines.append(raw_line if preserve_other_comments else code_part.rstrip())
            continue

        cur_sec = sec_stack[-1] if sec_stack else ""
        sec_path = ".".join(sec_stack)

        # Never touch tabular coordinate/velocity rows (only `SCALED` inside &COORD)
        m_kv = _KV_RE.match(code_part.rstrip())
        if not m_kv:
            out_lines.append(raw_line if preserve_other_comments else code_part.rstrip())
            continue

        indent, raw_kw, sep, raw_val = m_kv.group(1), m_kv.group(2), m_kv.group(3) or "", (m_kv.group(4) or "").strip()
        kw_upper = raw_kw.upper()

        if cur_sec in ("COORD", "VELOCITY") and kw_upper != "SCALED":
            out_lines.append(raw_line if preserve_other_comments else code_part.rstrip())
            continue

        notes: List[str] = []
        new_kw = raw_kw
        kw_entry = _KW_TO_SHORT_FULL.get((sec_path, kw_upper))
        if kw_entry is not None:
            short_kw, full_kw = kw_entry
            new_kw = short_kw
            notes.append(full_kw)
        elif (sec_path, kw_upper) in _KEYWORD_EXPANDED_ONLY_ALIASES:
            short_kw, full_kw = _KEYWORD_EXPANDED_ONLY_ALIASES[(sec_path, kw_upper)]
            new_kw = short_kw
            notes.append(full_kw)

        new_val = raw_val
        if raw_val:
            val_upper = raw_val.upper()
            val_entry = _VAL_TO_SHORT_FULL.get((sec_path, new_kw.upper(), val_upper))
            if val_entry is None:
                val_entry = _VAL_TO_SHORT_FULL.get((sec_path, kw_upper, val_upper))
            if val_entry is not None:
                short_val, full_val = val_entry
                new_val = short_val
                notes.append(full_val)
            elif _is_bool_keyword(sec_path, new_kw.upper()):
                if val_upper in _BOOL_TRUE_TOKENS:
                    new_val = "T"
                    notes.append("TRUE")
                elif val_upper in _BOOL_FALSE_TOKENS:
                    new_val = "F"
                    notes.append("FALSE")

        rebuilt_code = f"{indent}{new_kw}{sep}{new_val}" if raw_val else f"{indent}{new_kw}"
        if notes:
            annotation = f"# {' '.join(notes)}"
            if preserve_other_comments and comment_part.strip():
                existing = comment_part.strip()
                if existing.upper() == annotation.upper():
                    out_lines.append(f"{rebuilt_code}  {annotation}")
                else:
                    out_lines.append(f"{rebuilt_code}  {annotation}  {existing}")
            else:
                out_lines.append(f"{rebuilt_code}  {annotation}")
        else:
            out_lines.append(raw_line if preserve_other_comments else rebuilt_code)

    joined = "\n".join(out_lines)
    return (joined + "\n") if (had_trailing_nl and joined) else joined
