"""Lossless StructureData / coordinate / fixed-atom write-back to CP2K AST."""

from __future__ import annotations

import re
from typing import List, Optional, Sequence, Tuple

import numpy as np

from cp2k_studio.core.inp import Document, KeyValueNode, SectionNode

from .elements import DEFAULT_GTH_Q
from .models import (
    StructureData,
    _format_periodic,
    _parse_bool,
    _unit_scale_to_angstrom,
    format_fixed_atoms_list,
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

    if structure.has_cell and structure.cell is not None:
        cell_sec = _ensure_section(subsys, "CELL", preserved=True)
        cell_sec.preserved = True
        per_str = _format_periodic(structure.pbc)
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
                value=per_str,
                raw_body=f"      PERIODIC {per_str}",
            ),
        ]
        dft_sec = force_eval.find_section("DFT")
        poisson_sec = dft_sec.find_section("POISSON") if dft_sec is not None else None
        if poisson_sec is not None:
            existing_per = next((kv for kv in poisson_sec.iter_keywords("PERIODIC")), None)
            if existing_per is not None:
                existing_per.value = per_str
                existing_per.raw_body = None
    else:
        subsys.children = [
            child
            for child in subsys.children
            if not (isinstance(child, SectionNode) and child.canonical_name == "CELL")
        ]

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
        q = DEFAULT_GTH_Q.get(sym)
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
    """Losslessly update atomic coordinates in `&FORCE_EVAL/&SUBSYS/&COORD` from Angstrom positions."""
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
