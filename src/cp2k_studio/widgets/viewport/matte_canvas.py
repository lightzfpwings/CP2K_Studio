"""Matte 3D scene painter, high-DPI export renderer, and CPU/OpenGL canvas widgets."""

from __future__ import annotations

import math
from typing import List, Optional, Tuple

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPen
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QWidget

from cp2k_studio.core.color_packs import get_color_pack_manager
from cp2k_studio.core.i18n import tr
from cp2k_studio.core.structure_bridge import get_display_radius
from cp2k_studio.widgets.viewport.gl_isosurface import (
    GLIsosurfaceRenderer,
    get_offscreen_gl_renderer,
)
from cp2k_studio.widgets.viewport.gl_scene import GLMolecularRenderer
from cp2k_studio.widgets.viewport.gpu_backend import (
    GPUInfo,
    build_safe_opengl_format,
    query_active_gl_info,
    software_gpu_info,
)
from .geometry import _ACCENT_DARK, _ACCENT_LIGHT, _cell_edges, _element_qcolor, _supercell_shifts
from .matte_camera import _MatteCameraMixin
from .matte_interaction import _MatteInteractionMixin
from .matte_overlays import _MatteOverlaysMixin
from .matte_primitives import _MattePrimitivesMixin


class _Matte3DRendererMixin(
    _MatteCameraMixin,
    _MattePrimitivesMixin,
    _MatteOverlaysMixin,
    _MatteInteractionMixin,
):
    """Shared Matte Ceramic 3D painting pipeline for CPU Raster and GPU OpenGL canvases."""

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
        native_mol_gl: Optional[GLMolecularRenderer] = None,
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
        self._last_frame_w = w
        self._last_frame_h = h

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

        scene = self._display_scene
        m_atoms = len(scene.symbols)
        mol_used_gpu = False
        if (
            m_atoms > 0
            and native_mol_gl is not None
            and gl_fn is not None
            and native_mol_gl.ensure_initialized()
        ):
            painter.beginNativePainting()
            try:
                mol_used_gpu = native_mol_gl.render_scene(
                    gl_fn,
                    scene,
                    scene_version=self._scene_positions_version,
                    model=self._model,
                    theme=self._theme,
                    canvas_bg=canvas_bg,
                    viewport_phys=(phys_w, phys_h),
                    logical_size=(w, h),
                    center=center,
                    camera=self._camera,
                    scale=scale,
                    pan=self._pan,
                    fit_radius=fit_radius,
                    dpr=dpr,
                )
            finally:
                painter.endNativePainting()
            if mol_used_gpu:
                self._proj_lists_dirty = True

        if not mol_used_gpu:
            self._paint_cpu_molecules(
                painter,
                canvas_bg=canvas_bg,
                scale=scale,
                project_batch=project_batch,
                cam_t=cam_t,
                iso=iso,
                iso_used_gpu=iso_used_gpu,
            )
        else:
            if m_atoms == 0:
                self._projected_primary_data = []
                self._projected_pickable_data = []
                self._projected_pickable_bonds_data = []
                self._projected_atoms_all_data = []
                self._projected_bond_segs_data = []
                self._proj_lists_dirty = False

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
            draw_hover_halo=mol_used_gpu,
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
            list(self._projected_primary_data),
            list(self._projected_pickable_data),
            list(self._projected_pickable_bonds_data),
            list(self._projected_atoms_all_data),
            list(self._projected_bond_segs_data),
            self._proj_lists_dirty,
            self._pick_cache_key,
            self._last_frame_center.copy(),
            self._last_frame_fit_radius,
            self._last_frame_scale,
            self._last_frame_w,
            self._last_frame_h,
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
                self._projected_primary_data,
                self._projected_pickable_data,
                self._projected_pickable_bonds_data,
                self._projected_atoms_all_data,
                self._projected_bond_segs_data,
                self._proj_lists_dirty,
                self._pick_cache_key,
                self._last_frame_center,
                self._last_frame_fit_radius,
                self._last_frame_scale,
                self._last_frame_w,
                self._last_frame_h,
            ) = saved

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
        self._gl_mol_renderer = GLMolecularRenderer()
        self.setFormat(build_safe_opengl_format(samples=4))
        self._init_matte_state()

    @property
    def gpu_shader_active(self) -> bool:
        return self._gpu_info.hardware_accelerated and self._gl_mol_renderer.is_ready

    def set_auto_fallback(self, enabled: bool) -> None:
        self._auto_fallback = enabled

    def initializeGL(self) -> None:
        info = query_active_gl_info(self.context())
        self._gpu_info = info
        self._gl_iso_renderer.cleanup()
        self._gl_iso_renderer.ensure_initialized()
        self._gl_mol_renderer.cleanup()
        self._gl_mol_renderer.ensure_initialized()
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
            self._gl_mol_renderer.cleanup()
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
            self._paint_matte_scene(
                painter,
                native_gl=self._gl_iso_renderer,
                native_mol_gl=self._gl_mol_renderer,
                gl_fn=fn,
            )
        finally:
            painter.end()
