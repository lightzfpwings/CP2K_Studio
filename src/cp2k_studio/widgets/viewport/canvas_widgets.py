"""Concrete CPU Raster (`_Matte3DCanvas`) and GPU OpenGL (`_MatteOpenGLCanvas`) widgets."""

from __future__ import annotations

from PySide6.QtCore import QTimer, Signal
from PySide6.QtGui import QPainter
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QWidget

from .gl_isosurface import GLIsosurfaceRenderer
from .gl_scene import GLMolecularRenderer
from .gpu_backend import (
    GPUInfo,
    build_safe_opengl_format,
    query_active_gl_info,
    software_gpu_info,
)
from .matte_canvas import _Matte3DRendererMixin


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
