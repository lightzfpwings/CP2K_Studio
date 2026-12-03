"""Pure-Python parsers for non-ASE / specialized structure text formats (GJF, MOL2, ORCA)."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import List, Optional, Set, Tuple

import numpy as np

from .elements import get_ase_element_tables
from .models import StructureData, _cell_from_abc_angles


@lru_cache(maxsize=512)
def symbol_from_token(token: str) -> Optional[str]:
    clean = re.sub(r"\(.*\)$", "", token.strip())
    if not clean:
        return None
    tables = get_ase_element_tables()
    if clean.isdigit():
        try:
            from ase.data import chemical_symbols

            z = int(clean)
            if 1 <= z < len(chemical_symbols):
                return chemical_symbols[z]
        except Exception:
            return None
    el_raw = re.sub(r"[^A-Za-z].*$", "", clean)
    if not el_raw:
        return None
    sym = el_raw[0].upper() + el_raw[1:].lower()
    if tables is not None:
        atomic_numbers = tables[0]
        if sym in atomic_numbers:
            return sym
        if len(sym) > 1 and sym[0] in atomic_numbers:
            return sym[0]
    return sym


def parse_gaussian_gjf_file(path: Path) -> StructureData:
    """Robust parser for Gaussian `.gjf`/`.com` inputs (supports freeze flags, atomic numbers, Tv)."""
    lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    idx = 0
    n = len(lines)
    saw_route = False
    while idx < n:
        s = lines[idx].strip()
        if s.startswith("#"):
            saw_route = True
        elif saw_route and not s:
            idx += 1
            break
        idx += 1
    while idx < n and not lines[idx].strip():
        idx += 1
    while idx < n and lines[idx].strip():
        idx += 1
    while idx < n and not lines[idx].strip():
        idx += 1
    if idx < n:
        cm_tokens = lines[idx].strip().split()
        if len(cm_tokens) >= 2:
            try:
                int(cm_tokens[0])
                int(cm_tokens[1])
                idx += 1
            except ValueError:
                pass

    symbols: List[str] = []
    positions: List[List[float]] = []
    fixed_indices: Set[int] = set()
    tv_vectors: List[List[float]] = []

    while idx < n:
        s = lines[idx].strip()
        idx += 1
        if not s:
            if symbols:
                break
            continue
        tokens = s.replace("D", "E").replace("d", "e").split()
        if len(tokens) < 4:
            if symbols:
                break
            continue
        head = tokens[0].strip()
        if head.upper() == "TV":
            try:
                tv_vectors.append([float(tokens[1]), float(tokens[2]), float(tokens[3])])
                continue
            except ValueError:
                pass
        sym = symbol_from_token(head)
        if sym is None:
            if symbols:
                break
            continue
        xyz: Optional[List[float]] = None
        is_fixed = False
        if len(tokens) >= 5:
            try:
                flag = int(tokens[1])
                xyz = [float(tokens[2]), float(tokens[3]), float(tokens[4])]
                is_fixed = flag < 0
            except ValueError:
                xyz = None
        if xyz is None:
            try:
                xyz = [float(tokens[1]), float(tokens[2]), float(tokens[3])]
            except ValueError:
                if symbols:
                    break
                continue
        if is_fixed:
            fixed_indices.add(len(symbols))
        symbols.append(sym)
        positions.append(xyz)

    if not symbols:
        raise ValueError(f"Could not parse atomic coordinates from Gaussian file: {path.name}")

    cell: Optional[np.ndarray] = None
    pbc: Tuple[bool, bool, bool] = (False, False, False)
    if len(tv_vectors) == 3:
        cell = np.array(tv_vectors, dtype=float)
        pbc = (True, True, True)
    return StructureData(
        symbols=symbols,
        kinds=list(symbols),
        positions=np.array(positions, dtype=float),
        cell=cell,
        pbc=pbc,
        fixed_indices=fixed_indices,
        source_note=f"Imported: {path.name}",
    )


def parse_mol2_file(path: Path) -> StructureData:
    """Parse Sybyl TRIPOS `.mol2` structure files (including optional `@<TRIPOS>CRYSIN` cell)."""
    lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    section = ""
    symbols: List[str] = []
    positions: List[List[float]] = []
    charges: List[Optional[float]] = []
    cell: Optional[np.ndarray] = None
    pbc: Tuple[bool, bool, bool] = (False, False, False)

    for raw in lines:
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("@<TRIPOS>"):
            section = s.upper()
            continue
        if section == "@<TRIPOS>ATOM":
            tokens = s.split()
            if len(tokens) < 6:
                continue
            try:
                x, y, z = float(tokens[2]), float(tokens[3]), float(tokens[4])
            except ValueError:
                continue
            atom_type = tokens[5].split(".", 1)[0]
            sym = symbol_from_token(atom_type) or symbol_from_token(tokens[1]) or "X"
            symbols.append(sym)
            positions.append([x, y, z])
            q_val: Optional[float] = None
            if len(tokens) >= 9:
                try:
                    q_val = float(tokens[8])
                except ValueError:
                    q_val = None
            charges.append(q_val)
        elif section == "@<TRIPOS>CRYSIN":
            tokens = s.split()
            if len(tokens) >= 6:
                try:
                    abc = [float(tokens[0]), float(tokens[1]), float(tokens[2])]
                    ang = [float(tokens[3]), float(tokens[4]), float(tokens[5])]
                    if min(abc) > 1e-4:
                        cell = _cell_from_abc_angles(abc, ang)
                        pbc = (True, True, True)
                except ValueError:
                    pass

    if not symbols:
        raise ValueError(f"No atoms found in MOL2 file: {path.name}")
    has_nonzero_q = any(q is not None and abs(q) > 1e-12 for q in charges)
    return StructureData(
        symbols=symbols,
        kinds=list(symbols),
        positions=np.array(positions, dtype=float),
        cell=cell,
        pbc=pbc,
        charges=charges if has_nonzero_q else [],
        source_note=f"Imported: {path.name}",
    )


def parse_orca_input_file(path: Path) -> StructureData:
    """Parse Cartesian `* xyz <charge> <mult> ... *` block from an ORCA input file."""
    lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    in_xyz = False
    symbols: List[str] = []
    positions: List[List[float]] = []
    for raw in lines:
        s = raw.strip()
        if not in_xyz:
            if re.match(r"^\*\s*xyz\b", s, re.IGNORECASE):
                in_xyz = True
            continue
        if s.startswith("*"):
            break
        if not s or s.startswith("#"):
            continue
        tokens = s.split()
        if len(tokens) < 4:
            continue
        sym = symbol_from_token(tokens[0])
        if sym is None:
            continue
        try:
            positions.append([float(tokens[1]), float(tokens[2]), float(tokens[3])])
            symbols.append(sym)
        except ValueError:
            continue
    if not symbols:
        raise ValueError(f"No `* xyz` coordinates found in file: {path.name}")
    return StructureData(
        symbols=symbols,
        kinds=list(symbols),
        positions=np.array(positions, dtype=float),
        cell=None,
        pbc=(False, False, False),
        source_note=f"Imported: {path.name}",
    )
