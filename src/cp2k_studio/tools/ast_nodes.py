"""AST node definitions and source location metadata for CP2K input files."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Union


@dataclass
class Diagnostic:
    """Syntax, preprocessor, or semantic diagnostic message."""

    severity: str  # "error" | "warning" | "info"
    code: str
    message: str
    file_path: Optional[str] = None
    line: Optional[int] = None

    def format(self) -> str:
        loc = ""
        if self.file_path and self.line is not None:
            loc = f"{self.file_path}:{self.line}: "
        elif self.line is not None:
            loc = f"line {self.line}: "
        elif self.file_path:
            loc = f"{self.file_path}: "
        return f"[{self.severity.upper()}][{self.code}] {loc}{self.message}"


@dataclass
class BlankLineNode:
    line: int = 0
    file_path: Optional[str] = None


@dataclass
class CommentNode:
    text: str  # Includes leading '#' or '!'
    line: int = 0
    file_path: Optional[str] = None


@dataclass
class DirectiveNode:
    """Preserved preprocessor directive line (@SET, @INCLUDE, @IF, @ELSE, @ENDIF)."""

    directive: str  # Upper-case name without '@', e.g., SET, INCLUDE, IF
    raw_text: str  # Trimmed line without trailing comment
    comment: Optional[str] = None
    line: int = 0
    file_path: Optional[str] = None


@dataclass
class KeyValueNode:
    """A keyword/value statement (or a tabular data line inside preserved sections)."""

    key: str  # Canonical upper-case keyword (or element symbol inside &COORD)
    value: str  # Normalized value string (may be empty for boolean/flag keywords)
    raw_key: str = ""  # Original casing of key
    raw_body: Optional[str] = None  # Exact spacing without indent/comment (used in preserved sections)
    comment: Optional[str] = None
    line: int = 0
    end_line: int = 0
    file_path: Optional[str] = None

    @property
    def canonical_key(self) -> str:
        return self.key.upper()


def _iter_child_sections(children: List["ASTNode"], name: Optional[str] = None) -> List["SectionNode"]:
    target = name.upper() if name else None
    return [
        c
        for c in children
        if isinstance(c, SectionNode) and (target is None or c.canonical_name == target)
    ]


def _find_child_section(
    children: List["ASTNode"], name: str, param: Optional[str] = None
) -> Optional["SectionNode"]:
    target = name.upper()
    target_param = param.upper() if param is not None else None
    for child in children:
        if isinstance(child, SectionNode) and child.canonical_name == target:
            if target_param is None:
                return child
            if child.param is not None and child.param.strip().upper() == target_param:
                return child
    return None


@dataclass
class SectionNode:
    """A CP2K &SECTION [param] ... &END [SECTION] block."""

    name: str  # Canonical upper-case section name
    param: Optional[str] = None  # Optional inline section parameter (e.g., 'C' in '&KIND C')
    raw_name: str = ""
    open_comment: Optional[str] = None
    close_comment: Optional[str] = None
    close_name: Optional[str] = None  # Explicit name after &END, or None if bare &END
    children: List["ASTNode"] = field(default_factory=list)
    line: int = 0
    end_line: int = 0
    file_path: Optional[str] = None
    preserved: bool = False  # True for CELL / COORD / VELOCITY etc.

    @property
    def canonical_name(self) -> str:
        return self.name.upper()

    def iter_sections(self, name: Optional[str] = None) -> List["SectionNode"]:
        return _iter_child_sections(self.children, name)

    def find_section(
        self, name: str, param: Optional[str] = None
    ) -> Optional["SectionNode"]:
        return _find_child_section(self.children, name, param)

    def iter_keywords(self, key: Optional[str] = None) -> List[KeyValueNode]:
        target = key.upper() if key else None
        return [
            c
            for c in self.children
            if isinstance(c, KeyValueNode) and (target is None or c.canonical_key == target)
        ]

    def get_value(self, key: str) -> Optional[str]:
        matches = self.iter_keywords(key)
        return matches[-1].value if matches else None


ASTNode = Union[BlankLineNode, CommentNode, DirectiveNode, KeyValueNode, SectionNode]
TuplePath = tuple


@dataclass
class Document:
    """Root AST container for a CP2K input file."""

    children: List[ASTNode] = field(default_factory=list)
    file_path: Optional[str] = None
    diagnostics: List[Diagnostic] = field(default_factory=list)

    def iter_sections(self, name: Optional[str] = None) -> List[SectionNode]:
        return _iter_child_sections(self.children, name)

    def find_section(
        self, name: str, param: Optional[str] = None
    ) -> Optional[SectionNode]:
        return _find_child_section(self.children, name, param)

    def walk_sections(self, prefix: TuplePath = ()) -> List[tuple]:
        """Return list of (path_tuple, SectionNode) across the entire document."""
        out: List[tuple] = []

        def _visit(nodes: List[ASTNode], cur: tuple) -> None:
            for node in nodes:
                if isinstance(node, SectionNode):
                    path = cur + (node.canonical_name,)
                    out.append((path, node))
                    _visit(node.children, path)

        _visit(self.children, prefix)
        return out
