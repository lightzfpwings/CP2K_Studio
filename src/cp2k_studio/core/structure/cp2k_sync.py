"""CP2K AST -> StructureData extraction (cell, inline/external coordinates, kinds, constraints)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import numpy as np

from cp2k_studio.core.inp import Document

from .models import (
    PathLike,
    StructureData,
    _cell_from_abc_angles,
    _normalize_element,
    _parse_bool,
    _parse_floats,
    _parse_periodic,
    _unit_scale_to_angstrom,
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
                    from .formats import read_atomic_structure_file

                    struct = read_atomic_structure_file(candidate)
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
