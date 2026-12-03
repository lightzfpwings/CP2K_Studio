"""Multiwfn-inspired pre-defined CP2K 2026 calculation mode & precision presets."""

from __future__ import annotations

from .builder import (
    build_factory_mode_text,
    build_template_document_text,
    get_effective_mode_text,
)
from .catalog import (
    DEFAULT_PRECISION_ID,
    EXCLUDED_PREDEFINED_KEYWORDS,
    EXCLUDED_PREDEFINED_SECTIONS,
    PRECISION_MANAGED_PATHS,
    PREDEFINED_PRECISIONS,
    PREDEFINED_TEMPLATES,
    TEMPLATE_STORE_SCHEMA_VERSION,
    CP2KPrecisionSpec,
    CP2KTemplateSpec,
    get_precision_preset,
    get_predefined_template,
    is_excluded_predefined_keyword,
    is_excluded_predefined_section,
    is_precision_managed_keyword,
    list_precision_presets,
    list_predefined_templates,
)
from .conflicts import sanitize_cp2k_template_conflicts
from .merger import merge_predefined_document_preserving_system
from .persistence import (
    apply_precision_to_document,
    default_user_templates_path,
    get_effective_precision_params,
    has_any_custom_templates,
    is_mode_template_customized,
    is_precision_preset_customized,
    load_user_template_overrides,
    restore_factory_templates,
    save_mode_template_override,
    save_precision_preset_override,
    set_user_templates_path,
)

__all__ = [
    "CP2KPrecisionSpec",
    "CP2KTemplateSpec",
    "DEFAULT_PRECISION_ID",
    "EXCLUDED_PREDEFINED_KEYWORDS",
    "EXCLUDED_PREDEFINED_SECTIONS",
    "PRECISION_MANAGED_PATHS",
    "PREDEFINED_PRECISIONS",
    "PREDEFINED_TEMPLATES",
    "TEMPLATE_STORE_SCHEMA_VERSION",
    "apply_precision_to_document",
    "build_factory_mode_text",
    "build_template_document_text",
    "default_user_templates_path",
    "get_effective_mode_text",
    "get_effective_precision_params",
    "get_precision_preset",
    "get_predefined_template",
    "has_any_custom_templates",
    "is_excluded_predefined_keyword",
    "is_excluded_predefined_section",
    "is_mode_template_customized",
    "is_precision_managed_keyword",
    "is_precision_preset_customized",
    "list_precision_presets",
    "list_predefined_templates",
    "load_user_template_overrides",
    "merge_predefined_document_preserving_system",
    "restore_factory_templates",
    "sanitize_cp2k_template_conflicts",
    "save_mode_template_override",
    "save_precision_preset_override",
    "set_user_templates_path",
]
