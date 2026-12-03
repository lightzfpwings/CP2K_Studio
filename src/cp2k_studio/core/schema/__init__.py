"""CP2K 2026 official manual parameter schema, basis/potential suggestions, and abbreviations."""

from __future__ import annotations

from .abbreviations import (
    apply_cp2k_abbreviations,
    canonical_schema_keyword,
    keyword_aliases_for,
)
from .registry import (
    CP2K_PARAM_SPECS,
    get_param_spec,
    is_equal_to_cp2k_default,
    list_all_schema_sections,
    list_section_param_specs,
    lookup_param_spec,
    normalize_section_path,
    suggest_basis_sets,
    suggest_potentials,
)
from .spec_model import BASIS_SET_FILE_OPTIONS, POTENTIAL_FILE_OPTIONS, ParamKind, ParamSpec

__all__ = [
    "BASIS_SET_FILE_OPTIONS",
    "CP2K_PARAM_SPECS",
    "POTENTIAL_FILE_OPTIONS",
    "ParamKind",
    "ParamSpec",
    "apply_cp2k_abbreviations",
    "canonical_schema_keyword",
    "get_param_spec",
    "is_equal_to_cp2k_default",
    "keyword_aliases_for",
    "list_all_schema_sections",
    "list_section_param_specs",
    "lookup_param_spec",
    "normalize_section_path",
    "suggest_basis_sets",
    "suggest_potentials",
]
