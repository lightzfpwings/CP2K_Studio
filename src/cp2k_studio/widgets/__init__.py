"""PySide6 UI widgets for CP2K Studio."""

from __future__ import annotations

from cp2k_studio.widgets.ast_tree import AstTreeWidget
from cp2k_studio.widgets.code_editor import CP2KCodeEditor
from cp2k_studio.widgets.diagnostics_panel import DiagnosticsPanel
from cp2k_studio.widgets.diff_dialog import DiffPreviewDialog
from cp2k_studio.widgets.inspector_panel import SectionInspectorPanel
from cp2k_studio.widgets.options_panel import CalculationOptionsPanel
from cp2k_studio.widgets.predefined_dialog import PredefinedParametersDialog
from cp2k_studio.widgets.presets_bar import PresetsBar
from cp2k_studio.widgets.structure_panel import StructurePanel
from cp2k_studio.widgets.themes import ThemeName, apply_theme
from cp2k_studio.widgets.viewport import StructureViewportWidget, ViewportBackend

__all__ = [
    "AstTreeWidget",
    "CP2KCodeEditor",
    "CalculationOptionsPanel",
    "DiagnosticsPanel",
    "DiffPreviewDialog",
    "PredefinedParametersDialog",
    "PresetsBar",
    "SectionInspectorPanel",
    "StructurePanel",
    "StructureViewportWidget",
    "ThemeName",
    "ViewportBackend",
    "apply_theme",
]
