"""Flagship Matte Ceramic 3D Molecular & Crystal Structure Viewport.

Features:
- Cross-vendor GPU hardware acceleration via OpenGL (`QOpenGLWidget`, 4x MSAA,
  Compatibility-friendly profile) supporting Intel iGPU/Arc, AMD Radeon iGPU/RX,
  and NVIDIA GeForce/RTX/Quadro, with automatic safe fallback to Qt CPU Raster.
- Smooth SO(3) camera transition animations (OutCubic glide for +X/+Y/+Z/Reset)
  and inertial damped wheel zoom.
- 5-stop studio ceramic matte sphere shading with exact 3D cylinder-sphere bond seams,
  periodic boundary ring/fragment completion, and obstacle-avoiding transparent labels.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import List, Optional, Sequence, Set, Tuple

import numpy as np
from PySide6.QtCore import QEasingCurve, QMarginsF, QPointF, QRectF, QSizeF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QLinearGradient,
    QMouseEvent,
    QPageLayout,
    QPageSize,
    QPainter,
    QPainterPath,
    QPdfWriter,
    QPen,
    QPolygonF,
    QRadialGradient,
    QWheelEvent,
)
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from cp2k_studio.core.color_packs import get_color_pack_manager
from cp2k_studio.core.i18n import tr
from cp2k_studio.core.volumetric import (
    CubeDataset,
    IsosurfaceMesh,
    MoldenDataset,
    VolumeGridData,
    evaluate_molden_orbital,
    extract_isosurface_mesh,
)
from cp2k_studio.core.structure_bridge import (
    DisplayScene,
    StructureData,
    build_display_scene,
    compute_component_unwrap_shifts,
    compute_periodic_bonds,
    find_molecule_component,
    get_display_radius,
    get_element_visuals,
    measure_angle,
    measure_dihedral,
    measure_distance,
    should_auto_complete_bonds,
)
from cp2k_studio.widgets.motion import FloatingToast, animations_enabled, apply_subtle_shadow
from cp2k_studio.widgets.themes import ThemeName, make_monospace_font
from cp2k_studio.widgets.viewport.gl_isosurface import (
    GLIsosurfaceRenderer,
    get_offscreen_gl_renderer,
)
from cp2k_studio.widgets.viewport.gpu_backend import (
    GPUInfo,
    RenderMode,
    build_safe_opengl_format,
    is_headless_platform,
    query_active_gl_info,
    software_gpu_info,
)

_ACCENT_LIGHT = QColor("#1E5B58")
_ACCENT_DARK = QColor("#6FC2BC")
_FIXED_RING = QColor("#C67D38")


def _cell_edges(cell: np.ndarray) -> List[Tuple[np.ndarray, np.ndarray]]:
    o = np.zeros(3, dtype=float)
    a, b, c = cell[0], cell[1], cell[2]
    corners = [o, a, b, c, a + b, a + c, b + c, a + b + c]
    edge_idx = [
        (0, 1), (0, 2), (0, 3),
        (1, 4), (1, 5),
        (2, 4), (2, 6),
        (3, 5), (3, 6),
        (4, 7), (5, 7), (6, 7),
    ]
    return [(corners[i], corners[j]) for i, j in edge_idx]


def _supercell_shifts(cell: Optional[np.ndarray], repeat: Tuple[int, int, int]) -> List[np.ndarray]:
    if cell is None or repeat == (1, 1, 1):
        return [np.zeros(3, dtype=float)]
    shifts: List[np.ndarray] = []
    for ix in range(repeat[0]):
        for iy in range(repeat[1]):
            for iz in range(repeat[2]):
                shifts.append(ix * cell[0] + iy * cell[1] + iz * cell[2])
    return shifts


def _nearest_so3(mat: np.ndarray) -> np.ndarray:
    """Project a 3x3 matrix to the nearest proper rotation matrix in SO(3)."""
    u, _, vt = np.linalg.svd(mat)
    r = u @ vt
    if np.linalg.det(r) < 0:
        u[:, -1] *= -1.0
        r = u @ vt
    return r


_ROTATE_AXES = {
    "left": (0.0, -1.0, 0.0),   # Yaw -theta around vertical screen axis (front moves left)
    "right": (0.0, 1.0, 0.0),   # Yaw +theta around vertical screen axis (front moves right)
    "up": (-1.0, 0.0, 0.0),     # Pitch -theta around horizontal screen axis (front tilts up)
    "down": (1.0, 0.0, 0.0),    # Pitch +theta around horizontal screen axis (front tilts down)
    "front": (0.0, 0.0, 1.0),   # Roll +theta around viewing +Z axis (counter-clockwise)
    "back": (0.0, 0.0, -1.0),   # Roll -theta around viewing -Z axis (clockwise)
}


def _axis_angle_matrix(axis: Sequence[float], angle_rad: float) -> np.ndarray:
    """Construct a proper SO(3) rotation matrix via Rodrigues' rotation formula."""
    k = np.asarray(axis, dtype=float)
    norm = float(np.linalg.norm(k))
    if norm < 1e-12 or abs(angle_rad) < 1e-12:
        return np.eye(3, dtype=float)
    kx, ky, kz = (k / norm).tolist()
    c = math.cos(angle_rad)
    s = math.sin(angle_rad)
    omc = 1.0 - c
    return np.array(
        [
            [c + kx * kx * omc, kx * ky * omc - kz * s, kx * kz * omc + ky * s],
            [ky * kx * omc + kz * s, c + ky * ky * omc, ky * kz * omc - kx * s],
            [kz * kx * omc - ky * s, kz * ky * omc + kx * s, c + kz * kz * omc],
        ],
        dtype=float,
    )


def _so3_axis_angle(rot: np.ndarray) -> Tuple[np.ndarray, float]:
    """Decompose a proper SO(3) matrix into (unit_axis, angle_rad in [0, pi])."""
    cos_a = max(-1.0, min(1.0, 0.5 * (float(np.trace(rot)) - 1.0)))
    angle = math.acos(cos_a)
    if angle < 1e-8:
        return np.array([0.0, 0.0, 1.0], dtype=float), 0.0
    if math.pi - angle < 1e-4:
        r_plus = rot + np.eye(3, dtype=float)
        norms = np.linalg.norm(r_plus, axis=0)
        col = int(np.argmax(norms))
        if norms[col] > 1e-8:
            return r_plus[:, col] / norms[col], angle
        return np.array([0.0, 0.0, 1.0], dtype=float), angle
    axis = np.array(
        [rot[2, 1] - rot[1, 2], rot[0, 2] - rot[2, 0], rot[1, 0] - rot[0, 1]],
        dtype=float,
    ) / (2.0 * math.sin(angle))
    norm = float(np.linalg.norm(axis))
    if norm < 1e-12:
        return np.array([0.0, 0.0, 1.0], dtype=float), 0.0
    return axis / norm, angle


def _blend_qcolor(c1: QColor, c2: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(
        round(c1.red() * (1.0 - t) + c2.red() * t),
        round(c1.green() * (1.0 - t) + c2.green() * t),
        round(c1.blue() * (1.0 - t) + c2.blue() * t),
        round(c1.alpha() * (1.0 - t) + c2.alpha() * t),
    )


def _element_qcolor(symbol: str, model: str, theme: ThemeName) -> QColor:
    _, rgb = get_element_visuals(symbol)
    c = QColor.fromRgbF(rgb[0], rgb[1], rgb[2])
    if model in ("stick", "wireframe") and theme == "light":
        luma = 0.2126 * c.red() + 0.7152 * c.green() + 0.0722 * c.blue()
        if luma > 148:
            c = c.darker(round(100 * luma / 148))
    return c


class _Matte3DRendererMixin:
    """Shared Matte Ceramic 3D scene, camera, picking, and QPainter rendering engine.

    Mixed into both CPU Raster (`_Matte3DCanvas(QWidget)`) and cross-vendor GPU OpenGL
    (`_MatteOpenGLCanvas(QOpenGLWidget)`) canvases for pixel-identical visuals across all GPUs.
    """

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
        self._cached_colors: Optional[List[QColor]] = None
        self._cached_visual_key: Optional[Tuple] = None

        self._camera = np.eye(3, dtype=float)
        self._zoom = 1.0
        self._target_zoom = 1.0
        self._pan = QPointF(0.0, 0.0)
        self._button: Optional[Qt.MouseButton] = None
        self._press_pos = QPointF()
        self._last_pos = QPointF()
        self._dragged = False
        self._projected_primary: List[Tuple[int, float, float, float, float]] = []
        self._projected_pickable: List[Tuple[int, float, float, float, float]] = []
        self._projected_pickable_bonds: List[Tuple[int, float, float, float, float, float, float]] = []
        self._projected_atoms_all: List[Tuple[float, float, float]] = []
        self._projected_bond_segs: List[Tuple[float, float, float, float, float]] = []

        # Cached frame projection & active Alt-drag single-molecule transform state
        self._last_frame_center = np.zeros(3, dtype=float)
        self._last_frame_fit_radius = 1.4
        self._last_frame_scale = 40.0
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

    def set_isosurface(self, mesh: Optional[IsosurfaceMesh]) -> None:
        """Attach or clear a 3D orbital / volumetric isosurface mesh overlay."""
        self._isosurface = mesh
        self._cached_bounds = None
        self.update()

    def invalidate_visual_cache(self) -> None:
        self._cached_bounds = None
        self._cached_radii_ang = None
        self._cached_colors = None
        self._cached_visual_key = None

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
    # Painting (Studio 5-Stop Ceramic Spheres + Depth Cueing + Cell Labels)
    # ------------------------------------------------------------------
    def _paint_matte_scene(
        self,
        painter: QPainter,
        *,
        logical_size: Optional[Tuple[float, float]] = None,
        override_bg: Optional[QColor] = None,
        transparent_bg: bool = False,
        include_overlay: bool = True,
        include_axes: bool = True,
        include_selection: bool = True,
        include_cell: Optional[bool] = None,
        native_gl: Optional[GLIsosurfaceRenderer] = None,
        gl_fn=None,
        pixel_scale: Optional[float] = None,
    ) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        if logical_size is not None:
            w, h = float(logical_size[0]), float(logical_size[1])
            scene_rect = QRectF(0.0, 0.0, w, h)
        else:
            w, h = float(self.width()), float(self.height())
            scene_rect = QRectF(self.rect())

        if override_bg is not None:
            canvas_bg = QColor(override_bg)
            is_light_bg = canvas_bg.lightnessF() >= 0.5
        else:
            is_light_bg = self._theme == "light"
            canvas_bg = QColor("#FCFBF8") if is_light_bg else QColor("#181A1B")
        muted_ink = QColor("#69706E") if is_light_bg else QColor("#939B99")
        accent = _ACCENT_LIGHT if is_light_bg else _ACCENT_DARK
        if not transparent_bg:
            painter.fillRect(scene_rect, canvas_bg)

        st = self._structure
        has_iso = self._isosurface is not None and self._isosurface.visible and not self._isosurface.is_empty
        if st.natoms == 0 and not st.has_cell and not has_iso:
            painter.setPen(muted_ink)
            painter.drawText(
                scene_rect,
                Qt.AlignmentFlag.AlignCenter,
                tr("viewport.empty_canvas"),
            )
            return

        if self._mol_drag_frame is not None:
            center, fit_radius, _ = self._mol_drag_frame
            scale = (min(w, h) * 0.44 / fit_radius) * self._zoom
        else:
            if self._cached_bounds is None:
                shifts = _supercell_shifts(st.cell if st.has_cell else None, self._repeat)
                pts_blocks: List[np.ndarray] = []
                if st.natoms > 0:
                    for sh in shifts:
                        pts_blocks.append(st.positions + sh)
                if st.has_cell and st.cell is not None and self._show_cell:
                    for p0, p1 in _cell_edges(st.cell):
                        pts_blocks.append(np.vstack([p0, p1]))
                if has_iso and self._isosurface is not None:
                    for v_arr in (self._isosurface.pos_verts, self._isosurface.neg_verts):
                        if len(v_arr) > 0:
                            vmin = v_arr.min(axis=0).astype(float)
                            vmax = v_arr.max(axis=0).astype(float)
                            pts_blocks.append(np.vstack([vmin, vmax]))

                all_pts = np.vstack(pts_blocks)
                c_calc = all_pts.mean(axis=0)
                r_calc = max(float(np.linalg.norm(all_pts - c_calc, axis=1).max()), 1.4)
                self._cached_bounds = (c_calc, r_calc)
            center, fit_radius = self._cached_bounds
            scale = (min(w, h) * 0.44 / fit_radius) * self._zoom
            self._last_frame_center = center.copy()
            self._last_frame_fit_radius = fit_radius
            self._last_frame_scale = scale

        ox = w * 0.5 + self._pan.x()
        oy = h * 0.5 + self._pan.y()
        cam_t = self._camera.T

        def project_batch(pts: np.ndarray) -> np.ndarray:
            rel = (pts - center) @ cam_t
            out = np.empty_like(rel)
            out[:, 0] = ox + rel[:, 0] * scale
            out[:, 1] = oy - rel[:, 1] * scale
            out[:, 2] = rel[:, 2]
            return out

        draw_cell = self._show_cell if include_cell is None else bool(include_cell)
        if draw_cell and st.has_cell and st.cell is not None:
            self._draw_unit_cell(painter, st.cell, project_batch)

        # GPU-accelerated smooth Phong isosurface (Back pass BEFORE atoms/bonds)
        iso_used_gpu = False
        dpr = float(pixel_scale) if pixel_scale is not None else float(self.devicePixelRatioF())
        phys_w = max(1, int(round(w * dpr)))
        phys_h = max(1, int(round(h * dpr)))
        iso = self._isosurface if has_iso else None

        def _render_iso_gpu_pass(pass_mode: str) -> bool:
            if iso is None:
                return False
            if native_gl is not None and gl_fn is not None:
                if native_gl.ensure_initialized():
                    painter.beginNativePainting()
                    try:
                        native_gl.render_pass(
                            gl_fn,
                            iso,
                            viewport_phys=(phys_w, phys_h),
                            logical_size=(w, h),
                            center=center,
                            camera=self._camera,
                            scale=scale,
                            pan=self._pan,
                            fit_radius=fit_radius,
                            pass_mode=pass_mode,
                        )
                    finally:
                        painter.endNativePainting()
                    return True
            offscreen = get_offscreen_gl_renderer()
            img = offscreen.render_pass_image(
                iso,
                pixel_size=(phys_w, phys_h),
                logical_size=(w, h),
                center=center,
                camera=self._camera,
                scale=scale,
                pan=self._pan,
                fit_radius=fit_radius,
                pass_mode=pass_mode,
            )
            if img is not None and not img.isNull():
                painter.drawImage(scene_rect, img)
                return True
            return False

        if iso is not None:
            if iso.style == "translucent":
                iso_used_gpu = _render_iso_gpu_pass("back")
            else:
                # For solid/wireframe, check if GPU is available when drawing front pass below
                iso_used_gpu = (native_gl is not None and gl_fn is not None and native_gl.ensure_initialized())

        draw_items: List[Tuple[float, int, object]] = []
        self._projected_primary = []
        self._projected_pickable = []
        self._projected_pickable_bonds = []
        self._projected_atoms_all = []
        self._projected_bond_segs = []

        scene = self._display_scene
        m_atoms = len(scene.symbols)
        if m_atoms > 0:
            proj = project_batch(scene.positions)
            z_min = float(proj[:, 2].min())
            z_max = float(proj[:, 2].max())
            z_span = max(z_max - z_min, 1e-4)

            vis_key = (id(scene), m_atoms, self._model, self._theme, get_color_pack_manager().current_id)
            if self._cached_visual_key != vis_key or self._cached_radii_ang is None or self._cached_colors is None:
                self._cached_radii_ang = [get_display_radius(sym, self._model) for sym in scene.symbols]
                self._cached_colors = [_element_qcolor(sym, self._model, self._theme) for sym in scene.symbols]
                self._cached_visual_key = vis_key
            radii_ang = self._cached_radii_ang
            colors = self._cached_colors

            if self._model != "space-filling" and scene.bonds:
                for i, j in scene.bonds:
                    x0, y0, z0 = float(proj[i, 0]), float(proj[i, 1]), float(proj[i, 2])
                    x1, y1, z1 = float(proj[j, 0]), float(proj[j, 1]), float(proj[j, 2])
                    c0, c1 = colors[i], colors[j]
                    sr0 = 2.0 if self._model == "wireframe" else max(2.4, radii_ang[i] * scale)
                    sr1 = 2.0 if self._model == "wireframe" else max(2.4, radii_ang[j] * scale)
                    is_solid = scene.roles[i] != 2 and scene.roles[j] != 2

                    # Orient back-to-front so atom 0 is always <= atom 1 in camera depth
                    if z0 > z1:
                        x0, y0, z0, x1, y1, z1 = x1, y1, z1, x0, y0, z0
                        c0, c1 = c1, c0
                        sr0, sr1 = sr1, sr0

                    dx_px = x1 - x0
                    dy_px = y1 - y0
                    d_xy_px = math.hypot(dx_px, dy_px)
                    dz = z1 - z0
                    d_xy_3d = d_xy_px / max(scale, 1e-9)
                    dist_3d = math.hypot(d_xy_3d, dz)
                    if dist_3d < 1e-6:
                        continue

                    u_z = dz / dist_3d

                    if self._model == "ball-and-stick":
                        bw = 0.068 if ("H" in (scene.symbols[i], scene.symbols[j])) else 0.088
                        width = max(1.4, 2.0 * bw * scale)
                        r_px = width * 0.5
                        if d_xy_px < 0.5:
                            continue
                        r0_eff = sr0 / scale
                        r1_eff = sr1 / scale
                        rb_eff = r_px / scale
                        t0 = math.sqrt(max(0.0, r0_eff * r0_eff - rb_eff * rb_eff))
                        t1 = math.sqrt(max(0.0, r1_eff * r1_eff - rb_eff * rb_eff))
                        if dist_3d <= t0 + t1:
                            continue
                        has_front_collar = dz > 1e-6
                        if has_front_collar:
                            s0_frac = t0 / dist_3d
                            s1_frac = 0.85 * t1 / dist_3d
                            z_start = z0 + t0 * u_z
                            z_end = z1 - t1 * u_z
                            z_key = 0.5 * (z_start + z_end)
                        else:
                            # Exact coplanar tie: bond draws before both atoms, tuck both ends inside spheres
                            s0_frac = 0.85 * t0 / dist_3d
                            s1_frac = 0.85 * t1 / dist_3d
                            z_key = z0
                        bx0 = x0 + dx_px * s0_frac
                        by0 = y0 + dy_px * s0_frac
                        bx1 = x1 - dx_px * s1_frac
                        by1 = y1 - dy_px * s1_frac
                    elif self._model == "stick":
                        width = max(1.6, 2.0 * 0.13 * scale)
                        if d_xy_px < 0.4:
                            continue
                        has_front_collar = dz > 1e-6
                        z_key = 0.5 * (z0 + z1) if has_front_collar else z0
                        bx0, by0, bx1, by1 = x0, y0, x1, y1
                    else:
                        width = 1.6
                        if d_xy_px < 0.4:
                            continue
                        has_front_collar = False
                        z_key = 0.5 * (z0 + z1) if dz > 1e-6 else z0
                        bx0, by0, bx1, by1 = x0, y0, x1, y1

                    depth_fade = max(0.0, min(1.0, (z_max - z_key) / z_span)) * 0.10
                    self._projected_bond_segs.append((bx0, by0, bx1, by1, width * 0.5))
                    if is_solid:
                        self._projected_pickable_bonds.append(
                            (scene.orig_indices[i], bx0, by0, bx1, by1, z_key, width * 0.5)
                        )
                    draw_items.append(
                        (
                            z_key,
                            0,
                            (bx0, by0, bx1, by1, width, u_z, has_front_collar, c0, c1, is_solid, depth_fade, canvas_bg),
                        )
                    )

            for idx in range(m_atoms):
                sx, sy, sz = float(proj[idx, 0]), float(proj[idx, 1]), float(proj[idx, 2])
                sr = 2.0 if self._model == "wireframe" else max(2.4, radii_ang[idx] * scale)
                role = scene.roles[idx]
                orig_idx = scene.orig_indices[idx]
                is_solid = role != 2
                depth_fade = max(0.0, min(1.0, (z_max - sz) / z_span)) * 0.10
                self._projected_atoms_all.append((sx, sy, sr))
                draw_items.append(
                    (sz, 1, (orig_idx, sx, sy, sr, colors[idx], is_solid, depth_fade, canvas_bg))
                )
                if role == 0:
                    self._projected_primary.append((orig_idx, sx, sy, sz, sr))
                    self._projected_pickable.append((orig_idx, sx, sy, sz, sr))
                elif role == 1:
                    self._projected_pickable.append((orig_idx, sx, sy, sz, sr))

        # Only fall back to software QPainter polygon sorting if GPU OpenGL is completely unavailable
        if iso is not None and not iso_used_gpu and iso.style == "translucent":
            self._append_isosurface_draw_items(draw_items, iso, project_batch, cam_t)

        draw_items.sort(key=lambda item: (item[0], item[1]))

        for _, kind, payload in draw_items:
            if kind == 0:
                self._draw_matte_bond(painter, *payload)
            elif kind == 1:
                self._draw_matte_atom(painter, *payload)
            else:
                self._draw_isosurface_triangle(painter, *payload)

        # GPU-accelerated smooth Phong isosurface (Front / Solid / Wireframe pass AFTER atoms)
        if iso is not None:
            if iso.style == "translucent":
                if iso_used_gpu:
                    _render_iso_gpu_pass("front")
            else:
                front_mode = "wire" if iso.style == "wireframe" else "solid"
                if not _render_iso_gpu_pass(front_mode):
                    # Headless software fallback when OpenGL is unavailable
                    fb_items: List[Tuple[float, int, object]] = []
                    self._append_isosurface_draw_items(fb_items, iso, project_batch, cam_t)
                    fb_items.sort(key=lambda it: it[0])
                    for _, _, payload in fb_items:
                        self._draw_isosurface_triangle(painter, *payload)

        self._draw_selection_and_labels(
            painter,
            canvas_bg,
            muted_ink,
            accent,
            canvas_size=(w, h),
            include_selection=include_selection,
        )
        if include_overlay:
            self._draw_overlay_text(painter, muted_ink, accent, canvas_size=(w, h))
        if include_axes:
            self._draw_axes_triad(painter, canvas_bg, canvas_size=(w, h))

    def render_export_scene(
        self,
        painter: QPainter,
        output_width: int,
        output_height: int,
        *,
        scale: float = 2.0,
        background: str = "white",
        include_axes: bool = False,
        include_overlay: bool = False,
        include_cell: Optional[bool] = None,
    ) -> None:
        """Render the current 3D viewport to an arbitrary QPainter with white-margin expansion.

        Any extra width/height beyond `(base_w * scale, base_h * scale)` expands strictly as
        symmetric white margins without rescaling or distorting the molecular structure.
        """
        base_w = float(max(1, self.width()))
        base_h = float(max(1, self.height()))
        out_w = float(max(1, output_width))
        out_h = float(max(1, output_height))
        render_s = min(max(0.25, float(scale)), out_w / base_w, out_h / base_h)
        content_w = base_w * render_s
        content_h = base_h * render_s
        margin_x = max(0.0, (out_w - content_w) * 0.5)
        margin_y = max(0.0, (out_h - content_h) * 0.5)

        if background != "transparent":
            painter.fillRect(QRectF(0.0, 0.0, out_w, out_h), QColor("#FFFFFF"))

        saved = (
            self._hover_idx,
            set(self._alt_hover_mol),
            list(self._projected_primary),
            list(self._projected_pickable),
            list(self._projected_pickable_bonds),
            list(self._projected_atoms_all),
            list(self._projected_bond_segs),
            self._last_frame_center.copy(),
            self._last_frame_fit_radius,
            self._last_frame_scale,
        )
        try:
            self._hover_idx = None
            self._alt_hover_mol = set()
            painter.save()
            painter.translate(margin_x, margin_y)
            painter.scale(render_s, render_s)
            if background == "theme":
                painter.setClipRect(QRectF(0.0, 0.0, base_w, base_h))
                self._paint_matte_scene(
                    painter,
                    logical_size=(base_w, base_h),
                    override_bg=None,
                    transparent_bg=False,
                    include_overlay=include_overlay,
                    include_axes=include_axes,
                    include_selection=False,
                    include_cell=include_cell,
                    pixel_scale=render_s,
                )
            elif background == "transparent":
                self._paint_matte_scene(
                    painter,
                    logical_size=(base_w, base_h),
                    override_bg=QColor("#FFFFFF"),
                    transparent_bg=True,
                    include_overlay=include_overlay,
                    include_axes=include_axes,
                    include_selection=False,
                    include_cell=include_cell,
                    pixel_scale=render_s,
                )
            else:
                self._paint_matte_scene(
                    painter,
                    logical_size=(base_w, base_h),
                    override_bg=QColor("#FFFFFF"),
                    transparent_bg=False,
                    include_overlay=include_overlay,
                    include_axes=include_axes,
                    include_selection=False,
                    include_cell=include_cell,
                    pixel_scale=render_s,
                )
            painter.restore()
        finally:
            (
                self._hover_idx,
                self._alt_hover_mol,
                self._projected_primary,
                self._projected_pickable,
                self._projected_pickable_bonds,
                self._projected_atoms_all,
                self._projected_bond_segs,
                self._last_frame_center,
                self._last_frame_fit_radius,
                self._last_frame_scale,
            ) = saved

    def _append_isosurface_draw_items(
        self,
        draw_items: List[Tuple[float, int, object]],
        iso: IsosurfaceMesh,
        project_batch,
        cam_t: np.ndarray,
    ) -> None:
        """Project and shade orbital/volumetric isosurface triangles for depth-sorted painting."""
        # Studio 3-point key + fill lights aligned with ceramic sphere highlights
        l1 = np.array([-0.38, 0.54, 0.75], dtype=np.float64)
        l1 /= np.linalg.norm(l1)
        l2 = np.array([0.65, -0.25, 0.72], dtype=np.float64)
        l2 /= np.linalg.norm(l2)
        h1 = l1 + np.array([0.0, 0.0, 1.0], dtype=np.float64)
        h1 /= np.linalg.norm(h1)

        is_wire = iso.style == "wireframe"
        is_solid = iso.style == "solid"
        base_opacity = 1.0 if is_solid else max(0.08, min(1.0, float(iso.opacity)))
        is_dragging = self._button is not None

        lobes = (
            (iso.pos_verts, iso.pos_faces, iso.pos_normals, QColor(iso.pos_color)),
            (iso.neg_verts, iso.neg_faces, iso.neg_normals, QColor(iso.neg_color)),
        )
        for verts, faces, normals, base_col in lobes:
            n_faces = len(faces)
            if len(verts) == 0 or n_faces == 0:
                continue

            # Headless-only software fallback: cap triangle budget so CPU never stalls
            step = max(1, n_faces // 2200) if n_faces > 2200 else 1
            f_use = faces[::step] if step > 1 else faces

            pv = project_batch(verts.astype(np.float64, copy=False))
            pn = normals.astype(np.float64, copy=False) @ cam_t

            tri_pts = pv[f_use]  # (Nf, 3, 3)
            fz = tri_pts[:, :, 2].mean(axis=1)

            fn = pn[f_use].mean(axis=1)
            fn_len = np.linalg.norm(fn, axis=1, keepdims=True)
            fn = np.divide(fn, np.maximum(fn_len, 1e-8))

            # Screen-space signed area to skip degenerate zero-area slivers
            ax = tri_pts[:, 1, 0] - tri_pts[:, 0, 0]
            ay = tri_pts[:, 1, 1] - tri_pts[:, 0, 1]
            bx = tri_pts[:, 2, 0] - tri_pts[:, 0, 0]
            by = tri_pts[:, 2, 1] - tri_pts[:, 0, 1]
            area2 = np.abs(ax * by - ay * bx)

            nz = fn[:, 2]
            if is_solid:
                keep = (area2 > 0.35) & (nz >= -0.06)
            else:
                keep = area2 > 0.35
            if not np.any(keep):
                continue

            tri_pts = tri_pts[keep]
            fz = fz[keep]
            fn = fn[keep]
            nz = nz[keep]

            # Two-sided shading normal facing viewer
            sign = np.where(nz >= 0.0, 1.0, -1.0)
            fn_v = fn * sign[:, None]
            diff1 = np.clip(fn_v @ l1, 0.0, 1.0)
            diff2 = np.clip(fn_v @ l2, 0.0, 1.0)
            spec = (np.clip(fn_v @ h1, 0.0, 1.0) ** 18.0) * 0.28
            rim = (1.0 - np.clip(fn_v[:, 2], 0.0, 1.0)) ** 2.2

            lit = 0.28 + 0.60 * diff1 + 0.16 * diff2
            br, bg, bb = float(base_col.red()), float(base_col.green()), float(base_col.blue())
            rr = np.clip(br * lit + (255.0 - br) * spec, 0.0, 255.0).astype(np.int32)
            gg = np.clip(bg * lit + (255.0 - bg) * spec, 0.0, 255.0).astype(np.int32)
            bb_arr = np.clip(bb * lit + (255.0 - bb) * spec, 0.0, 255.0).astype(np.int32)

            if is_wire:
                alphas = np.full(len(fz), int(round(max(0.25, base_opacity) * 210)), dtype=np.int32)
            elif is_solid:
                alphas = np.full(len(fz), 255, dtype=np.int32)
            else:
                # Fresnel glass-like rim enhancement + subtle back-face attenuation
                back_mul = np.where(nz >= 0.0, 1.0, 0.58)
                eff_op = np.clip(base_opacity * back_mul * (0.76 + 0.38 * rim), 0.06, 0.96)
                alphas = np.round(eff_op * 255.0).astype(np.int32)

            x0 = tri_pts[:, 0, 0].tolist()
            y0 = tri_pts[:, 0, 1].tolist()
            x1 = tri_pts[:, 1, 0].tolist()
            y1 = tri_pts[:, 1, 1].tolist()
            x2 = tri_pts[:, 2, 0].tolist()
            y2 = tri_pts[:, 2, 1].tolist()
            zs = fz.tolist()
            rs = rr.tolist()
            gs = gg.tolist()
            bs = bb_arr.tolist()
            als = alphas.tolist()

            for k in range(len(zs)):
                draw_items.append(
                    (
                        zs[k],
                        2,
                        (x0[k], y0[k], x1[k], y1[k], x2[k], y2[k], rs[k], gs[k], bs[k], als[k], is_wire, is_solid),
                    )
                )

    @staticmethod
    def _draw_isosurface_triangle(
        painter: QPainter,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        r: int,
        g: int,
        b: int,
        alpha: int,
        is_wire: bool,
        is_solid: bool,
    ) -> None:
        poly = QPolygonF((QPointF(x0, y0), QPointF(x1, y1), QPointF(x2, y2)))
        col = QColor(r, g, b, alpha)
        if is_wire:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(col, 0.75))
            painter.drawPolygon(poly)
        else:
            painter.setBrush(QBrush(col))
            if is_solid:
                painter.setPen(QPen(col, 0.45))
            else:
                painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPolygon(poly)

    def _draw_unit_cell(self, painter: QPainter, cell: np.ndarray, project_batch) -> None:
        edges = _cell_edges(cell)
        pts = np.vstack([p for edge in edges for p in edge])
        proj = project_batch(pts)

        axis_colors = (QColor("#B85A50"), QColor("#3D8265"), QColor("#3E74AB"))
        axis_names = ("a", "b", "c")
        box_color = QColor("#C6BEB2") if self._theme == "light" else QColor("#4A5052")

        for k in range(len(edges)):
            p0 = QPointF(float(proj[2 * k, 0]), float(proj[2 * k, 1]))
            p1 = QPointF(float(proj[2 * k + 1, 0]), float(proj[2 * k + 1, 1]))
            if k < 3:
                pen = QPen(axis_colors[k], 1.65, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
                painter.setPen(pen)
                painter.drawLine(p0, p1)
                vec = p1 - p0
                vlen = math.hypot(vec.x(), vec.y())
                if vlen > 18.0:
                    tip = p1 + QPointF(vec.x() / vlen * 9.0, vec.y() / vlen * 9.0)
                    painter.setFont(self._mono_font)
                    painter.setPen(axis_colors[k])
                    painter.drawText(
                        QRectF(tip.x() - 7, tip.y() - 9, 14, 18),
                        Qt.AlignmentFlag.AlignCenter,
                        axis_names[k],
                    )
            else:
                pen = QPen(box_color, 1.1, Qt.PenStyle.DashLine)
                pen.setDashPattern([4.5, 3.5])
                painter.setPen(pen)
                painter.drawLine(p0, p1)

    def _draw_matte_bond(
        self,
        painter: QPainter,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        width: float,
        u_z: float,
        has_front_collar: bool,
        c0: QColor,
        c1: QColor,
        is_primary: bool,
        depth_fade: float,
        canvas_bg: QColor,
    ) -> None:
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy)
        if length < 0.4:
            return
        alpha = 255 if is_primary else 148
        r_px = width * 0.5
        nx, ny = -dy / length, dx / length
        light_sign = 1.0 if (nx * -0.36 + ny * -0.52 >= 0.0) else -1.0

        if self._model == "ball-and-stick":
            ry_cap = r_px * u_z if has_front_collar else 0.0

            painter.save()
            painter.translate(x0, y0)
            painter.rotate(math.degrees(math.atan2(dy, dx)))

            path = QPainterPath()
            path.moveTo(length, -r_px)
            path.lineTo(0.0, -r_px)
            if ry_cap > 0.15:
                path.arcTo(QRectF(-ry_cap, -r_px, 2.0 * ry_cap, 2.0 * r_px), 90.0, 180.0)
            else:
                path.lineTo(0.0, r_px)
            path.lineTo(length, r_px)
            path.closeSubpath()

            grad = QLinearGradient(0.0, light_sign * r_px, 0.0, -light_sign * r_px)
            b_l_hex, b_m_hex, b_d_hex = get_color_pack_manager().resolve_bond_hex()
            l_c = _blend_qcolor(QColor(b_l_hex), canvas_bg, depth_fade)
            m_c = _blend_qcolor(QColor(b_m_hex), canvas_bg, depth_fade)
            d_c = _blend_qcolor(QColor(b_d_hex), canvas_bg, depth_fade)
            b_c = _blend_qcolor(d_c, m_c, 0.24)
            for c in (l_c, m_c, d_c, b_c):
                c.setAlpha(alpha)
            grad.setColorAt(0.00, l_c)
            grad.setColorAt(0.36, m_c)
            grad.setColorAt(0.84, d_c)
            grad.setColorAt(1.00, b_c)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(grad))
            painter.drawPath(path)

            # Subtle contact ambient occlusion where the cylinder emerges from the back sphere
            if has_front_collar and r_px >= 1.5:
                ao_len = min(length, max(3.0, r_px * 1.45))
                ao_alpha = round((26.0 + 38.0 * u_z) * (alpha / 255.0))
                ao_grad = QLinearGradient(-ry_cap, 0.0, ao_len, 0.0)
                ao_grad.setColorAt(0.0, QColor(20, 26, 30, ao_alpha))
                ao_grad.setColorAt(1.0, QColor(20, 26, 30, 0))
                painter.setBrush(QBrush(ao_grad))
                painter.drawPath(path)

                if ry_cap > 0.45:
                    seam = QPainterPath()
                    seam.moveTo(0.0, -r_px)
                    seam.arcTo(QRectF(-ry_cap, -r_px, 2.0 * ry_cap, 2.0 * r_px), 90.0, 180.0)
                    seam_alpha = round((28.0 + 52.0 * u_z) * (alpha / 255.0))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.setPen(QPen(QColor(22, 28, 32, seam_alpha), 0.75))
                    painter.drawPath(seam)

            painter.restore()
        elif self._model == "stick":
            a0 = _blend_qcolor(c0, canvas_bg, depth_fade)
            a1 = _blend_qcolor(c1, canvas_bg, depth_fade)
            half_len = length * 0.5
            ry_mid = r_px * u_z

            def _cyl_brush(base: QColor) -> QBrush:
                hi = _blend_qcolor(base.lighter(115), QColor("#FFFDF8"), 0.10)
                mid = QColor(base)
                sh = base.darker(126)
                for col in (hi, mid, sh):
                    col.setAlpha(alpha)
                g = QLinearGradient(0.0, light_sign * r_px, 0.0, -light_sign * r_px)
                g.setColorAt(0.0, hi)
                g.setColorAt(0.38, mid)
                g.setColorAt(1.0, sh)
                return QBrush(g)

            painter.save()
            painter.translate(x0, y0)
            painter.rotate(math.degrees(math.atan2(dy, dx)))
            painter.setPen(Qt.PenStyle.NoPen)

            # Back half (0 -> mid) with foreshortened elliptical wrap at the back joint
            p0 = QPainterPath()
            p0.moveTo(half_len + 0.35, -r_px)
            p0.lineTo(0.0, -r_px)
            if has_front_collar and ry_mid > 0.15:
                p0.arcTo(QRectF(-ry_mid, -r_px, 2.0 * ry_mid, 2.0 * r_px), 90.0, 180.0)
            else:
                p0.lineTo(0.0, r_px)
            p0.lineTo(half_len + 0.35, r_px)
            p0.closeSubpath()
            painter.setBrush(_cyl_brush(a0))
            painter.drawPath(p0)

            # Front half (mid -> length) with exact foreshortened elliptical cross-section at midpoint
            p1 = QPainterPath()
            p1.moveTo(length, -r_px)
            p1.lineTo(half_len, -r_px)
            if ry_mid > 0.15:
                p1.arcTo(QRectF(half_len - ry_mid, -r_px, 2.0 * ry_mid, 2.0 * r_px), 90.0, 180.0)
            else:
                p1.lineTo(half_len, r_px)
            p1.lineTo(length, r_px)
            p1.closeSubpath()
            painter.setBrush(_cyl_brush(a1))
            painter.drawPath(p1)
            painter.restore()
        else:
            a0 = _blend_qcolor(c0, canvas_bg, depth_fade)
            a1 = _blend_qcolor(c1, canvas_bg, depth_fade)
            a0.setAlpha(alpha)
            a1.setAlpha(alpha)
            mx, my = (x0 + x1) * 0.5, (y0 + y1) * 0.5
            painter.setPen(QPen(a0, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            painter.drawLine(QPointF(x0, y0), QPointF(mx, my))
            painter.setPen(QPen(a1, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            painter.drawLine(QPointF(mx, my), QPointF(x1, y1))

    def _draw_matte_atom(
        self,
        painter: QPainter,
        idx: int,
        sx: float,
        sy: float,
        sr: float,
        base_color: QColor,
        is_primary: bool,
        depth_fade: float,
        canvas_bg: QColor,
    ) -> None:
        if is_primary and self._hover_idx == idx:
            outer = sr + 8.0
            halo = QRadialGradient(QPointF(sx, sy), outer)
            halo.setColorAt(sr / outer, QColor(30, 91, 88, 190))
            halo.setColorAt((sr + 3.2) / outer, QColor(90, 175, 169, 130))
            halo.setColorAt(1.0, QColor(90, 175, 169, 0))
            painter.setBrush(halo)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(sx, sy), outer, outer)

        color = _blend_qcolor(base_color, canvas_bg, depth_fade)
        alpha = 255 if is_primary else 160
        color.setAlpha(alpha)

        if self._model == "wireframe":
            painter.setBrush(color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(sx, sy), sr, sr)
        elif self._model == "stick":
            grad = QRadialGradient(QPointF(sx - sr * 0.28, sy - sr * 0.34), sr * 1.44)
            c0 = _blend_qcolor(color.lighter(115), QColor("#FFFDF8"), 0.10)
            c1 = QColor(color)
            c2 = color.darker(126)
            for c in (c0, c1, c2):
                c.setAlpha(alpha)
            grad.setColorAt(0.00, c0)
            grad.setColorAt(0.40, c1)
            grad.setColorAt(1.00, c2)
            painter.setBrush(QBrush(grad))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(sx, sy), sr, sr)
        else:
            # 5-stop studio ceramic matte sphere shading with soft warm highlight & subtle bounce edge
            grad = QRadialGradient(QPointF(sx - sr * 0.28, sy - sr * 0.34), sr * 1.44)
            c0 = _blend_qcolor(color.lighter(113), QColor("#FFFDF8"), 0.14)
            c1 = QColor(color)
            c2 = color.darker(115)
            c3 = color.darker(136)
            c4 = color.darker(123)  # Gentle studio bounce-light rim
            for c in (c0, c1, c2, c3, c4):
                c.setAlpha(alpha)
            grad.setColorAt(0.00, c0)
            grad.setColorAt(0.36, c1)
            grad.setColorAt(0.74, c2)
            grad.setColorAt(0.92, c3)
            grad.setColorAt(1.00, c4)
            rim = color.darker(128)
            rim.setAlpha(alpha)
            painter.setBrush(QBrush(grad))
            painter.setPen(QPen(rim, 0.75))
            painter.drawEllipse(QPointF(sx, sy), sr, sr)

    @staticmethod
    def _point_to_rect_dist(px: float, py: float, rx: float, ry: float, rw: float, rh: float) -> float:
        cx = min(max(px, rx), rx + rw)
        cy = min(max(py, ry), ry + rh)
        return math.hypot(px - cx, py - cy)

    @staticmethod
    def _seg_to_rect_dist(
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        rx: float,
        ry: float,
        rw: float,
        rh: float,
    ) -> float:
        """Accurate minimum Euclidean distance between a 2D bond segment and a label box."""
        cx = rx + rw * 0.5
        cy = ry + rh * 0.5
        dx = x1 - x0
        dy = y1 - y0
        denom = dx * dx + dy * dy
        if denom < 1e-9:
            return _Matte3DCanvas._point_to_rect_dist(x0, y0, rx, ry, rw, rh)

        # Sample closest point to box center, endpoints, interior quarters, and box corner projections
        ts = [
            0.0,
            0.25,
            0.5,
            0.75,
            1.0,
            min(1.0, max(0.0, ((cx - x0) * dx + (cy - y0) * dy) / denom)),
        ]
        for corner_x, corner_y in ((rx, ry), (rx + rw, ry), (rx, ry + rh), (rx + rw, ry + rh)):
            ts.append(min(1.0, max(0.0, ((corner_x - x0) * dx + (corner_y - y0) * dy) / denom)))

        best = float("inf")
        for t in ts:
            px = x0 + dx * t
            py = y0 + dy * t
            d = _Matte3DCanvas._point_to_rect_dist(px, py, rx, ry, rw, rh)
            if d < best:
                best = d
                if best == 0.0:
                    return 0.0
        return best

    def _find_clear_label_rect(
        self,
        sx: float,
        sy: float,
        sr: float,
        lw: float,
        lh: float,
        *,
        ring_pad: float,
        placed_rects: Sequence[QRectF],
    ) -> Tuple[QRectF, float]:
        """Choose a label rectangle around `(sx, sy)` that avoids atoms, bonds, HUD, and other labels."""
        w, h = float(self.width()), float(self.height())
        hx, hy = lw * 0.5, lh * 0.5
        search_r = sr + ring_pad + max(lw, lh) + 32.0

        # Pre-filter local obstacles for O(1) scoring per label even on large COF/MOF structures
        local_atoms = [
            (ax, ay, ar)
            for ax, ay, ar in self._projected_atoms_all
            if abs(ax - sx) <= search_r + ar and abs(ay - sy) <= search_r + ar
        ]
        local_bonds = [
            (bx0, by0, bx1, by1, br)
            for bx0, by0, bx1, by1, br in self._projected_bond_segs
            if max(bx0, bx1) + br >= sx - search_r
            and min(bx0, bx1) - br <= sx + search_r
            and max(by0, by1) + br >= sy - search_r
            and min(by0, by1) - br <= sy + search_r
        ]
        local_placed = [
            pr for pr in placed_rects
            if abs(pr.center().x() - sx) <= search_r + pr.width()
            and abs(pr.center().y() - sy) <= search_r + pr.height()
        ]

        # Preferred angles in screen space (-90 = above atom, 0 = right, +90 = below, 180 = left)
        angles_deg = (
            -90.0, -45.0, -135.0, 0.0, 180.0, 45.0, 135.0, 90.0,
            -67.5, -112.5, -22.5, -157.5, 22.5, 157.5, 67.5, 112.5,
        )
        hud_top = QRectF(0.0, 0.0, 320.0, 56.0)
        hud_triad = QRectF(max(0.0, w - 92.0), max(0.0, h - 92.0), 92.0, 92.0)

        best_rect = QRectF(sx - hx, sy - sr - ring_pad - 6.0 - lh, lw, lh)
        best_total = float("inf")
        best_overlap = float("inf")

        for ring_idx, gap in enumerate((5.5, 13.0)):
            r_ring = sr + ring_pad + gap
            for ang_idx, deg in enumerate(angles_deg):
                rad = math.radians(deg)
                cos_t = math.cos(rad)
                sin_t = math.sin(rad)
                m = max(abs(cos_t), abs(sin_t), 1e-6)
                ux = cos_t / m
                uy = sin_t / m
                cx = sx + cos_t * r_ring + ux * hx
                cy = sy + sin_t * r_ring + uy * hy
                rx = cx - hx
                ry = cy - hy
                cand = QRectF(rx, ry, lw, lh)

                overlap_cost = 0.0
                # 1. Keep inside canvas margins
                if rx < 6.0:
                    overlap_cost += 400.0 * (6.0 - rx)
                if ry < 6.0:
                    overlap_cost += 400.0 * (6.0 - ry)
                if rx + lw > w - 6.0:
                    overlap_cost += 400.0 * (rx + lw - (w - 6.0))
                if ry + lh > h - 6.0:
                    overlap_cost += 400.0 * (ry + lh - (h - 6.0))

                # 2. Avoid all rendered atom spheres
                for ax, ay, ar in local_atoms:
                    d = self._point_to_rect_dist(ax, ay, rx, ry, lw, lh)
                    if d < ar + 3.0:
                        pen = (ar + 3.0) - d
                        overlap_cost += 120.0 * pen * pen

                # 3. Avoid all rendered bond cylinders
                for bx0, by0, bx1, by1, br in local_bonds:
                    pad = br + 3.0
                    if max(bx0, bx1) + pad < rx or min(bx0, bx1) - pad > rx + lw:
                        continue
                    if max(by0, by1) + pad < ry or min(by0, by1) - pad > ry + lh:
                        continue
                    d = self._seg_to_rect_dist(bx0, by0, bx1, by1, rx, ry, lw, lh)
                    if d < pad:
                        pen = pad - d
                        overlap_cost += 90.0 * pen * pen

                # 4. Avoid other placed labels
                for pr in local_placed:
                    exp_pr = pr.adjusted(-2.0, -2.0, 2.0, 2.0)
                    if cand.intersects(exp_pr):
                        inter = cand.intersected(exp_pr)
                        overlap_cost += 80.0 * (inter.width() * inter.height() + 8.0)

                # 5. Gently avoid HUD text & bottom-right XYZ triad
                if cand.intersects(hud_top) or cand.intersects(hud_triad):
                    overlap_cost += 250.0

                # Subtle aesthetic preference for Ring 1 and clean top/diagonal cardinal directions
                tie_bias = ring_idx * 4.0 + ang_idx * 0.05
                total = overlap_cost + tie_bias
                if total < best_total:
                    best_total = total
                    best_overlap = overlap_cost
                    best_rect = cand
                    if overlap_cost == 0.0 and ring_idx == 0 and ang_idx == 0:
                        return best_rect, 0.0
            if best_overlap == 0.0:
                return best_rect, 0.0

        # Clamp strictly into canvas if every candidate was tight
        clamped_x = min(max(6.0, best_rect.x()), max(6.0, w - lw - 6.0))
        clamped_y = min(max(6.0, best_rect.y()), max(6.0, h - lh - 6.0))
        return QRectF(clamped_x, clamped_y, lw, lh), best_overlap

    @staticmethod
    def _draw_transparent_label(
        painter: QPainter,
        rect: QRectF,
        text: str,
        ink: QColor,
        canvas_bg: QColor,
        *,
        needs_contour: bool,
    ) -> None:
        """Render atom/charge annotation cleanly without an opaque box covering atoms or bonds."""
        if needs_contour:
            halo = QColor(canvas_bg)
            halo.setAlpha(175)
            painter.setPen(halo)
            for ox, oy in ((-1.0, 0.0), (1.0, 0.0), (0.0, -1.0), (0.0, 1.0)):
                painter.drawText(rect.translated(ox, oy), Qt.AlignmentFlag.AlignCenter, text)
        painter.setPen(ink)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _draw_selection_and_labels(
        self,
        painter: QPainter,
        canvas_bg: QColor,
        muted_ink: QColor,
        accent: QColor,
        *,
        canvas_size: Optional[Tuple[float, float]] = None,
        include_selection: bool = True,
    ) -> None:
        st = self._structure
        by_idx = {idx: (sx, sy, sr) for idx, sx, sy, _, sr in self._projected_primary}

        if st.fixed_indices:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(_FIXED_RING, 1.9, Qt.PenStyle.DashLine))
            for idx in st.fixed_indices:
                if idx in by_idx:
                    sx, sy, sr = by_idx[idx]
                    painter.drawEllipse(QPointF(sx, sy), sr + 3.4, sr + 3.4)

        active_mol = (self._mol_drag_set or self._alt_hover_mol) if include_selection else set()
        if active_mol:
            mol_pen_color = QColor(accent)
            mol_pen_color.setAlpha(220 if self._mol_drag_set else 155)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(
                QPen(
                    mol_pen_color,
                    2.0 if self._mol_drag_set else 1.5,
                    Qt.PenStyle.SolidLine if self._mol_drag_set else Qt.PenStyle.DotLine,
                )
            )
            for idx in active_mol:
                if idx in by_idx:
                    sx, sy, sr = by_idx[idx]
                    painter.drawEllipse(QPointF(sx, sy), sr + 5.6, sr + 5.6)

        placed_rects: List[QRectF] = []
        painter.setFont(self._mono_font)
        fm = painter.fontMetrics()
        lh = float(fm.height())
        if canvas_size is not None:
            cw, ch = float(canvas_size[0]), float(canvas_size[1])
        else:
            cw, ch = float(self.width()), float(self.height())

        def _is_on_screen(x: float, y: float, r: float) -> bool:
            return (-r <= x <= cw + r) and (-r <= y <= ch + r)

        # 1. Selected atom rings + smart obstacle-avoiding transparent labels (highest priority)
        active_selected = self._selected if include_selection else []
        if active_selected:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(accent, 2.2))
            for idx in active_selected:
                if idx in by_idx:
                    sx, sy, sr = by_idx[idx]
                    if _is_on_screen(sx, sy, sr + 8.0):
                        painter.drawEllipse(QPointF(sx, sy), sr + 4.4, sr + 4.4)
            if len(active_selected) <= 4:
                for idx in active_selected:
                    if idx not in by_idx:
                        continue
                    sx, sy, sr = by_idx[idx]
                    if not _is_on_screen(sx, sy, sr):
                        continue
                    lbl = f"{st.symbols[idx]}{idx + 1}"
                    lw = float(fm.horizontalAdvance(lbl)) + 2.0
                    rect, overlap = self._find_clear_label_rect(
                        sx, sy, sr, lw, lh, ring_pad=4.8, placed_rects=placed_rects
                    )
                    placed_rects.append(rect)
                    self._draw_transparent_label(
                        painter, rect, lbl, accent, canvas_bg, needs_contour=(overlap > 0.0)
                    )

        # 2. All-atom labels (when Labels toggle is active), avoiding atoms, bonds, and selection labels
        if self._show_labels:
            selected_set = set(active_selected)
            for idx, (sx, sy, sr) in by_idx.items():
                if idx in selected_set or not _is_on_screen(sx, sy, sr):
                    continue
                lbl = f"{st.symbols[idx]}{idx + 1}"
                lw = float(fm.horizontalAdvance(lbl)) + 2.0
                ring_pad = 3.8 if idx in st.fixed_indices else 0.0
                rect, overlap = self._find_clear_label_rect(
                    sx, sy, sr, lw, lh, ring_pad=ring_pad, placed_rects=placed_rects
                )
                placed_rects.append(rect)
                self._draw_transparent_label(
                    painter, rect, lbl, muted_ink, canvas_bg, needs_contour=(overlap > 0.0)
                )

    def _draw_overlay_text(
        self,
        painter: QPainter,
        muted_ink: QColor,
        accent: QColor,
        *,
        canvas_size: Optional[Tuple[float, float]] = None,
    ) -> None:
        st = self._structure
        cw = float(canvas_size[0]) if canvas_size is not None else float(self.width())
        model_label = {
            "ball-and-stick": tr("viewport.model.ball_stick"),
            "space-filling": tr("viewport.model.space_fill"),
            "stick": tr("viewport.model.stick"),
            "wireframe": tr("viewport.model.wireframe"),
        }.get(self._model, self._model)

        painter.setFont(self.font())
        painter.setPen(muted_ink)
        painter.drawText(16, 24, tr("viewport.overlay.geometry", model=model_label))

        cell_info = st.cell_lengths_angles()
        if cell_info is not None:
            a, b, c, al, be, ga, _ = cell_info
            pbc_str = "".join(ax for ax, fl in zip(("X", "Y", "Z"), st.pbc) if fl) or "NONE"
            cell_line = f"PBC {pbc_str}  ·  a={a:.2f}  b={b:.2f}  c={c:.2f} Å  ({al:.1f}°, {be:.1f}°, {ga:.1f}°)"
        else:
            cell_line = tr("viewport.overlay.non_periodic")
        painter.setFont(self._mono_font)
        painter.drawText(16, 46, cell_line)

        if self._selected:
            if len(self._selected) <= 4:
                names = ", ".join(f"{st.symbols[i]}{i + 1}" for i in self._selected)
                sel_text = tr("viewport.overlay.selected_names", names=names)
            else:
                sel_text = tr("viewport.overlay.selected_count", count=len(self._selected))
            painter.setFont(self.font())
            painter.setPen(accent)
            tw = painter.fontMetrics().horizontalAdvance(sel_text)
            painter.drawText(int(cw) - 18 - tw, 24, sel_text)

    def _draw_axes_triad(
        self,
        painter: QPainter,
        canvas_bg: QColor,
        *,
        canvas_size: Optional[Tuple[float, float]] = None,
    ) -> None:
        if canvas_size is not None:
            cw, ch = float(canvas_size[0]), float(canvas_size[1])
        else:
            cw, ch = float(self.width()), float(self.height())
        origin = QPointF(cw - 48.0, ch - 50.0)
        axes = (
            (np.array([1.0, 0.0, 0.0]), "x", QColor("#B85A50")),
            (np.array([0.0, 1.0, 0.0]), "y", QColor("#3D8265")),
            (np.array([0.0, 0.0, 1.0]), "z", QColor("#3E74AB")),
        )
        dirs = [(self._camera @ vec, lbl, col) for vec, lbl, col in axes]
        end_on = None
        painter.setFont(self._mono_font)
        for vec, lbl, col in sorted(dirs, key=lambda item: float(item[0][2])):
            vx, vy, vz = float(vec[0]), float(vec[1]), float(vec[2])
            offset = QPointF(30.0 * vx, -30.0 * vy)
            end = origin + offset
            length = math.hypot(offset.x(), offset.y())
            if length < 5.0:
                end_on = (vz, lbl, col)
                continue
            unit = offset / length
            head = min(7.5, length * 0.78)
            base = end - unit * head
            wing = QPointF(-unit.y(), unit.x()) * (head * 0.46)
            painter.setPen(QPen(col, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(origin, base)
            painter.setBrush(col)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPolygon(QPolygonF([end, base + wing, base - wing]))
            lp = end + unit * 9.0
            painter.setPen(col)
            painter.drawText(QRectF(lp.x() - 7, lp.y() - 9, 14, 18), Qt.AlignmentFlag.AlignCenter, lbl)

        if end_on is not None:
            vz, lbl, col = end_on
            painter.setPen(QPen(col, 1.4))
            painter.setBrush(canvas_bg)
            painter.drawEllipse(origin, 4.8, 4.8)
            if vz > 0:
                painter.setBrush(col)
                painter.drawEllipse(origin, 1.7, 1.7)
            else:
                painter.drawLine(origin + QPointF(-2, -2), origin + QPointF(2, 2))
                painter.drawLine(origin + QPointF(-2, 2), origin + QPointF(2, -2))

    # ------------------------------------------------------------------
    # Mouse Orbit, Pan, Alt Single-Molecule Transform, Inertial Zoom & Picking
    # ------------------------------------------------------------------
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


class _Matte3DCanvas(_Matte3DRendererMixin, QWidget):
    """Software CPU Raster Matte Ceramic 3D canvas (universal driver-independent fallback)."""

    atom_clicked = Signal(int, bool)
    molecule_transformed = Signal(object, str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._init_matte_state()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        try:
            self._paint_matte_scene(painter)
        finally:
            painter.end()


class _MatteOpenGLCanvas(_Matte3DRendererMixin, QOpenGLWidget):
    """Cross-vendor GPU-accelerated OpenGL Matte 3D canvas (Intel / AMD / NVIDIA iGPU & dGPU)."""

    atom_clicked = Signal(int, bool)
    molecule_transformed = Signal(object, str)
    gpu_info_ready = Signal(object)
    gl_fallback_requested = Signal(str)

    _GL_MULTISAMPLE = 0x809D

    def __init__(self, parent=None, *, auto_fallback: bool = True) -> None:
        super().__init__(parent)
        self._auto_fallback = auto_fallback
        self._gpu_info: GPUInfo = software_gpu_info("Initializing OpenGL...")
        self._gl_iso_renderer = GLIsosurfaceRenderer()
        self.setFormat(build_safe_opengl_format(samples=4))
        self._init_matte_state()

    def set_auto_fallback(self, enabled: bool) -> None:
        self._auto_fallback = enabled

    def initializeGL(self) -> None:
        info = query_active_gl_info(self.context())
        self._gpu_info = info
        self._gl_iso_renderer.cleanup()
        self._gl_iso_renderer.ensure_initialized()
        ctx = self.context()
        if ctx is not None:
            ctx.aboutToBeDestroyed.connect(self._cleanup_gl_resources)
        self.gpu_info_ready.emit(info)
        if not info.hardware_accelerated and self._auto_fallback:
            reason = info.renderer_raw or "Software OpenGL"
            QTimer.singleShot(0, lambda r=reason: self.gl_fallback_requested.emit(r))

    def _cleanup_gl_resources(self) -> None:
        self.makeCurrent()
        try:
            self._gl_iso_renderer.cleanup()
        finally:
            self.doneCurrent()

    def paintGL(self) -> None:
        ctx = self.context()
        if ctx is None or not ctx.isValid():
            if self._auto_fallback:
                QTimer.singleShot(0, lambda: self.gl_fallback_requested.emit("Invalid OpenGL Context"))
            return
        fn = ctx.functions()
        try:
            fn.glEnable(self._GL_MULTISAMPLE)
        except Exception:
            pass
        painter = QPainter(self)
        try:
            self._paint_matte_scene(painter, native_gl=self._gl_iso_renderer, gl_fn=fn)
        finally:
            painter.end()


class StructureViewportWidget(QWidget):
    """Hero 3D Structure Workspace with universal GPU OpenGL / CPU Raster rendering."""

    atoms_selected = Signal(list)
    fix_selected_requested = Signal(list)
    unfix_selected_requested = Signal(list)
    molecule_transformed = Signal(object, str)
    render_backend_changed = Signal(object)
    export_image_requested = Signal()

    def __init__(self, parent=None, *, render_mode: RenderMode = "auto") -> None:
        super().__init__(parent)
        self.setObjectName("structureWorkspace")
        self._structure = StructureData()
        self._bonds: List[Tuple[int, int]] = []
        self._pbc_bonds: List[Tuple[int, int, Tuple[int, int, int]]] = []
        self._display_scene = DisplayScene()
        self._display_scene_key: Optional[Tuple] = None
        self._selected_atoms: List[int] = []
        self._theme: ThemeName = "light"
        self._render_mode: RenderMode = "auto"
        self._use_gl = False
        self._gpu_info: GPUInfo = software_gpu_info()
        self._gl_canvas: Optional[_MatteOpenGLCanvas] = None
        self._last_structure_sig: Optional[Tuple] = None
        self._last_topology_sig: Optional[Tuple] = None
        self._whole_user_override = False
        self._current_model_key = "ball-and-stick"

        # Active MOLDEN / CUBE volumetric state
        self._cube_dataset: Optional[CubeDataset] = None
        self._molden_dataset: Optional[MoldenDataset] = None
        self._active_volume: Optional[VolumeGridData] = None
        self._active_isosurface: Optional[IsosurfaceMesh] = None
        self._vol_updating = False
        self._iso_rebuild_timer = QTimer(self)
        self._iso_rebuild_timer.setSingleShot(True)
        self._iso_rebuild_timer.setInterval(90)
        self._iso_rebuild_timer.timeout.connect(self._rebuild_active_isosurface)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 10)
        layout.setSpacing(8)

        # 1. Clean Swiss Editorial Header (Row 1: Title + Subtitle, Row 2: Floating Pill Controls)
        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(10)
        self.lbl_title = QLabel("H2O_demo", self)
        self.lbl_title.setObjectName("heading")
        self.lbl_subtitle = QLabel("", self)
        self.lbl_subtitle.setObjectName("muted")
        self.lbl_subtitle.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_subtitle.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.btn_export_image = QPushButton(self)
        self.btn_export_image.setStyleSheet("padding: 3px 10px; font-size: 9.2pt;")
        self.btn_export_image.clicked.connect(self.export_image_requested.emit)
        title_row.addWidget(self.lbl_title)
        title_row.addWidget(self.lbl_subtitle, 1)
        title_row.addWidget(self.btn_export_image)
        layout.addLayout(title_row)

        # Floating Glass-Paper Pill Toolbar (Segmented display pills + Cell/Labels/Supercell)
        pill_row = QHBoxLayout()
        pill_row.setContentsMargins(0, 0, 0, 0)
        pill = QFrame(self)
        pill.setObjectName("floatingPill")
        apply_subtle_shadow(pill, blur=14.0, y_offset=3.0, alpha=16)
        pill_layout = QHBoxLayout(pill)
        pill_layout.setContentsMargins(6, 4, 8, 4)
        pill_layout.setSpacing(4)

        self._model_group = QButtonGroup(self)
        self._model_group.setExclusive(True)
        self._model_buttons: List[Tuple[str, QPushButton]] = []
        for tr_key, key in (
            ("viewport.pill.ball_stick", "ball-and-stick"),
            ("viewport.pill.space_fill", "space-filling"),
            ("viewport.pill.stick", "stick"),
            ("viewport.pill.wireframe", "wireframe"),
        ):
            btn = QPushButton(pill)
            btn.setCheckable(True)
            btn.setProperty("pill", True)
            if key == "ball-and-stick":
                btn.setChecked(True)
            btn.clicked.connect(lambda _chk, k=key: self._set_model(k))
            self._model_group.addButton(btn)
            self._model_buttons.append((tr_key, btn))
            pill_layout.addWidget(btn)

        sep1 = QFrame(pill)
        sep1.setObjectName("pillSeparator")
        sep1.setFrameShape(QFrame.Shape.VLine)
        pill_layout.addWidget(sep1)

        self.cell_check = QCheckBox(pill)
        self.cell_check.setChecked(True)
        self.cell_check.toggled.connect(lambda _: self._rerender(reset_cam=False))
        self.labels_check = QCheckBox(pill)
        self.labels_check.setChecked(False)
        self.labels_check.toggled.connect(lambda _: self._rerender(reset_cam=False))
        self.whole_check = QCheckBox(pill)
        self.whole_check.setChecked(False)
        self.whole_check.clicked.connect(self._on_whole_bonds_user_clicked)
        self.whole_check.toggled.connect(self._on_whole_bonds_toggled)
        pill_layout.addWidget(self.cell_check)
        pill_layout.addWidget(self.labels_check)
        pill_layout.addWidget(self.whole_check)

        sep2 = QFrame(pill)
        sep2.setObjectName("pillSeparator")
        sep2.setFrameShape(QFrame.Shape.VLine)
        pill_layout.addWidget(sep2)

        self._lbl_sc = QLabel(pill)
        self._lbl_sc.setObjectName("muted")
        self.rep_x = self._make_repeat_spin("", pill)
        self.rep_y = self._make_repeat_spin("", pill)
        self.rep_z = self._make_repeat_spin("", pill)
        pill_layout.addWidget(self._lbl_sc)
        pill_layout.addWidget(self.rep_x)
        pill_layout.addWidget(self.rep_y)
        pill_layout.addWidget(self.rep_z)

        pill_row.addWidget(pill)
        pill_row.addStretch(1)
        layout.addLayout(pill_row)

        # 1b. Collapsible Orbital / Isosurface Control Bar (visible when MOLDEN or CUBE is loaded)
        self.iso_bar = QFrame(self)
        self.iso_bar.setObjectName("floatingPill")
        apply_subtle_shadow(self.iso_bar, blur=12.0, y_offset=2.0, alpha=14)
        iso_outer = QVBoxLayout(self.iso_bar)
        iso_outer.setContentsMargins(8, 4, 8, 4)
        iso_outer.setSpacing(4)

        # Row 1: Source badge + MO/Field selector + Prev/Next + Grid quality + Clear
        iso_row1 = QHBoxLayout()
        iso_row1.setContentsMargins(0, 0, 0, 0)
        iso_row1.setSpacing(5)

        self._lbl_vol_badge = QLabel(self.iso_bar)
        self._lbl_vol_badge.setObjectName("muted")

        self.btn_mo_prev = QPushButton("◀", self.iso_bar)
        self.btn_mo_prev.setProperty("pill", True)
        self.btn_mo_prev.setFixedWidth(24)
        self.btn_mo_prev.clicked.connect(lambda: self._step_orbital(-1))

        self.mo_combo = QComboBox(self.iso_bar)
        self.mo_combo.setMinimumWidth(190)
        self.mo_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.mo_combo.currentIndexChanged.connect(self._on_mo_selection_changed)

        self.btn_mo_next = QPushButton("▶", self.iso_bar)
        self.btn_mo_next.setProperty("pill", True)
        self.btn_mo_next.setFixedWidth(24)
        self.btn_mo_next.clicked.connect(lambda: self._step_orbital(+1))

        self._lbl_vol_grid = QLabel(self.iso_bar)
        self._lbl_vol_grid.setObjectName("muted")
        self.vol_grid_combo = QComboBox(self.iso_bar)
        self.vol_grid_combo.setMinimumWidth(92)
        self.vol_grid_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.vol_grid_combo.addItem("", 44)
        self.vol_grid_combo.addItem("", 58)
        self.vol_grid_combo.addItem("", 76)
        self.vol_grid_combo.addItem("", 104)
        self.vol_grid_combo.setCurrentIndex(1)
        self.vol_grid_combo.currentIndexChanged.connect(self._on_mo_selection_changed)

        self.btn_vol_clear = QPushButton("×", self.iso_bar)
        self.btn_vol_clear.setProperty("pill", True)
        self.btn_vol_clear.setFixedWidth(24)
        self.btn_vol_clear.clicked.connect(self.clear_volumetric)

        iso_row1.addWidget(self._lbl_vol_badge)
        iso_row1.addWidget(self.btn_mo_prev)
        iso_row1.addWidget(self.mo_combo, 1)
        iso_row1.addWidget(self.btn_mo_next)
        iso_row1.addWidget(self._lbl_vol_grid)
        iso_row1.addWidget(self.vol_grid_combo)
        iso_row1.addWidget(self.btn_vol_clear)
        iso_outer.addLayout(iso_row1)

        # Row 2: Show | Isovalue | ± Dual | Style | Opacity
        iso_row2 = QHBoxLayout()
        iso_row2.setContentsMargins(0, 0, 0, 0)
        iso_row2.setSpacing(6)

        self.chk_iso_show = QCheckBox(self.iso_bar)
        self.chk_iso_show.setChecked(True)
        self.chk_iso_show.toggled.connect(self._on_iso_visual_changed)

        self._lbl_iso_val = QLabel(self.iso_bar)
        self._lbl_iso_val.setObjectName("muted")
        self.iso_value_spin = QDoubleSpinBox(self.iso_bar)
        self.iso_value_spin.setRange(0.0001, 5.0)
        self.iso_value_spin.setDecimals(4)
        self.iso_value_spin.setSingleStep(0.01)
        self.iso_value_spin.setValue(0.05)
        self.iso_value_spin.setFixedWidth(96)
        self.iso_value_spin.valueChanged.connect(self._schedule_iso_rebuild)

        self.chk_iso_dual = QCheckBox(self.iso_bar)
        self.chk_iso_dual.setChecked(True)
        self.chk_iso_dual.toggled.connect(self._schedule_iso_rebuild)

        self._lbl_iso_style = QLabel(self.iso_bar)
        self._lbl_iso_style.setObjectName("muted")
        self.iso_style_combo = QComboBox(self.iso_bar)
        self.iso_style_combo.setMinimumWidth(116)
        self.iso_style_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.iso_style_combo.addItem("", "translucent")
        self.iso_style_combo.addItem("", "solid")
        self.iso_style_combo.addItem("", "wireframe")
        self.iso_style_combo.currentIndexChanged.connect(self._on_iso_visual_changed)

        self._lbl_iso_opacity = QLabel(self.iso_bar)
        self._lbl_iso_opacity.setObjectName("muted")
        self.iso_opacity_spin = QSpinBox(self.iso_bar)
        self.iso_opacity_spin.setRange(10, 100)
        self.iso_opacity_spin.setSingleStep(10)
        self.iso_opacity_spin.setValue(60)
        self.iso_opacity_spin.setSuffix("%")
        self.iso_opacity_spin.setFixedWidth(64)
        self.iso_opacity_spin.valueChanged.connect(self._on_iso_visual_changed)

        iso_row2.addWidget(self.chk_iso_show)
        iso_row2.addWidget(self._lbl_iso_val)
        iso_row2.addWidget(self.iso_value_spin)
        iso_row2.addWidget(self.chk_iso_dual)
        iso_row2.addWidget(self._lbl_iso_style)
        iso_row2.addWidget(self.iso_style_combo)
        iso_row2.addWidget(self._lbl_iso_opacity)
        iso_row2.addWidget(self.iso_opacity_spin)
        iso_row2.addStretch(1)
        iso_outer.addLayout(iso_row2)

        self.iso_bar.setVisible(False)
        layout.addWidget(self.iso_bar)

        # 2. Stacked 3D Canvas (GPU OpenGL + Software CPU Raster fallback)
        self._stack = QStackedWidget(self)
        self._raster_canvas = _Matte3DCanvas(self)
        self._raster_canvas.atom_clicked.connect(self._on_atom_clicked)
        self._raster_canvas.molecule_transformed.connect(self._on_molecule_transformed)
        self._stack.addWidget(self._raster_canvas)
        layout.addWidget(self._stack, 1)

        # 3. Camera Orientation & 6-Direction Step Rotation Bar (both modules aligned on the left)
        camera_row = QHBoxLayout()
        camera_row.setContentsMargins(0, 0, 0, 0)
        camera_row.setSpacing(8)

        rotate_pill = QFrame(self)
        rotate_pill.setObjectName("floatingPill")
        apply_subtle_shadow(rotate_pill, blur=12.0, y_offset=2.0, alpha=14)
        rot_layout = QHBoxLayout(rotate_pill)
        rot_layout.setContentsMargins(8, 3, 6, 3)
        rot_layout.setSpacing(3)

        self._lbl_rotate = QLabel(rotate_pill)
        self._lbl_rotate.setObjectName("muted")
        self.rotate_angle_spin = QDoubleSpinBox(rotate_pill)
        self.rotate_angle_spin.setRange(0.1, 360.0)
        self.rotate_angle_spin.setDecimals(1)
        self.rotate_angle_spin.setSingleStep(5.0)
        self.rotate_angle_spin.setValue(15.0)
        self.rotate_angle_spin.setSuffix("°")
        self.rotate_angle_spin.setFixedWidth(82)
        rot_layout.addWidget(self._lbl_rotate)
        rot_layout.addWidget(self.rotate_angle_spin)

        rot_sep = QFrame(rotate_pill)
        rot_sep.setObjectName("pillSeparator")
        rot_sep.setFrameShape(QFrame.Shape.VLine)
        rot_layout.addWidget(rot_sep)

        self.btn_rot_left = self._make_rotate_btn("left", rotate_pill)
        self.btn_rot_right = self._make_rotate_btn("right", rotate_pill)
        self.btn_rot_up = self._make_rotate_btn("up", rotate_pill)
        self.btn_rot_down = self._make_rotate_btn("down", rotate_pill)
        self.btn_rot_front = self._make_rotate_btn("front", rotate_pill)
        self.btn_rot_back = self._make_rotate_btn("back", rotate_pill)
        self._rotate_buttons: List[Tuple[str, str, QPushButton]] = [
            ("viewport.btn.rot_left", "viewport.tip.rot_left", self.btn_rot_left),
            ("viewport.btn.rot_right", "viewport.tip.rot_right", self.btn_rot_right),
            ("viewport.btn.rot_up", "viewport.tip.rot_up", self.btn_rot_up),
            ("viewport.btn.rot_down", "viewport.tip.rot_down", self.btn_rot_down),
            ("viewport.btn.rot_front", "viewport.tip.rot_front", self.btn_rot_front),
            ("viewport.btn.rot_back", "viewport.tip.rot_back", self.btn_rot_back),
        ]
        for _, _, rbtn in self._rotate_buttons:
            rot_layout.addWidget(rbtn)

        axis_pill = QFrame(self)
        axis_pill.setObjectName("floatingPill")
        apply_subtle_shadow(axis_pill, blur=12.0, y_offset=2.0, alpha=14)
        axis_layout = QHBoxLayout(axis_pill)
        axis_layout.setContentsMargins(6, 3, 6, 3)
        axis_layout.setSpacing(3)

        self.btn_x = self._make_axis_pill_btn("+X", lambda: self._set_axis_view("x"), axis_pill)
        self.btn_y = self._make_axis_pill_btn("+Y", lambda: self._set_axis_view("y"), axis_pill)
        self.btn_z = self._make_axis_pill_btn("+Z", lambda: self._set_axis_view("z"), axis_pill)
        axis_layout.addWidget(self.btn_x)
        axis_layout.addWidget(self.btn_y)
        axis_layout.addWidget(self.btn_z)

        # Match pill heights so both modules align identically along top and bottom edges
        pill_h = max(rotate_pill.sizeHint().height(), axis_pill.sizeHint().height())
        rotate_pill.setMinimumHeight(pill_h)
        axis_pill.setMinimumHeight(pill_h)

        camera_row.addWidget(rotate_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        camera_row.addWidget(axis_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        camera_row.addStretch(1)
        layout.addLayout(camera_row)

        # 4. Clean Minimal Measurement & Quick Action Footer
        footer = QHBoxLayout()
        footer.setContentsMargins(2, 0, 2, 0)
        footer.setSpacing(6)
        self.hud_measure_label = QLabel(self)
        self.hud_measure_label.setObjectName("muted")
        self.hud_measure_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

        self.btn_fix_sel = QPushButton(self)
        self.btn_fix_sel.setStyleSheet("padding: 3px 10px; font-size: 9.2pt;")
        self.btn_fix_sel.setEnabled(False)
        self.btn_fix_sel.clicked.connect(lambda: self.fix_selected_requested.emit(list(self._selected_atoms)))

        self.btn_unfix_sel = QPushButton(self)
        self.btn_unfix_sel.setStyleSheet("padding: 3px 10px; font-size: 9.2pt;")
        self.btn_unfix_sel.setEnabled(False)
        self.btn_unfix_sel.clicked.connect(lambda: self.unfix_selected_requested.emit(list(self._selected_atoms)))

        self.btn_clear_sel = self._make_mini_btn("", lambda: self.atoms_selected.emit([]))
        self.btn_clear_sel.setEnabled(False)

        footer.addWidget(self.hud_measure_label, 1)
        footer.addWidget(self.btn_fix_sel)
        footer.addWidget(self.btn_unfix_sel)
        footer.addWidget(self.btn_clear_sel)
        layout.addLayout(footer)

        # Floating non-intrusive toast
        self.toast = FloatingToast(self, bottom_margin=84)
        self.set_render_mode(render_mode)
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        for tr_key, btn in self._model_buttons:
            btn.setText(tr(tr_key).replace("&", "&&"))
        self.cell_check.setText(tr("viewport.check.cell"))
        self.labels_check.setText(tr("viewport.check.labels"))
        self.whole_check.setText(tr("viewport.check.whole_bonds"))
        self.whole_check.setToolTip(tr("viewport.tip.whole_bonds"))
        self._lbl_sc.setText(tr("viewport.label.supercell"))
        self.rep_x.setToolTip(tr("viewport.tip.repeat_a"))
        self.rep_y.setToolTip(tr("viewport.tip.repeat_b"))
        self.rep_z.setToolTip(tr("viewport.tip.repeat_c"))
        self.btn_fix_sel.setText(tr("viewport.btn.fix_selected"))
        self.btn_fix_sel.setToolTip(tr("viewport.tip.fix_selected"))
        self.btn_unfix_sel.setText(tr("viewport.btn.unfix_selected"))
        self.btn_unfix_sel.setToolTip(tr("viewport.tip.unfix_selected"))
        self.btn_clear_sel.setText(tr("viewport.btn.clear_sel"))
        self.btn_export_image.setText(tr("viewport.btn.export_image"))
        self.btn_export_image.setToolTip(tr("viewport.tip.export_image"))
        self._lbl_rotate.setText(tr("viewport.label.rotate"))
        self.rotate_angle_spin.setToolTip(tr("viewport.tip.rotate_angle"))
        for text_key, tip_key, rbtn in self._rotate_buttons:
            rbtn.setText(tr(text_key).replace("&", "&&"))
            rbtn.setToolTip(tr(tip_key))
        # Volumetric / Orbital control bar translations
        self.chk_iso_show.setText(tr("viewport.iso.show"))
        self._lbl_iso_val.setText(tr("viewport.iso.isovalue"))
        self.chk_iso_dual.setText(tr("viewport.iso.dual"))
        self.chk_iso_dual.setToolTip(tr("viewport.iso.dual_tip"))
        self._lbl_iso_style.setText(tr("viewport.iso.style"))
        self.iso_style_combo.setItemText(0, tr("viewport.iso.style_translucent"))
        self.iso_style_combo.setItemText(1, tr("viewport.iso.style_solid"))
        self.iso_style_combo.setItemText(2, tr("viewport.iso.style_wireframe"))
        self._lbl_iso_opacity.setText(tr("viewport.iso.opacity"))
        self._lbl_vol_grid.setText(tr("viewport.iso.grid"))
        self.vol_grid_combo.setItemText(0, tr("viewport.iso.grid_fast"))
        self.vol_grid_combo.setItemText(1, tr("viewport.iso.grid_medium"))
        self.vol_grid_combo.setItemText(2, tr("viewport.iso.grid_fine"))
        self.vol_grid_combo.setItemText(3, tr("viewport.iso.grid_ultra"))
        self.btn_mo_prev.setToolTip(tr("viewport.iso.prev_mo"))
        self.btn_mo_next.setToolTip(tr("viewport.iso.next_mo"))
        self.btn_vol_clear.setToolTip(tr("viewport.iso.clear"))
        self._refresh_volumetric_badge()
        self._update_hud()
        self._matte_canvas.update()

    def _on_whole_bonds_user_clicked(self, _checked: bool) -> None:
        self._whole_user_override = True

    def _on_whole_bonds_toggled(self, _checked: bool) -> None:
        self._rerender(reset_cam=False)
        self._update_hud()

    def _make_repeat_spin(self, tip: str, parent: QWidget) -> QSpinBox:
        sb = QSpinBox(parent)
        sb.setRange(1, 3)
        sb.setValue(1)
        sb.setFixedWidth(36)
        sb.setToolTip(tip)
        sb.valueChanged.connect(lambda _: self._rerender(reset_cam=False))
        return sb

    def _make_mini_btn(self, text: str, slot) -> QPushButton:
        btn = QPushButton(text, self)
        btn.setStyleSheet("padding: 3px 9px; font-size: 9.2pt;")
        btn.clicked.connect(slot)
        return btn

    def _make_axis_pill_btn(self, text: str, slot, parent: QWidget) -> QPushButton:
        btn = QPushButton(text, parent)
        btn.setProperty("pill", True)
        btn.clicked.connect(slot)
        return btn

    def _make_rotate_btn(self, direction: str, parent: QWidget) -> QPushButton:
        btn = QPushButton(parent)
        btn.setProperty("pill", True)
        btn.setAutoRepeat(True)
        btn.setAutoRepeatDelay(350)
        btn.setAutoRepeatInterval(160)
        btn.clicked.connect(lambda _chk=False, d=direction: self.rotate_view(d))
        return btn

    def _set_model(self, model_key: str) -> None:
        self._current_model_key = model_key
        self._rerender(reset_cam=False)

    def show_toast(self, message: str, *, duration_ms: int = 2300) -> None:
        self.toast.show_message(message, duration_ms=duration_ms)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "toast"):
            self.toast.reposition()

    @property
    def _matte_canvas(self) -> _Matte3DRendererMixin:
        """Return the active Matte 3D canvas (GPU OpenGL or Software CPU Raster)."""
        if self._use_gl and self._gl_canvas is not None:
            return self._gl_canvas
        return self._raster_canvas

    @property
    def render_mode(self) -> RenderMode:
        return self._render_mode

    @property
    def gpu_info(self) -> GPUInfo:
        return self._gpu_info

    @property
    def backend_name(self) -> str:
        return "opengl_gpu" if (self._use_gl and self._gl_canvas is not None) else "software_raster"

    def set_render_mode(self, mode: RenderMode) -> RenderMode:
        """Switch between Auto GPU (Intel/AMD/NVIDIA), forced OpenGL GPU, and Software CPU Raster."""
        normalized: RenderMode = mode if mode in ("auto", "opengl", "software") else "auto"
        prev_canvas = self._matte_canvas
        self._render_mode = normalized

        want_gl = normalized in ("auto", "opengl") and not is_headless_platform()
        if want_gl:
            if self._gl_canvas is None:
                try:
                    gl_c = _MatteOpenGLCanvas(self, auto_fallback=(normalized == "auto"))
                    gl_c.atom_clicked.connect(self._on_atom_clicked)
                    gl_c.molecule_transformed.connect(self._on_molecule_transformed)
                    gl_c.gpu_info_ready.connect(self._on_gpu_info_ready)
                    gl_c.gl_fallback_requested.connect(self._on_gl_fallback_requested)
                    self._stack.addWidget(gl_c)
                    self._gl_canvas = gl_c
                except Exception:
                    self._gl_canvas = None
                    want_gl = False
            else:
                self._gl_canvas.set_auto_fallback(normalized == "auto")

        if want_gl and self._gl_canvas is not None:
            if prev_canvas is not self._gl_canvas:
                self._gl_canvas.copy_camera_from(prev_canvas)
            self._use_gl = True
            self._stack.setCurrentWidget(self._gl_canvas)
            self._gpu_info = self._gl_canvas._gpu_info
        else:
            if prev_canvas is not self._raster_canvas:
                self._raster_canvas.copy_camera_from(prev_canvas)
            self._use_gl = False
            self._stack.setCurrentWidget(self._raster_canvas)
            self._gpu_info = software_gpu_info()

        self._rerender(reset_cam=False)
        self.render_backend_changed.emit(self._gpu_info)
        return self._render_mode

    def _on_gpu_info_ready(self, info: GPUInfo) -> None:
        if self._use_gl:
            self._gpu_info = info
            self.render_backend_changed.emit(info)

    def _on_gl_fallback_requested(self, _reason: str) -> None:
        if self._render_mode == "auto" and self._use_gl:
            prev_canvas = self._matte_canvas
            self._raster_canvas.copy_camera_from(prev_canvas)
            self._use_gl = False
            self._stack.setCurrentWidget(self._raster_canvas)
            self._gpu_info = software_gpu_info()
            self._rerender(reset_cam=False)
            self.render_backend_changed.emit(self._gpu_info)

    def set_title(self, title: str) -> None:
        self.lbl_title.setText(title or "Untitled")

    # ------------------------------------------------------------------
    # Public ViewportBackend API
    # ------------------------------------------------------------------
    def set_structure(self, structure: StructureData, *, reset_cam: Optional[bool] = None) -> None:
        topology_sig = (
            structure.natoms,
            tuple(structure.symbols),
            structure.cell.tobytes() if structure.has_cell and structure.cell is not None else b"",
            structure.pbc,
        )
        sig = (
            topology_sig,
            structure.positions.tobytes() if structure.natoms else b"",
        )
        geometry_changed = sig != self._last_structure_sig
        topology_changed = topology_sig != self._last_topology_sig
        self._last_structure_sig = sig
        self._last_topology_sig = topology_sig
        self._structure = structure
        if geometry_changed:
            self._pbc_bonds = compute_periodic_bonds(structure)
            self._bonds = [(i, j) for i, j, sh in self._pbc_bonds if sh == (0, 0, 0)]
        should_reset = topology_changed if reset_cam is None else bool(reset_cam)
        if should_reset:
            self._whole_user_override = False
        if (geometry_changed or should_reset) and not self._whole_user_override:
            auto_complete = should_auto_complete_bonds(structure, self._pbc_bonds)
            if self.whole_check.isChecked() != auto_complete:
                self.whole_check.blockSignals(True)
                self.whole_check.setChecked(auto_complete)
                self.whole_check.blockSignals(False)
        self._rerender(reset_cam=should_reset)
        self._update_selection_buttons()
        self._update_hud()

    def _update_selection_buttons(self) -> None:
        has_sel = len(self._selected_atoms) > 0
        has_fixed_sel = any(i in self._structure.fixed_indices for i in self._selected_atoms)
        self.btn_fix_sel.setEnabled(has_sel)
        self.btn_unfix_sel.setEnabled(has_fixed_sel)
        self.btn_clear_sel.setEnabled(has_sel)

    def set_selected_atoms(self, indices: Sequence[int]) -> None:
        self._selected_atoms = [i for i in indices if 0 <= i < self._structure.natoms]
        self._update_selection_buttons()
        self._update_hud()
        self._rerender(reset_cam=False)

    def set_theme(self, theme: ThemeName) -> None:
        self._theme = theme
        self._rerender(reset_cam=False)

    def refresh_colors(self) -> None:
        """Repaint immediately after switching or reloading an external atom color pack."""
        self._raster_canvas.invalidate_visual_cache()
        if self._gl_canvas is not None:
            self._gl_canvas.invalidate_visual_cache()
        self._matte_canvas.update()

    def reset_camera(self) -> None:
        self._matte_canvas.reset_camera(animate=True)

    def rotate_view(
        self,
        direction: str,
        angle_deg: Optional[float] = None,
        *,
        animate: bool = True,
    ) -> None:
        """Rotate the 3D view by angle_deg (or the UI spinbox angle) in one of 6 directions."""
        step = self.rotate_angle_spin.value() if angle_deg is None else float(angle_deg)
        self._matte_canvas.rotate_camera(direction, step, animate=animate)

    def _set_axis_view(self, axis: str) -> None:
        self._matte_canvas.set_axis_view(axis)

    # ------------------------------------------------------------------
    # MOLDEN Orbital & CUBE Isosurface API
    # ------------------------------------------------------------------
    def has_volumetric(self) -> bool:
        return self._active_volume is not None or self._molden_dataset is not None or self._cube_dataset is not None

    def active_isosurface(self) -> Optional[IsosurfaceMesh]:
        return self._active_isosurface

    def _refresh_volumetric_badge(self) -> None:
        if self._molden_dataset is not None:
            name = self._molden_dataset.path.name if self._molden_dataset.path else self._molden_dataset.title
            self._lbl_vol_badge.setText(tr("viewport.iso.badge_molden", name=name))
        elif self._cube_dataset is not None:
            name = self._cube_dataset.path.name if self._cube_dataset.path else self._cube_dataset.title
            self._lbl_vol_badge.setText(tr("viewport.iso.badge_cube", name=name))
        else:
            self._lbl_vol_badge.setText("")

    def load_cube_dataset(self, dataset: CubeDataset) -> None:
        """Attach a parsed Gaussian/CP2K CUBE dataset and render its default isosurface."""
        self._vol_updating = True
        try:
            self._molden_dataset = None
            self._cube_dataset = dataset
            self.mo_combo.clear()
            for idx, grid in enumerate(dataset.grids):
                label = f"MO #{dataset.mo_ids[idx]}" if idx < len(dataset.mo_ids) else (grid.label or f"Field #{idx + 1}")
                self.mo_combo.addItem(label, idx)
            multi = len(dataset.grids) > 1
            self.mo_combo.setVisible(multi)
            self.btn_mo_prev.setVisible(multi)
            self.btn_mo_next.setVisible(multi)
            self._lbl_vol_grid.setVisible(False)
            self.vol_grid_combo.setVisible(False)

            vol = dataset.grids[0] if dataset.grids else None
            self._active_volume = vol
            if vol is not None:
                self.iso_value_spin.setValue(vol.suggested_isovalue())
                self.chk_iso_dual.setChecked(vol.is_signed)
            self.chk_iso_show.setChecked(True)
            self.iso_bar.setVisible(True)
            self._refresh_volumetric_badge()
        finally:
            self._vol_updating = False
        self._rebuild_active_isosurface()

    def load_molden_dataset(self, dataset: MoldenDataset) -> None:
        """Attach a parsed `[Molden Format]` wavefunction dataset and render its HOMO."""
        self._vol_updating = True
        try:
            self._cube_dataset = None
            self._molden_dataset = dataset
            self.mo_combo.clear()
            for idx, mo in enumerate(dataset.mos):
                self.mo_combo.addItem(mo.display_label(), idx)
            has_mos = len(dataset.mos) > 0
            self.mo_combo.setVisible(has_mos)
            self.btn_mo_prev.setVisible(has_mos)
            self.btn_mo_next.setVisible(has_mos)
            self._lbl_vol_grid.setVisible(has_mos)
            self.vol_grid_combo.setVisible(has_mos)
            if has_mos:
                self.mo_combo.setCurrentIndex(max(0, min(dataset.default_mo_index, len(dataset.mos) - 1)))
            self.iso_value_spin.setValue(0.05)
            self.chk_iso_dual.setChecked(True)
            self.chk_iso_show.setChecked(True)
            self.iso_bar.setVisible(True)
            self._refresh_volumetric_badge()
        finally:
            self._vol_updating = False
        self._evaluate_and_rebuild_molden()

    def clear_volumetric(self) -> None:
        """Unload active MOLDEN/CUBE dataset and hide the orbital/isosurface controls."""
        self._iso_rebuild_timer.stop()
        self._cube_dataset = None
        self._molden_dataset = None
        self._active_volume = None
        self._active_isosurface = None
        self.iso_bar.setVisible(False)
        self._raster_canvas.set_isosurface(None)
        if self._gl_canvas is not None:
            self._gl_canvas.set_isosurface(None)

    def _step_orbital(self, delta: int) -> None:
        cnt = self.mo_combo.count()
        if cnt <= 1:
            return
        nxt = max(0, min(cnt - 1, self.mo_combo.currentIndex() + delta))
        if nxt != self.mo_combo.currentIndex():
            self.mo_combo.setCurrentIndex(nxt)

    def _on_mo_selection_changed(self, _idx: int) -> None:
        if self._vol_updating:
            return
        if self._molden_dataset is not None:
            self._evaluate_and_rebuild_molden()
        elif self._cube_dataset is not None:
            idx = self.mo_combo.currentIndex()
            if 0 <= idx < len(self._cube_dataset.grids):
                self._active_volume = self._cube_dataset.grids[idx]
                self._rebuild_active_isosurface()

    def _evaluate_and_rebuild_molden(self) -> None:
        if self._molden_dataset is None or not self._molden_dataset.mos:
            self._active_volume = None
            self._apply_isosurface_to_canvases(None)
            return
        mo_idx = max(0, min(self.mo_combo.currentIndex(), len(self._molden_dataset.mos) - 1))
        grid_pts = int(self.vol_grid_combo.currentData() or 56)
        vol = evaluate_molden_orbital(self._molden_dataset, mo_idx, grid_points=grid_pts)
        self._active_volume = vol
        # Auto-adjust isovalue if current value exceeds orbital peak amplitude
        abs_max = max(abs(vol.value_min), abs(vol.value_max))
        if abs_max > 1e-8 and self.iso_value_spin.value() >= abs_max * 0.95:
            self._vol_updating = True
            try:
                self.iso_value_spin.setValue(vol.suggested_isovalue())
            finally:
                self._vol_updating = False
        self._rebuild_active_isosurface()

    def _schedule_iso_rebuild(self, *_args) -> None:
        if self._vol_updating:
            return
        self._iso_rebuild_timer.start()

    def _rebuild_active_isosurface(self) -> None:
        if self._active_volume is None:
            self._apply_isosurface_to_canvases(None)
            return
        style = str(self.iso_style_combo.currentData() or "translucent")
        opacity = self.iso_opacity_spin.value() / 100.0
        mesh = extract_isosurface_mesh(
            self._active_volume,
            self.iso_value_spin.value(),
            dual_sign=self.chk_iso_dual.isChecked(),
            opacity=opacity,
            style=style,
            visible=self.chk_iso_show.isChecked(),
        )
        self._active_isosurface = mesh
        self._apply_isosurface_to_canvases(mesh)

    def _on_iso_visual_changed(self, *_args) -> None:
        if self._vol_updating or self._active_isosurface is None:
            return
        self._active_isosurface.visible = self.chk_iso_show.isChecked()
        self._active_isosurface.style = str(self.iso_style_combo.currentData() or "translucent")
        self._active_isosurface.opacity = self.iso_opacity_spin.value() / 100.0
        self._apply_isosurface_to_canvases(self._active_isosurface)

    def _apply_isosurface_to_canvases(self, mesh: Optional[IsosurfaceMesh]) -> None:
        self._raster_canvas.set_isosurface(mesh)
        if self._gl_canvas is not None:
            self._gl_canvas.set_isosurface(mesh)

    # ------------------------------------------------------------------
    # Rendering Dispatch
    # ------------------------------------------------------------------
    def _rerender(self, *, reset_cam: bool) -> None:
        repeat = (self.rep_x.value(), self.rep_y.value(), self.rep_z.value())
        model = self._current_model_key
        show_cell = self.cell_check.isChecked()
        show_labels = self.labels_check.isChecked()
        complete_bonds = self.whole_check.isChecked()

        scene_key = (self._last_structure_sig, repeat, complete_bonds)
        if scene_key != self._display_scene_key:
            self._display_scene = build_display_scene(
                self._structure,
                repeat=repeat,
                complete_bonds=complete_bonds,
                pbc_bonds=self._pbc_bonds,
            )
            self._display_scene_key = scene_key

        self._matte_canvas.set_scene(
            self._structure,
            self._bonds,
            self._selected_atoms,
            model=model,
            show_cell=show_cell,
            show_labels=show_labels,
            repeat=repeat,
            theme=self._theme,
            reset_cam=reset_cam,
            complete_bonds=complete_bonds,
            display_scene=self._display_scene,
            pbc_bonds=self._pbc_bonds,
        )

    # ------------------------------------------------------------------
    # Picking & Readout
    # ------------------------------------------------------------------
    def _primary_positions(self) -> np.ndarray:
        """Return primary (0..N-1) display coordinates (unwrapped when `Complete` is enabled)."""
        st = self._structure
        if st.natoms == 0:
            return st.positions
        scene = self._display_scene
        if len(scene.orig_indices) < st.natoms or not self.whole_check.isChecked():
            return st.positions
        out = st.positions.copy()
        for disp_i, (orig_i, role) in enumerate(zip(scene.orig_indices, scene.roles)):
            if role == 0 and 0 <= orig_i < st.natoms:
                out[orig_i] = scene.positions[disp_i]
        return out

    def _on_atom_clicked(self, idx: int, toggle_multi: bool) -> None:
        sel = list(self._selected_atoms)
        if toggle_multi:
            if idx in sel:
                sel.remove(idx)
            else:
                sel.append(idx)
        else:
            sel = [] if sel == [idx] else [idx]
        self.atoms_selected.emit(sel)

    def _on_molecule_transformed(self, new_positions: np.ndarray, mode: str) -> None:
        self._structure.positions = np.array(new_positions, dtype=float)
        self._last_structure_sig = None
        self.set_structure(self._structure, reset_cam=False)
        self.molecule_transformed.emit(np.array(new_positions, dtype=float), mode)

    def _update_hud(self) -> None:
        st = self._structure
        if st.natoms == 0:
            self.lbl_subtitle.setText(tr("viewport.empty_subtitle"))
            self.hud_measure_label.setText(tr("viewport.waiting_structure"))
            return

        fixed_note = (
            tr("viewport.subtitle_fixed", fixed=len(st.fixed_indices))
            if st.fixed_indices
            else ""
        )
        self.lbl_subtitle.setText(
            tr(
                "viewport.subtitle",
                formula=st.formula_pretty,
                natoms=st.natoms,
                fixed_note=fixed_note,
            )
        )

        sel = self._selected_atoms
        measure_pos = self._primary_positions()
        if not sel:
            self.hud_measure_label.setText(tr("viewport.hud.default"))
        elif len(sel) == 1:
            i = sel[0]
            p = st.positions[i]
            fix_tag = tr("viewport.hud.fixed_tag") if i in st.fixed_indices else ""
            self.hud_measure_label.setText(
                tr(
                    "viewport.hud.atom",
                    idx=i + 1,
                    symbol=st.symbols[i],
                    x=p[0],
                    y=p[1],
                    z=p[2],
                    fix_tag=fix_tag,
                )
            )
        elif len(sel) == 2:
            i, j = sel
            d = measure_distance(measure_pos, i, j)
            self.hud_measure_label.setText(
                tr(
                    "viewport.hud.bond",
                    i=i + 1,
                    si=st.symbols[i],
                    j=j + 1,
                    sj=st.symbols[j],
                    d=d,
                )
            )
        elif len(sel) == 3:
            i, j, k = sel
            ang = measure_angle(measure_pos, i, j, k)
            self.hud_measure_label.setText(
                tr(
                    "viewport.hud.angle",
                    i=i + 1,
                    si=st.symbols[i],
                    j=j + 1,
                    sj=st.symbols[j],
                    k=k + 1,
                    sk=st.symbols[k],
                    ang=ang,
                )
            )
        elif len(sel) == 4:
            i, j, k, l = sel
            dih = measure_dihedral(measure_pos, i, j, k, l)
            self.hud_measure_label.setText(
                tr(
                    "viewport.hud.dihedral",
                    i=i + 1,
                    j=j + 1,
                    k=k + 1,
                    l=l + 1,
                    dih=dih,
                )
            )
        else:
            self.hud_measure_label.setText(tr("viewport.hud.multi", count=len(sel)))

    def canvas_size(self) -> Tuple[int, int]:
        """Return current logical (width, height) in pixels of the active 3D canvas."""
        canvas = self._matte_canvas
        return (max(1, int(canvas.width())), max(1, int(canvas.height())))

    def has_unit_cell(self) -> bool:
        """Return True if the currently loaded structure defines a periodic unit cell."""
        return bool(self._structure.has_cell and self._structure.cell is not None)

    def render_export_image(
        self,
        output_width: int,
        output_height: int,
        *,
        scale: float = 2.0,
        background: str = "white",
        include_axes: bool = False,
        include_overlay: bool = False,
        include_cell: Optional[bool] = None,
    ) -> QImage:
        """Render the current 3D view into a crisp offscreen QImage with white-margin expansion."""
        w = max(1, int(output_width))
        h = max(1, int(output_height))
        fmt = (
            QImage.Format.Format_ARGB32_Premultiplied
            if background == "transparent"
            else QImage.Format.Format_RGB32
        )
        img = QImage(w, h, fmt)
        if background == "transparent":
            img.fill(Qt.GlobalColor.transparent)
        else:
            img.fill(QColor("#FFFFFF"))
        painter = QPainter(img)
        try:
            self._matte_canvas.render_export_scene(
                painter,
                w,
                h,
                scale=scale,
                background=background,
                include_axes=include_axes,
                include_overlay=include_overlay,
                include_cell=include_cell,
            )
        finally:
            painter.end()
        return img

    def export_image_to_file(
        self,
        file_path: str | Path,
        *,
        fmt: str,
        output_width: int,
        output_height: int,
        scale: float = 2.0,
        background: str = "white",
        include_axes: bool = False,
        include_overlay: bool = False,
        include_cell: Optional[bool] = None,
        jpg_quality: int = 95,
    ) -> Path:
        """Export the current 3D structure display to PNG, JPG, BMP, or true vector PDF."""
        dest = Path(file_path)
        fmt_norm = fmt.strip().lower().lstrip(".")
        if fmt_norm == "jpeg":
            fmt_norm = "jpg"
        if fmt_norm not in ("png", "jpg", "bmp", "pdf"):
            raise ValueError(f"Unsupported export format: {fmt}")

        w = max(1, int(output_width))
        h = max(1, int(output_height))
        effective_bg = background if (background != "transparent" or fmt_norm in ("png", "pdf")) else "white"
        dest.parent.mkdir(parents=True, exist_ok=True)

        if fmt_norm == "pdf":
            # Keep QPdfWriter logical resolution at 96 DPI (matching QImage/screen DIPs) so
            # point-sized QFonts never double-scale when render_export_scene applies render_s.
            pdf_dpi = 96
            page_w_pt = (w / float(pdf_dpi)) * 72.0
            page_h_pt = (h / float(pdf_dpi)) * 72.0
            writer = QPdfWriter(str(dest))
            writer.setTitle(self.lbl_title.text() or "CP2K Studio Structure")
            writer.setCreator("CP2K Studio")
            writer.setResolution(pdf_dpi)
            writer.setPageLayout(
                QPageLayout(
                    QPageSize(QSizeF(page_w_pt, page_h_pt), QPageSize.Unit.Point),
                    QPageLayout.Orientation.Portrait,
                    QMarginsF(0.0, 0.0, 0.0, 0.0),
                    QPageLayout.Unit.Point,
                )
            )
            painter = QPainter(writer)
            try:
                dev_w = max(1, writer.width())
                dev_h = max(1, writer.height())
                if dev_w != w or dev_h != h:
                    painter.scale(dev_w / float(w), dev_h / float(h))
                self._matte_canvas.render_export_scene(
                    painter,
                    w,
                    h,
                    scale=scale,
                    background=effective_bg,
                    include_axes=include_axes,
                    include_overlay=include_overlay,
                    include_cell=include_cell,
                )
            finally:
                painter.end()
            if not dest.is_file() or dest.stat().st_size == 0:
                raise OSError(f"Failed to write PDF file: {dest}")
            return dest

        img = self.render_export_image(
            w,
            h,
            scale=scale,
            background=effective_bg,
            include_axes=include_axes,
            include_overlay=include_overlay,
            include_cell=include_cell,
        )
        qt_fmt = {"png": "PNG", "jpg": "JPEG", "bmp": "BMP"}[fmt_norm]
        quality = int(jpg_quality) if fmt_norm == "jpg" else -1
        if not img.save(str(dest), qt_fmt, quality):
            raise OSError(f"Failed to write {qt_fmt} image: {dest}")
        return dest

    def closeEvent(self, event) -> None:
        super().closeEvent(event)
