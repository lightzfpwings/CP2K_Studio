"""Context-bound hardware-accelerated OpenGL per-pixel Phong & Fresnel isosurface renderer."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

import numpy as np
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QVector2D, QVector3D, QVector4D
from PySide6.QtOpenGL import QOpenGLBuffer, QOpenGLShader, QOpenGLShaderProgram

from cp2k_studio.core.volumetric import IsosurfaceMesh

from .gl_iso_shaders import (
    ISO_FRAG_SHADER,
    ISO_VERT_SHADER,
    build_interleaved_triangles,
    build_interleaved_wireframe,
)

_GL_FLOAT = 0x1406
_GL_LINES = 0x0001
_GL_TRIANGLES = 0x0004
_GL_DEPTH_BUFFER_BIT = 0x00000100
_GL_DEPTH_TEST = 0x0B71
_GL_CULL_FACE = 0x0B44
_GL_FRONT = 0x0404
_GL_BACK = 0x0405
_GL_CCW = 0x0901
_GL_LESS = 0x0201
_GL_LEQUAL = 0x0203
_GL_GREATER = 0x0204
_GL_GEQUAL = 0x0206
_GL_BLEND = 0x0BE2
_GL_SRC_ALPHA = 0x0302
_GL_ONE_MINUS_SRC_ALPHA = 0x0303
_GL_ONE = 0x0001
_GL_MULTISAMPLE = 0x809D


@dataclass
class _LobeVBO:
    tri_vbo: Optional[QOpenGLBuffer] = None
    tri_vertex_count: int = 0
    wire_vbo: Optional[QOpenGLBuffer] = None
    wire_vertex_count: int = 0

    def destroy(self) -> None:
        if self.tri_vbo is not None:
            self.tri_vbo.destroy()
            self.tri_vbo = None
        if self.wire_vbo is not None:
            self.wire_vbo.destroy()
            self.wire_vbo = None
        self.tri_vertex_count = 0
        self.wire_vertex_count = 0


class GLIsosurfaceRenderer:
    """Context-bound GPU OpenGL per-pixel Phong isosurface renderer with VBO caching."""

    def __init__(self) -> None:
        self._program: Optional[QOpenGLShaderProgram] = None
        self._ready = False
        self._failed = False
        self._cached_mesh_id: int = -1
        self._pos_lobe = _LobeVBO()
        self._neg_lobe = _LobeVBO()
        self._loc_pos = -1
        self._loc_norm = -1
        self._u_center = -1
        self._u_cam0 = -1
        self._u_cam1 = -1
        self._u_cam2 = -1
        self._u_scale = -1
        self._u_pan = -1
        self._u_color = -1
        self._u_params = -1

    def ensure_initialized(self) -> bool:
        if self._ready:
            return True
        if self._failed:
            return False
        prog = QOpenGLShaderProgram()
        ok_v = prog.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Vertex, ISO_VERT_SHADER)
        ok_f = prog.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Fragment, ISO_FRAG_SHADER)
        ok_l = prog.link() if (ok_v and ok_f) else False
        if not ok_l:
            self._failed = True
            return False
        self._program = prog
        self._loc_pos = prog.attributeLocation("aPos")
        self._loc_norm = prog.attributeLocation("aNormal")
        self._u_center = prog.uniformLocation("uCenter")
        self._u_cam0 = prog.uniformLocation("uCamRow0")
        self._u_cam1 = prog.uniformLocation("uCamRow1")
        self._u_cam2 = prog.uniformLocation("uCamRow2")
        self._u_scale = prog.uniformLocation("uScaleXYZ")
        self._u_pan = prog.uniformLocation("uPanNDC")
        self._u_color = prog.uniformLocation("uColor")
        self._u_params = prog.uniformLocation("uParams")
        self._ready = self._loc_pos >= 0 and self._loc_norm >= 0
        if not self._ready:
            self._failed = True
        return self._ready

    def clear_buffers(self) -> None:
        self._pos_lobe.destroy()
        self._neg_lobe.destroy()
        self._cached_mesh_id = -1

    def cleanup(self) -> None:
        self.clear_buffers()
        self._program = None
        self._ready = False

    def _upload_lobe_tri(self, lobe: _LobeVBO, verts: np.ndarray, faces: np.ndarray, normals: np.ndarray) -> None:
        lobe.destroy()
        packed = build_interleaved_triangles(verts, faces, normals)
        if len(packed) == 0:
            return
        vbo = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
        if not vbo.create():
            return
        vbo.bind()
        vbo.setUsagePattern(QOpenGLBuffer.UsagePattern.StaticDraw)
        raw = packed.tobytes()
        vbo.allocate(raw, len(raw))
        vbo.release()
        lobe.tri_vbo = vbo
        lobe.tri_vertex_count = len(packed)

    def _ensure_wire_vbo(self, lobe: _LobeVBO, verts: np.ndarray, faces: np.ndarray, normals: np.ndarray) -> None:
        if lobe.wire_vbo is not None or len(faces) == 0:
            return
        packed = build_interleaved_wireframe(verts, faces, normals)
        if len(packed) == 0:
            return
        vbo = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
        if not vbo.create():
            return
        vbo.bind()
        vbo.setUsagePattern(QOpenGLBuffer.UsagePattern.StaticDraw)
        raw = packed.tobytes()
        vbo.allocate(raw, len(raw))
        vbo.release()
        lobe.wire_vbo = vbo
        lobe.wire_vertex_count = len(packed)

    def _sync_mesh(self, mesh: IsosurfaceMesh) -> None:
        if mesh.mesh_id != self._cached_mesh_id:
            self._upload_lobe_tri(self._pos_lobe, mesh.pos_verts, mesh.pos_faces, mesh.pos_normals)
            self._upload_lobe_tri(self._neg_lobe, mesh.neg_verts, mesh.neg_faces, mesh.neg_normals)
            self._cached_mesh_id = mesh.mesh_id
        if mesh.style == "wireframe":
            self._ensure_wire_vbo(self._pos_lobe, mesh.pos_verts, mesh.pos_faces, mesh.pos_normals)
            self._ensure_wire_vbo(self._neg_lobe, mesh.neg_verts, mesh.neg_faces, mesh.neg_normals)

    def _draw_lobe(self, fn, lobe: _LobeVBO, color_hex: str, *, wireframe: bool) -> None:
        vbo = lobe.wire_vbo if wireframe else lobe.tri_vbo
        count = lobe.wire_vertex_count if wireframe else lobe.tri_vertex_count
        if vbo is None or count <= 0 or self._program is None:
            return
        c = QColor(color_hex)
        self._program.setUniformValue(self._u_color, QVector3D(c.redF(), c.greenF(), c.blueF()))
        vbo.bind()
        self._program.enableAttributeArray(self._loc_pos)
        self._program.enableAttributeArray(self._loc_norm)
        stride = 24
        self._program.setAttributeBuffer(self._loc_pos, _GL_FLOAT, 0, 3, stride)
        self._program.setAttributeBuffer(self._loc_norm, _GL_FLOAT, 12, 3, stride)
        fn.glDrawArrays(_GL_LINES if wireframe else _GL_TRIANGLES, 0, count)
        self._program.disableAttributeArray(self._loc_pos)
        self._program.disableAttributeArray(self._loc_norm)
        vbo.release()

    def render_pass(
        self,
        fn,
        mesh: IsosurfaceMesh,
        *,
        viewport_phys: Tuple[int, int],
        logical_size: Tuple[float, float],
        center: np.ndarray,
        camera: np.ndarray,
        scale: float,
        pan: QPointF,
        fit_radius: float,
        pass_mode: str,
        premultiply_alpha: bool = False,
        blend_over_existing: bool = True,
    ) -> None:
        """Execute a GPU Phong render pass (`'back'`, `'front'`, `'solid'`, `'wire'`)."""
        if not self.ensure_initialized() or self._program is None:
            return
        self._sync_mesh(mesh)
        if self._pos_lobe.tri_vertex_count == 0 and self._neg_lobe.tri_vertex_count == 0:
            return

        pw, ph = max(1, int(viewport_phys[0])), max(1, int(viewport_phys[1]))
        lw, lh = max(1.0, float(logical_size[0])), max(1.0, float(logical_size[1]))
        z_half = max(float(fit_radius) * 6.0, 200.0)

        fn.glViewport(0, 0, pw, ph)
        fn.glEnable(_GL_MULTISAMPLE)
        fn.glEnable(_GL_DEPTH_TEST)
        fn.glFrontFace(_GL_CCW)

        prog = self._program
        prog.bind()
        prog.setUniformValue(self._u_center, QVector3D(float(center[0]), float(center[1]), float(center[2])))
        prog.setUniformValue(self._u_cam0, QVector3D(float(camera[0, 0]), float(camera[0, 1]), float(camera[0, 2])))
        prog.setUniformValue(self._u_cam1, QVector3D(float(camera[1, 0]), float(camera[1, 1]), float(camera[1, 2])))
        prog.setUniformValue(self._u_cam2, QVector3D(float(camera[2, 0]), float(camera[2, 1]), float(camera[2, 2])))
        prog.setUniformValue(self._u_scale, QVector3D(2.0 * scale / lw, 2.0 * scale / lh, 1.0 / z_half))
        prog.setUniformValue(self._u_pan, QVector2D(float(2.0 * pan.x() / lw), float(-2.0 * pan.y() / lh)))
        premult_f = 1.0 if premultiply_alpha else 0.0

        try:
            if pass_mode == "wire":
                fn.glClear(_GL_DEPTH_BUFFER_BIT)
                fn.glDisable(_GL_CULL_FACE)
                fn.glDepthFunc(_GL_LESS)
                fn.glDepthMask(True)
                fn.glColorMask(True, True, True, True)
                if blend_over_existing:
                    fn.glEnable(_GL_BLEND)
                    fn.glBlendFunc(_GL_ONE if premultiply_alpha else _GL_SRC_ALPHA, _GL_ONE_MINUS_SRC_ALPHA)
                else:
                    fn.glDisable(_GL_BLEND)
                prog.setUniformValue(self._u_params, QVector4D(float(max(0.25, mesh.opacity)), 1.0, 1.0, premult_f))
                self._draw_lobe(fn, self._pos_lobe, mesh.pos_color, wireframe=True)
                self._draw_lobe(fn, self._neg_lobe, mesh.neg_color, wireframe=True)

            elif pass_mode == "solid":
                fn.glClear(_GL_DEPTH_BUFFER_BIT)
                fn.glDisable(_GL_BLEND)
                fn.glDisable(_GL_CULL_FACE)
                fn.glDepthMask(True)
                fn.glDepthFunc(_GL_LESS)
                fn.glColorMask(True, True, True, True)
                prog.setUniformValue(self._u_params, QVector4D(1.0, 1.0, 0.0, premult_f))
                self._draw_lobe(fn, self._pos_lobe, mesh.pos_color, wireframe=False)
                self._draw_lobe(fn, self._neg_lobe, mesh.neg_color, wireframe=False)

            elif pass_mode in ("back", "front"):
                is_back = pass_mode == "back"
                fn.glClearDepthf(0.0 if is_back else 1.0)
                fn.glClear(_GL_DEPTH_BUFFER_BIT)
                fn.glEnable(_GL_CULL_FACE)
                fn.glCullFace(_GL_FRONT if is_back else _GL_BACK)
                prog.setUniformValue(
                    self._u_params,
                    QVector4D(float(mesh.opacity), 0.56 if is_back else 1.0, 0.0, premult_f),
                )

                fn.glColorMask(False, False, False, False)
                fn.glDepthMask(True)
                fn.glDepthFunc(_GL_GREATER if is_back else _GL_LESS)
                self._draw_lobe(fn, self._pos_lobe, mesh.pos_color, wireframe=False)
                self._draw_lobe(fn, self._neg_lobe, mesh.neg_color, wireframe=False)

                fn.glColorMask(True, True, True, True)
                fn.glDepthMask(False)
                fn.glDepthFunc(_GL_GEQUAL if is_back else _GL_LEQUAL)
                if blend_over_existing:
                    fn.glEnable(_GL_BLEND)
                    fn.glBlendFunc(_GL_ONE if premultiply_alpha else _GL_SRC_ALPHA, _GL_ONE_MINUS_SRC_ALPHA)
                else:
                    fn.glDisable(_GL_BLEND)
                self._draw_lobe(fn, self._pos_lobe, mesh.pos_color, wireframe=False)
                self._draw_lobe(fn, self._neg_lobe, mesh.neg_color, wireframe=False)
                fn.glClearDepthf(1.0)
        finally:
            fn.glColorMask(True, True, True, True)
            fn.glDepthMask(True)
            fn.glDepthFunc(_GL_LESS)
            fn.glClearDepthf(1.0)
            fn.glDisable(_GL_CULL_FACE)
            fn.glDisable(_GL_DEPTH_TEST)
            fn.glDisable(_GL_BLEND)
            prog.release()
