"""Camera state, SO(3) glide animations, and scene setup mixin for the 3D Matte canvas."""

from __future__ import annotations

import math
from typing import List, Optional, Sequence, Set, Tuple

import numpy as np
from PySide6.QtCore import QEasingCurve, QPointF, Qt, QVariantAnimation
from PySide6.QtGui import QColor

from cp2k_studio.core.color_packs import get_color_pack_manager
from cp2k_studio.core.structure_bridge import DisplayScene, StructureData, build_display_scene, get_display_radius
from cp2k_studio.core.volumetric import IsosurfaceMesh
from cp2k_studio.widgets.motion import animations_enabled
from cp2k_studio.widgets.themes import ThemeName, make_monospace_font
from .geometry import (
    _ROTATE_AXES,
    _axis_angle_matrix,
    _nearest_so3,
    _so3_axis_angle,
)


class _MatteCameraMixin:
    """Manages camera orientation, animated transitions, zoom, and scene buffers."""

    def _init_matte_state(self) -> None:
        self.setMinimumSize(360, 140)
        self.setMouseTracking(True)

        self._structure = StructureData()
        self._bonds: List[Tuple[int, int]] = []
        self._pbc_bonds: List[Tuple[int, int, Tuple[int, int, int]]] = []
        self._display_scene = DisplayScene()
        self._selected: List[int] = []
        self._hover_idx: Optional[int] = None
        self._alt_hover_mol: Set[int] = set()
        self._model = "ball-and-stick"
        self._show_cell = True
        self._show_labels = False
        self._complete_bonds = True
        self._repeat = (1, 1, 1)
        self._theme: ThemeName = "light"
        self._isosurface: Optional[IsosurfaceMesh] = None
        self._cached_bounds: Optional[Tuple[np.ndarray, float]] = None
        self._cached_radii_ang: Optional[List[float]] = None
        self._cached_radii_np: Optional[np.ndarray] = None
        self._cached_colors: Optional[List[QColor]] = None
        self._cached_visual_key: Optional[Tuple] = None
        self._scene_positions_version: int = 0
        self._pick_cache_key: Optional[Tuple] = None
        self._proj_coords_np: Optional[np.ndarray] = None
        self._proj_radii_np: Optional[np.ndarray] = None
        self._pickable_mask_np: Optional[np.ndarray] = None
        self._proj_lists_dirty: bool = True

        self._camera = np.eye(3, dtype=float)
        self._zoom = 1.0
        self._target_zoom = 1.0
        self._pan = QPointF(0.0, 0.0)
        self._button: Optional[Qt.MouseButton] = None
        self._press_pos = QPointF()
        self._last_pos = QPointF()
        self._dragged = False
        self._last_cursor_shape: Optional[Qt.CursorShape] = None
        self._projected_primary_data: List[Tuple[int, float, float, float, float]] = []
        self._projected_pickable_data: List[Tuple[int, float, float, float, float]] = []
        self._projected_pickable_bonds_data: List[Tuple[int, float, float, float, float, float, float]] = []
        self._projected_atoms_all_data: List[Tuple[float, float, float]] = []
        self._projected_bond_segs_data: List[Tuple[float, float, float, float, float]] = []

        # Cached frame projection & active Alt-drag single-molecule transform state
        self._last_frame_center = np.zeros(3, dtype=float)
        self._last_frame_fit_radius = 1.4
        self._last_frame_scale = 40.0
        self._last_frame_w = 1.0
        self._last_frame_h = 1.0
        self._mol_drag_indices: List[int] = []
        self._mol_drag_set: Set[int] = set()
        self._mol_drag_new_pos: Optional[np.ndarray] = None
        self._mol_drag_orig_disp_pos: Optional[np.ndarray] = None
        self._mol_drag_unwrapped: Optional[np.ndarray] = None
        self._mol_drag_shift_carts: Optional[np.ndarray] = None
        self._mol_drag_pivot = np.zeros(3, dtype=float)
        self._mol_drag_disp_map: List[Tuple[int, int, np.ndarray]] = []
        self._mol_drag_rot = np.eye(3, dtype=float)
        self._mol_drag_trans = np.zeros(3, dtype=float)
        self._mol_drag_frame: Optional[Tuple[np.ndarray, float, float]] = None

        # Smooth SO(3) camera glide animation
        self._cam_start = np.eye(3, dtype=float)
        self._cam_end = np.eye(3, dtype=float)
        self._rot_anim_axis: Optional[np.ndarray] = None
        self._rot_anim_angle: float = 0.0
        self._zoom_start = 1.0
        self._zoom_end = 1.0
        self._pan_start = QPointF()
        self._pan_end = QPointF()

        self._cam_anim = QVariantAnimation(self)
        self._cam_anim.setDuration(260)
        self._cam_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._cam_anim.setStartValue(0.0)
        self._cam_anim.setEndValue(1.0)
        self._cam_anim.valueChanged.connect(self._on_cam_anim_tick)

        # Inertial wheel zoom animation
        self._zoom_anim = QVariantAnimation(self)
        self._zoom_anim.setDuration(135)
        self._zoom_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._zoom_anim.valueChanged.connect(self._on_zoom_anim_tick)

        self._mono_font = make_monospace_font(9.5)

        self._init_default_view()

    def copy_camera_from(self, other: "_Matte3DRendererMixin") -> None:
        """Synchronize camera orientation, zoom, and pan seamlessly when switching render mode."""
        self._cam_anim.stop()
        self._zoom_anim.stop()
        self._rot_anim_axis = None
        self._rot_anim_angle = 0.0
        self._camera = other._camera.copy()
        self._cam_end = other._camera.copy()
        self._zoom = float(other._zoom)
        self._target_zoom = float(other._target_zoom)
        self._pan = QPointF(other._pan)
        self._isosurface = other._isosurface
        self._pick_cache_key = None
        self._proj_lists_dirty = True

    def set_isosurface(self, mesh: Optional[IsosurfaceMesh]) -> None:
        """Attach or clear a 3D orbital / volumetric isosurface mesh overlay."""
        self._isosurface = mesh
        self._cached_bounds = None
        self._pick_cache_key = None
        self._proj_lists_dirty = True
        self.update()

    def invalidate_visual_cache(self) -> None:
        self._cached_bounds = None
        self._cached_radii_ang = None
        self._cached_radii_np = None
        self._cached_colors = None
        self._cached_visual_key = None
        self._pick_cache_key = None
        self._proj_lists_dirty = True
        self._scene_positions_version += 1

    def _init_default_view(self) -> None:
        self._camera = self._default_camera_matrix()
        self._zoom = self._target_zoom = 1.0
        self._pan = QPointF(0.0, 0.0)

    def _default_camera_matrix(self) -> np.ndarray:
        st = self._structure
        if st.natoms > 0:
            spans = st.positions.max(axis=0) - st.positions.min(axis=0)
            if spans[2] < 0.35 * max(spans[0], spans[1], 1e-6):
                yaw, pitch = 0.05, 0.11
            else:
                yaw, pitch = 0.32, 0.22
        else:
            yaw, pitch = 0.32, 0.22
        cy, sy = math.cos(yaw), math.sin(yaw)
        cp, sp = math.cos(pitch), math.sin(pitch)
        ry = np.array([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]], dtype=float)
        rx = np.array([[1.0, 0.0, 0.0], [0.0, cp, -sp], [0.0, sp, cp]], dtype=float)
        return rx @ ry

    def _orbit_camera(self, yaw: float, pitch: float) -> None:
        cy, sy = math.cos(yaw), math.sin(yaw)
        cp, sp = math.cos(pitch), math.sin(pitch)
        ry = np.array([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]], dtype=float)
        rx = np.array([[1.0, 0.0, 0.0], [0.0, cp, -sp], [0.0, sp, cp]], dtype=float)
        self._camera = _nearest_so3(rx @ ry @ self._camera)

    def _animate_camera_to(
        self,
        target_cam: np.ndarray,
        target_zoom: float,
        target_pan: QPointF,
        *,
        animate: bool = True,
    ) -> None:
        self._zoom_anim.stop()
        self._rot_anim_axis = None
        self._rot_anim_angle = 0.0
        self._target_zoom = target_zoom
        if not animate or not animations_enabled():
            self._cam_anim.stop()
            self._camera = target_cam.copy()
            self._cam_end = target_cam.copy()
            self._zoom = target_zoom
            self._pan = QPointF(target_pan)
            self.update()
            return
        self._cam_start = self._camera.copy()
        self._cam_end = target_cam.copy()
        self._zoom_start = self._zoom
        self._zoom_end = target_zoom
        self._pan_start = QPointF(self._pan)
        self._pan_end = QPointF(target_pan)
        self._cam_anim.stop()
        self._cam_anim.setDuration(260)
        self._cam_anim.start()

    def rotate_camera(
        self,
        direction: str,
        angle_deg: float,
        *,
        animate: bool = True,
    ) -> None:
        """Incrementally rotate the camera around screen axes in 6 directions by angle_deg."""
        axis_tuple = _ROTATE_AXES.get(direction.lower())
        if axis_tuple is None:
            raise ValueError(f"Unknown rotation direction: {direction!r}")
        angle_rad = math.radians(float(angle_deg))
        if abs(angle_rad) < 1e-12:
            return

        axis = np.array(axis_tuple, dtype=float)
        step_rot = _axis_angle_matrix(axis, angle_rad)
        was_running = self._cam_anim.state() == QVariantAnimation.State.Running
        base_target = self._cam_end if was_running else self._camera
        target_cam = _nearest_so3(step_rot @ base_target)
        target_zoom = self._zoom_end if was_running else self._zoom
        target_pan = QPointF(self._pan_end) if was_running else QPointF(self._pan)

        if not animate or not animations_enabled():
            self._cam_anim.stop()
            self._rot_anim_axis = None
            self._rot_anim_angle = 0.0
            self._camera = target_cam
            self._cam_end = target_cam.copy()
            self._zoom = target_zoom
            self._pan = target_pan
            self.update()
            return

        if was_running and self._rot_anim_axis is not None:
            dot = float(np.dot(self._rot_anim_axis, axis))
            if abs(abs(dot) - 1.0) < 1e-6:
                t_cur = float(self._cam_anim.currentValue() or 0.0)
                rem_angle = (1.0 - t_cur) * self._rot_anim_angle * (1.0 if dot > 0.0 else -1.0)
                anim_axis = axis
                anim_angle = rem_angle + angle_rad
            else:
                anim_axis, anim_angle = _so3_axis_angle(target_cam @ self._camera.T)
        elif was_running:
            anim_axis, anim_angle = _so3_axis_angle(target_cam @ self._camera.T)
        else:
            anim_axis = axis
            anim_angle = angle_rad

        self._cam_start = self._camera.copy()
        self._cam_end = target_cam.copy()
        self._rot_anim_axis = anim_axis
        self._rot_anim_angle = anim_angle
        self._zoom_start = self._zoom
        self._zoom_end = target_zoom
        self._pan_start = QPointF(self._pan)
        self._pan_end = target_pan
        self._cam_anim.stop()
        self._cam_anim.setDuration(200)
        self._cam_anim.start()

    def _on_cam_anim_tick(self, value) -> None:
        t = float(value)
        if self._rot_anim_axis is not None:
            if t >= 1.0:
                self._camera = self._cam_end.copy()
            else:
                rot = _axis_angle_matrix(self._rot_anim_axis, t * self._rot_anim_angle)
                self._camera = _nearest_so3(rot @ self._cam_start)
        else:
            blended = (1.0 - t) * self._cam_start + t * self._cam_end
            self._camera = _nearest_so3(blended)
        self._zoom = (1.0 - t) * self._zoom_start + t * self._zoom_end
        self._pan = QPointF(
            (1.0 - t) * self._pan_start.x() + t * self._pan_end.x(),
            (1.0 - t) * self._pan_start.y() + t * self._pan_end.y(),
        )
        self.update()

    def _on_zoom_anim_tick(self, value) -> None:
        self._zoom = float(value)
        self.update()

    def set_scene(
        self,
        structure: StructureData,
        bonds: List[Tuple[int, int]],
        selected: Sequence[int],
        *,
        model: str,
        show_cell: bool,
        show_labels: bool,
        repeat: Tuple[int, int, int],
        theme: ThemeName,
        reset_cam: bool = False,
        complete_bonds: bool = False,
        display_scene: Optional[DisplayScene] = None,
        pbc_bonds: Optional[Sequence[Tuple[int, int, Tuple[int, int, int]]]] = None,
    ) -> None:
        self._structure = structure
        self._bonds = bonds
        self._pbc_bonds = (
            list(pbc_bonds) if pbc_bonds is not None else [(i, j, (0, 0, 0)) for i, j in bonds]
        )
        self._selected = list(selected)
        self._alt_hover_mol.clear()
        self._clear_molecule_drag_state()
        self._model = model
        self._show_cell = show_cell
        self._show_labels = show_labels
        self._complete_bonds = complete_bonds
        self._repeat = repeat
        self._theme = theme
        if display_scene is not None:
            self._display_scene = display_scene
        elif structure.natoms > 0:
            pbc_b = [(i, j, (0, 0, 0)) for i, j in bonds] if not complete_bonds else None
            self._display_scene = build_display_scene(
                structure,
                repeat=repeat,
                complete_bonds=complete_bonds,
                pbc_bonds=pbc_b,
            )
        else:
            self._display_scene = DisplayScene()
        self._cached_bounds = None
        self._cached_visual_key = None
        self._cached_radii_np = None
        self._pick_cache_key = None
        self._proj_lists_dirty = True
        self._scene_positions_version += 1
        if reset_cam:
            self.reset_camera(animate=False)
        else:
            self.update()

    def reset_camera(self, *, animate: bool = True) -> None:
        self._animate_camera_to(self._default_camera_matrix(), 1.0, QPointF(0.0, 0.0), animate=animate)

    def set_axis_view(self, axis: str) -> None:
        if axis == "x":
            target = np.array([[0.0, 1.0, 0.0], [0.0, 0.0, 1.0], [1.0, 0.0, 0.0]], dtype=float)
        elif axis == "y":
            target = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, -1.0, 0.0]], dtype=float)
        else:
            target = np.eye(3, dtype=float)
        self._animate_camera_to(target, self._zoom, QPointF(0.0, 0.0), animate=True)

    # ------------------------------------------------------------------
    # Vectorized on-demand projection & lazy overlay/picking caches
    # ------------------------------------------------------------------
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
