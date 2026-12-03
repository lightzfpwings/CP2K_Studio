"""Hardware-accelerated OpenGL VBO molecular renderer for Matte Ceramic atoms & bonds.

Packs atoms (analytic sphere impostors) and bonds (exact orthographic ray-cylinder
impostors or wireframe lines) into static GPU VBOs via vectorized NumPy. On camera
orbit, pan, and zoom frames, ZERO CPU atom/bond loops or depth-sorting occur — only
uniform updates and a handful of `glDrawArrays` calls execute directly on the GPU.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence, Tuple

import numpy as np
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QVector2D, QVector3D, QVector4D
from PySide6.QtOpenGL import QOpenGLBuffer, QOpenGLShader, QOpenGLShaderProgram

from cp2k_studio.core.color_packs import get_color_pack_manager
from cp2k_studio.core.structure_bridge import DisplayScene, get_display_radius
from cp2k_studio.widgets.themes import ThemeName
from .geometry import _element_qcolor
from .gl_shaders import (
    BOND_FRAG_SHADER,
    BOND_VERT_SHADER,
    SPHERE_FRAG_SHADER,
    SPHERE_VERT_SHADER,
    WIRE_FRAG_SHADER,
    WIRE_VERT_SHADER,
    aabb_corners as _aabb_corners,
    pack_bond_quads as _pack_bond_quads,
    pack_sphere_quads as _pack_sphere_quads,
    pack_wire_lines as _pack_wire_lines,
)

# OpenGL numeric constants (no PyOpenGL dependency required)
_GL_FLOAT = 0x1406
_GL_LINES = 0x0001
_GL_TRIANGLES = 0x0004
_GL_DEPTH_BUFFER_BIT = 0x00000100
_GL_DEPTH_TEST = 0x0B71
_GL_CULL_FACE = 0x0B44
_GL_LESS = 0x0201
_GL_LEQUAL = 0x0203
_GL_BLEND = 0x0BE2
_GL_SRC_ALPHA = 0x0302
_GL_ONE_MINUS_SRC_ALPHA = 0x0303
_GL_MULTISAMPLE = 0x809D


@dataclass
class _VBOChunk:
    vbo: Optional[QOpenGLBuffer] = None
    vertex_count: int = 0

    def destroy(self) -> None:
        if self.vbo is not None:
            self.vbo.destroy()
            self.vbo = None
        self.vertex_count = 0

    def upload(self, data: np.ndarray) -> None:
        self.destroy()
        if data.size == 0 or len(data) == 0:
            return
        buf = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
        if not buf.create():
            return
        buf.bind()
        buf.setUsagePattern(QOpenGLBuffer.UsagePattern.StaticDraw)
        raw = np.ascontiguousarray(data, dtype=np.float32).tobytes()
        buf.allocate(raw, len(raw))
        buf.release()
        self.vbo = buf
        self.vertex_count = int(len(data))


class GLMolecularRenderer:
    """Context-bound GPU OpenGL renderer for atoms (spheres) and bonds (cylinders/wireframe)."""

    def __init__(self) -> None:
        self._sphere_prog: Optional[QOpenGLShaderProgram] = None
        self._bond_prog: Optional[QOpenGLShaderProgram] = None
        self._wire_prog: Optional[QOpenGLShaderProgram] = None
        self._ready = False
        self._failed = False

        self._cache_key: Optional[Tuple] = None
        self._cached_corners: np.ndarray = np.zeros((1, 3), dtype=np.float64)
        self._cached_model: str = "ball-and-stick"

        self._opaque_spheres = _VBOChunk()
        self._ghost_spheres = _VBOChunk()
        self._opaque_bonds = _VBOChunk()
        self._ghost_bonds = _VBOChunk()
        self._opaque_wires = _VBOChunk()
        self._ghost_wires = _VBOChunk()

        # Attribute / uniform location caches
        self._sp_loc: dict[str, int] = {}
        self._bd_loc: dict[str, int] = {}
        self._wr_loc: dict[str, int] = {}

    @property
    def is_ready(self) -> bool:
        return self._ready and not self._failed

    @staticmethod
    def _compile_program(vert_src: str, frag_src: str) -> Optional[QOpenGLShaderProgram]:
        prog = QOpenGLShaderProgram()
        ok_v = prog.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Vertex, vert_src)
        ok_f = prog.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Fragment, frag_src)
        if not (ok_v and ok_f and prog.link()):
            return None
        return prog

    def ensure_initialized(self) -> bool:
        if self._ready:
            return True
        if self._failed:
            return False

        sp = self._compile_program(SPHERE_VERT_SHADER, SPHERE_FRAG_SHADER)
        bd = self._compile_program(BOND_VERT_SHADER, BOND_FRAG_SHADER)
        wr = self._compile_program(WIRE_VERT_SHADER, WIRE_FRAG_SHADER)
        if sp is None or bd is None or wr is None:
            self._failed = True
            return False

        self._sphere_prog = sp
        self._bond_prog = bd
        self._wire_prog = wr

        self._sp_loc = {
            "aCenter": sp.attributeLocation("aCenter"),
            "aColor": sp.attributeLocation("aColor"),
            "aCornerRadiusAlpha": sp.attributeLocation("aCornerRadiusAlpha"),
            "uCenter": sp.uniformLocation("uCenter"),
            "uCamRow0": sp.uniformLocation("uCamRow0"),
            "uCamRow1": sp.uniformLocation("uCamRow1"),
            "uCamRow2": sp.uniformLocation("uCamRow2"),
            "uViewParams": sp.uniformLocation("uViewParams"),
            "uPanAndMin": sp.uniformLocation("uPanAndMin"),
            "uCanvasBg": sp.uniformLocation("uCanvasBg"),
            "uDepthParams": sp.uniformLocation("uDepthParams"),
            "uPassParams": sp.uniformLocation("uPassParams"),
        }
        self._bd_loc = {
            "aP0": bd.attributeLocation("aP0"),
            "aP1": bd.attributeLocation("aP1"),
            "aC0": bd.attributeLocation("aC0"),
            "aC1": bd.attributeLocation("aC1"),
            "aCornerMeta": bd.attributeLocation("aCornerMeta"),
            "aAtomRadii": bd.attributeLocation("aAtomRadii"),
            "uCenter": bd.uniformLocation("uCenter"),
            "uCamRow0": bd.uniformLocation("uCamRow0"),
            "uCamRow1": bd.uniformLocation("uCamRow1"),
            "uCamRow2": bd.uniformLocation("uCamRow2"),
            "uViewParams": bd.uniformLocation("uViewParams"),
            "uPanAndMins": bd.uniformLocation("uPanAndMins"),
            "uCanvasBg": bd.uniformLocation("uCanvasBg"),
            "uBondLight": bd.uniformLocation("uBondLight"),
            "uBondMid": bd.uniformLocation("uBondMid"),
            "uBondDark": bd.uniformLocation("uBondDark"),
            "uDepthParams": bd.uniformLocation("uDepthParams"),
            "uPassParams": bd.uniformLocation("uPassParams"),
        }
        self._wr_loc = {
            "aPos": wr.attributeLocation("aPos"),
            "aColorAlpha": wr.attributeLocation("aColorAlpha"),
            "uCenter": wr.uniformLocation("uCenter"),
            "uCamRow0": wr.uniformLocation("uCamRow0"),
            "uCamRow1": wr.uniformLocation("uCamRow1"),
            "uCamRow2": wr.uniformLocation("uCamRow2"),
            "uScaleXYZ": wr.uniformLocation("uScaleXYZ"),
            "uPanNDC": wr.uniformLocation("uPanNDC"),
            "uCanvasBg": wr.uniformLocation("uCanvasBg"),
            "uZRange": wr.uniformLocation("uZRange"),
        }

        if (
            self._sp_loc["aCenter"] < 0
            or self._bd_loc["aP0"] < 0
            or self._wr_loc["aPos"] < 0
        ):
            self._failed = True
            return False

        self._ready = True
        return True

    def clear_buffers(self) -> None:
        self._opaque_spheres.destroy()
        self._ghost_spheres.destroy()
        self._opaque_bonds.destroy()
        self._ghost_bonds.destroy()
        self._opaque_wires.destroy()
        self._ghost_wires.destroy()
        self._cache_key = None

    def cleanup(self) -> None:
        self.clear_buffers()
        self._sphere_prog = None
        self._bond_prog = None
        self._wire_prog = None
        self._ready = False
        self._failed = False

    def _sync_scene(
        self,
        scene: DisplayScene,
        *,
        scene_version: int,
        model: str,
        theme: ThemeName,
    ) -> None:
        color_pack_id = get_color_pack_manager().current_id
        m_atoms = len(scene.symbols)
        key = (id(scene), scene_version, m_atoms, len(scene.bonds), model, theme, color_pack_id)
        if key == self._cache_key:
            return

        self._cache_key = key
        self._cached_model = model
        self._opaque_spheres.destroy()
        self._ghost_spheres.destroy()
        self._opaque_bonds.destroy()
        self._ghost_bonds.destroy()
        self._opaque_wires.destroy()
        self._ghost_wires.destroy()

        if m_atoms == 0:
            self._cached_corners = np.zeros((1, 3), dtype=np.float64)
            return

        pos = np.asarray(scene.positions, dtype=np.float32)
        self._cached_corners = _aabb_corners(scene.positions)

        # Deduplicate symbol -> (radius, rgb) lookup so packing stays O(unique_elements) + vectorized
        sym_radii: dict[str, float] = {}
        sym_rgb: dict[str, Tuple[float, float, float]] = {}
        for sym in set(scene.symbols):
            sym_radii[sym] = 0.0 if model == "wireframe" else float(get_display_radius(sym, model))
            qc = _element_qcolor(sym, model, theme)
            sym_rgb[sym] = (qc.redF(), qc.greenF(), qc.blueF())

        radii_ang = np.fromiter((sym_radii[s] for s in scene.symbols), dtype=np.float32, count=m_atoms)
        colors_rgb = np.array([sym_rgb[s] for s in scene.symbols], dtype=np.float32)
        roles = np.asarray(scene.roles, dtype=np.int32)
        solid_atom_mask = roles != 2
        ghost_atom_mask = ~solid_atom_mask

        self._opaque_spheres.upload(
            _pack_sphere_quads(pos[solid_atom_mask], colors_rgb[solid_atom_mask], radii_ang[solid_atom_mask], 1.0)
        )
        if np.any(ghost_atom_mask):
            self._ghost_spheres.upload(
                _pack_sphere_quads(
                    pos[ghost_atom_mask],
                    colors_rgb[ghost_atom_mask],
                    radii_ang[ghost_atom_mask],
                    160.0 / 255.0,
                )
            )

        if model != "space-filling" and scene.bonds:
            bonds_arr = np.asarray(scene.bonds, dtype=np.int32)
            idx0 = bonds_arr[:, 0]
            idx1 = bonds_arr[:, 1]
            solid_bond_mask = (roles[idx0] != 2) & (roles[idx1] != 2)
            ghost_bond_mask = ~solid_bond_mask

            if model == "wireframe":
                self._opaque_wires.upload(
                    _pack_wire_lines(pos, colors_rgb, idx0[solid_bond_mask], idx1[solid_bond_mask], 1.0)
                )
                if np.any(ghost_bond_mask):
                    self._ghost_wires.upload(
                        _pack_wire_lines(
                            pos,
                            colors_rgb,
                            idx0[ghost_bond_mask],
                            idx1[ghost_bond_mask],
                            148.0 / 255.0,
                        )
                    )
            else:
                if model == "ball-and-stick":
                    is_h = np.fromiter((s == "H" for s in scene.symbols), dtype=bool, count=m_atoms)
                    half_w = np.where(is_h[idx0] | is_h[idx1], 0.068, 0.088).astype(np.float32)
                else:
                    half_w = np.full(len(idx0), 0.13, dtype=np.float32)

                self._opaque_bonds.upload(
                    _pack_bond_quads(
                        pos,
                        colors_rgb,
                        radii_ang,
                        idx0[solid_bond_mask],
                        idx1[solid_bond_mask],
                        half_w[solid_bond_mask],
                        1.0,
                    )
                )
                if np.any(ghost_bond_mask):
                    self._ghost_bonds.upload(
                        _pack_bond_quads(
                            pos,
                            colors_rgb,
                            radii_ang,
                            idx0[ghost_bond_mask],
                            idx1[ghost_bond_mask],
                            half_w[ghost_bond_mask],
                            148.0 / 255.0,
                        )
                    )

    def _draw_sphere_chunk(self, fn, chunk: _VBOChunk, pass_mode: float, dpr: float) -> None:
        if chunk.vbo is None or chunk.vertex_count <= 0 or self._sphere_prog is None:
            return
        prog = self._sphere_prog
        loc = self._sp_loc
        prog.setUniformValue(loc["uPassParams"], QVector2D(pass_mode, dpr))
        chunk.vbo.bind()
        stride = 40  # 10 float32s
        prog.enableAttributeArray(loc["aCenter"])
        prog.enableAttributeArray(loc["aColor"])
        prog.enableAttributeArray(loc["aCornerRadiusAlpha"])
        prog.setAttributeBuffer(loc["aCenter"], _GL_FLOAT, 0, 3, stride)
        prog.setAttributeBuffer(loc["aColor"], _GL_FLOAT, 12, 3, stride)
        prog.setAttributeBuffer(loc["aCornerRadiusAlpha"], _GL_FLOAT, 24, 4, stride)
        fn.glDrawArrays(_GL_TRIANGLES, 0, chunk.vertex_count)
        prog.disableAttributeArray(loc["aCenter"])
        prog.disableAttributeArray(loc["aColor"])
        prog.disableAttributeArray(loc["aCornerRadiusAlpha"])
        chunk.vbo.release()

    def _draw_bond_chunk(self, fn, chunk: _VBOChunk, pass_mode: float, dpr: float) -> None:
        if chunk.vbo is None or chunk.vertex_count <= 0 or self._bond_prog is None:
            return
        prog = self._bond_prog
        loc = self._bd_loc
        prog.setUniformValue(loc["uPassParams"], QVector2D(pass_mode, dpr))
        chunk.vbo.bind()
        stride = 72  # 18 float32s
        for attr, offset, size in (
            ("aP0", 0, 3),
            ("aP1", 12, 3),
            ("aC0", 24, 3),
            ("aC1", 36, 3),
            ("aCornerMeta", 48, 4),
            ("aAtomRadii", 64, 2),
        ):
            a_loc = loc[attr]
            prog.enableAttributeArray(a_loc)
            prog.setAttributeBuffer(a_loc, _GL_FLOAT, offset, size, stride)
        fn.glDrawArrays(_GL_TRIANGLES, 0, chunk.vertex_count)
        for attr in ("aP0", "aP1", "aC0", "aC1", "aCornerMeta", "aAtomRadii"):
            prog.disableAttributeArray(loc[attr])
        chunk.vbo.release()

    def _draw_wire_chunk(self, fn, chunk: _VBOChunk) -> None:
        if chunk.vbo is None or chunk.vertex_count <= 0 or self._wire_prog is None:
            return
        prog = self._wire_prog
        loc = self._wr_loc
        chunk.vbo.bind()
        stride = 28  # 7 float32s
        prog.enableAttributeArray(loc["aPos"])
        prog.enableAttributeArray(loc["aColorAlpha"])
        prog.setAttributeBuffer(loc["aPos"], _GL_FLOAT, 0, 3, stride)
        prog.setAttributeBuffer(loc["aColorAlpha"], _GL_FLOAT, 12, 4, stride)
        fn.glDrawArrays(_GL_LINES, 0, chunk.vertex_count)
        prog.disableAttributeArray(loc["aPos"])
        prog.disableAttributeArray(loc["aColorAlpha"])
        chunk.vbo.release()

    def render_scene(
        self,
        fn,
        scene: DisplayScene,
        *,
        scene_version: int,
        model: str,
        theme: ThemeName,
        canvas_bg: QColor,
        viewport_phys: Tuple[int, int],
        logical_size: Tuple[float, float],
        center: np.ndarray,
        camera: np.ndarray,
        scale: float,
        pan: QPointF,
        fit_radius: float,
        dpr: float,
    ) -> bool:
        """Render all atoms and bonds on the GPU with exact per-pixel depth & studio shading."""
        if not self.ensure_initialized():
            return False
        self._sync_scene(scene, scene_version=scene_version, model=model, theme=theme)
        if self._opaque_spheres.vertex_count == 0 and self._ghost_spheres.vertex_count == 0:
            return True

        pw, ph = max(1, int(viewport_phys[0])), max(1, int(viewport_phys[1]))
        lw, lh = max(1.0, float(logical_size[0])), max(1.0, float(logical_size[1]))
        z_half = max(float(fit_radius) * 6.0, 200.0)
        scale_z = 1.0 / z_half

        # O(1) camera-space depth span from 8 AABB corners for subtle studio depth fade
        rel_corners_z = (self._cached_corners - center) @ camera[2]
        z_min = float(rel_corners_z.min())
        z_max = float(rel_corners_z.max())
        z_span = max(z_max - z_min, 1e-4)

        v_center = QVector3D(float(center[0]), float(center[1]), float(center[2]))
        v_cam0 = QVector3D(float(camera[0, 0]), float(camera[0, 1]), float(camera[0, 2]))
        v_cam1 = QVector3D(float(camera[1, 0]), float(camera[1, 1]), float(camera[1, 2]))
        v_cam2 = QVector3D(float(camera[2, 0]), float(camera[2, 1]), float(camera[2, 2]))
        pan_x = float(2.0 * pan.x() / lw)
        pan_y = float(-2.0 * pan.y() / lh)
        v_pan_ndc = QVector2D(pan_x, pan_y)
        v_view_params = QVector4D(float(scale), float(2.0 / lw), float(2.0 / lh), float(scale_z))
        v_bg = QVector3D(canvas_bg.redF(), canvas_bg.greenF(), canvas_bg.blueF())

        sphere_style = 2.0 if model == "wireframe" else (1.0 if model == "stick" else 0.0)
        min_atom_px = 2.0 if model == "wireframe" else 2.4
        bond_style = 1.0 if model == "stick" else 0.0
        min_bond_half_px = 0.8 if model == "stick" else 0.7
        v_sp_pan_min = QVector4D(pan_x, pan_y, float(min_atom_px), 0.0)
        v_bd_pan_mins = QVector4D(pan_x, pan_y, float(min_bond_half_px), float(min_atom_px))

        b_l_hex, b_m_hex, b_d_hex = get_color_pack_manager().resolve_bond_hex()
        qc_bl, qc_bm, qc_bd = QColor(b_l_hex), QColor(b_m_hex), QColor(b_d_hex)
        v_bl = QVector3D(qc_bl.redF(), qc_bl.greenF(), qc_bl.blueF())
        v_bm = QVector3D(qc_bm.redF(), qc_bm.greenF(), qc_bm.blueF())
        v_bd = QVector3D(qc_bd.redF(), qc_bd.greenF(), qc_bd.blueF())

        fn.glViewport(0, 0, pw, ph)
        fn.glEnable(_GL_MULTISAMPLE)
        fn.glEnable(_GL_DEPTH_TEST)
        fn.glDisable(_GL_CULL_FACE)
        fn.glClearDepthf(1.0)
        fn.glClear(_GL_DEPTH_BUFFER_BIT)
        fn.glColorMask(True, True, True, True)

        def _bind_spheres() -> None:
            prog = self._sphere_prog
            loc = self._sp_loc
            prog.bind()
            prog.setUniformValue(loc["uCenter"], v_center)
            prog.setUniformValue(loc["uCamRow0"], v_cam0)
            prog.setUniformValue(loc["uCamRow1"], v_cam1)
            prog.setUniformValue(loc["uCamRow2"], v_cam2)
            prog.setUniformValue(loc["uViewParams"], v_view_params)
            prog.setUniformValue(loc["uPanAndMin"], v_sp_pan_min)
            prog.setUniformValue(loc["uCanvasBg"], v_bg)
            prog.setUniformValue(loc["uDepthParams"], QVector4D(z_max, z_span, scale_z, sphere_style))

        def _bind_bonds() -> None:
            prog = self._bond_prog
            loc = self._bd_loc
            prog.bind()
            prog.setUniformValue(loc["uCenter"], v_center)
            prog.setUniformValue(loc["uCamRow0"], v_cam0)
            prog.setUniformValue(loc["uCamRow1"], v_cam1)
            prog.setUniformValue(loc["uCamRow2"], v_cam2)
            prog.setUniformValue(loc["uViewParams"], v_view_params)
            prog.setUniformValue(loc["uPanAndMins"], v_bd_pan_mins)
            prog.setUniformValue(loc["uCanvasBg"], v_bg)
            prog.setUniformValue(loc["uBondLight"], v_bl)
            prog.setUniformValue(loc["uBondMid"], v_bm)
            prog.setUniformValue(loc["uBondDark"], v_bd)
            prog.setUniformValue(loc["uDepthParams"], QVector4D(z_max, z_span, scale_z, bond_style))

        def _bind_wires() -> None:
            prog = self._wire_prog
            loc = self._wr_loc
            prog.bind()
            prog.setUniformValue(loc["uCenter"], v_center)
            prog.setUniformValue(loc["uCamRow0"], v_cam0)
            prog.setUniformValue(loc["uCamRow1"], v_cam1)
            prog.setUniformValue(loc["uCamRow2"], v_cam2)
            prog.setUniformValue(loc["uScaleXYZ"], QVector3D(float(2.0 * scale / lw), float(2.0 * scale / lh), float(scale_z)))
            prog.setUniformValue(loc["uPanNDC"], v_pan_ndc)
            prog.setUniformValue(loc["uCanvasBg"], v_bg)
            prog.setUniformValue(loc["uZRange"], QVector2D(z_max, z_span))

        try:
            # --- Pass 0: Opaque depth-tested solid cores (exact analytic gl_FragDepth) ---
            fn.glDisable(_GL_BLEND)
            fn.glDepthMask(True)
            fn.glDepthFunc(_GL_LESS)

            if self._opaque_spheres.vertex_count > 0:
                _bind_spheres()
                self._draw_sphere_chunk(fn, self._opaque_spheres, 0.0, dpr)
                self._sphere_prog.release()

            if self._opaque_bonds.vertex_count > 0:
                _bind_bonds()
                self._draw_bond_chunk(fn, self._opaque_bonds, 0.0, dpr)
                self._bond_prog.release()
            elif self._opaque_wires.vertex_count > 0:
                fn.glLineWidth(max(1.0, 1.6 * dpr))
                _bind_wires()
                self._draw_wire_chunk(fn, self._opaque_wires)
                self._wire_prog.release()

            # --- Pass 1: 1-pixel analytic anti-aliased edge feathering (zero depth halo) ---
            fn.glEnable(_GL_BLEND)
            fn.glBlendFunc(_GL_SRC_ALPHA, _GL_ONE_MINUS_SRC_ALPHA)
            fn.glDepthMask(False)
            fn.glDepthFunc(_GL_LEQUAL)

            if self._opaque_bonds.vertex_count > 0:
                _bind_bonds()
                self._draw_bond_chunk(fn, self._opaque_bonds, 1.0, dpr)
                self._bond_prog.release()

            if self._opaque_spheres.vertex_count > 0:
                _bind_spheres()
                self._draw_sphere_chunk(fn, self._opaque_spheres, 1.0, dpr)
                self._sphere_prog.release()

            # --- Pass 2 + 3: Translucent ghost/periodic-image atoms & bonds (depth pre-pass) ---
            has_ghost = (
                self._ghost_spheres.vertex_count > 0
                or self._ghost_bonds.vertex_count > 0
                or self._ghost_wires.vertex_count > 0
            )
            if has_ghost:
                # Depth pre-pass against existing opaque depth buffer
                fn.glColorMask(False, False, False, False)
                fn.glDepthMask(True)
                fn.glDepthFunc(_GL_LESS)
                fn.glDisable(_GL_BLEND)

                if self._ghost_spheres.vertex_count > 0:
                    _bind_spheres()
                    self._draw_sphere_chunk(fn, self._ghost_spheres, 2.0, dpr)
                    self._sphere_prog.release()
                if self._ghost_bonds.vertex_count > 0:
                    _bind_bonds()
                    self._draw_bond_chunk(fn, self._ghost_bonds, 2.0, dpr)
                    self._bond_prog.release()

                # Blended color pass on winning ghost front surface
                fn.glColorMask(True, True, True, True)
                fn.glDepthMask(False)
                fn.glDepthFunc(_GL_LEQUAL)
                fn.glEnable(_GL_BLEND)
                fn.glBlendFunc(_GL_SRC_ALPHA, _GL_ONE_MINUS_SRC_ALPHA)

                if self._ghost_bonds.vertex_count > 0:
                    _bind_bonds()
                    self._draw_bond_chunk(fn, self._ghost_bonds, 3.0, dpr)
                    self._bond_prog.release()
                elif self._ghost_wires.vertex_count > 0:
                    fn.glLineWidth(max(1.0, 1.6 * dpr))
                    _bind_wires()
                    self._draw_wire_chunk(fn, self._ghost_wires)
                    self._wire_prog.release()
                if self._ghost_spheres.vertex_count > 0:
                    _bind_spheres()
                    self._draw_sphere_chunk(fn, self._ghost_spheres, 3.0, dpr)
                    self._sphere_prog.release()
        finally:
            # Strictly restore OpenGL state before returning control to Qt QPainter
            fn.glColorMask(True, True, True, True)
            fn.glDepthMask(True)
            fn.glDepthFunc(_GL_LESS)
            fn.glDisable(_GL_DEPTH_TEST)
            fn.glDisable(_GL_BLEND)
            if self._sphere_prog is not None:
                self._sphere_prog.release()
            if self._bond_prog is not None:
                self._bond_prog.release()
            if self._wire_prog is not None:
                self._wire_prog.release()
        return True
