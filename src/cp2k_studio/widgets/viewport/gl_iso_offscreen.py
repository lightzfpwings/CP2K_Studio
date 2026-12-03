"""Offscreen 4x MSAA OpenGL FBO isosurface renderer for CPU mode and high-res exports."""

from __future__ import annotations

from typing import Optional, Tuple

import numpy as np
from PySide6.QtCore import QPointF
from PySide6.QtGui import QImage, QOffscreenSurface, QOpenGLContext, QSurfaceFormat
from PySide6.QtOpenGL import QOpenGLFramebufferObject, QOpenGLFramebufferObjectFormat

from cp2k_studio.core.volumetric import IsosurfaceMesh

from .gl_isosurface import GLIsosurfaceRenderer

_GL_DEPTH_BUFFER_BIT = 0x00000100
_GL_COLOR_BUFFER_BIT = 0x00004000


class GLOffscreenIsosurfaceRenderer:
    """Offscreen 4x MSAA OpenGL FBO renderer for CPU Raster mode and high-res PNG/PDF export."""

    def __init__(self) -> None:
        self._ctx: Optional[QOpenGLContext] = None
        self._surface: Optional[QOffscreenSurface] = None
        self._fbo: Optional[QOpenGLFramebufferObject] = None
        self._fbo_size: Tuple[int, int] = (0, 0)
        self._renderer = GLIsosurfaceRenderer()
        self._init_attempted = False
        self._available = False

    def _ensure_context(self) -> bool:
        if self._init_attempted:
            return self._available
        self._init_attempted = True
        try:
            fmt = QSurfaceFormat()
            fmt.setDepthBufferSize(24)
            fmt.setSamples(4)
            ctx = QOpenGLContext()
            ctx.setFormat(fmt)
            if not ctx.create():
                return False
            surf = QOffscreenSurface()
            surf.setFormat(ctx.format())
            surf.create()
            if not surf.isValid() or not ctx.makeCurrent(surf):
                return False
            ok = self._renderer.ensure_initialized()
            ctx.doneCurrent()
            if not ok:
                return False
            self._ctx = ctx
            self._surface = surf
            self._available = True
            return True
        except Exception:
            self._available = False
            return False

    def render_pass_image(
        self,
        mesh: IsosurfaceMesh,
        *,
        pixel_size: Tuple[int, int],
        logical_size: Tuple[float, float],
        center: np.ndarray,
        camera: np.ndarray,
        scale: float,
        pan: QPointF,
        fit_radius: float,
        pass_mode: str,
    ) -> Optional[QImage]:
        """Render one smooth Phong pass into a transparent RGBA `QImage` (or None if GL unavailable)."""
        if not self._ensure_context() or self._ctx is None or self._surface is None:
            return None

        pw = max(1, min(4096, int(pixel_size[0])))
        ph = max(1, min(4096, int(pixel_size[1])))

        prev_ctx = QOpenGLContext.currentContext()
        prev_surf = prev_ctx.surface() if prev_ctx is not None else None
        if not self._ctx.makeCurrent(self._surface):
            return None
        try:
            if self._fbo is None or self._fbo_size != (pw, ph):
                fbo_fmt = QOpenGLFramebufferObjectFormat()
                fbo_fmt.setAttachment(QOpenGLFramebufferObject.Attachment.CombinedDepthStencil)
                fbo_fmt.setSamples(4)
                self._fbo = QOpenGLFramebufferObject(pw, ph, fbo_fmt)
                if not self._fbo.isValid():
                    fbo_fmt.setSamples(0)
                    self._fbo = QOpenGLFramebufferObject(pw, ph, fbo_fmt)
                if not self._fbo.isValid():
                    self._fbo = None
                    self._fbo_size = (0, 0)
                    return None
                self._fbo_size = (pw, ph)

            self._fbo.bind()
            fn = self._ctx.functions()
            fn.glViewport(0, 0, pw, ph)
            fn.glClearColor(0.0, 0.0, 0.0, 0.0)
            fn.glClear(_GL_COLOR_BUFFER_BIT | _GL_DEPTH_BUFFER_BIT)
            self._renderer.render_pass(
                fn,
                mesh,
                viewport_phys=(pw, ph),
                logical_size=logical_size,
                center=center,
                camera=camera,
                scale=scale,
                pan=pan,
                fit_radius=fit_radius,
                pass_mode=pass_mode,
                premultiply_alpha=True,
                blend_over_existing=False,
            )
            self._fbo.release()
            return self._fbo.toImage()
        except Exception:
            return None
        finally:
            self._ctx.doneCurrent()
            if prev_ctx is not None and prev_surf is not None:
                prev_ctx.makeCurrent(prev_surf)

    def cleanup(self) -> None:
        if self._ctx is not None and self._surface is not None:
            if self._ctx.makeCurrent(self._surface):
                self._renderer.cleanup()
                self._fbo = None
                self._ctx.doneCurrent()
        self._ctx = None
        self._surface = None
        self._available = False
        self._init_attempted = False


_OFFSCREEN_GL_RENDERER: Optional[GLOffscreenIsosurfaceRenderer] = None


def get_offscreen_gl_renderer() -> GLOffscreenIsosurfaceRenderer:
    global _OFFSCREEN_GL_RENDERER
    if _OFFSCREEN_GL_RENDERER is None:
        _OFFSCREEN_GL_RENDERER = GLOffscreenIsosurfaceRenderer()
    return _OFFSCREEN_GL_RENDERER
