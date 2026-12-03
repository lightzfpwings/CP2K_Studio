"""Core CP2K input engine facade over `cp2k_studio.core.inp`."""

from __future__ import annotations

import difflib
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from cp2k_studio.core.inp import (
    AppliedChange,
    CP2KXmlSchema,
    DEFAULT_PRESERVE_SECTIONS,
    Document,
    ExpandResult,
    FormatOptions,
    InspectResult,
    PreprocessResult,
    ValidateResult,
    delete_param,
    detect_calculation,
    document_to_dict,
    format_document,
    get_param,
    parse_source_lines,
    parse_text,
    preprocess_text,
    set_param,
    validate_document,
)

PathLike = Union[str, Path]


def format_section_segment(name: str, param: Optional[str] = None) -> str:
    """Format a CP2K section segment for dot-path lookup (e.g. `KIND[O]`)."""
    canonical = name.strip().upper()
    if param is not None and param.strip():
        return f"{canonical}[{param.strip()}]"
    return canonical


def build_section_path(segments: Sequence[Tuple[str, Optional[str]]]) -> str:
    """Join `(section_name, param)` tuples into a canonical dot-separated path."""
    return ".".join(format_section_segment(name, param) for name, param in segments)


class CP2KEngine:
    """Lossless GUI-friendly facade over `cp2k_studio.core.inp`.

    Preserves comments (when requested), blank lines, `@SET/@INCLUDE/@IF` directives,
    and `&CELL/&COORD/&VELOCITY` column alignment by default.
    """

    def __init__(self, *, schema_path: Optional[PathLike] = None) -> None:
        self.schema: Optional[CP2KXmlSchema] = (
            CP2KXmlSchema.from_file(Path(schema_path)) if schema_path is not None else None
        )

    @staticmethod
    def gui_format_options(*, preserve_comments: bool = True) -> FormatOptions:
        """Build FormatOptions tailored for interactive GUI round-trips."""
        return FormatOptions(
            strip_comments=not preserve_comments,
            strip_blank_lines=False,
            indent_size=2,
            preserve_sections=set(DEFAULT_PRESERVE_SECTIONS),
            line_ending="lf",
            explicit_end_names=True,
        )

    @staticmethod
    def _preprocess(
        text: str,
        *,
        file_path: Optional[PathLike] = None,
    ) -> Tuple[Optional[str], PreprocessResult]:
        clean = text.lstrip("\ufeff")
        resolved = str(Path(file_path).resolve()) if file_path is not None else None
        base_dir = Path(file_path).resolve().parent if file_path is not None else None
        pp = preprocess_text(clean, file_path=resolved, base_dir=base_dir)
        return resolved, pp

    def strip_comments(self, text: str, *, file_path: Optional[PathLike] = None) -> str:
        """Remove all `#`/`!` comments (including generator banners) while preserving alignment."""
        normalized = text.replace("\r\n", "\n").lstrip("\ufeff")
        if not normalized.strip():
            return ""
        try:
            doc = self.parse(normalized, file_path=file_path)
            rendered = format_document(doc, self.gui_format_options(preserve_comments=False))
            return rendered.lstrip("\n")
        except Exception:
            return self._strip_comments_fallback(normalized)

    @staticmethod
    def _strip_comments_fallback(text: str) -> str:
        out_lines: List[str] = []
        for raw_line in text.splitlines():
            in_quote: Optional[str] = None
            cut = len(raw_line)
            for idx, ch in enumerate(raw_line):
                if in_quote:
                    if ch == in_quote:
                        in_quote = None
                elif ch in ('"', "'"):
                    in_quote = ch
                elif ch in ("#", "!"):
                    cut = idx
                    break
            cleaned = raw_line[:cut].rstrip()
            if not cleaned and raw_line.strip():
                continue
            out_lines.append(cleaned)
        joined = "\n".join(out_lines).lstrip("\n")
        return (joined + "\n") if joined else ""

    def load_schema(self, schema_path: Optional[PathLike]) -> bool:
        self.schema = CP2KXmlSchema.from_file(Path(schema_path)) if schema_path is not None else None
        return self.schema is not None

    def parse(self, text: str, *, file_path: Optional[PathLike] = None) -> Document:
        resolved = str(Path(file_path).resolve()) if file_path is not None else "<memory>"
        return parse_text(text.lstrip("\ufeff"), file_path=resolved, preserve_sections=DEFAULT_PRESERVE_SECTIONS)

    def to_ast_dict(self, doc: Document) -> Dict[str, Any]:
        return document_to_dict(doc)

    def inspect(self, text: str, *, file_path: Optional[PathLike] = None) -> InspectResult:
        resolved, pp = self._preprocess(text, file_path=file_path)
        doc = parse_source_lines(pp.lines, file_path=resolved or "<memory>")
        return InspectResult(
            file_path=resolved,
            detection=detect_calculation(doc),
            variables=dict(pp.variables),
            included_files=list(pp.included_files),
            diagnostics=list(pp.diagnostics) + list(doc.diagnostics),
        )

    def validate(self, text: str, *, file_path: Optional[PathLike] = None) -> ValidateResult:
        resolved, pp = self._preprocess(text, file_path=file_path)
        doc = parse_source_lines(pp.lines, file_path=resolved or "<memory>")
        diags = list(pp.diagnostics) + validate_document(doc, schema=self.schema)
        return ValidateResult(
            file_path=resolved,
            detection=detect_calculation(doc),
            diagnostics=diags,
            variables=dict(pp.variables),
            included_files=list(pp.included_files),
        )

    def get_parameter(self, doc: Document, path_expr: str) -> Optional[str]:
        return get_param(doc, path_expr)

    def set_parameter(
        self,
        text: str,
        path_expr: str,
        value: str,
        *,
        file_path: Optional[PathLike] = None,
        create_missing: bool = True,
        preserve_comments: bool = True,
    ) -> Tuple[str, List[AppliedChange]]:
        doc = self.parse(text, file_path=file_path)
        changes = set_param(
            doc,
            path_expr,
            value,
            create_missing=create_missing,
            source="studio",
        )
        rendered = format_document(doc, self.gui_format_options(preserve_comments=preserve_comments))
        return rendered, changes

    def delete_parameter(
        self,
        text: str,
        path_expr: str,
        *,
        file_path: Optional[PathLike] = None,
        preserve_comments: bool = True,
    ) -> Tuple[str, List[AppliedChange]]:
        doc = self.parse(text, file_path=file_path)
        changes = delete_param(doc, path_expr, source="studio")
        rendered = format_document(doc, self.gui_format_options(preserve_comments=preserve_comments))
        return rendered, changes

    def format_text(
        self,
        text: str,
        *,
        file_path: Optional[PathLike] = None,
        preserve_comments: bool = True,
    ) -> str:
        opts = self.gui_format_options(preserve_comments=preserve_comments)
        resolved = str(Path(file_path).resolve()) if file_path is not None else "<memory>"
        doc = parse_text(text.lstrip("\ufeff"), file_path=resolved, preserve_sections=opts.preserve_sections)
        return format_document(doc, opts)

    def expand_text(
        self,
        text: str,
        *,
        file_path: Optional[PathLike] = None,
        raw: bool = False,
        preserve_comments: bool = True,
    ) -> ExpandResult:
        resolved, pp = self._preprocess(text, file_path=file_path)
        diags = list(pp.diagnostics)
        if raw:
            expanded = pp.text
        else:
            opts = self.gui_format_options(preserve_comments=preserve_comments)
            doc = parse_source_lines(
                pp.lines,
                file_path=resolved or "<memory>",
                preserve_sections=opts.preserve_sections,
            )
            diags.extend(doc.diagnostics)
            expanded = format_document(doc, opts)
        return ExpandResult(
            file_path=resolved,
            expanded_text=expanded,
            variables=dict(pp.variables),
            included_files=list(pp.included_files),
            diagnostics=diags,
        )

    @staticmethod
    def unified_diff(old_text: str, new_text: str, label: str = "input.inp") -> str:
        old_lines = old_text.replace("\r\n", "\n").splitlines(keepends=True)
        new_lines = new_text.replace("\r\n", "\n").splitlines(keepends=True)
        return "".join(
            difflib.unified_diff(old_lines, new_lines, fromfile=f"a/{label}", tofile=f"b/{label}")
        )
