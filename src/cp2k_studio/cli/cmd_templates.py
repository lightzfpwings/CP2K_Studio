"""CP2K 2026 calculation template & official schema query CLI subcommands."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict, List

from cp2k_studio.core.document import CP2KEngine
from cp2k_studio.core.schema import (
    CP2K_PARAM_SPECS,
    ParamSpec,
    apply_cp2k_abbreviations,
    keyword_aliases_for,
    list_all_schema_sections,
    list_section_param_specs,
    lookup_param_spec,
    suggest_basis_sets,
    suggest_potentials,
)
from cp2k_studio.core.structure import (
    apply_centered_cubic_cell,
    extract_structure_from_document,
    is_structure_missing_periodicity,
)
from cp2k_studio.core.templates import (
    DEFAULT_PRECISION_ID,
    build_template_document_text,
    get_precision_preset,
    get_predefined_template,
    is_mode_template_customized,
    is_precision_preset_customized,
    list_precision_presets,
    list_predefined_templates,
    restore_factory_templates,
)

from .common import load_structure_any, print_json, write_text_output


def register_template_and_schema_commands(subparsers: argparse._SubParsersAction) -> None:
    """Register `template` and `schema` command groups."""
    p_tpl = subparsers.add_parser("template", help="List, generate, or reset CP2K 2026 templates.")
    tpl_sub = p_tpl.add_subparsers(dest="template_action", required=True)

    tl = tpl_sub.add_parser("list", help="List available CP2K 2026 calculation modes and precision presets.")
    tl.add_argument("--json", action="store_true", help="Emit JSON output.")
    tl.set_defaults(handler=_cmd_template_list)

    tg = tpl_sub.add_parser("generate", help="Generate a complete CP2K 2026 input file from a template.")
    tg.add_argument("mode", help="Template mode id (e.g. energy, geo_opt, cell_opt, md, ts, vib, band, tddft).")
    tg.add_argument("--precision", default=DEFAULT_PRECISION_ID, help="Precision preset (fast/standard/accurate/ultra).")
    tg.add_argument("--structure", default=None, help="Optional atomic structure file (CIF/POSCAR/XYZ/PDB/etc.).")
    tg.add_argument("--from-inp", default=None, help="Preserve structure, basis sets, and constraints from an .inp.")
    tg.add_argument(
        "--cubic-cell",
        nargs="?",
        const=5.0,
        type=float,
        default=None,
        help="Add centered cubic cell with optional padding in Å (default 5.0) for non-periodic structures.",
    )
    tg.add_argument("--project", default=None, help="Override GLOBAL.PROJECT_NAME.")
    tg.add_argument("--abbreviate", action="store_true", help="Apply official CP2K abbreviations with inline comments.")
    tg.add_argument("-o", "--output", default=None, help="Write generated .inp to file.")
    tg.set_defaults(handler=_cmd_template_generate)

    tr_cmd = tpl_sub.add_parser("reset", help="Restore factory defaults for user template overrides.")
    tr_cmd.add_argument("--json", action="store_true", help="Emit JSON output.")
    tr_cmd.set_defaults(handler=_cmd_template_reset)

    p_sch = subparsers.add_parser("schema", help="Query CP2K 2026 parameter schema, basis sets, and potentials.")
    sch_sub = p_sch.add_subparsers(dest="schema_action", required=True)

    ss = sch_sub.add_parser("sections", help="List all schema section paths.")
    ss.add_argument("--json", action="store_true", help="Emit JSON output.")
    ss.set_defaults(handler=_cmd_schema_sections)

    sq = sch_sub.add_parser("search", help="Search CP2K parameter specs by keyword, path, or description.")
    sq.add_argument("query", help="Case-insensitive search substring.")
    sq.add_argument("--json", action="store_true", help="Emit JSON output.")
    sq.set_defaults(handler=_cmd_schema_search)

    si = sch_sub.add_parser("info", help="Show schema details for SECTION.KEYWORD or an entire SECTION.")
    si.add_argument("path", help="Section or parameter path, e.g. FORCE_EVAL.DFT.MGRID.CUTOFF.")
    si.add_argument("--json", action="store_true", help="Emit JSON output.")
    si.set_defaults(handler=_cmd_schema_info)

    sb = sch_sub.add_parser("basis", help="Suggest CP2K MOLOPT/GTH basis sets for an element.")
    sb.add_argument("element", help="Element symbol (e.g. O, Fe, Pt).")
    sb.add_argument("--json", action="store_true", help="Emit JSON output.")
    sb.set_defaults(handler=_cmd_schema_basis)

    sp = sch_sub.add_parser("potential", help="Suggest CP2K GTH pseudopotentials for an element.")
    sp.add_argument("element", help="Element symbol (e.g. O, Fe, Pt).")
    sp.add_argument("--xc", default="PBE", help="XC functional family (default: PBE).")
    sp.add_argument("--json", action="store_true", help="Emit JSON output.")
    sp.set_defaults(handler=_cmd_schema_potential)


def _cmd_template_list(args: argparse.Namespace) -> int:
    modes = [
        {
            "id": t.template_id,
            "name": t.name_en,
            "short": t.short_en,
            "run_type": t.run_type,
            "description": t.desc_en,
            "customized": is_mode_template_customized(t.template_id),
        }
        for t in list_predefined_templates()
    ]
    precisions = [
        {
            "id": p.precision_id,
            "name": p.name_en,
            "description": p.desc_en,
            "customized": is_precision_preset_customized(p.precision_id),
        }
        for p in list_precision_presets()
    ]
    if args.json:
        print_json({"modes": modes, "precisions": precisions})
        return 0

    print("Calculation Modes:")
    for m in modes:
        mark = " [custom]" if m["customized"] else ""
        print(f"  {m['id']:<14} {m['run_type']:<14} {m['name']}{mark}")
    print("\nPrecision Presets:")
    for p in precisions:
        mark = " [custom]" if p["customized"] else ""
        print(f"  {p['id']:<14} {p['name']}{mark} — {p['description']}")
    return 0


def _cmd_template_generate(args: argparse.Namespace) -> int:
    if get_predefined_template(args.mode) is None:
        valid = ", ".join(t.template_id for t in list_predefined_templates())
        raise ValueError(f"Unknown template mode {args.mode!r}. Available: {valid}")
    if args.precision and get_precision_preset(args.precision) is None:
        valid = ", ".join(p.precision_id for p in list_precision_presets())
        raise ValueError(f"Unknown precision preset {args.precision!r}. Available: {valid}")

    current_doc = None
    current_struct = None
    preserve = False

    if args.from_inp:
        inp_path = Path(args.from_inp).resolve()
        if not inp_path.is_file():
            raise FileNotFoundError(f"Input file not found: {args.from_inp}")
        engine = CP2KEngine()
        raw = inp_path.read_text(encoding="utf-8-sig", errors="replace")
        current_doc = engine.parse(raw, file_path=inp_path)
        current_struct = extract_structure_from_document(current_doc, base_dir=inp_path.parent)
        preserve = True

    if args.structure:
        current_struct, _ = load_structure_any(args.structure)
        preserve = True

    if current_struct is not None and args.cubic_cell is not None:
        if is_structure_missing_periodicity(current_struct):
            current_struct = apply_centered_cubic_cell(current_struct, padding=float(args.cubic_cell))

    text = build_template_document_text(
        args.mode,
        precision_id=args.precision,
        current_structure=current_struct,
        current_doc=current_doc,
        project_name=args.project,
        preserve_structure=preserve,
    )
    if args.abbreviate:
        text = apply_cp2k_abbreviations(text, preserve_other_comments=True)
    write_text_output(text, output=args.output)
    return 0


def _cmd_template_reset(args: argparse.Namespace) -> int:
    restore_factory_templates()
    if args.json:
        print_json({"reset": True})
    else:
        print("Restored factory CP2K templates and precision presets.")
    return 0


def _spec_to_dict(spec: ParamSpec) -> Dict[str, Any]:
    return {
        "path": spec.full_path,
        "section": spec.section_path,
        "keyword": spec.keyword,
        "kind": spec.kind,
        "default": spec.default,
        "options": list(spec.options),
        "min_val": spec.min_val,
        "max_val": spec.max_val,
        "unit": spec.unit,
        "aliases": list(keyword_aliases_for(spec.section_path, spec.keyword)),
        "description_en": spec.desc_en,
        "description_zh": spec.desc_zh,
    }


def _cmd_schema_sections(args: argparse.Namespace) -> int:
    sections = list_all_schema_sections()
    if args.json:
        print_json({"count": len(sections), "sections": sections})
        return 0
    for sec in sections:
        print(sec)
    return 0


def _cmd_schema_search(args: argparse.Namespace) -> int:
    q = args.query.strip().lower()
    matches: List[ParamSpec] = []
    for spec in CP2K_PARAM_SPECS:
        hay = f"{spec.full_path} {spec.default} {spec.desc_en} {spec.desc_zh}".lower()
        if q in hay:
            matches.append(spec)
    matches.sort(key=lambda s: s.full_path)
    if args.json:
        print_json({"query": args.query, "count": len(matches), "matches": [_spec_to_dict(m) for m in matches]})
        return 0
    for m in matches:
        print(f"{m.full_path} [{m.kind}] default={m.default} — {m.desc_en}")
    return 0


def _cmd_schema_info(args: argparse.Namespace) -> int:
    raw = args.path.strip()
    if "." in raw:
        sec_part, _, kw_part = raw.rpartition(".")
        spec = lookup_param_spec(sec_part, kw_part)
        if spec is not None:
            if args.json:
                print_json(_spec_to_dict(spec))
                return 0
            print(f"Path:        {spec.full_path}")
            print(f"Type:        {spec.kind}")
            print(f"Default:     {spec.default}")
            if spec.options:
                print(f"Options:     {', '.join(spec.options)}")
            if spec.min_val is not None or spec.max_val is not None:
                print(f"Range:       [{spec.min_val}, {spec.max_val}] {spec.unit}".rstrip())
            print(f"Aliases:     {', '.join(keyword_aliases_for(spec.section_path, spec.keyword))}")
            print(f"Description: {spec.desc_en}")
            return 0

    sec_specs = list_section_param_specs(raw)
    if not sec_specs:
        print(f"No schema entry found for: {raw}", file=sys.stderr)
        return 1
    if args.json:
        print_json({"section": raw.upper(), "params": [_spec_to_dict(s) for s in sec_specs]})
        return 0
    print(f"Section {raw.upper()} ({len(sec_specs)} parameters):")
    for s in sec_specs:
        print(f"  {s.keyword:<24} [{s.kind:<5}] default={s.default:<16} {s.desc_en}")
    return 0


def _cmd_schema_basis(args: argparse.Namespace) -> int:
    items = suggest_basis_sets(args.element)
    if args.json:
        print_json({"element": args.element, "basis_sets": items})
        return 0
    for b in items:
        print(b)
    return 0


def _cmd_schema_potential(args: argparse.Namespace) -> int:
    items = suggest_potentials(args.element, args.xc)
    if args.json:
        print_json({"element": args.element, "xc": args.xc, "potentials": items})
        return 0
    for pot in items:
        print(pot)
    return 0
