"""Live diagnostics panel with severity filters and jump-to-line support."""

from __future__ import annotations

from typing import List, Sequence

from cp2k_studio.core.inp import Diagnostic
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cp2k_studio.core.i18n import tr

_ROLE_LINE = Qt.ItemDataRole.UserRole


class DiagnosticsPanel(QWidget):
    """Displays syntax, preprocessor, semantic, and CP2K 2026 validation diagnostics."""

    line_requested = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._all_diagnostics: List[Diagnostic] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(6)
        self.summary_label = QLabel(self)
        self.summary_label.setObjectName("panelSummary")
        self.summary_label.setMinimumWidth(0)

        self.filter_label = QLabel(self)
        self.filter_combo = QComboBox(self)
        self.filter_combo.setMinimumWidth(100)
        self.filter_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.filter_combo.addItems(["", "", ""])
        self.filter_combo.currentIndexChanged.connect(self._render_table)

        top.addWidget(self.summary_label, 1)
        top.addWidget(self.filter_label)
        top.addWidget(self.filter_combo)
        layout.addLayout(top)

        self.table = QTableWidget(0, 4, self)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.cellDoubleClicked.connect(self._on_row_activated)
        self.table.cellClicked.connect(self._on_row_activated)
        layout.addWidget(self.table, 1)

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self.filter_label.setText(tr("diagnostics.filter_label"))
        self.filter_combo.blockSignals(True)
        try:
            self.filter_combo.setItemText(0, tr("diagnostics.filter.all"))
            self.filter_combo.setItemText(1, tr("diagnostics.filter.errors"))
            self.filter_combo.setItemText(2, tr("diagnostics.filter.warnings_errors"))
        finally:
            self.filter_combo.blockSignals(False)
        self.table.setHorizontalHeaderLabels([
            tr("diagnostics.col.severity"),
            tr("diagnostics.col.code"),
            tr("diagnostics.col.line"),
            tr("diagnostics.col.message"),
        ])
        self._update_summary()

    def _update_summary(self) -> None:
        err_n = sum(1 for d in self._all_diagnostics if d.severity == "error")
        warn_n = sum(1 for d in self._all_diagnostics if d.severity == "warning")
        info_n = sum(1 for d in self._all_diagnostics if d.severity == "info")
        self.summary_label.setText(
            tr("diagnostics.summary", errors=err_n, warnings=warn_n, infos=info_n)
        )

    def set_diagnostics(self, diagnostics: Sequence[Diagnostic]) -> None:
        self._all_diagnostics = list(diagnostics)
        self._update_summary()
        self._render_table()

    def _filtered(self) -> List[Diagnostic]:
        mode = self.filter_combo.currentIndex()
        if mode == 1:
            return [d for d in self._all_diagnostics if d.severity == "error"]
        if mode == 2:
            return [d for d in self._all_diagnostics if d.severity in ("error", "warning")]
        return list(self._all_diagnostics)

    def _render_table(self) -> None:
        items = self._filtered()
        self.table.setRowCount(len(items))
        color_map = {
            "error": QColor("#C73E3A"),
            "warning": QColor("#C67D38"),
            "info": QColor("#336B9B"),
        }
        for row, diag in enumerate(items):
            sev_item = QTableWidgetItem(diag.severity.upper())
            sev_item.setForeground(color_map.get(diag.severity, QColor("#8B918F")))
            sev_item.setData(_ROLE_LINE, diag.line or 0)

            code_item = QTableWidgetItem(diag.code)
            line_item = QTableWidgetItem(str(diag.line) if diag.line else "-")
            line_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            msg_item = QTableWidgetItem(diag.message)

            self.table.setItem(row, 0, sev_item)
            self.table.setItem(row, 1, code_item)
            self.table.setItem(row, 2, line_item)
            self.table.setItem(row, 3, msg_item)

    def _on_row_activated(self, row: int, _col: int) -> None:
        item = self.table.item(row, 0)
        if item is None:
            return
        line = item.data(_ROLE_LINE)
        if isinstance(line, int) and line > 0:
            self.line_requested.emit(line)
