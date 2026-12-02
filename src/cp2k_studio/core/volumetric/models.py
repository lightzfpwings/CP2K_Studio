"""Volumetric data models (Cube, Molden, Isosurface) and file detectors."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple, Union

import numpy as np

from cp2k_studio.core.structure_bridge import BOHR_TO_ANGSTROM, StructureData

PathLike = Union[str, Path]

_ANG_TO_BOHR = 1.0 / BOHR_TO_ANGSTROM

# Atomic number -> element symbol table (Z = 1..118)
_ATOMIC_SYMBOLS: Tuple[str, ...] = (
    "X",
    "H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne",
    "Na", "Mg", "Al", "Si", "P", "S", "Cl", "Ar", "K", "Ca",
    "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn",
    "Ga", "Ge", "As", "Se", "Br", "Kr", "Rb", "Sr", "Y", "Zr",
    "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn",
    "Sb", "Te", "I", "Xe", "Cs", "Ba", "La", "Ce", "Pr", "Nd",
    "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb",
    "Lu", "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg",
    "Tl", "Pb", "Bi", "Po", "At", "Rn", "Fr", "Ra", "Ac", "Th",
    "Pa", "U", "Np", "Pu", "Am", "Cm", "Bk", "Cf", "Es", "Fm",
    "Md", "No", "Lr", "Rf", "Db", "Sg", "Bh", "Hs", "Mt", "Ds",
    "Rg", "Cn", "Nh", "Fl", "Mc", "Lv", "Ts", "Og",
)

MOLDEN_EXTENSIONS = {".molden", ".mld"}
CUBE_EXTENSIONS = {".cube", ".cub"}


def _atomic_number_to_symbol(z: int) -> str:
    if 1 <= z < len(_ATOMIC_SYMBOLS):
        return _ATOMIC_SYMBOLS[z]
    return "X"


def _parse_fortran_float(token: str) -> float:
    return float(token.replace("D", "E").replace("d", "e"))


def is_molden_file(path: PathLike) -> bool:
    """Detect Molden wavefunction files by extension or `[Molden Format]` header."""
    p = Path(path)
    name_l = p.name.lower()
    if p.suffix.lower() in MOLDEN_EXTENSIONS or name_l.endswith(".molden.input"):
        return True
    try:
        with p.open("r", encoding="utf-8", errors="ignore") as fh:
            head = fh.read(2048)
    except OSError:
        return False
    return "[molden format]" in head.lower()


def is_cube_file(path: PathLike) -> bool:
    """Detect Gaussian CUBE volumetric files by extension or 6-line header signature."""
    p = Path(path)
    if p.suffix.lower() in CUBE_EXTENSIONS:
        return True
    if p.suffix.lower() not in ("", ".txt", ".dat"):
        return False
    try:
        with p.open("r", encoding="utf-8", errors="ignore") as fh:
            lines = [fh.readline() for _ in range(7)]
    except OSError:
        return False
    if len(lines) < 6:
        return False
    try:
        h3 = lines[2].split()
        if len(h3) < 4:
            return False
        nat = int(h3[0])
        if nat == 0 or abs(nat) > 100000:
            return False
        for k in range(3, 6):
            hk = lines[k].split()
            if len(hk) < 4:
                return False
            nv = int(hk[0])
            if nv == 0 or abs(nv) > 2000:
                return False
            float(hk[1]); float(hk[2]); float(hk[3])
        return True
    except (ValueError, IndexError):
        return False


# ----------------------------------------------------------------------
# Data Models
# ----------------------------------------------------------------------
@dataclass
class VolumeGridData:
    """Regular (orthogonal or triclinic) 3D scalar field in Angstrom world coordinates."""

    origin_ang: np.ndarray  # (3,)
    axes_ang: np.ndarray  # (3, 3) rows = step vectors vx, vy, vz in Angstrom
    values: np.ndarray  # (nx, ny, nz) float32
    label: str = ""
    unit_label: str = "a.u."

    @property
    def shape(self) -> Tuple[int, int, int]:
        return (int(self.values.shape[0]), int(self.values.shape[1]), int(self.values.shape[2]))

    @property
    def value_min(self) -> float:
        return float(np.min(self.values)) if self.values.size else 0.0

    @property
    def value_max(self) -> float:
        return float(np.max(self.values)) if self.values.size else 0.0

    @property
    def is_signed(self) -> bool:
        vmin, vmax = self.value_min, self.value_max
        return vmin < -1e-7 and vmax > 1e-7

    def suggested_isovalue(self) -> float:
        abs_max = max(abs(self.value_min), abs(self.value_max))
        if abs_max <= 1e-12:
            return 0.02
        if self.is_signed:
            # Standard quantum orbital / MO / difference density isovalue ~ 0.03 - 0.05 a.u.
            if abs_max >= 0.08:
                return 0.05 if abs_max >= 0.15 else round(abs_max * 0.30, 4)
            return max(1e-5, round(abs_max * 0.25, 6))
        # Positive density cube (e.g., electron density)
        if abs_max >= 0.2:
            return 0.02
        return max(1e-5, round(abs_max * 0.15, 6))

    def translate(self, delta_ang: np.ndarray) -> None:
        self.origin_ang = self.origin_ang + np.asarray(delta_ang, dtype=float).reshape(3)


@dataclass
class CubeDataset:
    """Parsed Gaussian CUBE dataset with embedded structure and one or more scalar grids."""

    path: Optional[Path]
    title: str
    comment: str
    structure: StructureData
    grids: List[VolumeGridData]
    mo_ids: List[int] = field(default_factory=list)

    def translate(self, delta_ang: np.ndarray) -> None:
        d = np.asarray(delta_ang, dtype=float).reshape(3)
        for g in self.grids:
            g.translate(d)


@dataclass
class GTOShell:
    """Single contracted Gaussian shell centered on an atom (0-based atom_index)."""

    atom_index: int
    shell_type: str  # "s", "p", "d", "f", "g"
    exponents: np.ndarray  # (nprim,) in Bohr^-2
    coefficients: np.ndarray  # (nprim,)


@dataclass
class MoldenMO:
    """Single Molecular Orbital entry from a Molden `[MO]` section."""

    index: int  # 1-based sequential index
    sym: str
    energy: float  # Hartree
    spin: str  # "Alpha" | "Beta"
    occup: float
    coeffs: np.ndarray  # (nbasis,) float64
    tag: str = ""  # e.g., "HOMO", "HOMO-1", "LUMO", "LUMO+1"

    def display_label(self) -> str:
        spin_short = "α" if self.spin.lower().startswith("a") else "β"
        tag_part = f"  [{self.tag}]" if self.tag else ""
        return f"#{self.index} ({spin_short})  E={self.energy:+.4f} Ha  Occ={self.occup:.2f}{tag_part}"


@dataclass
class MoldenDataset:
    """Parsed `[Molden Format]` wavefunction with atoms, GTO basis, and MOs."""

    path: Optional[Path]
    title: str
    structure: StructureData
    shells: List[GTOShell]
    mos: List[MoldenMO]
    spherical_d: bool = False
    spherical_f: bool = False
    spherical_g: bool = False
    nbasis: int = 0
    default_mo_index: int = 0  # 0-based index into self.mos (prefers HOMO)
    _origin_shift_ang: np.ndarray = field(default_factory=lambda: np.zeros(3, dtype=float))

    def translate(self, delta_ang: np.ndarray) -> None:
        d = np.asarray(delta_ang, dtype=float).reshape(3)
        self._origin_shift_ang = self._origin_shift_ang + d
        if self.structure.natoms > 0:
            self.structure.positions = self.structure.positions + d


_MESH_ID_COUNTER = 0


def _next_mesh_id() -> int:
    global _MESH_ID_COUNTER
    _MESH_ID_COUNTER += 1
    return _MESH_ID_COUNTER


@dataclass
class IsosurfaceMesh:
    """Triangulated 3D isosurface mesh (positive and optional negative lobe) in Angstrom."""

    pos_verts: np.ndarray  # (Nv+, 3) float32
    pos_faces: np.ndarray  # (Nf+, 3) int32
    pos_normals: np.ndarray  # (Nv+, 3) float32
    neg_verts: np.ndarray  # (Nv-, 3) float32
    neg_faces: np.ndarray  # (Nf-, 3) int32
    neg_normals: np.ndarray  # (Nv-, 3) float32
    isovalue: float = 0.05
    pos_color: str = "#2F74B5"  # Publication cobalt blue (+)
    neg_color: str = "#C94A4A"  # Publication coral red (-)
    opacity: float = 0.60
    style: str = "translucent"  # "translucent" | "solid" | "wireframe"
    visible: bool = True
    label: str = ""
    mesh_id: int = field(default_factory=_next_mesh_id)

    @property
    def is_empty(self) -> bool:
        return len(self.pos_faces) == 0 and len(self.neg_faces) == 0

    @property
    def total_triangles(self) -> int:
        return int(len(self.pos_faces) + len(self.neg_faces))
