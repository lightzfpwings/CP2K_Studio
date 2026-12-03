"""Atomic structure I/O, measurements, fixed atoms, and language/color pack CLI commands."""

from __future__ import annotations

import argparse
from pathlib import Path

from cp2k_studio.core.color_packs import get_color_pack_manager
from cp2k_studio.core.document import CP2KEngine, DocumentController
from cp2k_studio.core.i18n import get_language_manager
from cp2k_studio.core.io import export_structure_file
from cp2k_studio.core.structure import (
    apply_centered_cubic_cell,
    compute_periodic_bonds,
    format_fixed_atoms_list,
    is_cp2k_input_file,
    is_structure_missing_periodicity,
    measure_angle,
    measure_dihedral,
    measure_distance,
)
from cp2k_studio.core.templates import build_template_document_text

from .common import (
    load_structure_any,
    parse_atom_index_spec,
    parse_ordered_atom_indices,
    print_json,
    read_text_input,
    write_text_output,
)


def register_structure_and_pack_commands(subparsers: argparse._SubParsersAction) -> None:
    """Register `structure` and `packs` command groups."""
    p_st = subparsers.add_parser("structure", help="Inspect, convert, measure, or constrain atomic structures.")
    st_sub = p_st.add_subparsers(dest="structure_action", required=True)

    si = st_sub.add_parser("info", help="Show formula, species, cell parameters, bonds, and fixed atoms.")
    si.add_argument("file", help="Structure or CP2K .inp/Molden/Cube file.")
    si.add_argument("--json", action="store_true", help="Emit JSON output.")
    si.set_defaults(handler=_cmd_structure_info)

    sc = st_sub.add_parser("convert", help="Convert structures across XYZ/CIF/POSCAR/PDB/GJF/MOL2/CP2K .inp.")
    sc.add_argument("input", help="Source structure or CP2K .inp file.")
    sc.add_argument("output", help="Destination structure or CP2K .inp file.")
    sc.add_argument(
        "--cubic-cell",
        nargs="?",
        const=5.0,
        type=float,
        default=None,
        help="Wrap non-periodic structure into a centered cubic cell (optional padding Å, default 5.0).",
    )
    sc.add_argument(
        "--template",
        default="energy",
        help="CP2K template mode when converting to a .inp file (default: energy).",
    )
    sc.set_defaults(handler=_cmd_structure_convert)

    sf = st_sub.add_parser("fix", help="Edit &MOTION/&CONSTRAINT/&FIXED_ATOMS in a CP2K .inp file.")
    sf.add_argument("file", help="CP2K .inp file path (or '-' for stdin).")
    sf.add_argument("--atoms", default=None, help="1-based indices/ranges to fix (e.g. 1,2,5..8).")
    sf.add_argument("--unfix", default=None, help="1-based indices/ranges to unfix.")
    sf.add_argument("--clear", action="store_true", help="Clear all fixed atom constraints.")
    sf.add_argument("--components", default=None, help="Components to fix (X, Y, Z, XY, XZ, YZ, XYZ).")
    sf.add_argument("-i", "--in-place", action="store_true", help="Overwrite input file in place.")
    sf.add_argument("-o", "--output", default=None, help="Write updated input to file.")
    sf.set_defaults(handler=_cmd_structure_fix)

    sm = st_sub.add_parser("measure", help="Measure distance (2 atoms), angle (3), or dihedral (4).")
    sm.add_argument("file", help="Structure or CP2K .inp file.")
    sm.add_argument("--atoms", required=True, help="2, 3, or 4 1-based atom indices (e.g. 1,2 or 1,2,3).")
    sm.add_argument("--json", action="store_true", help="Emit JSON output.")
    sm.set_defaults(handler=_cmd_structure_measure)

    p_pk = subparsers.add_parser("packs", help="Manage external language packs and atom color packs.")
    pk_sub = p_pk.add_subparsers(dest="packs_action", required=True)

    pl = pk_sub.add_parser("list", help="List available language packs and/or atom color packs.")
    pl.add_argument("--kind", choices=("all", "lang", "color"), default="all", help="Pack category.")
    pl.add_argument("--json", action="store_true", help="Emit JSON output.")
    pl.set_defaults(handler=_cmd_packs_list)

    pi = pk_sub.add_parser("install", help="Validate and install an external language or color pack JSON.")
    pi.add_argument("file", help="Path to external pack .json file.")
    pi.add_argument("--kind", choices=("lang", "color"), required=True, help="Pack category.")
    pi.add_argument("--json", action="store_true", help="Emit JSON output.")
    pi.set_defaults(handler=_cmd_packs_install)

    pe = pk_sub.add_parser("export-template", help="Export a starter JSON template for custom packs.")
    pe.add_argument("destination", help="Output .json path.")
    pe.add_argument("--kind", choices=("lang", "color"), required=True, help="Pack category.")
    pe.set_defaults(handler=_cmd_packs_export_template)


def _cmd_structure_info(args: argparse.Namespace) -> int:
    struct, kind = load_structure_any(args.file)
    pbc_bonds = compute_periodic_bonds(struct)
    cell_info = struct.cell_lengths_angles()
    payload = {
        "file": str(Path(args.file).resolve()),
        "kind": kind,
        "formula": struct.formula,
        "natoms": struct.natoms,
        "species": struct.species_counts(),
        "bonds_count": len(pbc_bonds),
        "has_cell": struct.has_cell,
        "pbc": list(struct.pbc),
        "fixed_atoms": format_fixed_atoms_list(struct.fixed_indices),
        "fixed_count": len(struct.fixed_indices),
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
    }
    if args.json:
        print_json(payload)
        return 0

    print(f"Formula:   {struct.formula} ({struct.natoms} atoms, {len(pbc_bonds)} bonds)")
    print(f"Species:   {', '.join(f'{k}:{v}' for k, v in struct.species_counts().items())}")
    print(f"PBC:       {''.join(ax for ax, fl in zip('XYZ', struct.pbc) if fl) or 'NONE'}")
    if cell_info:
        a, b, c, al, be, ga, vol = cell_info
        print(f"Cell:      a={a:.3f} b={b:.3f} c={c:.3f} Å | α={al:.1f}° β={be:.1f}° γ={ga:.1f}° | V={vol:.2f} Å³")
    if struct.fixed_indices:
        print(f"Fixed:     {payload['fixed_atoms']} ({len(struct.fixed_indices)} atoms)")
    return 0


def _cmd_structure_convert(args: argparse.Namespace) -> int:
    struct, _ = load_structure_any(args.input)
    if args.cubic_cell is not None and is_structure_missing_periodicity(struct):
        struct = apply_centered_cubic_cell(struct, padding=float(args.cubic_cell))
    dest = Path(args.output)
    if is_cp2k_input_file(dest):
        rendered = build_template_document_text(
            args.template,
            current_structure=struct,
            preserve_structure=True,
            project_name=dest.stem,
        )
        write_text_output(rendered, output=str(dest))
    else:
        dest.parent.mkdir(parents=True, exist_ok=True)
        export_structure_file(struct, dest)
    print(f"Converted {struct.formula} ({struct.natoms} atoms) -> {dest}")
    return 0


def _cmd_structure_fix(args: argparse.Namespace) -> int:
    text, src_path = read_text_input(args.file)
    ctrl = DocumentController(CP2KEngine(), preserve_comments=True, use_abbreviations=False)
    ctrl.new_document(text, file_path=src_path)
    comp = args.components.strip().upper() if args.components else None

    if args.clear:
        ctrl.set_fixed_atoms([], components=comp or "XYZ")
    elif args.atoms and args.unfix:
        raise ValueError("Specify only one of --atoms, --unfix, or --clear.")
    elif args.atoms:
        ctrl.add_fixed_atoms(parse_atom_index_spec(args.atoms), components=comp)
    elif args.unfix:
        ctrl.remove_fixed_atoms(parse_atom_index_spec(args.unfix), components=comp)
    else:
        raise ValueError("Specify --atoms, --unfix, or --clear.")

    write_text_output(ctrl.state.text, output=args.output, in_place=args.in_place, source_path=src_path)
    return 0


def _cmd_structure_measure(args: argparse.Namespace) -> int:
    struct, _ = load_structure_any(args.file)
    indices = parse_ordered_atom_indices(args.atoms)
    if len(indices) not in (2, 3, 4):
        raise ValueError(f"Expected 2, 3, or 4 atom indices for measurement, got {len(indices)}.")
    for idx in indices:
        if idx >= struct.natoms:
            raise ValueError(f"Atom index {idx + 1} exceeds atom count ({struct.natoms}).")

    labels = [f"{struct.symbols[i]}{i + 1}" for i in indices]
    if len(indices) == 2:
        kind, value, unit = "distance", measure_distance(struct.positions, indices[0], indices[1]), "Å"
    elif len(indices) == 3:
        kind, value, unit = "angle", measure_angle(struct.positions, indices[0], indices[1], indices[2]), "deg"
    else:
        kind = "dihedral"
        value = measure_dihedral(struct.positions, indices[0], indices[1], indices[2], indices[3])
        unit = "deg"

    payload = {
        "kind": kind,
        "atoms_1based": [i + 1 for i in indices],
        "labels": labels,
        "value": round(value, 6),
        "unit": unit,
    }
    if args.json:
        print_json(payload)
    else:
        print(f"{kind.capitalize()} ({' - '.join(labels)}): {value:.4f} {unit}")
    return 0


def _cmd_packs_list(args: argparse.Namespace) -> int:
    lang_mgr = get_language_manager()
    color_mgr = get_color_pack_manager()
    data = {}
    if args.kind in ("all", "lang"):
        data["language_packs"] = [
            {
                "code": p.code,
                "name": p.name,
                "english_name": p.english_name,
                "builtin": p.builtin,
                "active": p.code == lang_mgr.current_code,
            }
            for p in lang_mgr.list_packs()
        ]
    if args.kind in ("all", "color"):
        data["color_packs"] = [
            {
                "id": p.pack_id,
                "name": p.name,
                "builtin": p.builtin,
                "active": p.pack_id == color_mgr.current_id,
            }
            for p in color_mgr.list_packs()
        ]
    if args.json:
        print_json(data)
        return 0
    if "language_packs" in data:
        print("Language Packs:")
        for p in data["language_packs"]:
            act = " *" if p["active"] else ""
            print(f"  {p['code']:<10} {p['name']} ({p['english_name']}){act}")
    if "color_packs" in data:
        print("Color Packs:")
        for p in data["color_packs"]:
            act = " *" if p["active"] else ""
            print(f"  {p['id']:<18} {p['name']}{act}")
    return 0


def _cmd_packs_install(args: argparse.Namespace) -> int:
    if args.kind == "lang":
        pack = get_language_manager().install_pack_file(args.file, activate=True)
        payload = {"kind": "lang", "code": pack.code, "name": pack.name, "source": str(pack.source_path)}
    else:
        pack = get_color_pack_manager().install_pack_file(args.file, activate=True)
        payload = {"kind": "color", "id": pack.pack_id, "name": pack.name, "source": str(pack.source_path)}
    if args.json:
        print_json(payload)
    else:
        print(f"Installed {args.kind} pack: {payload.get('code') or payload.get('id')} ({payload['name']})")
    return 0


def _cmd_packs_export_template(args: argparse.Namespace) -> int:
    if args.kind == "lang":
        dest = get_language_manager().export_template(args.destination)
    else:
        dest = get_color_pack_manager().export_template(args.destination)
    print(f"Exported {args.kind} pack template -> {dest}")
    return 0
