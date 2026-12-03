"""Vectorized on-demand 2D projection and lazy overlay/picking cache mixin."""

from __future__ import annotations

from typing import List, Optional, Tuple

import numpy as np

from cp2k_studio.core.structure import get_display_radius


class _MatteProjectionMixin:
    """Computes and caches screen-space atom/bond projections for picking and label placement."""

    def _ensure_projected_arrays(self) -> Tuple[Optional[np.ndarray], Optional[np.ndarray]]:
        scene = self._display_scene
        m = len(scene.symbols)
        if m == 0:
            self._proj_coords_np = np.zeros((0, 3), dtype=np.float64)
            self._proj_radii_np = np.zeros((0,), dtype=np.float64)
            self._pickable_mask_np = np.zeros((0,), dtype=bool)
            return self._proj_coords_np, self._proj_radii_np

        w = float(self._last_frame_w) if self._last_frame_w > 1.0 else float(max(1, self.width()))
        h = float(self._last_frame_h) if self._last_frame_h > 1.0 else float(max(1, self.height()))
        if self._mol_drag_frame is not None:
            center = self._mol_drag_frame[0]
            scale = (min(w, h) * 0.44 / self._mol_drag_frame[1]) * self._zoom
        else:
            center = self._last_frame_center
            scale = float(self._last_frame_scale)

        key = (
            id(scene),
            self._scene_positions_version,
            w,
            h,
            center.tobytes(),
            self._camera.tobytes(),
            scale,
            float(self._pan.x()),
            float(self._pan.y()),
            self._model,
        )
        if key == self._pick_cache_key and self._proj_coords_np is not None and self._proj_radii_np is not None:
            return self._proj_coords_np, self._proj_radii_np

        rel = (scene.positions - center) @ self._camera.T
        proj = np.empty((m, 3), dtype=np.float64)
        proj[:, 0] = w * 0.5 + float(self._pan.x()) + rel[:, 0] * scale
        proj[:, 1] = h * 0.5 + float(self._pan.y()) - rel[:, 1] * scale
        proj[:, 2] = rel[:, 2]

        if self._model == "wireframe":
            radii_px = np.full(m, 2.0, dtype=np.float64)
        else:
            if self._cached_radii_np is None or len(self._cached_radii_np) != m:
                sym_map = {s: float(get_display_radius(s, self._model)) for s in set(scene.symbols)}
                self._cached_radii_np = np.fromiter((sym_map[s] for s in scene.symbols), dtype=np.float64, count=m)
            radii_px = np.maximum(2.4, self._cached_radii_np * scale)

        roles = np.asarray(scene.roles, dtype=np.int32)
        self._proj_coords_np = proj
        self._proj_radii_np = radii_px
        self._pickable_mask_np = roles != 2
        self._pick_cache_key = key
        return proj, radii_px

    def _ensure_overlay_lists(self) -> None:
        if not self._proj_lists_dirty:
            return
        self._proj_lists_dirty = False
        scene = self._display_scene
        m = len(scene.symbols)
        if m == 0:
            self._projected_primary_data = []
            self._projected_pickable_data = []
            self._projected_pickable_bonds_data = []
            self._projected_atoms_all_data = []
            self._projected_bond_segs_data = []
            return

        proj, radii_px = self._ensure_projected_arrays()
        assert proj is not None and radii_px is not None
        xs = proj[:, 0].tolist()
        ys = proj[:, 1].tolist()
        zs = proj[:, 2].tolist()
        rs = radii_px.tolist()
        roles = scene.roles
        origs = scene.orig_indices

        primary: List[Tuple[int, float, float, float, float]] = []
        pickable: List[Tuple[int, float, float, float, float]] = []
        atoms_all: List[Tuple[float, float, float]] = []
        for idx in range(m):
            sx, sy, sz, sr = xs[idx], ys[idx], zs[idx], rs[idx]
            atoms_all.append((sx, sy, sr))
            role = roles[idx]
            if role == 0:
                entry = (origs[idx], sx, sy, sz, sr)
                primary.append(entry)
                pickable.append(entry)
            elif role == 1:
                pickable.append((origs[idx], sx, sy, sz, sr))

        bond_segs: List[Tuple[float, float, float, float, float]] = []
        pick_bonds: List[Tuple[int, float, float, float, float, float, float]] = []
        if self._model != "space-filling" and scene.bonds:
            scale = float(self._last_frame_scale)
            half_w = 0.8 if self._model == "wireframe" else max(0.8, 0.095 * scale)
            for i, j in scene.bonds:
                x0, y0, z0 = xs[i], ys[i], zs[i]
                x1, y1, z1 = xs[j], ys[j], zs[j]
                bond_segs.append((x0, y0, x1, y1, half_w))
                if roles[i] != 2 and roles[j] != 2:
                    pick_bonds.append((origs[i], x0, y0, x1, y1, 0.5 * (z0 + z1), half_w))

        self._projected_primary_data = primary
        self._projected_pickable_data = pickable
        self._projected_atoms_all_data = atoms_all
        self._projected_bond_segs_data = bond_segs
        self._projected_pickable_bonds_data = pick_bonds

    @property
    def _projected_primary(self) -> List[Tuple[int, float, float, float, float]]:
        self._ensure_overlay_lists()
        return self._projected_primary_data

    @_projected_primary.setter
    def _projected_primary(self, value: List[Tuple[int, float, float, float, float]]) -> None:
        self._projected_primary_data = value
        self._proj_lists_dirty = False

    @property
    def _projected_pickable(self) -> List[Tuple[int, float, float, float, float]]:
        self._ensure_overlay_lists()
        return self._projected_pickable_data

    @_projected_pickable.setter
    def _projected_pickable(self, value: List[Tuple[int, float, float, float, float]]) -> None:
        self._projected_pickable_data = value

    @property
    def _projected_pickable_bonds(self) -> List[Tuple[int, float, float, float, float, float, float]]:
        self._ensure_overlay_lists()
        return self._projected_pickable_bonds_data

    @_projected_pickable_bonds.setter
    def _projected_pickable_bonds(self, value: List[Tuple[int, float, float, float, float, float, float]]) -> None:
        self._projected_pickable_bonds_data = value

    @property
    def _projected_atoms_all(self) -> List[Tuple[float, float, float]]:
        self._ensure_overlay_lists()
        return self._projected_atoms_all_data

    @_projected_atoms_all.setter
    def _projected_atoms_all(self, value: List[Tuple[float, float, float]]) -> None:
        self._projected_atoms_all_data = value

    @property
    def _projected_bond_segs(self) -> List[Tuple[float, float, float, float, float]]:
        self._ensure_overlay_lists()
        return self._projected_bond_segs_data

    @_projected_bond_segs.setter
    def _projected_bond_segs(self, value: List[Tuple[float, float, float, float, float]]) -> None:
        self._projected_bond_segs_data = value
