"""Command-line interface for CP2K input processing (`cp2ktool`)."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from . import __version__
from .ast_nodes import Diagnostic
from .config import (
    PatchRule,
    PresetConfig,
    discover_config_files,
    get_builtin_presets_text,
    get_executable_dir,
    get_user_config_path,
    parse_cli_override,
)
from .parser import FormatOptions, format_document, parse_file, parse_source_lines
from .plugin import CP2KPlugin, document_to_dict, unified_diff
from .preprocessor import preprocess_file


def _write_text_atomic(path: Path, content: str, backup: bool = False) -> None:
    """Safely write content via temp file in the same directory, preserving permissions."""
    resolved = path.resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    existed = resolved.exists()

    if backup and existed:
        shutil.copy2(str(resolved), str(resolved.with_name(resolved.name + ".bak")))

    fd, tmp_name = tempfile.mkstemp(prefix=".cp2ktool_", dir=str(resolved.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(content)
        if existed:
            try:
                shutil.copymode(str(resolved), str(tmp_path))
            except OSError:
                pass
        os.replace(str(tmp_path), str(resolved))
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _format_options_from_args(cfg: PresetConfig, args: argparse.Namespace) -> FormatOptions:
    base = cfg.format_options
    opts = FormatOptions(
        strip_comments=base.strip_comments,
        strip_blank_lines=base.strip_blank_lines,
        indent_size=base.indent_size,
        preserve_sections=set(base.preserve_sections),
        line_ending=base.line_ending,
        explicit_end_names=base.explicit_end_names,
    )
    if getattr(args, "keep_comments", False):
        opts.strip_comments = False
    if getattr(args, "strip_comments", False):
        opts.strip_comments = True
    if getattr(args, "keep_blank_lines", False):
        opts.strip_blank_lines = False
    if getattr(args, "strip_blank_lines", False):
        opts.strip_blank_lines = True
    if getattr(args, "indent", None) is not None:
        opts.indent_size = max(0, args.indent)
    if getattr(args, "crlf", False):
        opts.line_ending = "crlf"
    return opts


def _print_diagnostics(diags: List[Diagnostic], stream=None) -> int:
    out = stream or sys.stderr
    errors = 0
    for d in diags:
        print(d.format(), file=out)
        if d.severity == "error":
            errors += 1
    return errors


def _emit_json_list(results: List[Dict[str, Any]], file_count: int) -> None:
    payload: Any = results[0] if file_count == 1 and len(results) == 1 else results
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _cmd_apply(args: argparse.Namespace) -> int:
    if args.output and len(args.files) > 1:
        print("Error: --output can only be used with a single input file.", file=sys.stderr)
        return 2

    plugin = CP2KPlugin(
        config_path=Path(args.config) if args.config else None,
        no_default_discovery=args.no_default_config,
        schema_path=Path(args.schema) if args.schema else None,
    )
    fmt_opts = _format_options_from_args(plugin.config, args)
    overrides: List[PatchRule] = [parse_cli_override(s) for s in (args.set_rules or [])] + [
        parse_cli_override(d, action_hint="delete") for d in (args.del_rules or [])
    ]

    overall_rc = 0
    json_results: List[Dict[str, Any]] = []

    for file_str in args.files:
        path = Path(file_str)
        if not path.is_file():
            if args.json:
                json_results.append({"file_path": file_str, "ok": False, "error": f"File not found: '{file_str}'"})
            else:
                print(f"Error: File not found: '{file_str}'", file=sys.stderr)
            overall_rc = 1
            continue

        res = plugin.apply(
            path=path,
            solver=args.solver,
            task=args.task,
            profiles=args.profiles,
            overrides=overrides,
            use_base=not args.no_base,
            expand=args.expand,
            check=not args.no_check,
            format_options=fmt_opts,
        )
        wrote = False
        if args.diff or args.dry_run:
            if not args.json:
                if res.diff_text:
                    print(res.diff_text, end="")
                else:
                    print(f"[NO CHANGE] {path} (task={res.detection.task}, solver={res.detection.solver})")
                if res.diagnostics:
                    _print_diagnostics(res.diagnostics)
        else:
            if not args.json:
                _print_diagnostics(res.diagnostics)
            if res.error_count > 0 and args.strict:
                if not args.json:
                    print(
                        f"Aborted writing '{path}' due to {res.error_count} validation error(s) (--strict).",
                        file=sys.stderr,
                    )
                overall_rc = 1
            else:
                target = Path(args.output) if args.output else path
                _write_text_atomic(target, res.rendered_text, backup=args.backup)
                wrote = True
                if not args.quiet and not args.json:
                    print(
                        f"[OK] {target} (task={args.task or res.detection.task}, "
                        f"solver={args.solver or res.detection.solver}, changes={len(res.changes)})"
                    )
                    if args.verbose:
                        for ch in res.changes:
                            print(f"  - {ch.action}: {ch.path} ({ch.old_value!r} -> {ch.new_value!r})")

        if args.json:
            item = res.to_dict(include_text=bool(args.diff or args.dry_run))
            item["written"] = wrote
            if wrote:
                item["output_path"] = str((Path(args.output) if args.output else path).resolve())
            json_results.append(item)

    if args.json:
        _emit_json_list(json_results, len(args.files))
    return overall_rc


def _cmd_fmt(args: argparse.Namespace) -> int:
    if args.output and len(args.files) > 1:
        print("Error: --output can only be used with a single input file.", file=sys.stderr)
        return 2

    plugin = CP2KPlugin(
        config_path=Path(args.config) if args.config else None,
        no_default_discovery=args.no_default_config,
    )
    fmt_opts = _format_options_from_args(plugin.config, args)
    overall_rc = 0

    for file_str in args.files:
        path = Path(file_str)
        if not path.is_file():
            print(f"Error: File not found: '{file_str}'", file=sys.stderr)
            overall_rc = 1
            continue

        original_text = path.read_text(encoding="utf-8-sig", errors="replace")
        doc = parse_file(path, preserve_sections=fmt_opts.preserve_sections)
        if doc.diagnostics and _print_diagnostics(doc.diagnostics) > 0:
            overall_rc = 1
            if args.strict:
                continue

        rendered = format_document(doc, fmt_opts)
        if args.diff or args.dry_run:
            diff_text = unified_diff(original_text, rendered, path.name)
            print(diff_text, end="") if diff_text else print(f"[NO CHANGE] {path}")
            continue

        target = Path(args.output) if args.output else path
        _write_text_atomic(target, rendered, backup=args.backup)
        if not args.quiet:
            print(f"[FMT] {target}")

    return overall_rc


def _cmd_check(args: argparse.Namespace) -> int:
    plugin = CP2KPlugin(
        no_default_discovery=True,
        schema_path=Path(args.schema) if args.schema else None,
    )
    overall_rc = 0
    json_results: List[Dict[str, Any]] = []

    for file_str in args.files:
        path = Path(file_str)
        if not path.is_file():
            if args.json:
                json_results.append({"file_path": file_str, "ok": False, "error": f"File not found: '{file_str}'"})
            else:
                print(f"Error: File not found: '{file_str}'", file=sys.stderr)
            overall_rc = 1
            continue

        vr = plugin.validate(path=path)
        if vr.error_count > 0 or (args.strict and vr.warning_count > 0):
            overall_rc, status = 1, "FAIL"
        elif vr.warning_count > 0:
            status = "WARN"
        else:
            status = "OK"

        if args.json:
            item = vr.to_dict()
            item["status"] = status
            json_results.append(item)
        else:
            if vr.diagnostics:
                _print_diagnostics(vr.diagnostics, stream=sys.stdout)
            print(
                f"[{status}] {path} (task={vr.detection.task}, solver={vr.detection.solver}, "
                f"includes={len(vr.included_files)}, errors={vr.error_count}, warnings={vr.warning_count})"
            )

    if args.json:
        _emit_json_list(json_results, len(args.files))
    return overall_rc


def _cmd_expand(args: argparse.Namespace) -> int:
    path = Path(args.file)
    if not path.is_file():
        print(f"Error: File not found: '{args.file}'", file=sys.stderr)
        return 1

    plugin = CP2KPlugin(
        config_path=Path(args.config) if args.config else None,
        no_default_discovery=args.no_default_config,
    )
    fmt_opts = None if args.raw else _format_options_from_args(plugin.config, args)
    exp = plugin.expand(path=path, format_options=fmt_opts, raw=args.raw)
    err_cnt = _print_diagnostics(exp.diagnostics)

    if args.output:
        _write_text_atomic(Path(args.output), exp.expanded_text, backup=args.backup)
        print(f"[EXPAND] Written to {args.output}")
    else:
        sys.stdout.write(exp.expanded_text)

    return 1 if (err_cnt > 0 and args.strict) else 0


def _cmd_info(args: argparse.Namespace) -> int:
    path = Path(args.file)
    if not path.is_file():
        print(f"Error: File not found: '{args.file}'", file=sys.stderr)
        return 1

    plugin = CP2KPlugin(no_default_discovery=True)
    res = plugin.inspect(path=path)
    det = res.detection

    if args.json:
        payload = res.to_dict()
        if args.ast:
            pp = preprocess_file(path)
            payload["ast"] = document_to_dict(parse_source_lines(pp.lines, file_path=str(path.resolve())))
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print(f"File          : {path.resolve()}")
    print(f"Project       : {det.project or '(unset)'}")
    print(f"RUN_TYPE      : {det.run_type}")
    print(f"Detected Task : {det.task}")
    print(f"Detected SCF  : {det.solver}")
    print(f"KPOINTS       : {'Yes' if det.has_kpoints else 'No'}")
    print(f"SMEAR         : {'Yes' if det.has_smear else 'No'}")
    print(f"MO_MOLDEN     : {'Yes' if det.has_molden else 'No'}")
    print(f"TDDFPT        : {'Yes' if det.has_tddft else 'No'}")
    if res.variables:
        print(f"@SET Vars     : {res.variables}")
    if res.included_files:
        print(f"@INCLUDE Files: {', '.join(res.included_files)}")
    if res.diagnostics:
        print("Diagnostics   :")
        _print_diagnostics(res.diagnostics, stream=sys.stdout)
    return 0


def _cmd_config(args: argparse.Namespace) -> int:
    if args.config_action == "init":
        dest = get_user_config_path() if args.user else Path(args.dest or "presets.ini")
        if dest.exists() and not args.force:
            print(f"Error: '{dest}' already exists. Use --force to overwrite.", file=sys.stderr)
            return 1
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(get_builtin_presets_text(), encoding="utf-8", newline="\n")
        print(f"[OK] Default presets written to: {dest.resolve()}")
        return 0

    if args.config_action == "paths":
        print("Config discovery order (low -> high priority):")
        print("  1. <builtin:presets.ini>")
        print(f"  2. {get_user_config_path()}  (user config)")
        print(f"  3. {get_executable_dir() / 'presets.ini'}  (executable dir)")
        print(f"  4. {Path.cwd() / 'presets.ini'} / cp2k_presets.ini  (working dir)")
        active = discover_config_files()
        print("\nCurrently active external files:")
        print("  (none - using built-in defaults only)") if not active else [print(f"  - {p}") for p in active]
        return 0

    if args.config_action == "show":
        plugin = CP2KPlugin(
            config_path=Path(args.config) if args.config else None,
            no_default_discovery=args.no_default_config,
        )
        if args.json:
            print(json.dumps(plugin.config_summary(), ensure_ascii=False, indent=2))
            return 0
        cfg = plugin.config
        print("Loaded config layers (low -> high):")
        for src in cfg.loaded_sources:
            print(f"  - {src}")
        fmt = cfg.format_options
        print("\n[format]")
        print(f"  strip_comments    = {fmt.strip_comments}")
        print(f"  strip_blank_lines = {fmt.strip_blank_lines}")
        print(f"  indent_size       = {fmt.indent_size}")
        print(f"  preserve_sections = {', '.join(sorted(fmt.preserve_sections))}")
        print(f"  line_ending       = {fmt.line_ending}")
        prefixes = {"set": "", "update": "~", "upsert": "+", "delete": "-"}
        for sec_name, rules in cfg.layers.items():
            print(f"\n[{sec_name}]")
            if not rules:
                print("  (empty)")
            for r in rules:
                val_str = f" = {r.value}" if r.action != "delete" else " ="
                print(f"  {prefixes[r.action]}{r.path}{val_str}")
        return 0

    return 1


def _add_common_format_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("-c", "--config", help="Path to an explicit presets.ini file")
    parser.add_argument("--no-default-config", action="store_true", help="Ignore auto-discovered external presets.ini files")
    parser.add_argument("--keep-comments", action="store_true", help="Keep '#' and '!' comments")
    parser.add_argument("--strip-comments", action="store_true", help="Force stripping comments")
    parser.add_argument("--keep-blank-lines", action="store_true", help="Keep blank lines")
    parser.add_argument("--strip-blank-lines", action="store_true", help="Force stripping blank lines")
    parser.add_argument("--indent", type=int, help="Spaces per indentation level")
    parser.add_argument("--crlf", action="store_true", help="Write Windows CRLF line endings")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cp2ktool",
        description="CP2K input file processor: AST parser, preprocessor, safe formatter, CP2K 2026 linter, and presets.ini engine.",
    )
    parser.add_argument("-V", "--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_apply = subparsers.add_parser("apply", help="Auto-detect task/solver, apply presets.ini rules, format, and validate")
    p_apply.add_argument("files", nargs="+", help="One or more CP2K .inp files")
    p_apply.add_argument("-o", "--output", help="Write output to a separate file (single input)")
    p_apply.add_argument("--diff", action="store_true", help="Show unified diff without modifying files")
    p_apply.add_argument("--dry-run", action="store_true", help="Alias for --diff")
    p_apply.add_argument("--backup", action="store_true", help="Create <file>.bak before overwriting")
    p_apply.add_argument("--expand", action="store_true", help="Expand @SET/@INCLUDE/@IF into output")
    p_apply.add_argument("--solver", help="Override detected solver (e.g. ot, diis, none)")
    p_apply.add_argument("--task", help="Override detected task (e.g. cell_opt, geo_opt, energy, vib, md, ts, none)")
    p_apply.add_argument("--no-base", action="store_true", help="Skip [base] preset layer")
    p_apply.add_argument("-p", "--profile", dest="profiles", action="append", help="Apply a named [profile.<name>]")
    p_apply.add_argument("-s", "--set", dest="set_rules", action="append", help="Override/set parameter PATH=VALUE")
    p_apply.add_argument("-d", "--del", dest="del_rules", action="append", help="Delete keyword or section at PATH")
    p_apply.add_argument("--schema", help="Optional CP2K XML schema file (from `cp2k --xml`)")
    p_apply.add_argument("--no-check", action="store_true", help="Skip post-modification validation")
    p_apply.add_argument("--strict", action="store_true", help="Do not overwrite if validation finds errors")
    p_apply.add_argument("--json", action="store_true", help="Emit machine-readable JSON output")
    p_apply.add_argument("-v", "--verbose", action="store_true", help="Print each applied parameter change")
    p_apply.add_argument("-q", "--quiet", action="store_true", help="Suppress normal status messages")
    _add_common_format_flags(p_apply)
    p_apply.set_defaults(func=_cmd_apply)

    p_fmt = subparsers.add_parser("fmt", help="Format CP2K input files cleanly without modifying physics parameters")
    p_fmt.add_argument("files", nargs="+", help="One or more CP2K .inp files")
    p_fmt.add_argument("-o", "--output", help="Write output to a separate file (single input)")
    p_fmt.add_argument("--diff", action="store_true", help="Show unified diff without modifying files")
    p_fmt.add_argument("--dry-run", action="store_true", help="Alias for --diff")
    p_fmt.add_argument("--backup", action="store_true", help="Create <file>.bak before overwriting")
    p_fmt.add_argument("--strict", action="store_true", help="Skip writing files with syntax errors")
    p_fmt.add_argument("-q", "--quiet", action="store_true", help="Suppress status output")
    _add_common_format_flags(p_fmt)
    p_fmt.set_defaults(func=_cmd_fmt)

    p_check = subparsers.add_parser("check", help="Validate syntax, directives, semantics, and CP2K 2026 deprecations")
    p_check.add_argument("files", nargs="+", help="One or more CP2K .inp files")
    p_check.add_argument("--schema", help="Optional CP2K XML schema file (from `cp2k --xml`)")
    p_check.add_argument("--strict", action="store_true", help="Treat warnings as errors (non-zero exit)")
    p_check.add_argument("--json", action="store_true", help="Emit machine-readable JSON output")
    p_check.set_defaults(func=_cmd_check)

    p_expand = subparsers.add_parser("expand", help="Evaluate @SET, @INCLUDE, and @IF/@ELSE/@ENDIF into a flattened input")
    p_expand.add_argument("file", help="CP2K .inp file to expand")
    p_expand.add_argument("-o", "--output", help="Write expanded output to a file (default: stdout)")
    p_expand.add_argument("--raw", action="store_true", help="Emit preprocessed text without AST reformatting")
    p_expand.add_argument("--backup", action="store_true", help="Create <output>.bak before overwriting")
    p_expand.add_argument("--strict", action="store_true", help="Exit non-zero if preprocessing errors occur")
    _add_common_format_flags(p_expand)
    p_expand.set_defaults(func=_cmd_expand)

    p_info = subparsers.add_parser("info", help="Inspect detected task type, SCF solver, directives, and key sections")
    p_info.add_argument("file", help="CP2K .inp file to inspect")
    p_info.add_argument("--json", action="store_true", help="Emit machine-readable JSON output")
    p_info.add_argument("--ast", action="store_true", help="Include full AST tree (with --json)")
    p_info.set_defaults(func=_cmd_info)

    p_cfg = subparsers.add_parser("config", help="Manage external presets.ini configuration files")
    cfg_sub = p_cfg.add_subparsers(dest="config_action", required=True)
    p_cfg_init = cfg_sub.add_parser("init", help="Export a default presets.ini file for editing")
    p_cfg_init.add_argument("dest", nargs="?", help="Destination path (default: ./presets.ini)")
    p_cfg_init.add_argument("--user", action="store_true", help="Write to user-level config path")
    p_cfg_init.add_argument("-f", "--force", action="store_true", help="Overwrite existing file")
    p_cfg_init.set_defaults(func=_cmd_config)

    cfg_sub.add_parser("paths", help="Show presets.ini search order and active files").set_defaults(func=_cmd_config)

    p_cfg_show = cfg_sub.add_parser("show", help="Display the effective merged preset rules")
    p_cfg_show.add_argument("-c", "--config", help="Path to an explicit presets.ini file")
    p_cfg_show.add_argument("--no-default-config", action="store_true", help="Show built-in + --config only")
    p_cfg_show.add_argument("--json", action="store_true", help="Emit machine-readable JSON output")
    p_cfg_show.set_defaults(func=_cmd_config)

    return parser


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def main(argv: Optional[Sequence[str]] = None) -> int:
    _configure_stdio()
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
