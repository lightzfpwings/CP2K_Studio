"""Hardware-accelerated OpenGL VBO molecular renderer for Matte Ceramic atoms & bonds."""

from __future__ import annotations

from typing import Optional, Tuple

import numpy as np
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QVector2D, QVector3D, QVector4D
from PySide6.QtOpenGL import QOpenGLShader, QOpenGLShaderProgram

from cp2k_studio.core.color_packs import get_color_pack_manager
from cp2k_studio.core.structure import DisplayScene
from cp2k_studio.widgets.themes import ThemeName

from .gl_buffers import GLMolecularBuffers, VBOChunk
from .gl_shaders import (
    BOND_FRAG_SHADER,
    BOND_VERT_SHADER,
    SPHERE_FRAG_SHADER,
    SPHERE_VERT_SHADER,
    WIRE_FRAG_SHADER,
    WIRE_VERT_SHADER,
)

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


class GLMolecularRenderer:
    """Context-bound GPU OpenGL renderer for atoms (spheres) and bonds (cylinders/wireframe)."""

    def __init__(self) -> None:
        self._sphere_prog: Optional[QOpenGLShaderProgram] = None
        self._bond_prog: Optional[QOpenGLShaderProgram] = None
        self._wire_prog: Optional[QOpenGLShaderProgram] = None
        self._ready = False
        self._failed = False
        self._buffers = GLMolecularBuffers()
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

        if self._sp_loc["aCenter"] < 0 or self._bd_loc["aP0"] < 0 or self._wr_loc["aPos"] < 0:
            self._failed = True
            return False

        self._ready = True
        return True

    def clear_buffers(self) -> None:
        self._buffers.clear()

    def cleanup(self) -> None:
        self.clear_buffers()
        self._sphere_prog = None
        self._bond_prog = None
        self._wire_prog = None
        self._ready = False
        self._failed = False

    def _draw_sphere_chunk(self, fn, chunk: VBOChunk, pass_mode: float, dpr: float) -> None:
        if chunk.vbo is None or chunk.vertex_count <= 0 or self._sphere_prog is None:
            return
        prog = self._sphere_prog
        loc = self._sp_loc
        prog.setUniformValue(loc["uPassParams"], QVector2D(pass_mode, dpr))
        chunk.vbo.bind()
        stride = 40
        for attr, offset, size in (("aCenter", 0, 3), ("aColor", 12, 3), ("aCornerRadiusAlpha", 24, 4)):
            prog.enableAttributeArray(loc[attr])
            prog.setAttributeBuffer(loc[attr], _GL_FLOAT, offset, size, stride)
        fn.glDrawArrays(_GL_TRIANGLES, 0, chunk.vertex_count)
        for attr in ("aCenter", "aColor", "aCornerRadiusAlpha"):
            prog.disableAttributeArray(loc[attr])
        chunk.vbo.release()

    def _draw_bond_chunk(self, fn, chunk: VBOChunk, pass_mode: float, dpr: float) -> None:
        if chunk.vbo is None or chunk.vertex_count <= 0 or self._bond_prog is None:
            return
        prog = self._bond_prog
        loc = self._bd_loc
        prog.setUniformValue(loc["uPassParams"], QVector2D(pass_mode, dpr))
        chunk.vbo.bind()
        stride = 72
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

    def _draw_wire_chunk(self, fn, chunk: VBOChunk) -> None:
        if chunk.vbo is None or chunk.vertex_count <= 0 or self._wire_prog is None:
            return
        prog = self._wire_prog
        loc = self._wr_loc
        chunk.vbo.bind()
        stride = 28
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
        buf = self._buffers
        buf.sync_scene(scene, scene_version=scene_version, model=model, theme=theme)
        if buf.opaque_spheres.vertex_count == 0 and buf.ghost_spheres.vertex_count == 0:
            return True

        pw, ph = max(1, int(viewport_phys[0])), max(1, int(viewport_phys[1]))
        lw, lh = max(1.0, float(logical_size[0])), max(1.0, float(logical_size[1]))
        z_half = max(float(fit_radius) * 6.0, 200.0)
        scale_z = 1.0 / z_half

        rel_corners_z = (buf.cached_corners - center) @ camera[2]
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
            prog, loc = self._sphere_prog, self._sp_loc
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
            prog, loc = self._bond_prog, self._bd_loc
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
            prog, loc = self._wire_prog, self._wr_loc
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
            fn.glDisable(_GL_BLEND)
            fn.glDepthMask(True)
            fn.glDepthFunc(_GL_LESS)

            if buf.opaque_spheres.vertex_count > 0:
                _bind_spheres()
                self._draw_sphere_chunk(fn, buf.opaque_spheres, 0.0, dpr)
                self._sphere_prog.release()

            if buf.opaque_bonds.vertex_count > 0:
                _bind_bonds()
                self._draw_bond_chunk(fn, buf.opaque_bonds, 0.0, dpr)
                self._bond_prog.release()
            elif buf.opaque_wires.vertex_count > 0:
                fn.glLineWidth(max(1.0, 1.6 * dpr))
                _bind_wires()
                self._draw_wire_chunk(fn, buf.opaque_wires)
                self._wire_prog.release()

            fn.glEnable(_GL_BLEND)
            fn.glBlendFunc(_GL_SRC_ALPHA, _GL_ONE_MINUS_SRC_ALPHA)
            fn.glDepthMask(False)
            fn.glDepthFunc(_GL_LEQUAL)

            if buf.opaque_bonds.vertex_count > 0:
                _bind_bonds()
                self._draw_bond_chunk(fn, buf.opaque_bonds, 1.0, dpr)
                self._bond_prog.release()

            if buf.opaque_spheres.vertex_count > 0:
                _bind_spheres()
                self._draw_sphere_chunk(fn, buf.opaque_spheres, 1.0, dpr)
                self._sphere_prog.release()

            has_ghost = (
                buf.ghost_spheres.vertex_count > 0
                or buf.ghost_bonds.vertex_count > 0
                or buf.ghost_wires.vertex_count > 0
            )
            if has_ghost:
                fn.glColorMask(False, False, False, False)
                fn.glDepthMask(True)
                fn.glDepthFunc(_GL_LESS)
                fn.glDisable(_GL_BLEND)

                if buf.ghost_spheres.vertex_count > 0:
                    _bind_spheres()
                    self._draw_sphere_chunk(fn, buf.ghost_spheres, 2.0, dpr)
                    self._sphere_prog.release()
                if buf.ghost_bonds.vertex_count > 0:
                    _bind_bonds()
                    self._draw_bond_chunk(fn, buf.ghost_bonds, 2.0, dpr)
                    self._bond_prog.release()

                fn.glColorMask(True, True, True, True)
                fn.glDepthMask(False)
                fn.glDepthFunc(_GL_LEQUAL)
                fn.glEnable(_GL_BLEND)
                fn.glBlendFunc(_GL_SRC_ALPHA, _GL_ONE_MINUS_SRC_ALPHA)

                if buf.ghost_bonds.vertex_count > 0:
                    _bind_bonds()
                    self._draw_bond_chunk(fn, buf.ghost_bonds, 3.0, dpr)
                    self._bond_prog.release()
                elif buf.ghost_wires.vertex_count > 0:
                    fn.glLineWidth(max(1.0, 1.6 * dpr))
                    _bind_wires()
                    self._draw_wire_chunk(fn, buf.ghost_wires)
                    self._wire_prog.release()
                if buf.ghost_spheres.vertex_count > 0:
                    _bind_spheres()
                    self._draw_sphere_chunk(fn, buf.ghost_spheres, 3.0, dpr)
                    self._sphere_prog.release()
        finally:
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
