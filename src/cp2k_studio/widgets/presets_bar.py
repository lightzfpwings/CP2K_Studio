"""Compact 2×2 aligned equal-width Template & Precision bar for the right-hand .inp dock."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QGridLayout, QPushButton, QSizePolicy, QWidget

from cp2k_studio.core.i18n import tr
from cp2k_studio.core.templates import (
    DEFAULT_PRECISION_ID,
    is_mode_template_customized,
    is_precision_preset_customized,
    list_precision_presets,
    list_predefined_templates,
)


class PresetsBar(QWidget):
    """Streamlined 2×2 equal-width right-dock control bar:

    Row 1: Calculation Mode dropdown  | Precision Preset dropdown
    Row 2: Predefined button          | Apply button
    """

    predefined_requested = Signal(str, str)  # (template_id, precision_id)
    apply_requested = Signal(str, str)  # (template_id, precision_id)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("panelSurface")

        grid = QGridLayout(self)
        grid.setContentsMargins(8, 7, 8, 7)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)

        # Row 1: Calculation Mode Preset | Precision Preset
        self.template_combo = QComboBox(self)
        self.template_combo.setMinimumWidth(0)
        self.template_combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.template_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )

        self.precision_combo = QComboBox(self)
        self.precision_combo.setMinimumWidth(0)
        self.precision_combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.precision_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )

        # Row 2: Predefined | Apply
        self.predefined_btn = QPushButton(self)
        self.predefined_btn.setMinimumWidth(0)
        self.predefined_btn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.predefined_btn.clicked.connect(self._on_predefined_clicked)

        self.apply_btn = QPushButton(self)
        self.apply_btn.setMinimumWidth(0)
        self.apply_btn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.apply_btn.setProperty("accent", True)
        self.apply_btn.clicked.connect(self._on_apply_clicked)

        grid.addWidget(self.template_combo, 0, 0)
        grid.addWidget(self.precision_combo, 0, 1)
        grid.addWidget(self.predefined_btn, 1, 0)
        grid.addWidget(self.apply_btn, 1, 1)

        self.retranslate_ui()

    def _on_predefined_clicked(self) -> None:
        self.predefined_requested.emit(self.selected_template_id(), self.selected_precision_id())

    def _on_apply_clicked(self) -> None:
        self.apply_requested.emit(self.selected_template_id(), self.selected_precision_id())

    def selected_template_id(self) -> str:
        val = self.template_combo.currentData()
        return str(val) if val else "energy"

    def selected_precision_id(self) -> str:
        val = self.precision_combo.currentData()
        return str(val) if val else DEFAULT_PRECISION_ID

    def set_selected_template(self, template_id: str) -> None:
        idx = self.template_combo.findData(template_id)
        if idx >= 0 and idx != self.template_combo.currentIndex():
            self.template_combo.blockSignals(True)
            try:
                self.template_combo.setCurrentIndex(idx)
            finally:
                self.template_combo.blockSignals(False)

    def set_selected_precision(self, precision_id: str) -> None:
        idx = self.precision_combo.findData(precision_id)
        if idx >= 0 and idx != self.precision_combo.currentIndex():
            self.precision_combo.blockSignals(True)
            try:
                self.precision_combo.setCurrentIndex(idx)
            finally:
                self.precision_combo.blockSignals(False)

    def _rebuild_combos(self) -> None:
        cur_mode = self.template_combo.currentData() or "energy"
        cur_prec = self.precision_combo.currentData() or DEFAULT_PRECISION_ID

        self.template_combo.blockSignals(True)
        try:
            self.template_combo.clear()
            for tpl in list_predefined_templates():
                label = tpl.short_name()
                if is_mode_template_customized(tpl.template_id):
                    label = f"{label} *"
                self.template_combo.addItem(label, tpl.template_id)
                idx = self.template_combo.count() - 1
                tip = f"{tpl.display_name()}\n{tpl.description()}"
                self.template_combo.setItemData(idx, tip, Qt.ItemDataRole.ToolTipRole)
            idx_m = self.template_combo.findData(cur_mode)
            if idx_m >= 0:
                self.template_combo.setCurrentIndex(idx_m)
        finally:
            self.template_combo.blockSignals(False)

        self.precision_combo.blockSignals(True)
        try:
            self.precision_combo.clear()
            for prec in list_precision_presets():
                label = prec.display_name()
                if is_precision_preset_customized(prec.precision_id):
                    label = f"{label} *"
                self.precision_combo.addItem(label, prec.precision_id)
                idx = self.precision_combo.count() - 1
                self.precision_combo.setItemData(idx, prec.description(), Qt.ItemDataRole.ToolTipRole)
            idx_p = self.precision_combo.findData(cur_prec)
            if idx_p >= 0:
                self.precision_combo.setCurrentIndex(idx_p)
        finally:
            self.precision_combo.blockSignals(False)

    def refresh_custom_markers(self) -> None:
        """Refresh customized (`*`) indicators after saving or restoring factory defaults."""
        self._rebuild_combos()

    def retranslate_ui(self) -> None:
        self.template_combo.setToolTip(tr("presets.mode_tip"))
        self.precision_combo.setToolTip(tr("presets.precision_tip"))
        self.predefined_btn.setText(tr("presets.predefined"))
        self.predefined_btn.setToolTip(tr("presets.predefined_tip"))
        self.apply_btn.setText(tr("presets.apply"))
        self.apply_btn.setToolTip(tr("presets.apply_tip"))
        self._rebuild_combos()
