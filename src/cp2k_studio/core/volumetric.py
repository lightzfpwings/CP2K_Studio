"""MOLDEN & Gaussian CUBE parser, GTO orbital evaluator, and VTK isosurface extractor.

Supports:
- Gaussian `.cube` / `.cub` volumetric grids (orthogonal & triclinic CP2K cells,
  Bohr or Angstrom axes, single-volume density/MO/potential cubes and negative-natoms
  multi-MO cubes).
- `[Molden Format]` wavefunction files (`.molden`, `.molden.input`, `.mld`) produced by
  CP2K (`&PRINT / &MOLDEN`), Multiwfn, ORCA, Gaussian, PySCF, and Molpro, including
  `[Atoms]` (AU / Angs), `[GTO]` (`s`, `p`, `sp`, `d`, `f`, `g` shells), Cartesian
  (`6D`/`10F`/`15G`) & Spherical Harmonic (`[5D]`/`[7F]`/`[9G]`) basis functions, and
  `[MO]` coefficients with automatic HOMO/LUMO identification.
- Fast C++ isosurface extraction via VTK (`vtkImageData` + `vtkMarchingCubes` +
  smooth normals + adaptive decimation for 60 FPS interactive rendering).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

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


# ----------------------------------------------------------------------
# Gaussian CUBE Parser
# ----------------------------------------------------------------------
def parse_cube_file(path: PathLike) -> CubeDataset:
    """Parse a standard Gaussian/CP2K `.cube` file into `CubeDataset` (fast streaming slice)."""
    p = Path(path)
    text = p.read_text(encoding="utf-8", errors="replace")

    # Fast header scan without splitting multi-megabyte data tail into millions of Python line strings
    pos = 0
    text_len = len(text)

    def _next_line() -> str:
        nonlocal pos
        if pos >= text_len:
            return ""
        nl = text.find("\n", pos)
        if nl < 0:
            line = text[pos:]
            pos = text_len
        else:
            line = text[pos:nl]
            pos = nl + 1
        return line.rstrip("\r")

    title = _next_line().strip() or p.stem
    comment = _next_line().strip()

    h3_line = _next_line()
    h3 = h3_line.split()
    if len(h3) < 4:
        raise ValueError(f"Invalid CUBE header line 3 in {p.name}")
    raw_natoms = int(h3[0])
    is_mo_cube = raw_natoms < 0
    natoms = abs(raw_natoms)
    nval = int(h3[4]) if len(h3) >= 5 else 1
    origin_raw = np.array(
        [_parse_fortran_float(h3[1]), _parse_fortran_float(h3[2]), _parse_fortran_float(h3[3])],
        dtype=float,
    )

    counts: List[int] = []
    axes_ang = np.zeros((3, 3), dtype=float)
    axis_in_angstrom = False
    for idx in range(3):
        toks = _next_line().split()
        if len(toks) < 4:
            raise ValueError(f"Invalid CUBE axis line {4 + idx} in {p.name}")
        nv = int(toks[0])
        if nv == 0:
            raise ValueError(f"Zero grid dimension on axis {idx} in {p.name}")
        scale = 1.0 if nv < 0 else BOHR_TO_ANGSTROM
        if nv < 0:
            axis_in_angstrom = True
        counts.append(abs(nv))
        axes_ang[idx] = [
            _parse_fortran_float(toks[1]) * scale,
            _parse_fortran_float(toks[2]) * scale,
            _parse_fortran_float(toks[3]) * scale,
        ]

    # Origin & atom coordinates share the unit convention of the header (Bohr unless negative counts)
    coord_scale = 1.0 if axis_in_angstrom else BOHR_TO_ANGSTROM
    origin_ang = origin_raw * coord_scale

    symbols: List[str] = []
    positions = np.zeros((natoms, 3), dtype=float)
    for i in range(natoms):
        atom_line = _next_line()
        if not atom_line:
            raise ValueError(f"Unexpected EOF while reading atom {i + 1}/{natoms} in {p.name}")
        toks = atom_line.split()
        if len(toks) < 5:
            raise ValueError(f"Malformed atom line in {p.name}: {toks}")
        z = int(round(_parse_fortran_float(toks[0])))
        symbols.append(_atomic_number_to_symbol(z))
        positions[i] = [
            _parse_fortran_float(toks[2]) * coord_scale,
            _parse_fortran_float(toks[3]) * coord_scale,
            _parse_fortran_float(toks[4]) * coord_scale,
        ]

    # Parse remaining numeric tokens directly from the single tail slice (zero line-list overhead)
    tail = text[pos:]
    if "D" in tail or "d" in tail:
        tail = tail.replace("D", "E").replace("d", "e")
    raw_nums = np.fromstring(tail, sep=" ", dtype=np.float32)

    mo_ids: List[int] = []
    n_fields = max(1, nval)
    offset = 0
    if is_mo_cube:
        if raw_nums.size < 2:
            raise ValueError(f"Missing MO index header in multi-MO CUBE file {p.name}")
        nmo = int(round(raw_nums[0]))
        if nmo <= 0 or raw_nums.size < 1 + nmo:
            raise ValueError(f"Malformed MO header in CUBE file {p.name}")
        mo_ids = [int(round(x)) for x in raw_nums[1 : 1 + nmo]]
        n_fields = nmo
        offset = 1 + nmo

    nx, ny, nz = counts
    expected = nx * ny * nz * n_fields
    data_slice = raw_nums[offset:]
    if data_slice.size < expected:
        raise ValueError(
            f"CUBE data truncated in {p.name}: got {data_slice.size} values, expected {expected} ({nx}x{ny}x{nz}x{n_fields})"
        )
    data_slice = data_slice[:expected]

    grids: List[VolumeGridData] = []
    if n_fields == 1:
        arr = data_slice.reshape((nx, ny, nz)).astype(np.float32, copy=False)
        grids.append(
            VolumeGridData(
                origin_ang=origin_ang.copy(),
                axes_ang=axes_ang.copy(),
                values=arr,
                label=p.name,
            )
        )
    else:
        arr4 = data_slice.reshape((nx, ny, nz, n_fields)).astype(np.float32, copy=False)
        for k in range(n_fields):
            mo_tag = f"MO #{mo_ids[k]}" if k < len(mo_ids) else f"Field #{k + 1}"
            grids.append(
                VolumeGridData(
                    origin_ang=origin_ang.copy(),
                    axes_ang=axes_ang.copy(),
                    values=np.ascontiguousarray(arr4[:, :, :, k]),
                    label=f"{p.name} ({mo_tag})",
                )
            )

    # Construct periodic cell if the grid defines a non-degenerate box starting near origin
    # (CP2K crystal cubes have cell = [nx*vx, ny*vy, nz*vz])
    box_cell = np.vstack([nx * axes_ang[0], ny * axes_ang[1], nz * axes_ang[2]])
    vol = abs(float(np.linalg.det(box_cell)))
    has_cell = vol > 1e-3 and float(np.linalg.norm(origin_ang)) < 1e-3
    structure = StructureData(
        symbols=symbols,
        kinds=list(symbols),
        positions=positions,
        cell=box_cell if has_cell else None,
        pbc=(True, True, True) if has_cell else (False, False, False),
        source_note=f"Loaded: {p.name}",
    )
    return CubeDataset(
        path=p,
        title=title,
        comment=comment,
        structure=structure,
        grids=grids,
        mo_ids=mo_ids,
    )


# ----------------------------------------------------------------------
# MOLDEN Parser & Vectorized GTO Evaluator
# ----------------------------------------------------------------------
def _double_factorial(n: int) -> int:
    if n <= 1:
        return 1
    out = 1
    k = n
    while k > 1:
        out *= k
        k -= 2
    return out


def _cart_gto_norm(alpha: float, lx: int, ly: int, lz: int) -> float:
    """Exact normalization factor for primitive Cartesian GTO x^lx y^ly z^lz exp(-alpha r^2)."""
    L = lx + ly + lz
    pref = (2.0 * alpha / math.pi) ** 0.75
    num = (4.0 * alpha) ** (0.5 * L)
    den = math.sqrt(
        _double_factorial(2 * lx - 1)
        * _double_factorial(2 * ly - 1)
        * _double_factorial(2 * lz - 1)
    )
    return pref * num / den


def _radial_shell_norm(alpha: float, L: int) -> float:
    """Radial normalization factor for spherical harmonic GTO r^L Y_Lm exp(-alpha r^2)."""
    return ((2.0 * alpha / math.pi) ** 0.75) * ((4.0 * alpha) ** (0.5 * L)) / math.sqrt(_double_factorial(2 * L - 1))


def _shell_ao_count(shell_type: str, spherical_d: bool, spherical_f: bool, spherical_g: bool) -> int:
    st = shell_type.lower()
    if st == "s":
        return 1
    if st == "p":
        return 3
    if st == "d":
        return 5 if spherical_d else 6
    if st == "f":
        return 7 if spherical_f else 10
    if st == "g":
        return 9 if spherical_g else 15
    return 0


def _assign_homo_lumo_tags(mos: List[MoldenMO]) -> int:
    """Tag HOMO/HOMO-1/LUMO/LUMO+1 per spin and return 0-based index of primary HOMO."""
    by_spin: Dict[str, List[int]] = {}
    for i, mo in enumerate(mos):
        key = "alpha" if mo.spin.lower().startswith("a") else "beta"
        by_spin.setdefault(key, []).append(i)

    primary_homo = 0
    found_any_homo = False
    for spin_key, idxs in by_spin.items():
        occ_idxs = [i for i in idxs if mos[i].occup > 1e-4]
        virt_idxs = [i for i in idxs if mos[i].occup <= 1e-4]
        if occ_idxs:
            homo_i = max(occ_idxs, key=lambda i: (mos[i].energy, i))
            mos[homo_i].tag = "HOMO"
            if spin_key == "alpha" or not found_any_homo:
                primary_homo = homo_i
                found_any_homo = True
            # Mark HOMO-1
            below = [i for i in occ_idxs if i != homo_i]
            if below:
                h1 = max(below, key=lambda i: (mos[i].energy, i))
                mos[h1].tag = "HOMO-1"
        if virt_idxs:
            lumo_i = min(virt_idxs, key=lambda i: (mos[i].energy, i))
            mos[lumo_i].tag = "LUMO"
            above = [i for i in virt_idxs if i != lumo_i]
            if above:
                l1 = min(above, key=lambda i: (mos[i].energy, i))
                mos[l1].tag = "LUMO+1"
    return primary_homo


def parse_molden_file(path: PathLike) -> MoldenDataset:
    """Parse a `[Molden Format]` wavefunction file (CP2K, Multiwfn, ORCA, Gaussian, PySCF)."""
    p = Path(path)
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()

    section = ""
    atoms_unit = "au"
    symbols: List[str] = []
    positions_list: List[Tuple[float, float, float]] = []
    shells: List[GTOShell] = []
    mos: List[MoldenMO] = []

    spherical_d = False
    spherical_f = False
    spherical_g = False

    # State for [GTO]
    current_atom_idx: Optional[int] = None
    i = 0
    n_lines = len(lines)

    # State for [MO]
    mo_sym = ""
    mo_ene = 0.0
    mo_spin = "Alpha"
    mo_occ = 0.0
    mo_coeffs: Dict[int, float] = {}
    in_mo_block = False

    def _flush_mo() -> None:
        nonlocal mo_sym, mo_ene, mo_spin, mo_occ, mo_coeffs, in_mo_block
        if not in_mo_block or not mo_coeffs:
            return
        max_idx = max(mo_coeffs.keys())
        arr = np.zeros(max_idx, dtype=np.float64)
        for k, v in mo_coeffs.items():
            if 1 <= k <= max_idx:
                arr[k - 1] = v
        mos.append(
            MoldenMO(
                index=len(mos) + 1,
                sym=mo_sym,
                energy=mo_ene,
                spin=mo_spin,
                occup=mo_occ,
                coeffs=arr,
            )
        )
        mo_sym = ""
        mo_ene = 0.0
        mo_spin = "Alpha"
        mo_occ = 0.0
        mo_coeffs = {}
        in_mo_block = False

    while i < n_lines:
        raw = lines[i].strip()
        i += 1
        if not raw:
            if section == "gto":
                current_atom_idx = None
            continue

        # Detect [Section] headers
        m_sec = re.match(r"^\[([^\]]+)\]\s*(.*)$", raw)
        if m_sec:
            if section == "mo":
                _flush_mo()
            sec_name = m_sec.group(1).strip().lower()
            sec_arg = m_sec.group(2).strip().lower()

            if sec_name == "5d":
                spherical_d = True
                spherical_f = True
                continue
            if sec_name in ("5d7f", "5d 7f"):
                spherical_d = True
                spherical_f = True
                continue
            if sec_name in ("5d10f", "5d 10f"):
                spherical_d = True
                spherical_f = False
                continue
            if sec_name == "7f":
                spherical_f = True
                continue
            if sec_name == "9g":
                spherical_g = True
                continue
            if sec_name == "6d":
                spherical_d = False
                continue
            if sec_name == "10f":
                spherical_f = False
                continue

            section = sec_name
            if section == "atoms":
                if "angs" in sec_arg:
                    atoms_unit = "angs"
                else:
                    atoms_unit = "au"
            elif section == "gto":
                current_atom_idx = None
            continue

        if section == "atoms":
            toks = raw.split()
            if len(toks) >= 6:
                el = re.sub(r"[^A-Za-z]", "", toks[0])
                el = (el[0].upper() + el[1:].lower()) if el else _atomic_number_to_symbol(int(toks[2]))
                scale = 1.0 if atoms_unit == "angs" else BOHR_TO_ANGSTROM
                x = _parse_fortran_float(toks[3]) * scale
                y = _parse_fortran_float(toks[4]) * scale
                z = _parse_fortran_float(toks[5]) * scale
                symbols.append(el)
                positions_list.append((x, y, z))

        elif section == "gto":
            toks = raw.split()
            if not toks:
                current_atom_idx = None
                continue
            # Atom header line: "<atom_idx> 0" (or just "<atom_idx>")
            if current_atom_idx is None:
                try:
                    current_atom_idx = int(toks[0]) - 1
                except ValueError:
                    current_atom_idx = None
                continue
            # Shell header line: "<type> <nprim> [<scale>]"
            st_l = toks[0].lower()
            if st_l in ("s", "p", "sp", "d", "f", "g") and len(toks) >= 2:
                nprim = int(toks[1])
                exps: List[float] = []
                c1s: List[float] = []
                c2s: List[float] = []
                for _ in range(nprim):
                    if i >= n_lines:
                        break
                    ptoks = lines[i].strip().split()
                    i += 1
                    if len(ptoks) < 2:
                        continue
                    exps.append(_parse_fortran_float(ptoks[0]))
                    c1s.append(_parse_fortran_float(ptoks[1]))
                    if st_l == "sp" and len(ptoks) >= 3:
                        c2s.append(_parse_fortran_float(ptoks[2]))
                exp_arr = np.asarray(exps, dtype=np.float64)
                if st_l == "sp":
                    shells.append(GTOShell(current_atom_idx, "s", exp_arr, np.asarray(c1s, dtype=np.float64)))
                    shells.append(GTOShell(current_atom_idx, "p", exp_arr, np.asarray(c2s, dtype=np.float64)))
                else:
                    shells.append(GTOShell(current_atom_idx, st_l, exp_arr, np.asarray(c1s, dtype=np.float64)))
            else:
                # Some Molden generators don't insert a blank line between atoms
                try:
                    current_atom_idx = int(toks[0]) - 1
                except ValueError:
                    pass

        elif section == "mo":
            if "=" in raw:
                key, val = raw.split("=", 1)
                kl = key.strip().lower()
                vs = val.strip()
                if kl == "sym":
                    if mo_coeffs:
                        _flush_mo()
                    in_mo_block = True
                    mo_sym = vs
                elif kl == "ene":
                    if mo_coeffs:
                        _flush_mo()
                    in_mo_block = True
                    try:
                        mo_ene = _parse_fortran_float(vs.split()[0])
                    except (ValueError, IndexError):
                        mo_ene = 0.0
                elif kl == "spin":
                    if mo_coeffs:
                        _flush_mo()
                    in_mo_block = True
                    mo_spin = vs
                elif kl == "occup":
                    in_mo_block = True
                    try:
                        mo_occ = _parse_fortran_float(vs.split()[0])
                    except (ValueError, IndexError):
                        mo_occ = 0.0
            else:
                toks = raw.split()
                if len(toks) >= 2:
                    try:
                        ao_i = int(toks[0])
                        c_val = _parse_fortran_float(toks[1])
                        in_mo_block = True
                        mo_coeffs[ao_i] = c_val
                    except ValueError:
                        pass

    if section == "mo":
        _flush_mo()

    if not symbols:
        raise ValueError(f"No [Atoms] found in Molden file: {p.name}")

    # Auto-infer spherical vs Cartesian if AO count matches one over the other
    nbasis_cart = sum(_shell_ao_count(sh.shell_type, False, False, False) for sh in shells)
    nbasis_cur = sum(_shell_ao_count(sh.shell_type, spherical_d, spherical_f, spherical_g) for sh in shells)
    nbasis_sph = sum(_shell_ao_count(sh.shell_type, True, True, True) for sh in shells)
    if mos:
        mo_len = max(len(m.coeffs) for m in mos)
        if mo_len != nbasis_cur:
            if mo_len == nbasis_sph:
                spherical_d = spherical_f = spherical_g = True
                nbasis_cur = nbasis_sph
            elif mo_len == nbasis_cart:
                spherical_d = spherical_f = spherical_g = False
                nbasis_cur = nbasis_cart

    # Pad all MO vectors to nbasis_cur
    nbasis = max(nbasis_cur, max((len(m.coeffs) for m in mos), default=0))
    for mo in mos:
        if len(mo.coeffs) < nbasis:
            padded = np.zeros(nbasis, dtype=np.float64)
            padded[: len(mo.coeffs)] = mo.coeffs
            mo.coeffs = padded

    default_mo_idx = _assign_homo_lumo_tags(mos) if mos else 0
    structure = StructureData(
        symbols=symbols,
        kinds=list(symbols),
        positions=np.asarray(positions_list, dtype=float),
        cell=None,
        pbc=(False, False, False),
        source_note=f"Loaded: {p.name}",
    )
    return MoldenDataset(
        path=p,
        title=p.stem,
        structure=structure,
        shells=shells,
        mos=mos,
        spherical_d=spherical_d,
        spherical_f=spherical_f,
        spherical_g=spherical_g,
        nbasis=nbasis,
        default_mo_index=default_mo_idx,
    )


def _eval_shell_angular_and_norms(
    shell_type: str,
    dx: np.ndarray,
    dy: np.ndarray,
    dz: np.ndarray,
    r2: np.ndarray,
    exps: np.ndarray,
    coeffs: np.ndarray,
    *,
    spherical_d: bool,
    spherical_f: bool,
    spherical_g: bool,
) -> List[np.ndarray]:
    """Evaluate all AO components for one contracted GTO shell at masked points (Bohr)."""
    st = shell_type.lower()

    # Radial contraction helper: sum_k c_k * N_k * exp(-a_k * r^2)
    # Shape of exp_mat: (nprim, npts)
    exp_mat = np.exp(-exps[:, None] * r2[None, :])

    if st == "s":
        norms = np.array([_cart_gto_norm(float(a), 0, 0, 0) for a in exps], dtype=np.float64)
        rad = (coeffs * norms) @ exp_mat
        return [rad]

    if st == "p":
        # Molden order: px, py, pz
        norms = np.array([_cart_gto_norm(float(a), 1, 0, 0) for a in exps], dtype=np.float64)
        rad = (coeffs * norms) @ exp_mat
        return [rad * dx, rad * dy, rad * dz]

    if st == "d":
        if spherical_d:
            # Molden [5D] order: d0, d+1, d-1, d+2, d-2
            # = (3z^2 - r^2)/(2*sqrt(3)), xz, yz, (x^2 - y^2)/2, xy  (normalized real solid harmonics)
            norms = np.array([_radial_shell_norm(float(a), 2) for a in exps], dtype=np.float64)
            rad = (coeffs * norms) @ exp_mat
            inv_2s3 = 0.5 / math.sqrt(3.0)
            return [
                rad * (3.0 * dz * dz - r2) * inv_2s3,
                rad * (dx * dz),
                rad * (dy * dz),
                rad * 0.5 * (dx * dx - dy * dy),
                rad * (dx * dy),
            ]
        # Molden Cartesian 6D order: xx, yy, zz, xy, xz, yz
        exponents_6d = ((2, 0, 0), (0, 2, 0), (0, 0, 2), (1, 1, 0), (1, 0, 1), (0, 1, 1))
        polys = (dx * dx, dy * dy, dz * dz, dx * dy, dx * dz, dy * dz)
        out = []
        for (lx, ly, lz), poly in zip(exponents_6d, polys):
            norms = np.array([_cart_gto_norm(float(a), lx, ly, lz) for a in exps], dtype=np.float64)
            out.append(((coeffs * norms) @ exp_mat) * poly)
        return out

    if st == "f":
        if spherical_f:
            # Molden [7F] order: f0, f+1, f-1, f+2, f-2, f+3, f-3
            norms = np.array([_radial_shell_norm(float(a), 3) for a in exps], dtype=np.float64)
            rad = (coeffs * norms) @ exp_mat
            x2, y2, z2 = dx * dx, dy * dy, dz * dz
            return [
                rad * (dz * (5.0 * z2 - 3.0 * r2)) / (2.0 * math.sqrt(15.0)),
                rad * (dx * (5.0 * z2 - r2)) / (2.0 * math.sqrt(10.0)),
                rad * (dy * (5.0 * z2 - r2)) / (2.0 * math.sqrt(10.0)),
                rad * (dz * (x2 - y2)) * 0.5,
                rad * (dx * dy * dz),
                rad * (dx * (x2 - 3.0 * y2)) / (2.0 * math.sqrt(6.0)),
                rad * (dy * (3.0 * x2 - y2)) / (2.0 * math.sqrt(6.0)),
            ]
        # Molden Cartesian 10F order: xxx, yyy, zzz, xyy, xxy, xxz, xzz, yzz, yyz, xyz
        exponents_10f = (
            (3, 0, 0), (0, 3, 0), (0, 0, 3),
            (1, 2, 0), (2, 1, 0), (2, 0, 1),
            (1, 0, 2), (0, 1, 2), (0, 2, 1), (1, 1, 1),
        )
        polys = (
            dx ** 3, dy ** 3, dz ** 3,
            dx * dy * dy, dx * dx * dy, dx * dx * dz,
            dx * dz * dz, dy * dz * dz, dy * dy * dz, dx * dy * dz,
        )
        out = []
        for (lx, ly, lz), poly in zip(exponents_10f, polys):
            norms = np.array([_cart_gto_norm(float(a), lx, ly, lz) for a in exps], dtype=np.float64)
            out.append(((coeffs * norms) @ exp_mat) * poly)
        return out

    if st == "g":
        if spherical_g:
            # Molden [9G] order: g0, g+1, g-1, g+2, g-2, g+3, g-3, g+4, g-4
            norms = np.array([_radial_shell_norm(float(a), 4) for a in exps], dtype=np.float64)
            rad = (coeffs * norms) @ exp_mat
            x2, y2, z2 = dx * dx, dy * dy, dz * dz
            r4 = r2 * r2
            return [
                rad * (35.0 * z2 * z2 - 30.0 * z2 * r2 + 3.0 * r4) / (8.0 * math.sqrt(35.0)),
                rad * (dx * dz * (7.0 * z2 - 3.0 * r2)) / (2.0 * math.sqrt(14.0)),
                rad * (dy * dz * (7.0 * z2 - 3.0 * r2)) / (2.0 * math.sqrt(14.0)),
                rad * ((x2 - y2) * (7.0 * z2 - r2)) / (4.0 * math.sqrt(7.0)),
                rad * (dx * dy * (7.0 * z2 - r2)) / (2.0 * math.sqrt(7.0)),
                rad * (dx * dz * (x2 - 3.0 * y2)) / (2.0 * math.sqrt(2.0)),
                rad * (dy * dz * (3.0 * x2 - y2)) / (2.0 * math.sqrt(2.0)),
                rad * (x2 * x2 - 6.0 * x2 * y2 + y2 * y2) / 8.0,
                rad * (dx * dy * (x2 - y2)) * 0.5,
            ]
        # Molden Cartesian 15G order
        exponents_15g = (
            (4, 0, 0), (0, 4, 0), (0, 0, 4),
            (3, 1, 0), (3, 0, 1), (1, 3, 0), (0, 3, 1), (1, 0, 3), (0, 1, 3),
            (2, 2, 0), (2, 0, 2), (0, 2, 2),
            (2, 1, 1), (1, 2, 1), (1, 1, 2),
        )
        out = []
        for lx, ly, lz in exponents_15g:
            norms = np.array([_cart_gto_norm(float(a), lx, ly, lz) for a in exps], dtype=np.float64)
            poly = (dx ** lx) * (dy ** ly) * (dz ** lz)
            out.append(((coeffs * norms) @ exp_mat) * poly)
        return out

    return []


def evaluate_molden_orbital(
    dataset: MoldenDataset,
    mo_index: int,
    *,
    grid_points: int = 56,
    padding_ang: float = 3.2,
) -> VolumeGridData:
    """Evaluate molecular orbital `dataset.mos[mo_index]` on an automatic 3D grid (Angstrom).

    Uses vectorized NumPy evaluation with per-shell exponential screening for fast interactive response.
    """
    if not dataset.mos:
        raise ValueError("Molden dataset contains no [MO] orbitals.")
    idx = max(0, min(int(mo_index), len(dataset.mos) - 1))
    mo = dataset.mos[idx]

    pos_ang = dataset.structure.positions
    if len(pos_ang) == 0:
        raise ValueError("Molden dataset has no atomic coordinates.")

    pmin = pos_ang.min(axis=0) - float(padding_ang)
    pmax = pos_ang.max(axis=0) + float(padding_ang)
    spans = np.maximum(pmax - pmin, 1.0)
    max_span = float(spans.max())
    target_n = max(20, min(160, int(grid_points)))
    step = max_span / float(target_n - 1)

    nx = max(18, int(round(spans[0] / step)) + 1)
    ny = max(18, int(round(spans[1] / step)) + 1)
    nz = max(18, int(round(spans[2] / step)) + 1)

    xs = np.linspace(pmin[0], pmax[0], nx, dtype=np.float64)
    ys = np.linspace(pmin[1], pmax[1], ny, dtype=np.float64)
    zs = np.linspace(pmin[2], pmax[2], nz, dtype=np.float64)
    step_x = float(xs[1] - xs[0]) if nx > 1 else step
    step_y = float(ys[1] - ys[0]) if ny > 1 else step
    step_z = float(zs[1] - zs[0]) if nz > 1 else step

    xs_bohr = xs * _ANG_TO_BOHR
    ys_bohr = ys * _ANG_TO_BOHR
    zs_bohr = zs * _ANG_TO_BOHR
    psi_3d = np.zeros((nx, ny, nz), dtype=np.float64)

    coeffs_mo = mo.coeffs
    ao_cursor = 0
    # Group active shells by atom_index so (dx, dy, dz, r2) is computed ONCE per atom on a tight 3D sub-box
    shells_by_atom: Dict[int, List[Tuple[GTOShell, np.ndarray, float]]] = {}
    for sh in dataset.shells:
        n_comp = _shell_ao_count(sh.shell_type, dataset.spherical_d, dataset.spherical_f, dataset.spherical_g)
        if n_comp <= 0:
            continue
        sh_mo = coeffs_mo[ao_cursor : ao_cursor + n_comp]
        ao_cursor += n_comp
        if sh_mo.size == 0 or float(np.max(np.abs(sh_mo))) < 1e-8:
            continue
        if sh.atom_index < 0 or sh.atom_index >= len(pos_ang) or sh.exponents.size == 0:
            continue
        alpha_min = max(float(np.min(sh.exponents)), 1e-4)
        shells_by_atom.setdefault(sh.atom_index, []).append((sh, sh_mo, 22.0 / alpha_min))

    for atom_idx, atom_shells in shells_by_atom.items():
        cx, cy, cz = (pos_ang[atom_idx] * _ANG_TO_BOHR).tolist()
        max_r2_atom = max(item[2] for item in atom_shells)
        r_cut = math.sqrt(max_r2_atom)

        ix0 = int(np.searchsorted(xs_bohr, cx - r_cut, side="left"))
        ix1 = int(np.searchsorted(xs_bohr, cx + r_cut, side="right"))
        iy0 = int(np.searchsorted(ys_bohr, cy - r_cut, side="left"))
        iy1 = int(np.searchsorted(ys_bohr, cy + r_cut, side="right"))
        iz0 = int(np.searchsorted(zs_bohr, cz - r_cut, side="left"))
        iz1 = int(np.searchsorted(zs_bohr, cz + r_cut, side="right"))
        if ix0 >= ix1 or iy0 >= iy1 or iz0 >= iz1:
            continue

        lx = xs_bohr[ix0:ix1] - cx
        ly = ys_bohr[iy0:iy1] - cy
        lz = zs_bohr[iz0:iz1] - cz
        dx3, dy3, dz3 = np.meshgrid(lx, ly, lz, indexing="ij")
        dx_f = dx3.ravel()
        dy_f = dy3.ravel()
        dz_f = dz3.ravel()
        r2_f = dx_f * dx_f + dy_f * dy_f + dz_f * dz_f

        atom_mask = r2_f <= max_r2_atom
        if not np.any(atom_mask):
            continue

        dx_m = dx_f[atom_mask]
        dy_m = dy_f[atom_mask]
        dz_m = dz_f[atom_mask]
        r2_m = r2_f[atom_mask]
        atom_contrib = np.zeros(dx_m.shape[0], dtype=np.float64)

        for sh, sh_mo, sh_r2_cut in atom_shells:
            if sh_r2_cut < max_r2_atom * 0.999:
                sub = r2_m <= sh_r2_cut
                if not np.any(sub):
                    continue
                comps = _eval_shell_angular_and_norms(
                    sh.shell_type,
                    dx_m[sub],
                    dy_m[sub],
                    dz_m[sub],
                    r2_m[sub],
                    sh.exponents,
                    sh.coefficients,
                    spherical_d=dataset.spherical_d,
                    spherical_f=dataset.spherical_f,
                    spherical_g=dataset.spherical_g,
                )
                sh_sum = np.zeros(int(np.count_nonzero(sub)), dtype=np.float64)
                for c_mo, ao_vals in zip(sh_mo, comps):
                    if abs(float(c_mo)) >= 1e-8:
                        sh_sum += float(c_mo) * ao_vals
                atom_contrib[sub] += sh_sum
            else:
                comps = _eval_shell_angular_and_norms(
                    sh.shell_type,
                    dx_m,
                    dy_m,
                    dz_m,
                    r2_m,
                    sh.exponents,
                    sh.coefficients,
                    spherical_d=dataset.spherical_d,
                    spherical_f=dataset.spherical_f,
                    spherical_g=dataset.spherical_g,
                )
                for c_mo, ao_vals in zip(sh_mo, comps):
                    if abs(float(c_mo)) >= 1e-8:
                        atom_contrib += float(c_mo) * ao_vals

        box_view = psi_3d[ix0:ix1, iy0:iy1, iz0:iz1].ravel()
        box_view[atom_mask] += atom_contrib

    return VolumeGridData(
        origin_ang=np.array([xs[0], ys[0], zs[0]], dtype=float),
        axes_ang=np.diag([step_x, step_y, step_z]),
        values=psi_3d.astype(np.float32),
        label=mo.display_label(),
        unit_label="a.u.^-3/2",
    )


# ----------------------------------------------------------------------
# Fast Smooth VTK Isosurface Extractor
# ----------------------------------------------------------------------
def _compute_cubic_upsample_dims(nx: int, ny: int, nz: int) -> Optional[Tuple[int, int, int]]:
    """Choose fast C++ cubic upsampling dimensions so even Fast/coarse grids yield smooth curved contours."""
    max_dim = max(nx, ny, nz)
    total = nx * ny * nz
    if max_dim >= 132 or total >= 1_800_000:
        return None
    if max_dim <= 30:
        factor = 2.5
    elif max_dim <= 64:
        factor = 2.0
    elif max_dim <= 90:
        factor = 1.5
    else:
        factor = 1.25

    # Respect voxel budget (~2.2M voxels) so cubic resize + flying edges stays fast (< 25 ms)
    max_voxels = 2_200_000.0
    est = total * (factor ** 3)
    if est > max_voxels:
        factor = (max_voxels / max(1.0, float(total))) ** (1.0 / 3.0)
    if factor < 1.15:
        return None

    ox = max(nx, int(round((nx - 1) * factor)) + 1)
    oy = max(ny, int(round((ny - 1) * factor)) + 1)
    oz = max(nz, int(round((nz - 1) * factor)) + 1)
    if (ox, oy, oz) == (nx, ny, nz):
        return None
    return (ox, oy, oz)


def _extract_single_lobe_vtk(
    volume: VolumeGridData,
    level: float,
    *,
    max_triangles: int = 160000,
    smooth_iterations: int = 20,
    pass_band: float = 0.08,
    cubic_interpolate: bool = True,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Extract fast cubic-interpolated, Windowed-Sinc smoothed isosurface with outward CCW normals."""
    empty_v = np.zeros((0, 3), dtype=np.float32)
    empty_f = np.zeros((0, 3), dtype=np.int32)
    if volume.values.size == 0:
        return empty_v, empty_f, empty_v

    vmin = volume.value_min
    vmax = volume.value_max
    if level <= vmin or level >= vmax:
        return empty_v, empty_f, empty_v

    import vtk
    from vtk.util import numpy_support

    nx, ny, nz = volume.shape
    img = vtk.vtkImageData()
    img.SetDimensions(nx, ny, nz)
    img.SetOrigin(0.0, 0.0, 0.0)
    img.SetSpacing(1.0, 1.0, 1.0)

    # VTK image data uses Fortran (x-fastest) ordering!
    flat_f = np.ascontiguousarray(volume.values.ravel(order="F"), dtype=np.float32)
    vtk_arr = numpy_support.numpy_to_vtk(flat_f, deep=True, array_type=vtk.VTK_FLOAT)
    vtk_arr.SetName("scalars")
    img.GetPointData().SetScalars(vtk_arr)

    # Multi-threaded C++ cubic interpolation eliminates polygonal straight edges even at Fast grid level
    mc_input = img
    if cubic_interpolate:
        up_dims = _compute_cubic_upsample_dims(nx, ny, nz)
        if up_dims is not None:
            resizer = vtk.vtkImageResize()
            resizer.SetInputData(img)
            resizer.SetResizeMethodToOutputDimensions()
            resizer.SetOutputDimensions(up_dims[0], up_dims[1], up_dims[2])
            resizer.InterpolateOn()
            interp = vtk.vtkImageInterpolator()
            interp.SetInterpolationModeToCubic()
            resizer.SetInterpolator(interp)
            resizer.Update()
            if resizer.GetOutput() is not None:
                mc_input = resizer.GetOutput()

    mc = vtk.vtkFlyingEdges3D()
    mc.SetInputData(mc_input)
    mc.SetValue(0, float(level))
    mc.ComputeNormalsOff()
    mc.ComputeGradientsOff()
    mc.Update()
    poly = mc.GetOutput()

    if poly is None or poly.GetNumberOfCells() == 0:
        return empty_v, empty_f, empty_v

    # Map grid-index vertices (i, j, k) -> physical Angstrom space BEFORE smoothing so
    # Windowed-Sinc smoothing is 100% isotropic even on triclinic / anisotropic CP2K cells!
    pts_vtk = poly.GetPoints()
    if pts_vtk is None or pts_vtk.GetNumberOfPoints() == 0:
        return empty_v, empty_f, empty_v
    ijk = numpy_support.vtk_to_numpy(pts_vtk.GetData()).astype(np.float64, copy=False)
    verts_raw_ang = (volume.origin_ang[None, :] + ijk @ volume.axes_ang).astype(np.float32)

    vtk_pts_ang = vtk.vtkPoints()
    vtk_pts_ang.SetData(numpy_support.numpy_to_vtk(verts_raw_ang, deep=True, array_type=vtk.VTK_FLOAT))
    poly_ang = vtk.vtkPolyData()
    poly_ang.ShallowCopy(poly)
    poly_ang.SetPoints(vtk_pts_ang)

    # Keep full detail for GPU OpenGL (only gently decimate extreme >160k-triangle grids)
    n_cells = poly_ang.GetNumberOfCells()
    if max_triangles > 0 and n_cells > max_triangles:
        reduction = max(0.0, min(0.85, 1.0 - float(max_triangles) / float(n_cells)))
        if reduction > 0.05:
            dec = vtk.vtkQuadricDecimation()
            dec.SetInputData(poly_ang)
            dec.SetTargetReduction(reduction)
            dec.Update()
            if dec.GetOutput() is not None and dec.GetOutput().GetNumberOfCells() > 0:
                poly_ang = dec.GetOutput()

    # Volume-preserving Taubin / Windowed-Sinc smoothing removes all marching-cubes staircasing & facets
    if smooth_iterations > 0 and poly_ang.GetNumberOfPoints() > 8:
        smoother = vtk.vtkWindowedSincPolyDataFilter()
        smoother.SetInputData(poly_ang)
        smoother.SetNumberOfIterations(int(smooth_iterations))
        smoother.SetPassBand(float(pass_band))
        smoother.BoundarySmoothingOff()
        smoother.FeatureEdgeSmoothingOff()
        smoother.NonManifoldSmoothingOn()
        smoother.NormalizeCoordinatesOn()
        smoother.Update()
        if smoother.GetOutput() is not None and smoother.GetOutput().GetNumberOfCells() > 0:
            poly_ang = smoother.GetOutput()

    pts_out = poly_ang.GetPoints()
    if pts_out is None or pts_out.GetNumberOfPoints() == 0:
        return empty_v, empty_f, empty_v
    verts_ang = np.ascontiguousarray(numpy_support.vtk_to_numpy(pts_out.GetData()), dtype=np.float32)

    # Extract triangle indices via modern VTK 9.x GetConnectivityArray / GetOffsetsArray
    polys = poly_ang.GetPolys()
    conn_arr = polys.GetConnectivityArray()
    off_arr = polys.GetOffsetsArray()
    if conn_arr is None or off_arr is None or conn_arr.GetNumberOfTuples() == 0:
        return empty_v, empty_f, empty_v
    conn = numpy_support.vtk_to_numpy(conn_arr)
    offsets = numpy_support.vtk_to_numpy(off_arr)
    counts = np.diff(offsets)
    if counts.size > 0 and np.all(counts == 3):
        faces = conn.reshape(-1, 3).astype(np.int32, copy=True)
    else:
        tri_list: List[Tuple[int, int, int]] = []
        for idx_c in range(len(counts)):
            if int(counts[idx_c]) == 3:
                s0 = int(offsets[idx_c])
                tri_list.append((int(conn[s0]), int(conn[s0 + 1]), int(conn[s0 + 2])))
        faces = np.asarray(tri_list, dtype=np.int32) if tri_list else empty_f

    if faces.size == 0:
        return empty_v, empty_f, empty_v

    # Compute smooth area-weighted vertex normals in physical Angstrom space
    v0 = verts_ang[faces[:, 0]]
    v1 = verts_ang[faces[:, 1]]
    v2 = verts_ang[faces[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    normals = np.zeros_like(verts_ang, dtype=np.float32)
    np.add.at(normals, faces[:, 0], fn)
    np.add.at(normals, faces[:, 1], fn)
    np.add.at(normals, faces[:, 2], fn)
    nlen = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.divide(normals, np.maximum(nlen, 1e-8)).astype(np.float32)

    # Guarantee mathematically exact outward-pointing CCW winding for GL_CULL_FACE by sampling
    # the scalar field slightly along +normal vs -normal:
    #   For level > 0: interior has f > level, exterior has f < level => f(p + eps*n) < f(p - eps*n)
    #   For level < 0: interior has f < level, exterior has f > level => f(p + eps*n) > f(p - eps*n)
    try:
        inv_axes = np.linalg.inv(volume.axes_ang)
        step_ang = float(np.min(np.linalg.norm(volume.axes_ang, axis=1))) * 0.45
        sample_idx = np.linspace(0, len(verts_ang) - 1, min(64, len(verts_ang)), dtype=int)
        p_s = verts_ang[sample_idx].astype(np.float64)
        n_s = normals[sample_idx].astype(np.float64)
        ijk_plus = np.rint((p_s + n_s * step_ang - volume.origin_ang[None, :]) @ inv_axes).astype(int)
        ijk_minus = np.rint((p_s - n_s * step_ang - volume.origin_ang[None, :]) @ inv_axes).astype(int)
        ok = (
            (ijk_plus[:, 0] >= 0) & (ijk_plus[:, 0] < nx)
            & (ijk_plus[:, 1] >= 0) & (ijk_plus[:, 1] < ny)
            & (ijk_plus[:, 2] >= 0) & (ijk_plus[:, 2] < nz)
            & (ijk_minus[:, 0] >= 0) & (ijk_minus[:, 0] < nx)
            & (ijk_minus[:, 1] >= 0) & (ijk_minus[:, 1] < ny)
            & (ijk_minus[:, 2] >= 0) & (ijk_minus[:, 2] < nz)
        )
        if np.any(ok):
            ip = ijk_plus[ok]
            im = ijk_minus[ok]
            val_diff = (
                volume.values[ip[:, 0], ip[:, 1], ip[:, 2]].astype(np.float64)
                - volume.values[im[:, 0], im[:, 1], im[:, 2]].astype(np.float64)
            )
            mean_diff = float(np.mean(val_diff))
            inward = (mean_diff > 0.0) if (level > 0.0) else (mean_diff < 0.0)
            if inward:
                faces = faces[:, [0, 2, 1]].copy()
                normals = -normals
    except np.linalg.LinAlgError:
        pass

    return verts_ang, faces, normals


def extract_isosurface_mesh(
    volume: VolumeGridData,
    isovalue: float,
    *,
    dual_sign: bool = True,
    pos_color: str = "#2F74B5",
    neg_color: str = "#C94A4A",
    opacity: float = 0.60,
    style: str = "translucent",
    visible: bool = True,
    max_triangles_per_lobe: int = 160000,
    smooth_iterations: int = 20,
    cubic_interpolate: bool = True,
) -> IsosurfaceMesh:
    """Extract smooth positive (+isovalue) and optional negative (-isovalue) isosurface meshes."""
    iso = abs(float(isovalue))
    if iso <= 1e-12:
        iso = 1e-5
    pv, pf, pn = _extract_single_lobe_vtk(
        volume,
        +iso,
        max_triangles=max_triangles_per_lobe,
        smooth_iterations=smooth_iterations,
        cubic_interpolate=cubic_interpolate,
    )
    if dual_sign:
        nv, nf, nn = _extract_single_lobe_vtk(
            volume,
            -iso,
            max_triangles=max_triangles_per_lobe,
            smooth_iterations=smooth_iterations,
            cubic_interpolate=cubic_interpolate,
        )
    else:
        nv = np.zeros((0, 3), dtype=np.float32)
        nf = np.zeros((0, 3), dtype=np.int32)
        nn = np.zeros((0, 3), dtype=np.float32)
    return IsosurfaceMesh(
        pos_verts=pv,
        pos_faces=pf,
        pos_normals=pn,
        neg_verts=nv,
        neg_faces=nf,
        neg_normals=nn,
        isovalue=iso,
        pos_color=pos_color,
        neg_color=neg_color,
        opacity=max(0.08, min(1.0, float(opacity))),
        style=style if style in ("translucent", "solid", "wireframe") else "translucent",
        visible=bool(visible),
        label=volume.label,
    )


__all__ = [
    "CUBE_EXTENSIONS",
    "MOLDEN_EXTENSIONS",
    "CubeDataset",
    "GTOShell",
    "IsosurfaceMesh",
    "MoldenDataset",
    "MoldenMO",
    "VolumeGridData",
    "evaluate_molden_orbital",
    "extract_isosurface_mesh",
    "is_cube_file",
    "is_molden_file",
    "parse_cube_file",
    "parse_molden_file",
]
