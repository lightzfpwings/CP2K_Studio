"""CP2K input file CLI subcommands: inspect, validate, format, abbreviate, expand, param, ast."""

from __future__ import annotations

import argparse
import sys
from typing import Dict, List

from cp2k_studio.core.document import CP2KEngine, DocumentController
from cp2k_studio.core.inp import (
    ASTNode,
    DirectiveNode,
    KeyValueNode,
    SectionNode,
    format_document,
    parse_source_lines,
    preprocess_text,
)
from cp2k_studio.core.schema import apply_cp2k_abbreviations
from cp2k_studio.core.structure import extract_structure_from_document

from .common import print_json, read_text_input, write_text_output


def register_inp_commands(subparsers: argparse._SubParsersAction) -> None:
    """Register all CP2K `.inp` analysis, validation, formatting, and AST editing commands."""
    p_ins = subparsers.add_parser("inspect", help="Inspect CP2K input metadata, structure, and diagnostics.")
    p_ins.add_argument("file", help="CP2K .inp file path (or '-' for stdin).")
    p_ins.add_argument("--json", action="store_true", help="Emit structured JSON output.")
    p_ins.set_defaults(handler=_cmd_inspect)

    p_val = subparsers.add_parser("validate", help="Validate syntax, preprocessor, semantics, and XML schema.")
    p_val.add_argument("file", help="CP2K .inp file path (or '-' for stdin).")
    p_val.add_argument("--schema", default=None, help="Optional cp2k_input.xml schema path.")
    p_val.add_argument("--strict", action="store_true", help="Return non-zero exit code on warnings as well.")
    p_val.add_argument("--json", action="store_true", help="Emit structured JSON output.")
    p_val.set_defaults(handler=_cmd_validate)

    p_fmt = subparsers.add_parser("format", help="Losslessly format a CP2K .inp file.")
    p_fmt.add_argument("file", help="CP2K .inp file path (or '-' for stdin).")
    p_fmt.add_argument("--strip-comments", action="store_true", help="Remove '#' and '!' comments.")
    p_fmt.add_argument("--diff", action="store_true", help="Print unified diff instead of formatted text.")
    p_fmt.add_argument("-i", "--in-place", action="store_true", help="Overwrite input file in place.")
    p_fmt.add_argument("-o", "--output", default=None, help="Write formatted output to file.")
    p_fmt.set_defaults(handler=_cmd_format)

    p_abbr = subparsers.add_parser("abbreviate", help="Apply official CP2K abbreviations with inline comments.")
    p_abbr.add_argument("file", help="CP2K .inp file path (or '-' for stdin).")
    p_abbr.add_argument("--strip-comments", action="store_true", help="Strip unrelated comments first.")
    p_abbr.add_argument("--diff", action="store_true", help="Print unified diff instead of output text.")
    p_abbr.add_argument("-i", "--in-place", action="store_true", help="Overwrite input file in place.")
    p_abbr.add_argument("-o", "--output", default=None, help="Write output to file.")
    p_abbr.set_defaults(handler=_cmd_abbreviate)

    p_exp = subparsers.add_parser("expand", help="Expand @SET, @INCLUDE, @IF, and ${VAR} directives.")
    p_exp.add_argument("file", help="CP2K .inp file path (or '-' for stdin).")
    p_exp.add_argument("--var", action="append", default=[], metavar="K=V", help="Predefine preprocessor variable.")
    p_exp.add_argument("--raw", action="store_true", help="Emit raw preprocessed lines without AST reformatting.")
    p_exp.add_argument("--strip-comments", action="store_true", help="Strip comments when reformatting.")
    p_exp.add_argument("-o", "--output", default=None, help="Write expanded input to file.")
    p_exp.add_argument("--json", action="store_true", help="Emit JSON including variables, includes, diagnostics.")
    p_exp.set_defaults(handler=_cmd_expand)

    p_param = subparsers.add_parser("param", help="Get, set, or delete CP2K parameters losslessly.")
    param_sub = p_param.add_subparsers(dest="param_action", required=True)

    pg = param_sub.add_parser("get", help="Read a CP2K parameter by dot path (alias-aware).")
    pg.add_argument("file", help="CP2K .inp file path (or '-' for stdin).")
    pg.add_argument("path", help="Parameter path, e.g. FORCE_EVAL.DFT.MGRID.CUTOFF.")
    pg.add_argument("--json", action="store_true", help="Emit JSON output.")
    pg.set_defaults(handler=_cmd_param_get)

    ps = param_sub.add_parser("set", help="Set or insert a CP2K parameter by dot path.")
    ps.add_argument("file", help="CP2K .inp file path (or '-' for stdin).")
    ps.add_argument("path", help="Parameter path, e.g. FORCE_EVAL.DFT.MGRID.CUTOFF.")
    ps.add_argument("value", help="Parameter value.")
    ps.add_argument("--no-create", action="store_true", help="Do not create missing sections/keywords.")
    ps.add_argument("-i", "--in-place", action="store_true", help="Overwrite input file in place.")
    ps.add_argument("-o", "--output", default=None, help="Write updated input to file.")
    ps.set_defaults(handler=_cmd_param_set)

    pd = param_sub.add_parser("delete", help="Delete a CP2K parameter (and all its aliases).")
    pd.add_argument("file", help="CP2K .inp file path (or '-' for stdin).")
    pd.add_argument("path", help="Parameter path to delete.")
    pd.add_argument("--prune-empty", action="store_true", help="Remove empty optional parent sections.")
    pd.add_argument("-i", "--in-place", action="store_true", help="Overwrite input file in place.")
    pd.add_argument("-o", "--output", default=None, help="Write updated input to file.")
    pd.set_defaults(handler=_cmd_param_delete)

    p_ast = subparsers.add_parser("ast", help="Dump the lossless CP2K AST as a tree or JSON.")
    p_ast.add_argument("file", help="CP2K .inp file path (or '-' for stdin).")
    p_ast.add_argument("--json", action="store_true", help="Emit AST dictionary as JSON.")
    p_ast.set_defaults(handler=_cmd_ast)


def _cmd_inspect(args: argparse.Namespace) -> int:
    text, src_path = read_text_input(args.file)
    engine = CP2KEngine()
    res = engine.inspect(text, file_path=src_path)
    doc = engine.parse(text, file_path=src_path)
    struct = extract_structure_from_document(doc, base_dir=src_path.parent if src_path else None)
    cell_info = struct.cell_lengths_angles()

    payload = {
        "file": str(src_path) if src_path else "<stdin>",
        "project": res.detection.project,
        "run_type": res.detection.run_type,
        "task": res.detection.task,
        "solver": res.detection.solver,
        "has_kpoints": res.detection.has_kpoints,
        "has_smear": res.detection.has_smear,
        "has_molden": res.detection.has_molden,
        "has_tddft": res.detection.has_tddft,
        "structure": {
            "formula": struct.formula,
            "natoms": struct.natoms,
            "species": struct.species_counts(),
            "has_cell": struct.has_cell,
            "pbc": list(struct.pbc),
            "fixed_atoms_count": len(struct.fixed_indices),
            "cell": (
                {
                    "a": round(cell_info[0], 6),
                    "b": round(cell_info[1], 6),
                    "c": round(cell_info[2], 6),
                    "alpha": round(cell_info[3], 4),
                    "beta": round(cell_info[4], 4),
                    "gamma": round(cell_info[5], 4),
                    "volume": round(cell_info[6], 4),
                }
                if cell_info
                else None
            ),
        },
        "variables": res.variables,
        "included_files": res.included_files,
        "error_count": res.error_count,
        "warning_count": res.warning_count,
        "diagnostics": [d.format() for d in res.diagnostics],
    }
    if args.json:
        print_json(payload)
        return 0

    print(f"File:       {payload['file']}")
    print(f"Project:    {payload['project'] or '—'}")
    print(f"Run Type:   {payload['run_type']} (task={payload['task']}, solver={payload['solver']})")
    print(f"Structure:  {struct.formula} ({struct.natoms} atoms, fixed={len(struct.fixed_indices)})")
    if cell_info:
        a, b, c, al, be, ga, vol = cell_info
        print(f"Cell:       a={a:.3f} b={b:.3f} c={c:.3f} Å | α={al:.1f}° β={be:.1f}° γ={ga:.1f}° | V={vol:.2f} Å³")
    if res.variables:
        print(f"Variables:  {', '.join(f'{k}={v}' for k, v in res.variables.items())}")
    print(f"Diagnostics: {res.error_count} error(s), {res.warning_count} warning(s)")
    for d in res.diagnostics:
        print(f"  {d.format()}")
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    text, src_path = read_text_input(args.file)
    engine = CP2KEngine(schema_path=args.schema)
    res = engine.validate(text, file_path=src_path)
    passed = res.ok and (not args.strict or res.warning_count == 0)

    if args.json:
        print_json({
            "file": str(src_path) if src_path else "<stdin>",
            "ok": passed,
            "error_count": res.error_count,
            "warning_count": res.warning_count,
            "run_type": res.detection.run_type,
            "diagnostics": [
                {
                    "severity": d.severity,
                    "code": d.code,
                    "message": d.message,
                    "line": d.line,
                    "formatted": d.format(),
                }
                for d in res.diagnostics
            ],
        })
    else:
        status = "OK" if passed else "FAILED"
        print(f"{status}: {res.error_count} error(s), {res.warning_count} warning(s)")
        for d in res.diagnostics:
            print(f"  {d.format()}")
    return 0 if passed else 1


def _cmd_format(args: argparse.Namespace) -> int:
    text, src_path = read_text_input(args.file)
    engine = CP2KEngine()
    formatted = engine.format_text(text, file_path=src_path, preserve_comments=not args.strip_comments)
    if args.diff:
        diff = engine.unified_diff(text, formatted, label=src_path.name if src_path else "stdin.inp")
        sys.stdout.write(diff)
        return 0
    write_text_output(formatted, output=args.output, in_place=args.in_place, source_path=src_path)
    return 0


def _cmd_abbreviate(args: argparse.Namespace) -> int:
    text, src_path = read_text_input(args.file)
    engine = CP2KEngine()
    work = engine.strip_comments(text, file_path=src_path) if args.strip_comments else text
    updated = apply_cp2k_abbreviations(work, preserve_other_comments=not args.strip_comments)
    if args.diff:
        diff = engine.unified_diff(text, updated, label=src_path.name if src_path else "stdin.inp")
        sys.stdout.write(diff)
        return 0
    write_text_output(updated, output=args.output, in_place=args.in_place, source_path=src_path)
    return 0


def _parse_var_overrides(raw_vars: List[str]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for item in raw_vars:
        if "=" not in item:
            raise ValueError(f"Invalid --var {item!r}; expected KEY=VALUE.")
        k, _, v = item.partition("=")
        out[k.strip()] = v.strip()
    return out


def _cmd_expand(args: argparse.Namespace) -> int:
    text, src_path = read_text_input(args.file)
    init_vars = _parse_var_overrides(args.var)
    base_dir = src_path.parent if src_path else None
    pp = preprocess_text(
        text,
        file_path=str(src_path) if src_path else None,
        base_dir=base_dir,
        initial_vars=init_vars or None,
    )
    diags = list(pp.diagnostics)
    if args.raw:
        expanded = pp.text
    else:
        engine = CP2KEngine()
        opts = engine.gui_format_options(preserve_comments=not args.strip_comments)
        doc = parse_source_lines(
            pp.lines,
            file_path=str(src_path) if src_path else "<stdin>",
            preserve_sections=opts.preserve_sections,
        )
        diags.extend(doc.diagnostics)
        expanded = format_document(doc, opts)

    if args.json:
        print_json({
            "file": str(src_path) if src_path else "<stdin>",
            "variables": pp.variables,
            "included_files": pp.included_files,
            "diagnostics": [d.format() for d in diags],
            "expanded_text": expanded,
        })
    else:
        write_text_output(expanded, output=args.output)
    return 0 if all(d.severity != "error" for d in diags) else 1


def _cmd_param_get(args: argparse.Namespace) -> int:
    text, src_path = read_text_input(args.file)
    ctrl = DocumentController(CP2KEngine(), preserve_comments=True, use_abbreviations=False)
    ctrl.new_document(text, file_path=src_path)
    val = ctrl.get_parameter(args.path)
    if args.json:
        print_json({"path": args.path, "found": val is not None, "value": val})
        return 0 if val is not None else 1
    if val is None:
        print(f"Parameter not found: {args.path}", file=sys.stderr)
        return 1
    print(val)
    return 0


def _cmd_param_set(args: argparse.Namespace) -> int:
    text, src_path = read_text_input(args.file)
    ctrl = DocumentController(CP2KEngine(), preserve_comments=True, use_abbreviations=False)
    ctrl.new_document(text, file_path=src_path)
    ctrl.set_parameter(args.path, args.value, create_missing=not args.no_create)
    write_text_output(ctrl.state.text, output=args.output, in_place=args.in_place, source_path=src_path)
    return 0


def _cmd_param_delete(args: argparse.Namespace) -> int:
    text, src_path = read_text_input(args.file)
    ctrl = DocumentController(CP2KEngine(), preserve_comments=True, use_abbreviations=False)
    ctrl.new_document(text, file_path=src_path)
    ctrl.delete_parameter(args.path, prune_empty_sections=args.prune_empty)
    write_text_output(ctrl.state.text, output=args.output, in_place=args.in_place, source_path=src_path)
    return 0


def _print_ast_nodes(nodes: List[ASTNode], indent: int = 0) -> None:
    prefix = "  " * indent
    for node in nodes:
        if isinstance(node, SectionNode):
            param_s = f" {node.param}" if node.param else ""
            print(f"{prefix}&{node.canonical_name}{param_s}  (L{node.line}-L{node.end_line})")
            _print_ast_nodes(node.children, indent + 1)
        elif isinstance(node, KeyValueNode):
            print(f"{prefix}{node.canonical_key} = {node.value}  (L{node.line})")
        elif isinstance(node, DirectiveNode):
            print(f"{prefix}{node.raw_text}  (L{node.line})")


def _cmd_ast(args: argparse.Namespace) -> int:
    text, src_path = read_text_input(args.file)
    engine = CP2KEngine()
    doc = engine.parse(text, file_path=src_path)
    if args.json:
        print_json(engine.to_ast_dict(doc))
        return 0
    _print_ast_nodes(doc.children)
    return 0
