"""CP2K input file lexer, recursive-descent AST parser, and alignment-preserving formatter."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, List, Optional, Set, Tuple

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
from .preprocessor import DIRECTIVE_RE, SourceLine, strip_inline_comment

DEFAULT_PRESERVE_SECTIONS: Set[str] = {"CELL", "COORD", "VELOCITY"}

SECTION_OPEN_RE = re.compile(r"^&([A-Za-z_][A-Za-z0-9_]*)(?:\s+(.*))?$")
SECTION_END_RE = re.compile(r"^&END(?:\s+([A-Za-z_][A-Za-z0-9_]*))?(?:\s+(.*))?$", re.IGNORECASE)


@dataclass
class FormatOptions:
    """Formatting configuration loaded from [format] in presets.ini or CLI flags."""

    strip_comments: bool = True
    strip_blank_lines: bool = True
    indent_size: int = 2
    preserve_sections: Set[str] = field(default_factory=lambda: set(DEFAULT_PRESERVE_SECTIONS))
    line_ending: str = "lf"  # "lf" | "crlf"
    explicit_end_names: bool = True  # Normalize bare &END -> &END SECTION

    @property
    def newline(self) -> str:
        return "\r\n" if self.line_ending.lower() == "crlf" else "\n"


def normalize_whitespace_outside_quotes(text: str) -> str:
    """Collapse runs of whitespace outside single/double quotes into single spaces."""
    out: List[str] = []
    in_single = False
    in_double = False
    prev_space = False

    for ch in text.strip():
        if ch == "'" and not in_double:
            in_single = not in_single
            out.append(ch)
            prev_space = False
        elif ch == '"' and not in_single:
            in_double = not in_double
            out.append(ch)
            prev_space = False
        elif ch.isspace() and not in_single and not in_double:
            if not prev_space:
                out.append(" ")
                prev_space = True
        else:
            out.append(ch)
            prev_space = False
    return "".join(out)


def _merge_continuations(
    source_lines: List[SourceLine],
) -> List[Tuple[str, Optional[str], int, int, str]]:
    """Merge CP2K trailing-backslash ('\\') continuation lines."""
    merged: List[Tuple[str, Optional[str], int, int, str]] = []
    i = 0
    total = len(source_lines)

    while i < total:
        sl = source_lines[i]
        code, comment = strip_inline_comment(sl.text)
        start_line = end_line = sl.line_no
        fpath = sl.file_path

        code_r = code.rstrip()
        if code_r.endswith("\\") and not DIRECTIVE_RE.match(code):
            parts = [code_r[:-1].rstrip()]
            comments = [comment] if comment else []
            while i + 1 < total:
                i += 1
                next_sl = source_lines[i]
                end_line = next_sl.line_no
                next_code, next_comment = strip_inline_comment(next_sl.text)
                if next_comment:
                    comments.append(next_comment)
                next_r = next_code.rstrip()
                if next_r.endswith("\\"):
                    parts.append(next_r[:-1].strip())
                else:
                    parts.append(next_r.strip())
                    break
            joined_code = " ".join(p for p in parts if p)
            joined_comment = " ".join(c.strip() for c in comments) if comments else None
            merged.append((joined_code, joined_comment, start_line, end_line, fpath))
        else:
            merged.append((code, comment, start_line, end_line, fpath))
        i += 1

    return merged


def parse_source_lines(
    source_lines: List[SourceLine],
    file_path: Optional[str] = None,
    preserve_sections: Optional[Iterable[str]] = None,
) -> Document:
    """Parse SourceLine records into a CP2K AST Document."""
    preserve_set = (
        {s.upper() for s in preserve_sections}
        if preserve_sections is not None
        else set(DEFAULT_PRESERVE_SECTIONS)
    )
    doc = Document(file_path=file_path)
    stack: List[SectionNode] = []

    def _current_children() -> list:
        return stack[-1].children if stack else doc.children

    for code, comment, start_line, end_line, fpath in _merge_continuations(source_lines):
        stripped = code.strip()

        if not stripped and comment is None:
            _current_children().append(BlankLineNode(line=start_line, file_path=fpath))
            continue

        if not stripped and comment is not None:
            _current_children().append(CommentNode(text=comment.strip(), line=start_line, file_path=fpath))
            continue

        dir_match = DIRECTIVE_RE.match(stripped)
        if dir_match:
            _current_children().append(
                DirectiveNode(
                    directive=dir_match.group(1).upper(),
                    raw_text=stripped,
                    comment=comment.strip() if comment else None,
                    line=start_line,
                    file_path=fpath,
                )
            )
            continue

        end_match = SECTION_END_RE.match(stripped)
        if end_match:
            close_name, extra = end_match.group(1), end_match.group(2)
            if extra:
                doc.diagnostics.append(
                    Diagnostic("warning", "SYN004", f"Unexpected trailing text after &END: '{extra}'", fpath, start_line)
                )
            if not stack:
                suffix = f" {close_name}" if close_name else ""
                doc.diagnostics.append(
                    Diagnostic("error", "SYN001", f"Unexpected '&END{suffix}' with no open section", fpath, start_line)
                )
                continue

            top = stack[-1]
            if close_name is not None and close_name.upper() != top.canonical_name:
                doc.diagnostics.append(
                    Diagnostic(
                        "error",
                        "SYN002",
                        f"Mismatched '&END {close_name}' (expected '&END {top.canonical_name}' opened at line {top.line})",
                        fpath,
                        start_line,
                    )
                )
                match_idx = next(
                    (idx for idx in range(len(stack) - 1, -1, -1) if stack[idx].canonical_name == close_name.upper()),
                    None,
                )
                if match_idx is not None:
                    while len(stack) > match_idx:
                        popped = stack.pop()
                        popped.end_line = end_line
                    popped.close_name = close_name.upper()
                    popped.close_comment = comment.strip() if comment else None
                continue

            popped = stack.pop()
            popped.end_line = end_line
            popped.close_name = close_name.upper() if close_name else None
            popped.close_comment = comment.strip() if comment else None
            continue

        open_match = SECTION_OPEN_RE.match(stripped)
        if open_match:
            raw_sec_name, raw_param = open_match.group(1), open_match.group(2)
            sec_name = raw_sec_name.upper()
            norm_param = (
                normalize_whitespace_outside_quotes(raw_param)
                if raw_param and raw_param.strip()
                else None
            )
            node = SectionNode(
                name=sec_name,
                param=norm_param,
                raw_name=raw_sec_name,
                open_comment=comment.strip() if comment else None,
                line=start_line,
                end_line=end_line,
                file_path=fpath,
                preserved=(sec_name in preserve_set),
            )
            _current_children().append(node)
            stack.append(node)
            continue

        if stripped.startswith("&"):
            doc.diagnostics.append(
                Diagnostic("error", "SYN005", f"Malformed section directive: '{stripped}'", fpath, start_line)
            )
            continue

        parts = stripped.split(None, 1)
        raw_key = parts[0]
        raw_val = parts[1] if len(parts) > 1 else ""
        norm_val = normalize_whitespace_outside_quotes(raw_val) if raw_val else ""
        raw_body = code.rstrip() if any(sec.preserved for sec in stack) else None

        _current_children().append(
            KeyValueNode(
                key=raw_key.upper(),
                value=norm_val,
                raw_key=raw_key,
                raw_body=raw_body,
                comment=comment.strip() if comment else None,
                line=start_line,
                end_line=end_line,
                file_path=fpath,
            )
        )

    for unclosed in reversed(stack):
        doc.diagnostics.append(
            Diagnostic(
                "error",
                "SYN003",
                f"Unclosed section '&{unclosed.canonical_name}' (missing '&END {unclosed.canonical_name}')",
                unclosed.file_path,
                unclosed.line,
            )
        )

    return doc


def parse_text(
    text: str,
    file_path: Optional[str] = None,
    preserve_sections: Optional[Iterable[str]] = None,
) -> Document:
    """Parse raw CP2K input text without expanding preprocessor directives."""
    display_path = file_path or "<memory>"
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lines and lines[-1] == "":
        lines = lines[:-1]
    source_lines = [SourceLine(line, display_path, idx) for idx, line in enumerate(lines, start=1)]
    return parse_source_lines(source_lines, file_path=display_path, preserve_sections=preserve_sections)


def parse_file(path: Path, preserve_sections: Optional[Iterable[str]] = None) -> Document:
    """Parse a CP2K input file from disk without expanding preprocessor directives."""
    resolved = path.resolve()
    content = resolved.read_text(encoding="utf-8-sig", errors="replace")
    return parse_text(content, file_path=str(resolved), preserve_sections=preserve_sections)


def format_document(doc: Document, options: Optional[FormatOptions] = None) -> str:
    """Render a CP2K AST Document to formatted text with strict tabular alignment protection."""
    opts = options or FormatOptions()
    lines: List[str] = []

    def _emit_nodes(nodes: List[ASTNode], depth: int, in_preserved: bool) -> None:
        indent = " " * (depth * opts.indent_size)
        for node in nodes:
            if isinstance(node, BlankLineNode):
                if not opts.strip_blank_lines and lines and lines[-1] != "":
                    lines.append("")
                continue

            if isinstance(node, CommentNode):
                if not opts.strip_comments:
                    lines.append(f"{indent}{node.text.rstrip()}")
                continue

            if isinstance(node, DirectiveNode):
                line = f"{indent}{node.raw_text.rstrip()}"
                if not opts.strip_comments and node.comment:
                    line = f"{line} {node.comment.rstrip()}"
                lines.append(line.rstrip())
                continue

            if isinstance(node, KeyValueNode):
                if in_preserved and node.raw_body is not None:
                    line = node.raw_body.rstrip()
                else:
                    key_out = node.raw_key or node.key
                    line = f"{indent}{key_out} {node.value}" if node.value else f"{indent}{key_out}"
                if not opts.strip_comments and node.comment:
                    line = f"{line} {node.comment.rstrip()}"
                lines.append(line.rstrip())
                continue

            if isinstance(node, SectionNode):
                sec_name = node.canonical_name
                header = f"{indent}&{sec_name}"
                if node.param:
                    header = f"{header} {node.param}"
                if not opts.strip_comments and node.open_comment:
                    header = f"{header} {node.open_comment.rstrip()}"
                lines.append(header.rstrip())

                _emit_nodes(node.children, depth + 1, in_preserved or (sec_name in opts.preserve_sections))

                if opts.explicit_end_names or node.close_name:
                    footer = f"{indent}&END {node.close_name or sec_name}"
                else:
                    footer = f"{indent}&END"
                if not opts.strip_comments and node.close_comment:
                    footer = f"{footer} {node.close_comment.rstrip()}"
                lines.append(footer.rstrip())

    _emit_nodes(doc.children, depth=0, in_preserved=False)

    while lines and lines[0] == "":
        lines.pop(0)
    while lines and lines[-1] == "":
        lines.pop()

    return (opts.newline.join(lines) + opts.newline) if lines else ""
