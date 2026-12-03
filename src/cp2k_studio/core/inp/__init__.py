"""Pure-stdlib CP2K input AST parser, preprocessor, lossless editor, and validator."""

from __future__ import annotations

from .ast_nodes import (
    AppliedChange,
    ASTNode,
    BlankLineNode,
    CommentNode,
    DetectionResult,
    Diagnostic,
    DirectiveNode,
    Document,
    ExpandResult,
    InspectResult,
    KeyValueNode,
    SectionNode,
    ValidateResult,
    document_to_dict,
)
from .editor import (
    _parse_path_segments,
    _resolve_sections,
    delete_param,
    detect_calculation,
    get_param,
    set_param,
)
from .parser import (
    DEFAULT_PRESERVE_SECTIONS,
    FormatOptions,
    format_document,
    parse_file,
    parse_source_lines,
    parse_text,
)
from .preprocessor import (
    PreprocessResult,
    SourceLine,
    preprocess_file,
    preprocess_text,
)
from .validator import (
    CP2KXmlSchema,
    VALID_XC_FUNCTIONAL_SHORTCUTS,
    validate_document,
    validate_file,
    validate_text,
)

__all__ = [
    "ASTNode",
    "AppliedChange",
    "BlankLineNode",
    "CP2KXmlSchema",
    "CommentNode",
    "DEFAULT_PRESERVE_SECTIONS",
    "DetectionResult",
    "Diagnostic",
    "DirectiveNode",
    "Document",
    "ExpandResult",
    "FormatOptions",
    "InspectResult",
    "KeyValueNode",
    "PreprocessResult",
    "SectionNode",
    "SourceLine",
    "VALID_XC_FUNCTIONAL_SHORTCUTS",
    "ValidateResult",
    "_parse_path_segments",
    "_resolve_sections",
    "delete_param",
    "detect_calculation",
    "document_to_dict",
    "format_document",
    "get_param",
    "parse_file",
    "parse_source_lines",
    "parse_text",
    "preprocess_file",
    "preprocess_text",
    "set_param",
    "validate_document",
    "validate_file",
    "validate_text",
]
