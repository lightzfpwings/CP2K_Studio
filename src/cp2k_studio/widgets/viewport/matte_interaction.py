"""Mouse picking, orbit/pan/zoom, and Alt+Drag single-molecule transform handlers."""

from __future__ import annotations

import math
from typing import List, Optional, Tuple

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent

from cp2k_studio.core.structure_bridge import (
    compute_component_unwrap_shifts,
    find_molecule_component,
)
from cp2k_studio.widgets.motion import animations_enabled
from .geometry import _axis_angle_matrix, _nearest_so3


class _MatteInteractionMixin:
    """Handles atom/bond picking, Alt+Drag molecular moves, orbit rotation, and zoom."""

    @staticmethod
    def _point_to_seg_dist(px: float, py: float, x0: float, y0: float, x1: float, y1: float) -> float:
        dx, dy = x1 - x0, y1 - y0
        denom = dx * dx + dy * dy
        if denom < 1e-9:
            return math.hypot(px - x0, py - y0)
        t = min(1.0, max(0.0, ((px - x0) * dx + (py - y0) * dy) / denom))
        return math.hypot(px - (x0 + t * dx), py - (y0 + t * dy))

    def _pick_atom_at(self, pos: QPointF) -> Optional[int]:
        px, py = pos.x(), pos.y()
        best: Optional[Tuple[float, int]] = None
        for idx, sx, sy, sz, sr in self._projected_pickable:
            d = math.hypot(sx - px, sy - py)
            if d <= max(sr + 5.0, 9.0):
                if best is None or sz > best[0]:
                    best = (sz, idx)
        return best[1] if best is not None else None

    def _pick_bond_at(self, pos: QPointF) -> Optional[int]:
        px, py = pos.x(), pos.y()
        best: Optional[Tuple[float, int]] = None
        for orig_idx, x0, y0, x1, y1, z_key, half_w in self._projected_pickable_bonds:
            d = self._point_to_seg_dist(px, py, x0, y0, x1, y1)
            if d <= max(half_w + 4.5, 6.5):
                if best is None or z_key > best[0]:
                    best = (z_key, orig_idx)
        return best[1] if best is not None else None

    def _pick_molecule_atom_at(self, pos: QPointF) -> Optional[int]:
        hit = self._pick_atom_at(pos)
        if hit is not None:
            return hit
        return self._pick_bond_at(pos)

    def _resolve_alt_molecule(self, pos: QPointF) -> List[int]:
        """Return the hovered molecule's atom indices only when the system has >1 unbonded molecules."""
        n = self._structure.natoms
        if n < 2:
            return []
        hit = self._pick_molecule_atom_at(pos)
        if hit is None:
            return []
        bonds_src = self._pbc_bonds if self._pbc_bonds else self._bonds
        comp = find_molecule_component(n, hit, bonds_src)
        if 0 < len(comp) < n:
            return comp
        return []

    def _clear_molecule_drag_state(self) -> None:
        self._mol_drag_indices = []
        self._mol_drag_set = set()
        self._mol_drag_new_pos = None
        self._mol_drag_orig_disp_pos = None
        self._mol_drag_unwrapped = None
        self._mol_drag_shift_carts = None
        self._mol_drag_disp_map = []
        self._mol_drag_rot = np.eye(3, dtype=float)
        self._mol_drag_trans = np.zeros(3, dtype=float)
        self._mol_drag_frame = None

    def _begin_molecule_drag(self, mol_indices: List[int]) -> None:
        st = self._structure
        self._mol_drag_indices = list(mol_indices)
        self._mol_drag_set = set(mol_indices)
        self._mol_drag_new_pos = st.positions.copy()
        self._mol_drag_orig_disp_pos = self._display_scene.positions.copy()
        self._mol_drag_rot = np.eye(3, dtype=float)
        self._mol_drag_trans = np.zeros(3, dtype=float)

        cell = st.cell if (st.has_cell and st.cell is not None and any(st.pbc)) else None
        if cell is not None and self._pbc_bonds:
            shift_map = compute_component_unwrap_shifts(st.natoms, mol_indices, self._pbc_bonds)
            shift_carts = np.array(
                [
                    shift_map[i][0] * cell[0] + shift_map[i][1] * cell[1] + shift_map[i][2] * cell[2]
                    for i in mol_indices
                ],
                dtype=float,
            )
        else:
            shift_carts = np.zeros((len(mol_indices), 3), dtype=float)

        unwrapped = st.positions[mol_indices] + shift_carts
        self._mol_drag_shift_carts = shift_carts
        self._mol_drag_unwrapped = unwrapped
        self._mol_drag_pivot = unwrapped.mean(axis=0)

        idx_to_local = {atom_idx: k for k, atom_idx in enumerate(mol_indices)}
        disp_map: List[Tuple[int, int, np.ndarray]] = []
        for disp_i, orig_i in enumerate(self._display_scene.orig_indices):
            local_k = idx_to_local.get(orig_i)
            if local_k is not None:
                tile_offset = self._mol_drag_orig_disp_pos[disp_i] - unwrapped[local_k]
                disp_map.append((disp_i, local_k, tile_offset))
        self._mol_drag_disp_map = disp_map
        self._mol_drag_frame = (
            self._last_frame_center.copy(),
            float(self._last_frame_fit_radius),
            float(self._last_frame_scale),
        )

    def _apply_molecule_drag_transform(self) -> None:
        if (
            not self._mol_drag_indices
            or self._mol_drag_new_pos is None
            or self._mol_drag_unwrapped is None
            or self._mol_drag_shift_carts is None
        ):
            return
        pivot = self._mol_drag_pivot
        rel = self._mol_drag_unwrapped - pivot
        u_new = pivot + rel @ self._mol_drag_rot.T + self._mol_drag_trans
        self._mol_drag_new_pos[self._mol_drag_indices] = u_new - self._mol_drag_shift_carts
        disp_pos = self._display_scene.positions
        for disp_i, local_k, tile_offset in self._mol_drag_disp_map:
            disp_pos[disp_i] = u_new[local_k] + tile_offset

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() not in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            return
        self._cam_anim.stop()
        self._rot_anim_axis = None
        self._rot_anim_angle = 0.0
        self._button = event.button()
        self._press_pos = event.position()
        self._last_pos = event.position()
        self._dragged = False

        if event.modifiers() & Qt.KeyboardModifier.AltModifier:
            mol = self._resolve_alt_molecule(event.position())
            if mol:
                self._alt_hover_mol.clear()
                self._begin_molecule_drag(mol)
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                event.accept()
                self.update()
                return

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        if self._button is not None and (event.buttons() & self._button):
            delta = pos - self._last_pos
            if (pos - self._press_pos).manhattanLength() >= 4.0:
                self._dragged = True
            if self._mol_drag_indices:
                if self._button == Qt.MouseButton.LeftButton:
                    ry = _axis_angle_matrix((0.0, 1.0, 0.0), delta.x() * 0.011)
                    rx = _axis_angle_matrix((1.0, 0.0, 0.0), delta.y() * 0.011)
                    r_cam = rx @ ry
                    r_world = _nearest_so3(self._camera.T @ r_cam @ self._camera)
                    self._mol_drag_rot = _nearest_so3(r_world @ self._mol_drag_rot)
                    self._apply_molecule_drag_transform()
                elif self._button == Qt.MouseButton.RightButton:
                    scale = max(
                        self._mol_drag_frame[2] if self._mol_drag_frame is not None else self._last_frame_scale,
                        1e-6,
                    )
                    dv_cam = np.array([delta.x() / scale, -delta.y() / scale, 0.0], dtype=float)
                    dv_world = self._camera.T @ dv_cam
                    self._mol_drag_trans = self._mol_drag_trans + dv_world
                    self._apply_molecule_drag_transform()
                self._last_pos = pos
                event.accept()
                self.update()
                return

            if self._button == Qt.MouseButton.LeftButton:
                self._orbit_camera(delta.x() * 0.011, delta.y() * 0.011)
            elif self._button == Qt.MouseButton.RightButton:
                self._pan += delta
            self._last_pos = pos
            self.update()
        else:
            if event.modifiers() & Qt.KeyboardModifier.AltModifier:
                mol_set = set(self._resolve_alt_molecule(pos))
                if mol_set != self._alt_hover_mol:
                    self._alt_hover_mol = mol_set
                    self.setCursor(
                        Qt.CursorShape.OpenHandCursor if mol_set else Qt.CursorShape.ArrowCursor
                    )
                    self.update()
                return

            needs_repaint = False
            if self._alt_hover_mol:
                self._alt_hover_mol.clear()
                needs_repaint = True
            hit = self._pick_atom_at(pos)
            if hit != self._hover_idx:
                self._hover_idx = hit
                needs_repaint = True
            self.setCursor(Qt.CursorShape.PointingHandCursor if hit is not None else Qt.CursorShape.ArrowCursor)
            if needs_repaint:
                self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._mol_drag_indices:
            dragged = self._dragged
            btn = self._button
            if dragged and self._mol_drag_new_pos is not None:
                new_positions = self._mol_drag_new_pos.copy()
                self._clear_molecule_drag_state()
                self._button = None
                self.setCursor(Qt.CursorShape.ArrowCursor)
                mode = "rotate" if btn == Qt.MouseButton.LeftButton else "translate"
                self.molecule_transformed.emit(new_positions, mode)
            else:
                if self._mol_drag_orig_disp_pos is not None:
                    self._display_scene.positions[:] = self._mol_drag_orig_disp_pos
                self._clear_molecule_drag_state()
                self._button = None
                self.setCursor(Qt.CursorShape.ArrowCursor)
                self.update()
            event.accept()
            return

        if self._button == Qt.MouseButton.LeftButton and not self._dragged:
            hit = self._pick_atom_at(event.position())
            if hit is not None:
                multi = bool(
                    event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
                )
                self.atom_clicked.emit(hit, multi)
        self._button = None

    def wheelEvent(self, event: QWheelEvent) -> None:
        step = event.angleDelta().y() / 120.0
        self._target_zoom = max(0.22, min(10.0, self._target_zoom * (1.14 ** step)))
        if not animations_enabled():
            self._zoom = self._target_zoom
            self.update()
            return
        self._zoom_anim.stop()
        self._zoom_anim.setStartValue(self._zoom)
        self._zoom_anim.setEndValue(self._target_zoom)
        self._zoom_anim.start()
