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
