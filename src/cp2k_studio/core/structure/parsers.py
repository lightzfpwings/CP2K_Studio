"""Universal molecular/crystal file parsers (XYZ, CIF, POSCAR, PDB, GJF, MOL2, ORCA, CP2K)."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from .cp2k_sync import extract_structure_from_document
from .models import BOHR_TO_ANGSTROM, PathLike, StructureData, _cell_from_abc_angles, _get_ase_element_tables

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
        # Distinguish non-CP2K .inp files (e.g. ORCA `* xyz` or QE `ATOMIC_POSITIONS`)
        if re.search(r"^\s*\*\s*xyz\b", text, re.IGNORECASE | re.MULTILINE):
            return False
        if re.search(r"^\s*ATOMIC_POSITIONS\b", text, re.IGNORECASE | re.MULTILINE):
            return False
        return ext in (".inc", ".restart", ".cp2k")
    # Unknown/generic extensions (.txt, etc.): require strong CP2K markers including &END
    upper_hits = {m.strip().upper() for m in matches}
    return bool(
        ("&FORCE_EVAL" in upper_hits or "&GLOBAL" in upper_hits or "&SUBSYS" in upper_hits)
        and "&END" in upper_hits
    )


def detect_input_file_kind(path: PathLike) -> str:
    """Classify an input file as `'molden'`, `'cube'`, `'cp2k'`, or `'structure'`."""
    from cp2k_studio.core.volumetric import is_cube_file, is_molden_file

    if is_molden_file(path):
        return "molden"
    if is_cube_file(path):
        return "cube"
    return "cp2k" if is_cp2k_input_file(path) else "structure"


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
    """Wrap a non-periodic molecule in a centered `L × L × L` cubic cell with `PERIODIC NONE`.

    `L = max(Xmax - Xmin, Ymax - Ymin, Zmax - Zmin) + padding`, and the molecule's bounding-box
    center is translated to `(L/2, L/2, L/2)` so all atoms sit symmetrically inside the box.
    """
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
    dots = [abs(float(np.dot(cell[0], cell[1]))), abs(float(np.dot(cell[0], cell[2]))), abs(float(np.dot(cell[1], cell[2])))]
    return max(dots) < 1e-2


@lru_cache(maxsize=512)
def _symbol_from_token(token: str) -> Optional[str]:
    clean = re.sub(r"\(.*\)$", "", token.strip())
    if not clean:
        return None
    tables = _get_ase_element_tables()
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


def _parse_gaussian_gjf_file(path: Path) -> StructureData:
    """Robust parser for Gaussian `.gjf`/`.com` inputs (supports freeze flags, atomic numbers, Tv)."""
    lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    idx = 0
    n = len(lines)
    # 1. Skip link0 (%) and route (#) sections until blank line
    saw_route = False
    while idx < n:
        s = lines[idx].strip()
        if s.startswith("#"):
            saw_route = True
        elif saw_route and not s:
            idx += 1
            break
        idx += 1
    # Skip extra blank lines before title
    while idx < n and not lines[idx].strip():
        idx += 1
    # 2. Skip title lines until blank line
    while idx < n and lines[idx].strip():
        idx += 1
    while idx < n and not lines[idx].strip():
        idx += 1
    # 3. Charge & multiplicity line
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
        sym = _symbol_from_token(head)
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


def _parse_mol2_file(path: Path) -> StructureData:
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
            sym = _symbol_from_token(atom_type) or _symbol_from_token(tokens[1]) or "X"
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


def _parse_orca_input_file(path: Path) -> StructureData:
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
        sym = _symbol_from_token(tokens[0])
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


def import_structure_file(path: PathLike) -> StructureData:
    """Import any supported structure file (XYZ, PDB, GJF/COM, CIF, SDF/MOL, MOL2, POSCAR, XSF, CP2K .inp, and all ASE formats)."""
    from ase.io import read as ase_read

    p = Path(path).resolve()
    ext = p.suffix.lower()
    name_upper = p.name.upper()

    # 1. CP2K input files (.inp / .inc / .restart)
    if is_cp2k_input_file(p):
        from cp2k_studio.tools import CP2KPlugin

        raw = p.read_text(encoding="utf-8-sig", errors="replace")
        doc = CP2KPlugin(no_default_discovery=True).parse(text=raw, path=p)
        struct = extract_structure_from_document(doc, base_dir=p.parent)
        if struct.natoms == 0 and not struct.has_cell:
            raise ValueError(f"No atomic structure found in CP2K input file: {p.name}")
        struct.source_note = f"Imported: {p.name}"
        return struct

    # 1b. Molden / Cube volumetric files
    from cp2k_studio.core.volumetric import is_cube_file, is_molden_file, parse_cube_file, parse_molden_file

    if is_molden_file(p):
        ds = parse_molden_file(p)
        ds.structure.source_note = f"Imported: {p.name}"
        return ds.structure
    if is_cube_file(p):
        ds = parse_cube_file(p)
        ds.structure.source_note = f"Imported: {p.name}"
        return ds.structure

    # 2. Sybyl MOL2 (not built into stock ASE)
    if ext == ".mol2":
        return _parse_mol2_file(p)

    # 3. Gaussian GJF / COM (try ASE first, then robust fallback for freeze flags / atomic numbers / Tv)
    if ext in (".gjf", ".com"):
        try:
            atoms = ase_read(str(p), format="gaussian-in")
            if len(atoms) > 0:
                return StructureData.from_ase_atoms(atoms, source_note=f"Imported: {p.name}")
        except Exception:
            pass
        return _parse_gaussian_gjf_file(p)

    # 4. VASP POSCAR/CONTCAR by filename or extension hint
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

    # 5. Last-resort text fallbacks (ORCA `* xyz` or Gaussian Cartesian)
    for fallback in (_parse_orca_input_file, _parse_gaussian_gjf_file):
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
