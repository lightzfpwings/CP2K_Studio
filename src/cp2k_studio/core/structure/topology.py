"""Periodic boundary unwrapping, ring/pendant completion, and DisplayScene builder."""

from __future__ import annotations

from collections import deque
from typing import Dict, List, Optional, Sequence, Set, Tuple

import numpy as np

from .bonds import compute_periodic_bonds
from .models import DisplayScene, StructureData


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
    """Two-level minimum-hop unwrap: exhaust intra-cell components before crossing PBC edges."""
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
    """Decide whether `Complete` periodic bond display should be enabled automatically."""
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
    """Build display atoms & bonds with PBC-aware supercell linking and optional bond completion."""
    n = structure.natoms
    if n == 0:
        return DisplayScene()

    has_pbc = bool(structure.has_cell and structure.cell is not None and any(structure.pbc))
    cell = structure.cell if structure.has_cell and structure.cell is not None else None
    bonds_3d = list(pbc_bonds) if pbc_bonds is not None else compute_periodic_bonds(structure)
    adj = _build_directed_pbc_adj(n, bonds_3d)

    unwrap_shifts = _compute_unwrap_shifts(n, adj) if (complete_bonds and has_pbc) else [(0, 0, 0)] * n

    rx, ry, rz = repeat if cell is not None else (1, 1, 1)
    tiles = [
        (ix, iy, iz)
        for ix in range(max(1, rx))
        for iy in range(max(1, ry))
        for iz in range(max(1, rz))
    ]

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
            if len(adj[u_node[0]]) <= 6 and len(adj[v_node[0]]) <= 6:
                for cyc in _shortest_periodic_cycles(adj, u_node, v_node, max_len=8):
                    for cnode in cyc:
                        if cnode not in base_set:
                            if cnode not in extra_roles or comp_role < extra_roles[cnode]:
                                extra_roles[cnode] = comp_role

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
