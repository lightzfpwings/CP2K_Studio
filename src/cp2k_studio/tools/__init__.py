"""Zero-dependency CP2K input engine (AST parser, preprocessor, validator, presets, CLI)."""

from __future__ import annotations

__version__ = "0.2.0"

from .ast_nodes import Diagnostic, Document, KeyValueNode, SectionNode
from .config import PatchRule, PresetConfig, load_presets
from .parser import FormatOptions, format_document, parse_file, parse_text
from .patcher import (
    AppliedChange,
    DetectionResult,
    delete_param,
    detect_calculation,
    get_param,
    set_param,
)
from .plugin import (
    ApplyResult,
    CP2KPlugin,
    ExpandResult,
    InspectResult,
    ValidateResult,
    apply_presets,
    document_to_dict,
    expand_input,
    format_input,
    inspect_input,
    validate_input,
)
from .validator import CP2KXmlSchema

__all__ = [
    "__version__",
    "AppliedChange",
    "ApplyResult",
    "CP2KPlugin",
    "CP2KXmlSchema",
    "DetectionResult",
    "Diagnostic",
    "Document",
    "ExpandResult",
    "FormatOptions",
    "InspectResult",
    "KeyValueNode",
    "PatchRule",
    "PresetConfig",
    "SectionNode",
    "ValidateResult",
    "apply_presets",
    "delete_param",
    "detect_calculation",
    "document_to_dict",
    "expand_input",
    "format_document",
    "format_input",
    "get_param",
    "inspect_input",
    "load_presets",
    "parse_file",
    "parse_text",
    "set_param",
    "validate_input",
]
