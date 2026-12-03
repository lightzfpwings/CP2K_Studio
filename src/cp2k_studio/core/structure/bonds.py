"""Covalent bond perception (intra-cell & PBC) and connected molecule component queries."""

from __future__ import annotations

from collections import deque
from typing import Dict, List, Sequence, Set, Tuple, Union

import numpy as np

from .elements import get_element_visuals
from .models import StructureData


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
    """Covalent-radii bond perception with periodic boundary images `(i, j, (sa, sb, sc))`."""
    n = structure.natoms
    if n < 1 or n > 12000:
        return []
    if n == 1 and not (structure.has_cell and any(structure.pbc)):
        return []

    radii = np.array([get_element_visuals(sym)[0] for sym in structure.symbols], dtype=float)
    pos = structure.positions
    min_d2 = min_dist * min_dist

    bonds: List[Tuple[int, int, Tuple[int, int, int]]] = []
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
                    if gi < gj or (gi == gj and sh > (0, 0, 0)):
                        bonds.append((gi, gj, sh))

    return bonds
