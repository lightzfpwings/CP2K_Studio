"""CP2K text editor, syntax highlighter, AST tree, section inspector, diagnostics, and diff preview."""

from __future__ import annotations

from .ast_tree import AstTreeWidget
from .code_editor import CP2KCodeEditor
from .diagnostics_panel import DiagnosticsPanel
from .diff_dialog import DiffPreviewDialog
from .inspector_panel import SectionInspectorPanel
from .syntax import CP2KSyntaxHighlighter

__all__ = [
    "AstTreeWidget",
    "CP2KCodeEditor",
    "CP2KSyntaxHighlighter",
    "DiagnosticsPanel",
    "DiffPreviewDialog",
    "SectionInspectorPanel",
]
