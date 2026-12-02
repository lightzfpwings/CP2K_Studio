"""Structured JSON-serializable result models and AST dict serialization for `cp2k_studio.tools`."""

from __future__ import annotations

import difflib
import json
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

from . import __version__
from .ast_nodes import (
    ASTNode,
    BlankLineNode,
    CommentNode,
    Diagnostic,
    DirectiveNode,
    Document,
    KeyValueNode,
    SectionNode,
)
from .patcher import AppliedChange, DetectionResult


def _diagnostic_to_dict(diag: Diagnostic) -> Dict[str, Any]:
    return {
        "severity": diag.severity,
        "code": diag.code,
        "message": diag.message,
        "file_path": diag.file_path,
        "line": diag.line,
        "formatted": diag.format(),
    }


def _change_to_dict(ch: AppliedChange) -> Dict[str, Any]:
    return {
        "action": ch.action,
        "path": ch.path,
        "old_value": ch.old_value,
        "new_value": ch.new_value,
        "source": ch.source,
    }


def _node_to_dict(node: ASTNode) -> Dict[str, Any]:
    if isinstance(node, SectionNode):
        return {
            "type": "section",
            "name": node.canonical_name,
            "param": node.param,
            "line": node.line,
            "end_line": node.end_line,
            "preserved": node.preserved,
            "children": [_node_to_dict(c) for c in node.children if not isinstance(c, BlankLineNode)],
        }
    if isinstance(node, KeyValueNode):
        return {
            "type": "keyword",
            "key": node.canonical_key,
            "raw_key": node.raw_key or node.key,
            "value": node.value,
            "comment": node.comment,
            "line": node.line,
            "end_line": node.end_line,
        }
    if isinstance(node, DirectiveNode):
        return {
            "type": "directive",
            "directive": node.directive,
            "raw_text": node.raw_text,
            "comment": node.comment,
            "line": node.line,
        }
    if isinstance(node, CommentNode):
        return {"type": "comment", "text": node.text, "line": node.line}
    return {"type": "blank", "line": getattr(node, "line", 0)}


def document_to_dict(doc: Document) -> Dict[str, Any]:
    """Serialize a parsed CP2K AST Document into a GUI-friendly tree dictionary."""
    return {
        "file_path": doc.file_path,
        "diagnostics": [_diagnostic_to_dict(d) for d in doc.diagnostics],
        "children": [_node_to_dict(c) for c in doc.children if not isinstance(c, BlankLineNode)],
    }


def unified_diff(old_text: str, new_text: str, label: str) -> str:
    old_lines = old_text.replace("\r\n", "\n").splitlines(keepends=True)
    new_lines = new_text.replace("\r\n", "\n").splitlines(keepends=True)
    return "".join(difflib.unified_diff(old_lines, new_lines, fromfile=f"a/{label}", tofile=f"b/{label}"))


class _DiagnosticResultMixin:
    diagnostics: List[Diagnostic]

    @property
    def error_count(self) -> int:
        return sum(1 for d in self.diagnostics if d.severity == "error")

    @property
    def warning_count(self) -> int:
        return sum(1 for d in self.diagnostics if d.severity == "warning")

    @property
    def ok(self) -> bool:
        return self.error_count == 0


@dataclass
class InspectResult(_DiagnosticResultMixin):
    """Structured metadata detected from a CP2K input."""

    file_path: Optional[str]
    detection: DetectionResult
    variables: Dict[str, str] = field(default_factory=dict)
    included_files: List[str] = field(default_factory=list)
    diagnostics: List[Diagnostic] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": __version__,
            "file_path": self.file_path,
            "detection": asdict(self.detection),
            "variables": dict(self.variables),
            "included_files": list(self.included_files),
            "diagnostics": [_diagnostic_to_dict(d) for d in self.diagnostics],
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)


@dataclass
class ValidateResult(_DiagnosticResultMixin):
    """Structured validation report for a CP2K input."""

    file_path: Optional[str]
    detection: DetectionResult
    diagnostics: List[Diagnostic] = field(default_factory=list)
    variables: Dict[str, str] = field(default_factory=dict)
    included_files: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": __version__,
            "file_path": self.file_path,
            "ok": self.ok,
            "error_count": self.error_count,
            "warning_count": self.warning_count,
            "detection": asdict(self.detection),
            "included_files": list(self.included_files),
            "variables": dict(self.variables),
            "diagnostics": [_diagnostic_to_dict(d) for d in self.diagnostics],
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)


@dataclass
class ApplyResult(_DiagnosticResultMixin):
    """Structured result of applying presets/overrides to a CP2K input."""

    file_path: Optional[str]
    original_text: str
    rendered_text: str
    diff_text: str
    detection: DetectionResult
    changes: List[AppliedChange] = field(default_factory=list)
    diagnostics: List[Diagnostic] = field(default_factory=list)

    def to_dict(self, include_text: bool = False) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "version": __version__,
            "file_path": self.file_path,
            "ok": self.ok,
            "error_count": self.error_count,
            "warning_count": self.warning_count,
            "detection": asdict(self.detection),
            "change_count": len(self.changes),
            "changes": [_change_to_dict(c) for c in self.changes],
            "diagnostics": [_diagnostic_to_dict(d) for d in self.diagnostics],
        }
        if include_text:
            payload["rendered_text"] = self.rendered_text
            payload["diff_text"] = self.diff_text
        return payload

    def to_json(self, indent: int = 2, include_text: bool = False) -> str:
        return json.dumps(self.to_dict(include_text=include_text), ensure_ascii=False, indent=indent)


@dataclass
class ExpandResult(_DiagnosticResultMixin):
    """Structured result of expanding @SET / @INCLUDE / @IF directives."""

    file_path: Optional[str]
    expanded_text: str
    variables: Dict[str, str] = field(default_factory=dict)
    included_files: List[str] = field(default_factory=list)
    diagnostics: List[Diagnostic] = field(default_factory=list)

    def to_dict(self, include_text: bool = True) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "version": __version__,
            "file_path": self.file_path,
            "error_count": self.error_count,
            "variables": dict(self.variables),
            "included_files": list(self.included_files),
            "diagnostics": [_diagnostic_to_dict(d) for d in self.diagnostics],
        }
        if include_text:
            payload["expanded_text"] = self.expanded_text
        return payload

    def to_json(self, indent: int = 2, include_text: bool = True) -> str:
        return json.dumps(self.to_dict(include_text=include_text), ensure_ascii=False, indent=indent)
