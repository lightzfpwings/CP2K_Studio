"""Bond perception, periodic boundary unwrapping, molecule components, and DisplayScene builder."""

from __future__ import annotations

from collections import deque
from typing import Dict, List, Optional, Sequence, Set, Tuple

import numpy as np

from .models import DisplayScene, StructureData, get_element_visuals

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
