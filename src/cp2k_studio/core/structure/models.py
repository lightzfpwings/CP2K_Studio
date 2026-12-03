"""Core atomic structure models, unit/cell parsing helpers, and geometry measurements."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple, Union

import numpy as np

PathLike = Union[str, Path]

BOHR_TO_ANGSTROM = 0.529177210903
_SUBSCRIPT_MAP = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")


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

        return Atoms(
            symbols=list(self.symbols),
            positions=np.array(self.positions, dtype=float),
            cell=self.cell if self.has_cell else None,
            pbc=self.pbc if self.has_cell else (False, False, False),
        )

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


@dataclass
class DisplayScene:
    """Resolved 3D visualization scene with supercell tiles and optional PBC bond completion."""

    positions: np.ndarray = field(default_factory=lambda: np.zeros((0, 3), dtype=float))
    symbols: List[str] = field(default_factory=list)
    orig_indices: List[int] = field(default_factory=list)
    roles: List[int] = field(default_factory=list)
    bonds: List[Tuple[int, int]] = field(default_factory=list)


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
