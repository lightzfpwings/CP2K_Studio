"""CP2K AST <-> StructureData extraction and lossless document write-back."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set

import numpy as np
from cp2k_studio.core.inp import Document, KeyValueNode, SectionNode

from .models import (
    PathLike,
    StructureData,
    _DEFAULT_GTH_Q,
    _cell_from_abc_angles,
    _format_periodic,
    _normalize_element,
    _parse_bool,
    _parse_floats,
    _parse_periodic,
    _strip_unit_prefix,
    _unit_scale_to_angstrom,
    format_fixed_atoms_list,
    parse_fixed_atoms_list,
)

def extract_structure_from_document(
    doc: Optional[Document],
    *,
    base_dir: Optional[PathLike] = None,
) -> StructureData:
    """Parse `&CELL`, `&COORD` (or `&TOPOLOGY/COORD_FILE_NAME`), `&KIND`, and `&FIXED_ATOMS`."""
    if doc is None:
        return StructureData(source_note="Empty")

    fixed_indices: Set[int] = set()
    motion = doc.find_section("MOTION")
    if motion is not None:
        constraint = motion.find_section("CONSTRAINT")
        if constraint is not None:
            for fa in constraint.iter_sections("FIXED_ATOMS"):
                for kv in fa.iter_keywords("LIST"):
                    fixed_indices.update(parse_fixed_atoms_list(kv.value.split()))

    force_eval = doc.find_section("FORCE_EVAL")
    if force_eval is None:
        return StructureData(fixed_indices=fixed_indices, source_note="No &FORCE_EVAL")
    subsys = force_eval.find_section("SUBSYS")
    if subsys is None:
        return StructureData(fixed_indices=fixed_indices, source_note="No &SUBSYS")

    # 1. Kind -> element map (+ optional MM/FORCEFIELD/CHARGE per kind)
    kind_map: Dict[str, str] = {}
    kind_charges: Dict[str, float] = {}
    for ksec in subsys.iter_sections("KIND"):
        if not ksec.param:
            continue
        kname = ksec.param.strip().upper()
        el_val = ksec.get_value("ELEMENT")
        kind_map[kname] = el_val.strip() if el_val else re.sub(r"[^A-Za-z].*$", "", ksec.param.strip())

    mm_sec = force_eval.find_section("MM")
    ff_sec = mm_sec.find_section("FORCEFIELD") if mm_sec is not None else None
    if ff_sec is not None:
        for chg_sec in ff_sec.iter_sections("CHARGE"):
            atom_k = (chg_sec.get_value("ATOM") or "").strip().upper()
            q_raw = chg_sec.get_value("CHARGE")
            if atom_k and q_raw:
                parsed_q = _parse_floats(q_raw, 1)
                if parsed_q:
                    kind_charges[atom_k] = parsed_q[0]

    # 2. Cell parsing
    cell: Optional[np.ndarray] = None
    pbc: Tuple[bool, bool, bool] = (False, False, False)
    cell_sec = subsys.find_section("CELL")
    if cell_sec is not None:
        pbc = _parse_periodic(cell_sec.get_value("PERIODIC"))
        va_raw = cell_sec.get_value("A")
        vb_raw = cell_sec.get_value("B")
        vc_raw = cell_sec.get_value("C")
        if va_raw and vb_raw and vc_raw:
            va = _parse_floats(va_raw, 3)
            vb = _parse_floats(vb_raw, 3)
            vc = _parse_floats(vc_raw, 3)
            if va and vb and vc:
                cell = np.array([va, vb, vc], dtype=float)
        if cell is None:
            abc_raw = cell_sec.get_value("ABC")
            if abc_raw:
                abc = _parse_floats(abc_raw, 3)
                if abc:
                    ang_raw = cell_sec.get_value("ALPHA_BETA_GAMMA")
                    angles = [90.0, 90.0, 90.0]
                    if ang_raw:
                        parsed_ang = _parse_floats(ang_raw, 3)
                        if parsed_ang:
                            angles = parsed_ang
                    cell = _cell_from_abc_angles(abc, angles)

    # 3. Inline &COORD
    coord_sec = subsys.find_section("COORD")
    symbols: List[str] = []
    kinds: List[str] = []
    coords: List[List[float]] = []

    if coord_sec is not None:
        scaled = _parse_bool(coord_sec.get_value("SCALED"), default=False)
        unit_scale = _unit_scale_to_angstrom(coord_sec.get_value("UNIT"))
        for kv in coord_sec.iter_keywords():
            if kv.canonical_key in ("UNIT", "SCALED", "DEFAULT_KEYWORD"):
                continue
            tokens = kv.value.replace("D", "E").replace("d", "e").split()
            if len(tokens) < 3:
                continue
            try:
                xyz = [float(tokens[0]), float(tokens[1]), float(tokens[2])]
            except ValueError:
                continue
            raw_kind = (kv.raw_key or kv.key).strip()
            kinds.append(raw_kind)
            symbols.append(_normalize_element(raw_kind, kind_map))
            coords.append(xyz)

        if coords:
            pos = np.array(coords, dtype=float)
            if scaled and cell is not None:
                pos = pos @ cell
            elif not scaled:
                pos = pos * unit_scale
            charges_list: List[Optional[float]] = (
                [kind_charges.get(k.upper()) for k in kinds] if kind_charges else []
            )
            return StructureData(
                symbols=symbols,
                kinds=kinds,
                positions=pos,
                cell=cell,
                pbc=pbc if cell is not None else (False, False, False),
                fixed_indices={i for i in fixed_indices if 0 <= i < len(symbols)},
                charges=charges_list,
                source_note="Inline &COORD",
            )

    # 4. External &TOPOLOGY/COORD_FILE_NAME fallback
    topo_sec = subsys.find_section("TOPOLOGY")
    if topo_sec is not None:
        coord_file = topo_sec.get_value("COORD_FILE_NAME")
        if coord_file:
            clean_name = coord_file.strip().strip('"').strip("'")
            candidate = Path(clean_name)
            if not candidate.is_absolute() and base_dir is not None:
                candidate = Path(base_dir) / candidate
            if candidate.is_file():
                try:
                    from .parsers import import_structure_file

                    struct = import_structure_file(candidate)
                    if cell is not None:
                        struct.cell = cell
                        struct.pbc = pbc
                    struct.fixed_indices = {i for i in fixed_indices if 0 <= i < struct.natoms}
                    struct.source_note = f"External: {candidate.name}"
                    return struct
                except Exception:
                    pass

    return StructureData(
        cell=cell,
        pbc=pbc if cell is not None else (False, False, False),
        fixed_indices=fixed_indices,
        source_note="No coordinates",
    )

def _ensure_section(parent, name: str, param: Optional[str] = None, *, preserved: bool = False) -> SectionNode:
    existing = parent.find_section(name, param)
    if existing is not None:
        return existing
    sec = SectionNode(name=name.upper(), param=param, raw_name=name.upper(), preserved=preserved)
    parent.children.append(sec)
    return sec


def _ensure_subsys_before_dft(force_eval: SectionNode) -> None:
    """Keep `&SUBSYS` (`&CELL`/`&COORD`/`&KIND`) positioned above `&DFT` (Multiwfn layout)."""
    subsys_idx = next(
        (i for i, ch in enumerate(force_eval.children) if isinstance(ch, SectionNode) and ch.canonical_name == "SUBSYS"),
        None,
    )
    dft_idx = next(
        (i for i, ch in enumerate(force_eval.children) if isinstance(ch, SectionNode) and ch.canonical_name == "DFT"),
        None,
    )
    if subsys_idx is not None and dft_idx is not None and subsys_idx > dft_idx:
        subsys_node = force_eval.children.pop(subsys_idx)
        force_eval.children.insert(dft_idx, subsys_node)


def apply_structure_to_document(doc: Document, structure: StructureData) -> None:
    """Write StructureData into `&FORCE_EVAL/&SUBSYS` (`&CELL` 3x3 matrix, `&COORD`, `&KIND`) above `&DFT`."""
    force_eval = _ensure_section(doc, "FORCE_EVAL")
    if force_eval.get_value("METHOD") is None:
        force_eval.children.insert(0, KeyValueNode(key="METHOD", raw_key="METHOD", value="Quickstep"))
    subsys = _ensure_section(force_eval, "SUBSYS")
    _ensure_subsys_before_dft(force_eval)

    # Replace or insert &CELL
    if structure.has_cell and structure.cell is not None:
        cell_sec = _ensure_section(subsys, "CELL", preserved=True)
        cell_sec.preserved = True
        cell_sec.children = [
            KeyValueNode(
                key="A",
                raw_key="A",
                value=f"{structure.cell[0,0]:14.8f} {structure.cell[0,1]:14.8f} {structure.cell[0,2]:14.8f}",
                raw_body=f"      A  {structure.cell[0,0]:14.8f} {structure.cell[0,1]:14.8f} {structure.cell[0,2]:14.8f}",
            ),
            KeyValueNode(
                key="B",
                raw_key="B",
                value=f"{structure.cell[1,0]:14.8f} {structure.cell[1,1]:14.8f} {structure.cell[1,2]:14.8f}",
                raw_body=f"      B  {structure.cell[1,0]:14.8f} {structure.cell[1,1]:14.8f} {structure.cell[1,2]:14.8f}",
            ),
            KeyValueNode(
                key="C",
                raw_key="C",
                value=f"{structure.cell[2,0]:14.8f} {structure.cell[2,1]:14.8f} {structure.cell[2,2]:14.8f}",
                raw_body=f"      C  {structure.cell[2,0]:14.8f} {structure.cell[2,1]:14.8f} {structure.cell[2,2]:14.8f}",
            ),
            KeyValueNode(
                key="PERIODIC",
                raw_key="PERIODIC",
                value=_format_periodic(structure.pbc),
                raw_body=f"      PERIODIC {_format_periodic(structure.pbc)}",
            ),
        ]
        # Keep existing &DFT/&POISSON/PERIODIC consistent if already present
        dft_sec = force_eval.find_section("DFT")
        poisson_sec = dft_sec.find_section("POISSON") if dft_sec is not None else None
        if poisson_sec is not None:
            per_str = _format_periodic(structure.pbc)
            existing_per = next((kv for kv in poisson_sec.iter_keywords("PERIODIC")), None)
            if existing_per is not None:
                existing_per.value = per_str
                existing_per.raw_body = None
    else:
        # Remove stale &CELL from any previous template when importing a non-periodic structure without a cell
        subsys.children = [
            child
            for child in subsys.children
            if not (isinstance(child, SectionNode) and child.canonical_name == "CELL")
        ]

    # Replace or insert &COORD
    coord_sec = _ensure_section(subsys, "COORD", preserved=True)
    coord_sec.preserved = True
    coord_nodes: List[KeyValueNode] = []
    for sym, kind, xyz in zip(structure.symbols, structure.kinds or structure.symbols, structure.positions):
        label = kind or sym
        val_str = f"{xyz[0]:14.8f} {xyz[1]:14.8f} {xyz[2]:14.8f}"
        coord_nodes.append(
            KeyValueNode(
                key=label.upper(),
                raw_key=label,
                value=val_str,
                raw_body=f"      {label:<4s} {val_str}",
            )
        )
    coord_sec.children = coord_nodes

    # Ensure every species has a &KIND block (keep existing user basis/potential intact)
    existing_kinds = {
        (k.param or "").strip().upper() for k in subsys.iter_sections("KIND") if k.param
    }
    seen_labels: List[Tuple[str, str]] = []
    for sym, kind in zip(structure.symbols, structure.kinds or structure.symbols):
        lbl = kind or sym
        if lbl.upper() not in {x[0].upper() for x in seen_labels}:
            seen_labels.append((lbl, sym))

    for lbl, sym in seen_labels:
        if lbl.upper() in existing_kinds:
            continue
        q = _DEFAULT_GTH_Q.get(sym)
        basis = f"DZVP-MOLOPT-SR-GTH-q{q}" if q is not None else "DZVP-MOLOPT-SR-GTH"
        pot = f"GTH-PBE-q{q}" if q is not None else "GTH-PBE"
        ksec = SectionNode(
            name="KIND",
            param=lbl,
            raw_name="KIND",
            children=[
                KeyValueNode(key="BASIS_SET", raw_key="BASIS_SET", value=basis),
                KeyValueNode(key="POTENTIAL", raw_key="POTENTIAL", value=pot),
            ],
        )
        subsys.children.append(ksec)


def update_coordinates_in_document(
    doc: Document,
    structure: StructureData,
    new_positions: np.ndarray,
) -> bool:
    """Losslessly update atomic coordinates in `&FORCE_EVAL/&SUBSYS/&COORD` from Angstrom positions.

    Honors existing `SCALED TRUE` (fractional coordinates) and `UNIT` scaling when present,
    preserving original kind labels, indentation, and all other CP2K sections untouched.
    """
    pos = np.asarray(new_positions, dtype=float)
    if pos.ndim != 2 or pos.shape != (structure.natoms, 3) or structure.natoms == 0:
        return False

    force_eval = _ensure_section(doc, "FORCE_EVAL")
    subsys = _ensure_section(force_eval, "SUBSYS")
    coord_sec = subsys.find_section("COORD")

    if coord_sec is not None:
        scaled = _parse_bool(coord_sec.get_value("SCALED"), default=False)
        unit_scale = _unit_scale_to_angstrom(coord_sec.get_value("UNIT"))
        if scaled and structure.has_cell and structure.cell is not None:
            try:
                out_coords = pos @ np.linalg.inv(structure.cell)
            except np.linalg.LinAlgError:
                return False
        else:
            out_coords = pos / max(unit_scale, 1e-12)

        coord_kvs: List[KeyValueNode] = []
        for kv in coord_sec.iter_keywords():
            if kv.canonical_key in ("UNIT", "SCALED", "DEFAULT_KEYWORD"):
                continue
            tokens = kv.value.replace("D", "E").replace("d", "e").split()
            if len(tokens) < 3:
                continue
            try:
                float(tokens[0])
                float(tokens[1])
                float(tokens[2])
            except ValueError:
                continue
            coord_kvs.append(kv)

        if len(coord_kvs) == structure.natoms:
            coord_sec.preserved = True
            for kv, xyz in zip(coord_kvs, out_coords):
                raw_tokens = kv.value.split()
                extra = raw_tokens[3:] if len(raw_tokens) > 3 else []
                coord_str = f"{xyz[0]:14.8f} {xyz[1]:14.8f} {xyz[2]:14.8f}"
                val_str = f"{coord_str} {' '.join(extra)}" if extra else coord_str
                label = (kv.raw_key or kv.key).strip()
                indent = "      "
                if kv.raw_body:
                    m = re.match(r"^(\s*)", kv.raw_body)
                    if m:
                        indent = m.group(1)
                kv.value = val_str
                kv.raw_body = f"{indent}{label:<4s} {val_str}"
            return True

    # Fallback when coordinates came from an external file or &COORD count diverged
    coord_sec = _ensure_section(subsys, "COORD", preserved=True)
    coord_sec.preserved = True
    coord_nodes: List[KeyValueNode] = []
    for sym, kind, xyz in zip(structure.symbols, structure.kinds or structure.symbols, pos):
        label = kind or sym
        val_str = f"{xyz[0]:14.8f} {xyz[1]:14.8f} {xyz[2]:14.8f}"
        coord_nodes.append(
            KeyValueNode(
                key=label.upper(),
                raw_key=label,
                value=val_str,
                raw_body=f"      {label:<4s} {val_str}",
            )
        )
    coord_sec.children = coord_nodes
    return True

def apply_fixed_atoms_to_document(
    doc: Document,
    indices_0based: Sequence[int],
    *,
    components: str = "XYZ",
) -> None:
    """Update or clear `&MOTION/&CONSTRAINT/&FIXED_ATOMS` from 0-based atom indices."""
    list_str = format_fixed_atoms_list(indices_0based)
    motion = doc.find_section("MOTION")
    if not list_str:
        if motion is None:
            return
        constraint = motion.find_section("CONSTRAINT")
        if constraint is None:
            return
        constraint.children = [
            c for c in constraint.children if not (isinstance(c, SectionNode) and c.canonical_name == "FIXED_ATOMS")
        ]
        return

    motion = _ensure_section(doc, "MOTION")
    constraint = _ensure_section(motion, "CONSTRAINT")
    fixed_sec = _ensure_section(constraint, "FIXED_ATOMS")
    fixed_sec.children = [
        KeyValueNode(key="COMPONENTS_TO_FIX", raw_key="COMPONENTS_TO_FIX", value=components.upper()),
        KeyValueNode(key="LIST", raw_key="LIST", value=list_str),
    ]
