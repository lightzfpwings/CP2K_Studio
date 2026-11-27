"""3D Structure Viewport package with cross-vendor GPU OpenGL and CPU Raster backends."""

from __future__ import annotations

from cp2k_studio.widgets.viewport.base import ViewportBackend
from cp2k_studio.widgets.viewport.gpu_backend import (
    GPUInfo,
    RenderMode,
    classify_gl_adapter,
    configure_qt_graphics,
)
from cp2k_studio.widgets.viewport.pyvista_viewport import StructureViewportWidget

__all__ = [
    "GPUInfo",
    "RenderMode",
    "StructureViewportWidget",
    "ViewportBackend",
    "classify_gl_adapter",
    "configure_qt_graphics",
]
