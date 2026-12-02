"""Thin adapter isolating CP2K Studio from direct cp2k_studio.tools internals."""

from __future__ import annotations

import difflib
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from cp2k_studio.tools import (
    AppliedChange,
    ApplyResult,
    CP2KPlugin,
    Document,
    ExpandResult,
    FormatOptions,
    InspectResult,
    PatchRule,
    ValidateResult,
    delete_param,
    document_to_dict,
    format_document,
    get_param,
    set_param,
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
    """Lossless GUI-friendly facade around `cp2k_tools.CP2KPlugin`.

    Unlike CLI batch workflows (which often strip comments for compact output),
    CP2K Studio preserves comments, blank lines, `@SET/@INCLUDE/@IF` directives,
    and `&CELL/&COORD/&VELOCITY` column alignment by default.
    """

    def __init__(
        self,
        config_path: Optional[PathLike] = None,
        *,
        no_default_discovery: bool = False,
        schema_path: Optional[PathLike] = None,
    ) -> None:
        self.plugin = CP2KPlugin(
            config_path=config_path,
            no_default_discovery=no_default_discovery,
            schema_path=schema_path,
        )

    def gui_format_options(self, *, preserve_comments: bool = True) -> FormatOptions:
        """Build FormatOptions tailored for interactive GUI round-trips."""
        base = self.plugin.config.format_options
        return FormatOptions(
            strip_comments=not preserve_comments,
            strip_blank_lines=False,
            indent_size=base.indent_size,
            preserve_sections=set(base.preserve_sections),
            line_ending="lf",
            explicit_end_names=base.explicit_end_names,
        )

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
        res = self.plugin.load_schema(schema_path)
        return res is not None

    def reload_config(self, config_path: Optional[PathLike] = None) -> Dict[str, Any]:
        self.plugin.reload_config(config_path)
        return self.plugin.config_summary()

    def list_profiles(self) -> List[str]:
        return self.plugin.list_profiles()

    def list_tasks(self) -> List[str]:
        return self.plugin.list_tasks()

    def list_solvers(self) -> List[str]:
        return self.plugin.list_solvers()

    def config_summary(self) -> Dict[str, Any]:
        return self.plugin.config_summary()

    def parse(self, text: str, *, file_path: Optional[PathLike] = None) -> Document:
        return self.plugin.parse(text=text, path=file_path)

    def to_ast_dict(self, doc: Document) -> Dict[str, Any]:
        return document_to_dict(doc)

    def inspect(self, text: str, *, file_path: Optional[PathLike] = None) -> InspectResult:
        return self.plugin.inspect(text=text, path=file_path)

    def validate(self, text: str, *, file_path: Optional[PathLike] = None) -> ValidateResult:
        return self.plugin.validate(text=text, path=file_path)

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
        return self.plugin.format(text=text, path=file_path, format_options=opts)

    def expand_text(
        self,
        text: str,
        *,
        file_path: Optional[PathLike] = None,
        raw: bool = False,
        preserve_comments: bool = True,
    ) -> ExpandResult:
        opts = self.gui_format_options(preserve_comments=preserve_comments)
        return self.plugin.expand(text=text, path=file_path, format_options=opts, raw=raw)

    def preview_presets(
        self,
        text: str,
        *,
        file_path: Optional[PathLike] = None,
        solver: Optional[str] = None,
        task: Optional[str] = None,
        profiles: Optional[Sequence[str]] = None,
        overrides: Optional[Sequence[Union[str, PatchRule]]] = None,
        use_base: bool = True,
        expand: bool = False,
        preserve_comments: bool = True,
    ) -> ApplyResult:
        opts = self.gui_format_options(preserve_comments=preserve_comments)
        return self.plugin.apply(
            text=text,
            path=file_path,
            solver=solver,
            task=task,
            profiles=profiles,
            overrides=overrides,
            use_base=use_base,
            expand=expand,
            check=True,
            format_options=opts,
        )

    @staticmethod
    def unified_diff(old_text: str, new_text: str, label: str = "input.inp") -> str:
        old_lines = old_text.replace("\r\n", "\n").splitlines(keepends=True)
        new_lines = new_text.replace("\r\n", "\n").splitlines(keepends=True)
        return "".join(
            difflib.unified_diff(old_lines, new_lines, fromfile=f"a/{label}", tofile=f"b/{label}")
        )
