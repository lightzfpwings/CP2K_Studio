"""Bidirectional bridge between CP2K AST (&CELL/&COORD/&KIND/&FIXED_ATOMS) and ASE/NumPy structures."""

from __future__ import annotations

import math
import re
from collections import Counter, deque
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple, Union

import numpy as np
from cp2k_tools import Document, KeyValueNode, SectionNode

from cp2k_studio.core.color_packs import (
    DEFAULT_ELEMENT_HEX,
    get_color_pack_manager,
)

PathLike = Union[str, Path]

BOHR_TO_ANGSTROM = 0.529177210903

# Fallback covalent radii (Å) and curated matte scientific RGB colors
_DEFAULT_RADIUS = 0.77
_DEFAULT_COLOR = (0.67, 0.53, 0.73)  # Soft muted lavender fallback

# Built-in matte ceramic palette (sourced from color_packs.py; extensible via external color packs)
MATTE_ELEMENT_HEX: Dict[str, str] = DEFAULT_ELEMENT_HEX

# Schematic ball-and-stick display radii (Å) tuned for balanced publication proportions
BALL_DISPLAY_RADII: Dict[str, float] = {
    "H": 0.21,
    "He": 0.24,
    "B": 0.34,
    "C": 0.35,
    "N": 0.36,
    "O": 0.37,
    "F": 0.34,
    "Si": 0.43,
    "P": 0.41,
    "S": 0.41,
    "Cl": 0.40,
    "Br": 0.43,
    "I": 0.46,
}

# Standard VdW radii (Å) for space-filling mode
VDW_DISPLAY_RADII: Dict[str, float] = {
    "H": 1.10, "He": 1.40, "Li": 1.81, "Be": 1.53, "B": 1.92, "C": 1.70,
    "N": 1.55, "O": 1.52, "F": 1.47, "Ne": 1.54, "Na": 2.27, "Mg": 1.73,
    "Al": 1.84, "Si": 2.10, "P": 1.80, "S": 1.80, "Cl": 1.75, "Ar": 1.88,
    "K": 2.75, "Ca": 2.31, "Ti": 2.15, "Cr": 2.05, "Mn": 2.05, "Fe": 2.05,
    "Co": 2.00, "Ni": 2.00, "Cu": 2.00, "Zn": 2.10, "Br": 2.02, "Ag": 2.10,
    "I": 1.98, "Pt": 2.05, "Au": 2.10, "Pb": 2.02,
}


_SUBSCRIPT_MAP = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")

# Sensible default valence electron counts for common MOLOPT-SR-GTH / GTH-PBE kinds
_DEFAULT_GTH_Q: Dict[str, int] = {
    "H": 1, "He": 2, "Li": 3, "Be": 4, "B": 3, "C": 4, "N": 5, "O": 6, "F": 7, "Ne": 8,
    "Na": 9, "Mg": 10, "Al": 3, "Si": 4, "P": 5, "S": 6, "Cl": 7, "Ar": 8,
    "K": 9, "Ca": 10, "Ti": 12, "V": 13, "Cr": 14, "Mn": 15, "Fe": 16, "Co": 17,
    "Ni": 18, "Cu": 11, "Zn": 12, "Ga": 13, "Ge": 4, "As": 5, "Se": 6, "Br": 7,
    "Ag": 11, "Cd": 12, "In": 13, "Sn": 4, "I": 7, "Pt": 18, "Au": 11, "Pb": 4,
}


def _strip_unit_prefix(raw: str) -> Tuple[Optional[str], str]:
    """Extract optional leading `[unit]` token from a CP2K value string."""
    s = raw.strip()
    m = re.match(r"^\[([^\]]+)\]\s*(.*)$", s)
    if m:
        return m.group(1).strip().lower(), m.group(2).strip()
    return None, s


def _unit_scale_to_angstrom(unit: Optional[str]) -> float:
    if not unit:
        return 1.0
    u = unit.lower()
    if u in ("bohr", "au", "a.u.", "a0"):
        return BOHR_TO_ANGSTROM
    if u in ("nm", "nanometer"):
        return 10.0
    if u in ("pm", "picometer"):
        return 0.01
    return 1.0


def _parse_floats(raw: str, count: int) -> Optional[List[float]]:
    unit, rest = _strip_unit_prefix(raw)
    scale = _unit_scale_to_angstrom(unit)
    tokens = rest.replace("D", "E").replace("d", "e").split()
    if len(tokens) < count:
        return None
    try:
        vals = [float(tokens[i]) * scale for i in range(count)]
    except ValueError:
        return None
    return vals


def _parse_bool(raw: Optional[str], default: bool = False) -> bool:
    if raw is None:
        return default
    s = raw.strip().upper()
    if s in ("", "T", "TRUE", ".TRUE.", "YES", "ON", "1"):
        return True
    if s in ("F", "FALSE", ".FALSE.", "NO", "OFF", "0"):
        return False
    return default


def _normalize_element(kind_label: str, kind_map: Dict[str, str]) -> str:
    upper = kind_label.strip().upper()
    if upper in kind_map:
        raw_el = kind_map[upper]
    else:
        raw_el = re.sub(r"[^A-Za-z].*$", "", kind_label.strip()) or kind_label.strip()
    if not raw_el:
        return "X"
    return raw_el[0].upper() + raw_el[1:].lower()


def _cell_from_abc_angles(abc: Sequence[float], angles: Sequence[float]) -> np.ndarray:
    a, b, c = [float(x) for x in abc]
    alpha, beta, gamma = [math.radians(float(x)) for x in angles]
    cos_a, cos_b, cos_g = math.cos(alpha), math.cos(beta), math.cos(gamma)
    sin_g = math.sin(gamma)
    if abs(sin_g) < 1e-12:
        sin_g = 1.0

    va = [a, 0.0, 0.0]
    vb = [b * cos_g, b * sin_g, 0.0]
    cx = c * cos_b
    cy = c * (cos_a - cos_b * cos_g) / sin_g
    cz_sq = max(0.0, c * c - cx * cx - cy * cy)
    vc = [cx, cy, math.sqrt(cz_sq)]
    return np.array([va, vb, vc], dtype=float)


def _parse_periodic(raw: Optional[str]) -> Tuple[bool, bool, bool]:
    if not raw:
        return (True, True, True)
    val = raw.strip().upper()
    if val == "NONE":
        return (False, False, False)
    return ("X" in val, "Y" in val, "Z" in val)


def _format_periodic(pbc: Tuple[bool, bool, bool]) -> str:
    axes = "".join(ax for ax, flag in zip(("X", "Y", "Z"), pbc) if flag)
    return axes or "NONE"


def parse_fixed_atoms_list(tokens: Sequence[str]) -> Set[int]:
    """Parse CP2K 1-based FIXED_ATOMS LIST tokens (supports `1..10`) to 0-based indices."""
    out: Set[int] = set()
    for token in tokens:
        part = token.strip()
        if not part:
            continue
        if ".." in part:
            lo_s, _, hi_s = part.partition("..")
            try:
                lo, hi = int(lo_s), int(hi_s)
            except ValueError:
                continue
            if lo <= hi:
                for idx in range(max(1, lo), hi + 1):
                    out.add(idx - 1)
        else:
            try:
                idx = int(part)
            except ValueError:
                continue
            if idx >= 1:
                out.add(idx - 1)
    return out


def format_fixed_atoms_list(indices_0based: Iterable[int]) -> str:
    """Format 0-based atom indices into compact CP2K 1-based LIST string (e.g. `1..5 8 10..12`)."""
    sorted_1 = sorted({i + 1 for i in indices_0based if i >= 0})
    if not sorted_1:
        return ""
    ranges: List[str] = []
    start = prev = sorted_1[0]
    for cur in sorted_1[1:]:
        if cur == prev + 1:
            prev = cur
        else:
            ranges.append(f"{start}..{prev}" if prev - start >= 2 else (" ".join(str(x) for x in range(start, prev + 1))))
            start = prev = cur
    ranges.append(f"{start}..{prev}" if prev - start >= 2 else (" ".join(str(x) for x in range(start, prev + 1))))
    return " ".join(ranges)


@dataclass
class StructureData:
    """Lightweight representation of a CP2K atomic structure."""

    symbols: List[str] = field(default_factory=list)
    kinds: List[str] = field(default_factory=list)
    positions: np.ndarray = field(default_factory=lambda: np.zeros((0, 3), dtype=float))
    cell: Optional[np.ndarray] = None  # shape (3, 3), row vectors [A; B; C] in Angstrom
    pbc: Tuple[bool, bool, bool] = (False, False, False)
    fixed_indices: Set[int] = field(default_factory=set)
    charges: List[Optional[float]] = field(default_factory=list)
    source_note: str = "Empty"

    @property
    def natoms(self) -> int:
        return len(self.symbols)

    @property
    def has_cell(self) -> bool:
        return self.cell is not None and self.cell.shape == (3, 3) and float(np.linalg.norm(self.cell)) > 1e-8

    @property
    def formula(self) -> str:
        if not self.symbols:
            return "—"
        counts = Counter(self.symbols)
        ordered: List[str] = []
        if "C" in counts:
            ordered.append("C")
            if "H" in counts:
                ordered.append("H")
        for sym in sorted(counts):
            if sym not in ordered:
                ordered.append(sym)
        return "".join(f"{s}{counts[s] if counts[s] > 1 else ''}" for s in ordered)

    @property
    def formula_pretty(self) -> str:
        """Return chemical formula with crisp Unicode subscripts (e.g. `C₇₈H₆₀N₁₈O₁₂`, `H₂O`)."""
        raw = self.formula
        if raw == "—":
            return raw
        return raw.translate(_SUBSCRIPT_MAP)

    def species_counts(self) -> Dict[str, int]:
        return dict(Counter(self.symbols))

    def cell_lengths_angles(self) -> Optional[Tuple[float, float, float, float, float, float, float]]:
        """Return `(a, b, c, alpha, beta, gamma, volume)` in Å / degrees / Å³."""
        if not self.has_cell or self.cell is None:
            return None
        va, vb, vc = self.cell[0], self.cell[1], self.cell[2]
        a = float(np.linalg.norm(va))
        b = float(np.linalg.norm(vb))
        c = float(np.linalg.norm(vc))
        if min(a, b, c) < 1e-8:
            return None

        def _angle(u: np.ndarray, v: np.ndarray, lu: float, lv: float) -> float:
            cos_t = float(np.clip(np.dot(u, v) / (lu * lv), -1.0, 1.0))
            return math.degrees(math.acos(cos_t))

        alpha = _angle(vb, vc, b, c)
        beta = _angle(va, vc, a, c)
        gamma = _angle(va, vb, a, b)
        volume = abs(float(np.linalg.det(self.cell)))
        return (a, b, c, alpha, beta, gamma, volume)

    def to_ase_atoms(self):
        from ase import Atoms

        atoms = Atoms(
            symbols=list(self.symbols),
            positions=np.array(self.positions, dtype=float),
            cell=self.cell if self.has_cell else None,
            pbc=self.pbc if self.has_cell else (False, False, False),
        )
        return atoms

    @classmethod
    def from_ase_atoms(
        cls,
        atoms,
        *,
        fixed_indices: Optional[Set[int]] = None,
        source_note: str = "Imported",
    ) -> "StructureData":
        symbols = list(atoms.get_chemical_symbols())
        positions = np.array(atoms.get_positions(), dtype=float).reshape((-1, 3))
        raw_cell = np.array(atoms.get_cell(), dtype=float)
        has_cell = raw_cell.shape == (3, 3) and float(np.linalg.norm(raw_cell)) > 1e-8
        pbc_raw = tuple(bool(x) for x in atoms.get_pbc())
        pbc = (pbc_raw[0], pbc_raw[1], pbc_raw[2]) if has_cell else (False, False, False)
        charges: List[Optional[float]] = []
        try:
            init_q = atoms.get_initial_charges()
            if init_q is not None and len(init_q) == len(symbols) and any(abs(float(q)) > 1e-12 for q in init_q):
                charges = [float(q) for q in init_q]
        except Exception:
            charges = []
        return cls(
            symbols=symbols,
            kinds=list(symbols),
            positions=positions,
            cell=raw_cell if has_cell else None,
            pbc=pbc,
            fixed_indices=set(fixed_indices or ()),
            charges=charges,
            source_note=source_note,
        )


_ASE_DATA_CACHE: Optional[Tuple[Dict[str, int], np.ndarray, np.ndarray]] = None
_VISUALS_CACHE: Dict[Tuple[int, str], Tuple[float, Tuple[float, float, float]]] = {}


def _get_ase_element_tables() -> Optional[Tuple[Dict[str, int], np.ndarray, np.ndarray]]:
    global _ASE_DATA_CACHE
    if _ASE_DATA_CACHE is not None:
        return _ASE_DATA_CACHE
    try:
        from ase.data import atomic_numbers, covalent_radii
        from ase.data.colors import jmol_colors

        _ASE_DATA_CACHE = (atomic_numbers, covalent_radii, jmol_colors)
        return _ASE_DATA_CACHE
    except Exception:
        return None


def get_element_visuals(symbol: str) -> Tuple[float, Tuple[float, float, float]]:
    """Return `(covalent_radius_angstrom, (r, g, b))` honoring the active ColorPack (O(1) cached)."""
    mgr = get_color_pack_manager()
    cache_key = (id(mgr.current_pack), symbol)
    cached = _VISUALS_CACHE.get(cache_key)
    if cached is not None:
        return cached

    cov_rad = _DEFAULT_RADIUS
    resolved_rgb = mgr.resolve_element_rgb(symbol)
    rgb = resolved_rgb if resolved_rgb is not None else _DEFAULT_COLOR

    tables = _get_ase_element_tables()
    if tables is not None:
        atomic_numbers, covalent_radii, jmol_colors = tables
        z = atomic_numbers.get(symbol, 0)
        if z > 0:
            if z < len(covalent_radii) and covalent_radii[z] > 0.1:
                cov_rad = float(covalent_radii[z])
            if resolved_rgb is None:
                raw = tuple(float(c) for c in jmol_colors[z])
                luma = 0.2126 * raw[0] + 0.7152 * raw[1] + 0.0722 * raw[2]
                rgb = (
                    0.78 * raw[0] + 0.22 * luma,
                    0.78 * raw[1] + 0.22 * luma,
                    0.78 * raw[2] + 0.22 * luma,
                )

    if len(_VISUALS_CACHE) > 2048:
        _VISUALS_CACHE.clear()
    _VISUALS_CACHE[cache_key] = (cov_rad, rgb)
    return cov_rad, rgb


def get_display_radius(symbol: str, model: str) -> float:
    """Return schematic display radius (Å) for `ball-and-stick`, `space-filling`, or `stick`."""
    if model == "space-filling":
        if symbol in VDW_DISPLAY_RADII:
            return VDW_DISPLAY_RADII[symbol]
        cov_r, _ = get_element_visuals(symbol)
        return max(1.3, cov_r * 1.9)
    if model == "stick":
        return 0.13
    if model == "wireframe":
        return 0.0
    if symbol in BALL_DISPLAY_RADII:
        return BALL_DISPLAY_RADII[symbol]
    cov_r, _ = get_element_visuals(symbol)
    return min(0.46, max(0.28, cov_r * 0.34))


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
        from cp2k_tools import CP2KPlugin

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


def find_molecule_component(
    natoms: int,
    seed_index: int,
    bonds: Sequence[Union[Tuple[int, int], Tuple[int, int, Tuple[int, int, int]]]],
) -> List[int]:
    """Return sorted 0-based atom indices in the same covalently bonded molecule as `seed_index`."""
    if natoms <= 0 or not (0 <= seed_index < natoms):
        return []
    adj: List[List[int]] = [[] for _ in range(natoms)]
    for entry in bonds:
        i, j = int(entry[0]), int(entry[1])
        if 0 <= i < natoms and 0 <= j < natoms and i != j:
            adj[i].append(j)
            adj[j].append(i)

    visited: Set[int] = {seed_index}
    q: deque[int] = deque([seed_index])
    while q:
        u = q.popleft()
        for v in adj[u]:
            if v not in visited:
                visited.add(v)
                q.append(v)
    return sorted(visited)


def compute_component_unwrap_shifts(
    natoms: int,
    component: Sequence[int],
    pbc_bonds: Sequence[Tuple[int, int, Tuple[int, int, int]]],
) -> Dict[int, Tuple[int, int, int]]:
    """Compute integer lattice shifts to unwrap a single connected molecule into an intact cluster."""
    comp_set = set(component)
    if not comp_set:
        return {}
    adj: Dict[int, List[Tuple[int, Tuple[int, int, int]]]] = {i: [] for i in comp_set}
    for i, j, (sa, sb, sc) in pbc_bonds:
        if i in comp_set and j in comp_set:
            adj[i].append((j, (sa, sb, sc)))
            adj[j].append((i, (-sa, -sb, -sc)))

    root = component[0]
    shifts: Dict[int, Tuple[int, int, int]] = {root: (0, 0, 0)}
    q: deque[int] = deque([root])
    while q:
        u = q.popleft()
        su = shifts[u]
        for v, dsh in adj[u]:
            if v not in shifts:
                shifts[v] = (su[0] + dsh[0], su[1] + dsh[1], su[2] + dsh[2])
                q.append(v)
    for idx in comp_set:
        shifts.setdefault(idx, (0, 0, 0))
    return shifts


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


def _intra_pair_bonds(
    pos: np.ndarray,
    radii: np.ndarray,
    scale: float,
    min_d2: float,
) -> Tuple[List[int], List[int]]:
    """Fast intra-cell covalent bond finder: BLAS Gram matrix for N<=500, cKDTree for large N."""
    n = len(pos)
    if n < 2:
        return [], []
    if n > 500:
        try:
            from scipy.spatial import cKDTree

            max_cut = float(2.0 * radii.max() * scale)
            tree = cKDTree(pos)
            pairs = tree.query_pairs(r=max_cut, output_type="ndarray")
            if len(pairs) == 0:
                return [], []
            i_arr = pairs[:, 0]
            j_arr = pairs[:, 1]
            diff = pos[i_arr] - pos[j_arr]
            d2 = np.einsum("ij,ij->i", diff, diff)
            cut = (radii[i_arr] + radii[j_arr]) * scale
            keep = (d2 > min_d2) & (d2 <= cut * cut)
            return i_arr[keep].tolist(), j_arr[keep].tolist()
        except ImportError:
            pass

    # BLAS-accelerated squared Euclidean distance (3x less memory than (N, N, 3) broadcast)
    sq = np.einsum("ij,ij->i", pos, pos)
    dist2 = sq[:, None] + sq[None, :] - 2.0 * (pos @ pos.T)
    cut = (radii[:, None] + radii[None, :]) * scale
    upper = np.triu((dist2 > min_d2) & (dist2 <= cut * cut), k=1)
    ii, jj = np.nonzero(upper)
    return ii.tolist(), jj.tolist()


def compute_bonds(
    structure: StructureData,
    *,
    scale: float = 1.22,
    min_dist: float = 0.45,
) -> List[Tuple[int, int]]:
    """Fast covalent-radii intra-cell bond perception for visualization."""
    n = structure.natoms
    if n < 2 or n > 12000:
        return []

    radii = np.array([get_element_visuals(sym)[0] for sym in structure.symbols], dtype=float)
    ii, jj = _intra_pair_bonds(structure.positions, radii, scale, min_dist * min_dist)
    return list(zip(ii, jj))


def compute_periodic_bonds(
    structure: StructureData,
    *,
    scale: float = 1.22,
    min_dist: float = 0.45,
) -> List[Tuple[int, int, Tuple[int, int, int]]]:
    """Covalent-radii bond perception with periodic boundary images `(i, j, (sa, sb, sc))`.

    Each undirected bond is returned once: atom `i` in cell `(0, 0, 0)` is bonded to
    atom `j` in cell `(sa, sb, sc)`. When the structure has no periodic cell, all shifts
    are `(0, 0, 0)` and the result matches `compute_bonds`.
    """
    n = structure.natoms
    if n < 1 or n > 12000:
        return []
    if n == 1 and not (structure.has_cell and any(structure.pbc)):
        return []

    radii = np.array([get_element_visuals(sym)[0] for sym in structure.symbols], dtype=float)
    pos = structure.positions
    min_d2 = min_dist * min_dist

    bonds: List[Tuple[int, int, Tuple[int, int, int]]] = []
    # 1. Intra-cell bonds (shift = (0, 0, 0))
    if n >= 2:
        ii, jj = _intra_pair_bonds(pos, radii, scale, min_d2)
        for i, j in zip(ii, jj):
            bonds.append((i, j, (0, 0, 0)))

    if not (structure.has_cell and structure.cell is not None and any(structure.pbc)):
        return bonds

    cell = structure.cell
    try:
        inv_cell = np.linalg.inv(cell)
    except np.linalg.LinAlgError:
        return bonds

    frac = pos @ inv_cell
    max_cut = float(2.0 * radii.max() * scale)
    pad = max_cut * np.linalg.norm(inv_cell, axis=0)
    f_min = frac.min(axis=0)
    f_max = frac.max(axis=0)

    ranges = [(-1, 0, 1) if flag else (0,) for flag in structure.pbc]
    for sa in ranges[0]:
        for sb in ranges[1]:
            for sc in ranges[2]:
                if sa == 0 and sb == 0 and sc == 0:
                    continue
                sh = (sa, sb, sc)
                s_vec = np.array([sa, sb, sc], dtype=float)
                # Fast Cauchy-Schwarz slab filter: keep only atoms that can possibly bond across `sh`
                mask_i = np.ones(n, dtype=bool)
                mask_j = np.ones(n, dtype=bool)
                for k in range(3):
                    lo_i = f_min[k] + s_vec[k] - pad[k]
                    hi_i = f_max[k] + s_vec[k] + pad[k]
                    mask_i &= (frac[:, k] >= lo_i) & (frac[:, k] <= hi_i)

                    lo_j = f_min[k] - s_vec[k] - pad[k]
                    hi_j = f_max[k] - s_vec[k] + pad[k]
                    mask_j &= (frac[:, k] >= lo_j) & (frac[:, k] <= hi_j)

                idx_i = np.nonzero(mask_i)[0]
                idx_j = np.nonzero(mask_j)[0]
                if len(idx_i) == 0 or len(idx_j) == 0:
                    continue

                shift_cart = sa * cell[0] + sb * cell[1] + sc * cell[2]
                diff = (pos[idx_j][None, :, :] + shift_cart) - pos[idx_i][:, None, :]
                d2 = np.einsum("ijk,ijk->ij", diff, diff)
                cut = (radii[idx_i][:, None] + radii[idx_j][None, :]) * scale
                hit_i, hit_j = np.nonzero((d2 > min_d2) & (d2 <= cut * cut))
                for li, lj in zip(hit_i.tolist(), hit_j.tolist()):
                    gi = int(idx_i[li])
                    gj = int(idx_j[lj])
                    # Canonical undirected deduplication
                    if gi < gj or (gi == gj and sh > (0, 0, 0)):
                        bonds.append((gi, gj, sh))

    return bonds


@dataclass
class DisplayScene:
    """Resolved 3D visualization scene with supercell tiles and optional PBC bond completion."""

    positions: np.ndarray = field(default_factory=lambda: np.zeros((0, 3), dtype=float))
    symbols: List[str] = field(default_factory=list)
    orig_indices: List[int] = field(default_factory=list)
    # Role: 0 = primary unit-cell atom, 1 = periodic boundary completion, 2 = supercell ghost
    roles: List[int] = field(default_factory=list)
    bonds: List[Tuple[int, int]] = field(default_factory=list)


def _build_directed_pbc_adj(
    natoms: int,
    pbc_bonds: Sequence[Tuple[int, int, Tuple[int, int, int]]],
) -> List[List[Tuple[int, Tuple[int, int, int]]]]:
    adj: List[List[Tuple[int, Tuple[int, int, int]]]] = [[] for _ in range(natoms)]
    for i, j, (sa, sb, sc) in pbc_bonds:
        adj[i].append((j, (sa, sb, sc)))
        adj[j].append((i, (-sa, -sb, -sc)))
    return adj


def _compute_unwrap_shifts(
    natoms: int,
    adj: Sequence[Sequence[Tuple[int, Tuple[int, int, int]]]],
) -> List[Tuple[int, int, int]]:
    """Two-level minimum-hop unwrap: exhaust intra-cell components before crossing PBC edges.

    - Finite 0D molecules split across periodic walls become 100% intact with minimum displacement.
    - Detached boundary atoms/caps (e.g. wrapped terminal H atoms on a COF/MOF) snap onto their
      bonded parent fragment without tearing intact intra-cell frameworks apart.
    """
    comp_id = [-1] * natoms
    intra_comps: List[List[int]] = []
    for i in range(natoms):
        if comp_id[i] != -1:
            continue
        cid = len(intra_comps)
        q: deque[int] = deque([i])
        comp_id[i] = cid
        members: List[int] = []
        while q:
            u = q.popleft()
            members.append(u)
            for v, dsh in adj[u]:
                if dsh == (0, 0, 0) and comp_id[v] == -1:
                    comp_id[v] = cid
                    q.append(v)
        intra_comps.append(members)

    atom_shift: List[Optional[Tuple[int, int, int]]] = [None] * natoms
    for cid in sorted(range(len(intra_comps)), key=lambda c: len(intra_comps[c]), reverse=True):
        root = intra_comps[cid][0]
        if atom_shift[root] is not None:
            continue
        atom_shift[root] = (0, 0, 0)
        cur_layer: deque[int] = deque([root])
        next_layer: deque[Tuple[int, int, Tuple[int, int, int]]] = deque()
        while cur_layer or next_layer:
            while cur_layer:
                u = cur_layer.popleft()
                su = atom_shift[u]
                assert su is not None
                for v, dsh in adj[u]:
                    if dsh == (0, 0, 0) and atom_shift[v] is None:
                        atom_shift[v] = su
                        cur_layer.append(v)
                    elif dsh != (0, 0, 0) and atom_shift[v] is None:
                        next_layer.append((u, v, dsh))
            while not cur_layer and next_layer:
                pu, pv, pdsh = next_layer.popleft()
                if atom_shift[pv] is None:
                    psu = atom_shift[pu]
                    assert psu is not None
                    atom_shift[pv] = (psu[0] + pdsh[0], psu[1] + pdsh[1], psu[2] + pdsh[2])
                    cur_layer.append(pv)

    return [s if s is not None else (0, 0, 0) for s in atom_shift]


def _shortest_periodic_cycles(
    adj: Sequence[Sequence[Tuple[int, Tuple[int, int, int]]]],
    u_node: Tuple[int, Tuple[int, int, int]],
    v_node: Tuple[int, Tuple[int, int, int]],
    *,
    max_len: int = 8,
    max_states: int = 300,
) -> List[List[Tuple[int, Tuple[int, int, int]]]]:
    """Find all shortest chemical rings (length <= `max_len`) containing edge `u_node -- v_node`."""
    q: deque[Tuple[Tuple[int, Tuple[int, int, int]], List[Tuple[int, Tuple[int, int, int]]]]] = deque(
        [(v_node, [u_node, v_node])]
    )
    dist: Dict[Tuple[int, Tuple[int, int, int]], int] = {v_node: 1}
    best_len: Optional[int] = None
    cycles: List[List[Tuple[int, Tuple[int, int, int]]]] = []
    expanded = 0

    while q and expanded < max_states:
        cur, path = q.popleft()
        if best_len is not None and len(path) > best_len:
            break
        if len(path) > max_len:
            continue
        expanded += 1
        ci, csh = cur
        for nj, dsh in adj[ci]:
            nxt = (nj, (csh[0] + dsh[0], csh[1] + dsh[1], csh[2] + dsh[2]))
            if len(path) == 2 and nxt == u_node:
                continue
            if nxt == u_node:
                best_len = len(path)
                cycles.append(path)
                continue
            if nxt not in dist or dist[nxt] == len(path):
                dist[nxt] = len(path)
                q.append((nxt, path + [nxt]))
    return cycles


def _collect_pendant_group(
    adj: Sequence[Sequence[Tuple[int, Tuple[int, int, int]]]],
    anchor: Tuple[int, Tuple[int, int, int]],
    start: Tuple[int, Tuple[int, int, int]],
    forbidden: Set[Tuple[int, Tuple[int, int, int]]],
    *,
    max_size: int = 6,
) -> Optional[Set[Tuple[int, Tuple[int, int, int]]]]:
    """Return a small finite terminal substituent (e.g. -H, -OH, -CH3, -OCH3) or None if framework."""
    q: deque[Tuple[int, Tuple[int, int, int]]] = deque([start])
    group: Set[Tuple[int, Tuple[int, int, int]]] = {start}
    while q:
        ci, csh = q.popleft()
        for nj, dsh in adj[ci]:
            nxt = (nj, (csh[0] + dsh[0], csh[1] + dsh[1], csh[2] + dsh[2]))
            if nxt == anchor:
                continue
            if nxt in forbidden:
                return None
            if nxt not in group:
                group.add(nxt)
                if len(group) > max_size:
                    return None
                q.append(nxt)
    return group


def should_auto_complete_bonds(
    structure: StructureData,
    pbc_bonds: Optional[Sequence[Tuple[int, int, Tuple[int, int, int]]]] = None,
    *,
    boundary_tol_angstrom: float = 0.01,
) -> bool:
    """Decide whether `Complete` periodic bond display should be enabled automatically.

    Rules:
    1. Only applies to periodic systems with a valid unit cell.
    2. If any atom protrudes outside the unit cell (along a periodic axis) while already
       having at least one intra-cell chemical bond, do NOT auto-enable `Complete`.
    3. Otherwise, enable `Complete` if and only if at least one atom is completely unbonded
       within the raw unit cell (degree 0) yet forms at least one bond upon periodic expansion.
    """
    n = structure.natoms
    if n == 0 or not (structure.has_cell and structure.cell is not None and any(structure.pbc)):
        return False

    bonds_3d = list(pbc_bonds) if pbc_bonds is not None else compute_periodic_bonds(structure)
    if not bonds_3d:
        return False

    intra_deg = [0] * n
    pbc_deg = [0] * n
    for i, j, sh in bonds_3d:
        if 0 <= i < n and 0 <= j < n:
            pbc_deg[i] += 1
            pbc_deg[j] += 1
            if sh == (0, 0, 0):
                intra_deg[i] += 1
                intra_deg[j] += 1

    cell = structure.cell
    try:
        inv_cell = np.linalg.inv(cell)
    except np.linalg.LinAlgError:
        return False

    frac = structure.positions @ inv_cell
    pbc_axes = [k for k, flag in enumerate(structure.pbc) if flag]
    axis_tols = [
        min(1e-2, max(1e-4, boundary_tol_angstrom / max(float(np.linalg.norm(cell[k])), 1e-6)))
        for k in pbc_axes
    ]

    for i in range(n):
        if intra_deg[i] < 1:
            continue
        for k, tol in zip(pbc_axes, axis_tols):
            fk = float(frac[i, k])
            if fk < -tol or fk > 1.0 + tol:
                return False

    return any(intra_deg[i] == 0 and pbc_deg[i] > 0 for i in range(n))


def build_display_scene(
    structure: StructureData,
    *,
    repeat: Tuple[int, int, int] = (1, 1, 1),
    complete_bonds: bool = False,
    pbc_bonds: Optional[Sequence[Tuple[int, int, Tuple[int, int, int]]]] = None,
) -> DisplayScene:
    """Build display atoms & bonds with PBC-aware supercell linking and optional bond completion.

    When `complete_bonds=True` on a periodic structure:
    1. Unwraps split 0D molecules and detached boundary atoms/caps cleanly into intact fragments.
    2. Completes any remaining framework bonds crossing outer cell boundaries, closing severed
       rings (length <= 8, e.g. benzene/triazine) and attaching small terminal substituents
       (e.g. -H, -OH, -CH3, -OCH3) so no dangling half-rings remain.
    """
    n = structure.natoms
    if n == 0:
        return DisplayScene()

    has_pbc = bool(structure.has_cell and structure.cell is not None and any(structure.pbc))
    cell = structure.cell if structure.has_cell and structure.cell is not None else None
    bonds_3d = list(pbc_bonds) if pbc_bonds is not None else compute_periodic_bonds(structure)
    adj = _build_directed_pbc_adj(n, bonds_3d)

    if complete_bonds and has_pbc:
        unwrap_shifts = _compute_unwrap_shifts(n, adj)
    else:
        unwrap_shifts = [(0, 0, 0)] * n

    rx, ry, rz = repeat if cell is not None else (1, 1, 1)
    tiles = [
        (ix, iy, iz)
        for ix in range(max(1, rx))
        for iy in range(max(1, ry))
        for iz in range(max(1, rz))
    ]

    # Map (orig_idx, lattice_shift) -> role (0=primary, 1=boundary completion, 2=supercell ghost)
    node_roles: Dict[Tuple[int, Tuple[int, int, int]], int] = {}
    ordered_nodes: List[Tuple[int, Tuple[int, int, int]]] = []

    for ix, iy, iz in tiles:
        tile_role = 0 if (ix == 0 and iy == 0 and iz == 0) else 2
        for i in range(n):
            ux, uy, uz = unwrap_shifts[i]
            node = (i, (ix + ux, iy + uy, iz + uz))
            if node not in node_roles:
                node_roles[node] = tile_role
                ordered_nodes.append(node)
            elif tile_role < node_roles[node]:
                node_roles[node] = tile_role

    # Step 2: Complete remaining cross-boundary framework bonds, severed rings, and pendant groups
    if complete_bonds and has_pbc and bonds_3d:
        base_set = set(node_roles.keys())
        extra_roles: Dict[Tuple[int, Tuple[int, int, int]], int] = {}

        severed: List[Tuple[Tuple[int, Tuple[int, int, int]], Tuple[int, Tuple[int, int, int]], int]] = []
        for node in ordered_nodes:
            u, su = node
            u_role = node_roles[node]
            comp_role = 1 if u_role == 0 else 2
            for v, dsh in adj[u]:
                sv = (su[0] + dsh[0], su[1] + dsh[1], su[2] + dsh[2])
                v_node = (v, sv)
                if v_node not in base_set:
                    severed.append((node, v_node, comp_role))

        for u_node, v_node, comp_role in severed:
            if v_node not in extra_roles or comp_role < extra_roles[v_node]:
                extra_roles[v_node] = comp_role
            # Close severed chemical rings (for covalent/molecular/organic framework atoms)
            if len(adj[u_node[0]]) <= 6 and len(adj[v_node[0]]) <= 6:
                for cyc in _shortest_periodic_cycles(adj, u_node, v_node, max_len=8):
                    for cnode in cyc:
                        if cnode not in base_set:
                            if cnode not in extra_roles or comp_role < extra_roles[cnode]:
                                extra_roles[cnode] = comp_role

        # Complete small terminal pendant substituents (e.g. -H, -OH, -CH3, -OCH3) on added ring atoms
        known = base_set | set(extra_roles.keys())
        pendant_roles: Dict[Tuple[int, Tuple[int, int, int]], int] = {}
        for enode, erole in list(extra_roles.items()):
            ci, csh = enode
            if len(adj[ci]) > 6:
                continue
            for nj, dsh in adj[ci]:
                nxt = (nj, (csh[0] + dsh[0], csh[1] + dsh[1], csh[2] + dsh[2]))
                if nxt in known:
                    continue
                grp = _collect_pendant_group(adj, enode, nxt, known, max_size=6)
                if grp is not None:
                    for gnode in grp:
                        if gnode not in pendant_roles or erole < pendant_roles[gnode]:
                            pendant_roles[gnode] = erole

        for gnode, grole in pendant_roles.items():
            if gnode not in base_set:
                if gnode not in extra_roles or grole < extra_roles[gnode]:
                    extra_roles[gnode] = grole

        for enode, erole in extra_roles.items():
            node_roles[enode] = erole
            ordered_nodes.append(enode)

    # Materialize Cartesian positions, symbols, roles, and resolved bonds
    m = len(ordered_nodes)
    node_to_idx = {node: idx for idx, node in enumerate(ordered_nodes)}
    pos_out = np.empty((m, 3), dtype=float)
    syms_out: List[str] = []
    orig_out: List[int] = []
    roles_out: List[int] = []

    for out_i, (orig_i, (sa, sb, sc)) in enumerate(ordered_nodes):
        p = structure.positions[orig_i]
        if cell is not None and (sa != 0 or sb != 0 or sc != 0):
            p = p + sa * cell[0] + sb * cell[1] + sc * cell[2]
        pos_out[out_i] = p
        syms_out.append(structure.symbols[orig_i])
        orig_out.append(orig_i)
        roles_out.append(node_roles[(orig_i, (sa, sb, sc))])

    resolved_bonds_set: Set[Tuple[int, int]] = set()
    for out_i, (u, su) in enumerate(ordered_nodes):
        for v, dsh in adj[u]:
            v_node = (v, (su[0] + dsh[0], su[1] + dsh[1], su[2] + dsh[2]))
            out_j = node_to_idx.get(v_node)
            if out_j is not None and out_i < out_j:
                resolved_bonds_set.add((out_i, out_j))

    return DisplayScene(
        positions=pos_out,
        symbols=syms_out,
        orig_indices=orig_out,
        roles=roles_out,
        bonds=sorted(resolved_bonds_set),
    )


def measure_distance(positions: np.ndarray, i: int, j: int) -> float:
    return float(np.linalg.norm(positions[j] - positions[i]))


def measure_angle(positions: np.ndarray, i: int, j: int, k: int) -> float:
    v1 = positions[i] - positions[j]
    v2 = positions[k] - positions[j]
    n1, n2 = float(np.linalg.norm(v1)), float(np.linalg.norm(v2))
    if n1 < 1e-10 or n2 < 1e-10:
        return 0.0
    cos_t = float(np.clip(np.dot(v1, v2) / (n1 * n2), -1.0, 1.0))
    return math.degrees(math.acos(cos_t))


def measure_dihedral(positions: np.ndarray, i: int, j: int, k: int, l: int) -> float:
    b0 = -(positions[j] - positions[i])
    b1 = positions[k] - positions[j]
    b2 = positions[l] - positions[k]
    n1 = float(np.linalg.norm(b1))
    if n1 < 1e-10:
        return 0.0
    b1 = b1 / n1
    v = b0 - np.dot(b0, b1) * b1
    w = b2 - np.dot(b2, b1) * b1
    x = float(np.dot(v, w))
    y = float(np.dot(np.cross(b1, v), w))
    return math.degrees(math.atan2(y, x))
