"""High-level Python Plugin API for CP2K input parsing, validation, and presets."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from . import __version__
from .ast_nodes import Diagnostic, Document
from .config import PatchRule, PresetConfig, load_presets, parse_cli_override
from .parser import FormatOptions, format_document, parse_file, parse_source_lines, parse_text
from .patcher import (
    apply_rules,
    compose_rules,
    delete_param,
    detect_calculation,
    get_param,
    set_param,
)
from .preprocessor import PreprocessResult, preprocess_file, preprocess_text
from .results import (
    ApplyResult,
    ExpandResult,
    InspectResult,
    ValidateResult,
    document_to_dict,
    unified_diff,
)
from .validator import CP2KXmlSchema, validate_document, validate_text

PathLike = Union[str, Path]


def _normalize_overrides(overrides: Optional[Sequence[Union[str, PatchRule]]]) -> List[PatchRule]:
    if not overrides:
        return []
    return [item if isinstance(item, PatchRule) else parse_cli_override(str(item)) for item in overrides]


def _resolve_and_preprocess(
    *,
    text: Optional[str],
    path: Optional[PathLike],
    base_dir: Optional[PathLike],
    initial_vars: Optional[Dict[str, str]],
) -> Tuple[Optional[str], Optional[Path], str, str, PreprocessResult]:
    """Resolve input source (text or path) and run preprocessor once."""
    if text is not None:
        original_text = text.lstrip("\ufeff")
        resolved_path = str(Path(path).resolve()) if path is not None else None
        label = Path(path).name if path is not None else "input.inp"
        bdir = Path(base_dir) if base_dir is not None else (Path(path).resolve().parent if path is not None else None)
        pp = preprocess_text(original_text, file_path=resolved_path, base_dir=bdir, initial_vars=initial_vars)
        return resolved_path, bdir, label, original_text, pp
    if path is not None:
        p = Path(path).resolve()
        original_text = p.read_text(encoding="utf-8-sig", errors="replace")
        pp = preprocess_file(p, initial_vars=initial_vars)
        return str(p), p.parent, p.name, original_text, pp
    raise ValueError("Either 'text' or 'path' must be provided.")


class CP2KPlugin:
    """Reusable, stateful plugin facade for PyQt / PySide GUIs and Python apps."""

    def __init__(
        self,
        config_path: Optional[PathLike] = None,
        *,
        no_default_discovery: bool = False,
        schema_path: Optional[PathLike] = None,
    ) -> None:
        self._config_path = Path(config_path) if config_path is not None else None
        self._no_default_discovery = no_default_discovery
        self.config: PresetConfig = load_presets(
            explicit_config=self._config_path,
            no_default_discovery=no_default_discovery,
        )
        self.schema: Optional[CP2KXmlSchema] = (
            CP2KXmlSchema.from_file(Path(schema_path)) if schema_path is not None else None
        )

    def reload_config(
        self,
        config_path: Optional[PathLike] = None,
        *,
        no_default_discovery: Optional[bool] = None,
    ) -> PresetConfig:
        """Reload presets.ini layers."""
        if config_path is not None:
            self._config_path = Path(config_path)
        if no_default_discovery is not None:
            self._no_default_discovery = no_default_discovery
        self.config = load_presets(
            explicit_config=self._config_path,
            no_default_discovery=self._no_default_discovery,
        )
        return self.config

    def load_schema(self, schema_path: Optional[PathLike]) -> Optional[CP2KXmlSchema]:
        """Attach or clear an optional `cp2k --xml` schema for strict keyword validation."""
        self.schema = CP2KXmlSchema.from_file(Path(schema_path)) if schema_path is not None else None
        return self.schema

    def list_profiles(self) -> List[str]:
        return self.config.list_profiles()

    def list_tasks(self) -> List[str]:
        return self.config.list_tasks()

    def list_solvers(self) -> List[str]:
        return self.config.list_solvers()

    def config_summary(self) -> Dict[str, Any]:
        """Return a JSON-serializable summary of active presets.ini layers and rules."""
        fmt = self.config.format_options
        return {
            "version": __version__,
            "loaded_sources": list(self.config.loaded_sources),
            "format": {
                "strip_comments": fmt.strip_comments,
                "strip_blank_lines": fmt.strip_blank_lines,
                "indent_size": fmt.indent_size,
                "preserve_sections": sorted(fmt.preserve_sections),
                "line_ending": fmt.line_ending,
                "explicit_end_names": fmt.explicit_end_names,
            },
            "tasks": self.list_tasks(),
            "solvers": self.list_solvers(),
            "profiles": self.list_profiles(),
            "layers": {
                layer: [{"action": r.action, "path": r.path, "value": r.value} for r in rules]
                for layer, rules in self.config.layers.items()
            },
        }

    def parse(
        self,
        *,
        text: Optional[str] = None,
        path: Optional[PathLike] = None,
        preserve_sections: Optional[Sequence[str]] = None,
    ) -> Document:
        """Parse CP2K input from memory or disk into an editable AST Document."""
        ps = preserve_sections if preserve_sections is not None else self.config.format_options.preserve_sections
        if text is not None:
            resolved = str(Path(path).resolve()) if path is not None else "<memory>"
            return parse_text(text, file_path=resolved, preserve_sections=ps)
        if path is not None:
            return parse_file(Path(path), preserve_sections=ps)
        raise ValueError("Either 'text' or 'path' must be provided.")

    def to_ast_dict(self, *, text: Optional[str] = None, path: Optional[PathLike] = None) -> Dict[str, Any]:
        """Parse CP2K input and return a GUI-ready AST tree dictionary."""
        return document_to_dict(self.parse(text=text, path=path))

    def inspect(
        self,
        *,
        text: Optional[str] = None,
        path: Optional[PathLike] = None,
        base_dir: Optional[PathLike] = None,
        initial_vars: Optional[Dict[str, str]] = None,
    ) -> InspectResult:
        """Detect task type, SCF solver, directives, and key capabilities."""
        resolved_path, _, _, _, pp = _resolve_and_preprocess(
            text=text, path=path, base_dir=base_dir, initial_vars=initial_vars
        )
        doc = parse_source_lines(pp.lines, file_path=resolved_path or "<memory>")
        return InspectResult(
            file_path=resolved_path,
            detection=detect_calculation(doc),
            variables=dict(pp.variables),
            included_files=list(pp.included_files),
            diagnostics=list(pp.diagnostics) + list(doc.diagnostics),
        )

    def validate(
        self,
        *,
        text: Optional[str] = None,
        path: Optional[PathLike] = None,
        base_dir: Optional[PathLike] = None,
        schema: Optional[CP2KXmlSchema] = None,
        initial_vars: Optional[Dict[str, str]] = None,
    ) -> ValidateResult:
        """Run full preprocessor, syntax, semantic, CP2K 2026 deprecation, and XML schema checks."""
        active_schema = schema if schema is not None else self.schema
        resolved_path, _, _, _, pp = _resolve_and_preprocess(
            text=text, path=path, base_dir=base_dir, initial_vars=initial_vars
        )
        doc = parse_source_lines(pp.lines, file_path=resolved_path or "<memory>")
        diags = list(pp.diagnostics) + validate_document(doc, schema=active_schema)
        return ValidateResult(
            file_path=resolved_path,
            detection=detect_calculation(doc),
            diagnostics=diags,
            variables=dict(pp.variables),
            included_files=list(pp.included_files),
        )

    def format(
        self,
        *,
        text: Optional[str] = None,
        path: Optional[PathLike] = None,
        format_options: Optional[FormatOptions] = None,
    ) -> str:
        """Format CP2K input text cleanly while preserving &CELL/&COORD/&VELOCITY alignment."""
        opts = format_options or self.config.format_options
        return format_document(self.parse(text=text, path=path, preserve_sections=opts.preserve_sections), opts)

    def expand(
        self,
        *,
        text: Optional[str] = None,
        path: Optional[PathLike] = None,
        base_dir: Optional[PathLike] = None,
        format_options: Optional[FormatOptions] = None,
        raw: bool = False,
        initial_vars: Optional[Dict[str, str]] = None,
    ) -> ExpandResult:
        """Evaluate @SET, @INCLUDE, and @IF/@ELSE/@ENDIF directives into a single buffer."""
        resolved_path, _, _, _, pp = _resolve_and_preprocess(
            text=text, path=path, base_dir=base_dir, initial_vars=initial_vars
        )
        diags = list(pp.diagnostics)
        if raw:
            expanded = pp.text
        else:
            opts = format_options or self.config.format_options
            doc = parse_source_lines(pp.lines, file_path=resolved_path or "<memory>", preserve_sections=opts.preserve_sections)
            diags.extend(doc.diagnostics)
            expanded = format_document(doc, opts)
        return ExpandResult(
            file_path=resolved_path,
            expanded_text=expanded,
            variables=dict(pp.variables),
            included_files=list(pp.included_files),
            diagnostics=diags,
        )

    def apply(
        self,
        *,
        text: Optional[str] = None,
        path: Optional[PathLike] = None,
        base_dir: Optional[PathLike] = None,
        solver: Optional[str] = None,
        task: Optional[str] = None,
        profiles: Optional[Sequence[str]] = None,
        overrides: Optional[Sequence[Union[str, PatchRule]]] = None,
        use_base: bool = True,
        expand: bool = False,
        check: bool = True,
        format_options: Optional[FormatOptions] = None,
        schema: Optional[CP2KXmlSchema] = None,
        initial_vars: Optional[Dict[str, str]] = None,
    ) -> ApplyResult:
        """Apply layered presets + overrides to CP2K input and return rendered text, diff, and diagnostics."""
        opts = format_options or self.config.format_options
        active_schema = schema if schema is not None else self.schema
        resolved_path, bdir, label, original_text, pp = _resolve_and_preprocess(
            text=text, path=path, base_dir=base_dir, initial_vars=initial_vars
        )
        pp_doc = parse_source_lines(pp.lines, file_path=resolved_path or "<memory>", preserve_sections=opts.preserve_sections)
        doc = pp_doc if expand else self.parse(text=text, path=path, preserve_sections=opts.preserve_sections)

        detection = detect_calculation(pp_doc)
        rules = compose_rules(
            config=self.config,
            detection=detection,
            solver_override=solver,
            task_override=task,
            profiles=list(profiles) if profiles else None,
            cli_overrides=_normalize_overrides(overrides),
            use_base=use_base,
        )
        changes = apply_rules(doc, rules)
        rendered = format_document(doc, opts)
        diff_text = unified_diff(original_text, rendered, label)

        post_diags: List[Diagnostic] = []
        if check:
            if expand:
                post_diags = list(pp.diagnostics) + validate_document(doc, schema=active_schema)
            else:
                post_diags, _, _ = validate_text(
                    rendered, file_path=resolved_path, base_dir=bdir, schema=active_schema, initial_vars=initial_vars
                )

        return ApplyResult(
            file_path=resolved_path,
            original_text=original_text,
            rendered_text=rendered,
            diff_text=diff_text,
            detection=detection,
            changes=changes,
            diagnostics=post_diags,
        )


def inspect_input(
    *,
    text: Optional[str] = None,
    path: Optional[PathLike] = None,
    base_dir: Optional[PathLike] = None,
    initial_vars: Optional[Dict[str, str]] = None,
) -> InspectResult:
    return CP2KPlugin(no_default_discovery=True).inspect(
        text=text, path=path, base_dir=base_dir, initial_vars=initial_vars
    )


def validate_input(
    *,
    text: Optional[str] = None,
    path: Optional[PathLike] = None,
    base_dir: Optional[PathLike] = None,
    schema_path: Optional[PathLike] = None,
    initial_vars: Optional[Dict[str, str]] = None,
) -> ValidateResult:
    return CP2KPlugin(no_default_discovery=True, schema_path=schema_path).validate(
        text=text, path=path, base_dir=base_dir, initial_vars=initial_vars
    )


def format_input(
    *,
    text: Optional[str] = None,
    path: Optional[PathLike] = None,
    format_options: Optional[FormatOptions] = None,
) -> str:
    return CP2KPlugin(no_default_discovery=True).format(text=text, path=path, format_options=format_options)


def expand_input(
    *,
    text: Optional[str] = None,
    path: Optional[PathLike] = None,
    base_dir: Optional[PathLike] = None,
    format_options: Optional[FormatOptions] = None,
    raw: bool = False,
    initial_vars: Optional[Dict[str, str]] = None,
) -> ExpandResult:
    return CP2KPlugin(no_default_discovery=True).expand(
        text=text, path=path, base_dir=base_dir, format_options=format_options, raw=raw, initial_vars=initial_vars
    )


def apply_presets(
    *,
    text: Optional[str] = None,
    path: Optional[PathLike] = None,
    config_path: Optional[PathLike] = None,
    no_default_discovery: bool = False,
    solver: Optional[str] = None,
    task: Optional[str] = None,
    profiles: Optional[Sequence[str]] = None,
    overrides: Optional[Sequence[Union[str, PatchRule]]] = None,
    use_base: bool = True,
    expand: bool = False,
    check: bool = True,
    format_options: Optional[FormatOptions] = None,
    schema_path: Optional[PathLike] = None,
) -> ApplyResult:
    plugin = CP2KPlugin(
        config_path=config_path,
        no_default_discovery=no_default_discovery,
        schema_path=schema_path,
    )
    return plugin.apply(
        text=text,
        path=path,
        solver=solver,
        task=task,
        profiles=profiles,
        overrides=overrides,
        use_base=use_base,
        expand=expand,
        check=check,
        format_options=format_options,
    )


__all__ = [
    "ApplyResult",
    "CP2KPlugin",
    "ExpandResult",
    "InspectResult",
    "ValidateResult",
    "apply_presets",
    "delete_param",
    "document_to_dict",
    "expand_input",
    "format_input",
    "get_param",
    "inspect_input",
    "set_param",
    "unified_diff",
    "validate_input",
]
