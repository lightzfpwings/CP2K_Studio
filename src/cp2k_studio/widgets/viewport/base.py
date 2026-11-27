"""Abstract backend protocol for CP2K Studio 3D structure viewports."""

from __future__ import annotations

from typing import Protocol, Sequence

from cp2k_studio.core.structure_bridge import StructureData
from cp2k_studio.widgets.themes import ThemeName


class ViewportBackend(Protocol):
    """Decouples MainWindow from the concrete 3D rendering engine (OpenGL GPU / CPU Raster)."""

    def set_structure(self, structure: StructureData) -> None: ...

    def set_selected_atoms(self, indices: Sequence[int]) -> None: ...

    def set_theme(self, theme: ThemeName) -> None: ...

    def reset_camera(self) -> None: ...

    def rotate_view(self, direction: str, angle_deg: float | None = None) -> None: ...
