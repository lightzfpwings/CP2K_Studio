"""Modular PySide6 UI widget packages for CP2K Studio."""

from __future__ import annotations

from cp2k_studio.widgets.editor import (
    AstTreeWidget,
    CP2KCodeEditor,
    CP2KSyntaxHighlighter,
    DiagnosticsPanel,
    DiffPreviewDialog,
    SectionInspectorPanel,
)
from cp2k_studio.widgets.export_image import (
    ExportGeometry,
    ExportImageDialog,
    ImageExportOptions,
    compute_export_geometry,
)
from cp2k_studio.widgets.options import CalculationOptionsPanel, SchemaBrowserPanel
from cp2k_studio.widgets.predefined import PredefinedParametersDialog, PresetsBar
from cp2k_studio.widgets.structure_panel import StructurePanel
from cp2k_studio.widgets.themes import ThemeName, apply_theme, get_palette
from cp2k_studio.widgets.viewport import GPUInfo, RenderMode, StructureViewportWidget

__all__ = [
    "AstTreeWidget",
    "CP2KCodeEditor",
    "CP2KSyntaxHighlighter",
    "CalculationOptionsPanel",
    "DiagnosticsPanel",
    "DiffPreviewDialog",
    "ExportGeometry",
    "ExportImageDialog",
    "GPUInfo",
    "ImageExportOptions",
    "PredefinedParametersDialog",
    "PresetsBar",
    "RenderMode",
    "SchemaBrowserPanel",
    "SectionInspectorPanel",
    "StructurePanel",
    "StructureViewportWidget",
    "ThemeName",
    "apply_theme",
    "compute_export_geometry",
    "get_palette",
]
