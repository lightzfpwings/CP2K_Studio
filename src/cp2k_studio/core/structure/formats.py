"""Molecular and crystal structure file readers/writers (XYZ, CIF, POSCAR, PDB, GJF, MOL2, ORCA)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, Optional

import numpy as np

from .models import PathLike, StructureData
from .text_formats import parse_gaussian_gjf_file, parse_mol2_file, parse_orca_input_file

_CP2K_SECTION_RE = re.compile(
    r"^\s*(?:&(?:GLOBAL|FORCE_EVAL|SUBSYS|COORD|CELL|DFT|MOTION|GEO_OPT|CELL_OPT|MD|SCF|XC|MGRID|QS|KIND|END)\b|@(?:SET|INCLUDE|IF)\b)",
    re.IGNORECASE | re.MULTILINE,
)

_ASE_EXT_FORMAT_HINTS: Dict[str, str] = {
    ".cif": "cif",
    ".xyz": "xyz",
    ".extxyz": "extxyz",
    ".pdb": "proteindatabank",
    ".ent": "proteindatabank",
    ".gjf": "gaussian-in",
    ".com": "gaussian-in",
    ".sdf": "sdf",
    ".mol": "mol",
    ".vasp": "vasp",
    ".poscar": "vasp",
    ".contcar": "vasp",
    ".xsf": "xsf",
    ".axsf": "xsf",
    ".cube": "cube",
    ".cub": "cube",
    ".gro": "gromacs",
    ".g96": "gromos",
    ".gen": "gen",
    ".pwi": "espresso-in",
    ".pwo": "espresso-out",
    ".log": "gaussian-out",
    ".lmp": "lammps-data",
    ".lammps": "lammps-data",
    ".car": "dmol-car",
    ".arc": "dmol-arc",
    ".cell": "castep-cell",
    ".geom": "castep-geom",
    ".xv": "siesta-xv",
    ".traj": "traj",
}


def is_cp2k_input_file(path: PathLike) -> bool:
    """Detect whether a file is a CP2K input file via extension and lightweight content sniffing."""
    p = Path(path)
    ext = p.suffix.lower()
    try:
        raw_bytes = p.read_bytes()[:16384]
    except OSError:
        return ext in (".inp", ".inc", ".restart", ".cp2k")
    if b"\x00" in raw_bytes:
        return False
    text = raw_bytes.decode("utf-8", errors="replace")
    matches = _CP2K_SECTION_RE.findall(text)
    if ext in (".inp", ".inc", ".restart", ".cp2k"):
        if matches:
            return True
        if not text.strip():
            return True
        if re.search(r"^\s*\*\s*xyz\b", text, re.IGNORECASE | re.MULTILINE):
            return False
        if re.search(r"^\s*ATOMIC_POSITIONS\b", text, re.IGNORECASE | re.MULTILINE):
            return False
        return ext in (".inc", ".restart", ".cp2k")
    upper_hits = {m.strip().upper() for m in matches}
    return bool(
        ("&FORCE_EVAL" in upper_hits or "&GLOBAL" in upper_hits or "&SUBSYS" in upper_hits)
        and "&END" in upper_hits
    )


def is_structure_missing_periodicity(structure: StructureData) -> bool:
    """Return True if a non-empty structure carries no periodic unit cell information."""
    return structure.natoms > 0 and not structure.has_cell


def compute_non_periodic_cubic_cell_size(structure: StructureData, *, padding: float = 5.0) -> float:
    """Return `max(Xmax-Xmin, Ymax-Ymin, Zmax-Zmin) + padding` (Å) for an isolated molecule."""
    if structure.natoms == 0:
        return float(padding)
    pos = np.asarray(structure.positions, dtype=float)
    spans = pos.max(axis=0) - pos.min(axis=0)
    return float(max(float(spans[0]), float(spans[1]), float(spans[2]))) + float(padding)


def apply_centered_cubic_cell(structure: StructureData, *, padding: float = 5.0) -> StructureData:
    """Wrap a non-periodic molecule in a centered `L × L × L` cubic cell with `PERIODIC NONE`."""
    if structure.natoms == 0:
        return structure
    pos = np.asarray(structure.positions, dtype=float)
    box_len = compute_non_periodic_cubic_cell_size(structure, padding=padding)
    bbox_center = 0.5 * (pos.min(axis=0) + pos.max(axis=0))
    target_center = np.array([box_len * 0.5, box_len * 0.5, box_len * 0.5], dtype=float)
    centered_pos = pos - bbox_center + target_center
    return StructureData(
        symbols=list(structure.symbols),
        kinds=list(structure.kinds or structure.symbols),
        positions=centered_pos,
        cell=np.diag([box_len, box_len, box_len]).astype(float),
        pbc=(False, False, False),
        fixed_indices=set(structure.fixed_indices),
        charges=list(structure.charges),
        source_note=structure.source_note,
    )


def _is_dummy_pdb_unit_cell(cell: Optional[np.ndarray], natoms: int) -> bool:
    """Detect placeholder `CRYST1 1.000 1.000 1.000 90 90 90` boxes emitted by non-periodic PDB tools."""
    if cell is None or natoms <= 0 or cell.shape != (3, 3):
        return False
    norms = np.linalg.norm(cell, axis=1)
    if not np.allclose(norms, 1.0, atol=1e-3):
        return False
    dots = [
        abs(float(np.dot(cell[0], cell[1]))),
        abs(float(np.dot(cell[0], cell[2]))),
        abs(float(np.dot(cell[1], cell[2]))),
    ]
    return max(dots) < 1e-2


def read_atomic_structure_file(path: PathLike) -> StructureData:
    """Read an atomic structure file (XYZ, PDB, GJF/COM, CIF, SDF/MOL, MOL2, POSCAR, XSF, ORCA, ASE)."""
    from ase.io import read as ase_read

    p = Path(path).resolve()
    ext = p.suffix.lower()
    name_upper = p.name.upper()

    if ext == ".mol2":
        return parse_mol2_file(p)

    if ext in (".gjf", ".com"):
        try:
            atoms = ase_read(str(p), format="gaussian-in")
            if len(atoms) > 0:
                return StructureData.from_ase_atoms(atoms, source_note=f"Imported: {p.name}")
        except Exception:
            pass
        return parse_gaussian_gjf_file(p)

    fmt_hint = _ASE_EXT_FORMAT_HINTS.get(ext)
    if fmt_hint is None and (name_upper.startswith("POSCAR") or name_upper.startswith("CONTCAR")):
        fmt_hint = "vasp"

    atoms = None
    last_err: Optional[Exception] = None
    if fmt_hint is not None:
        try:
            atoms = ase_read(str(p), format=fmt_hint)
        except Exception as exc:
            last_err = exc
    if atoms is None:
        try:
            atoms = ase_read(str(p))
        except Exception as exc:
            last_err = exc

    if atoms is not None:
        struct = StructureData.from_ase_atoms(atoms, source_note=f"Imported: {p.name}")
        if ext in (".pdb", ".ent") and _is_dummy_pdb_unit_cell(struct.cell, struct.natoms):
            struct.cell = None
            struct.pbc = (False, False, False)
        return struct

    for fallback in (parse_orca_input_file, parse_gaussian_gjf_file):
        try:
            return fallback(p)
        except Exception:
            continue

    raise ValueError(f"Unsupported or unreadable structure file '{p.name}': {last_err}")


def export_structure_file(structure: StructureData, path: PathLike) -> Path:
    """Export the active structure via ASE."""
    from ase.io import write as ase_write

    p = Path(path).resolve()
    ase_write(str(p), structure.to_ase_atoms())
    return p
