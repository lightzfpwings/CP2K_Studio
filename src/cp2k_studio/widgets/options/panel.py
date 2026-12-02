"""Editorial Calculation Setup panel aligned with the official CP2K 2026 manual."""

from __future__ import annotations

from typing import List, Optional, Tuple

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from cp2k_studio.core.controller import DocumentController
from cp2k_studio.core.cp2k_schema import ParamSpec, get_param_spec
from cp2k_studio.core.i18n import tr
from cp2k_studio.core.structure_bridge import format_fixed_atoms_list
from cp2k_studio.widgets.motion import AnimatedTabWidget
from .helpers import _wrap_scroll
from .sync_apply import _OptionsSyncApplyMixin
from .tab_builders import _OptionsTabBuildersMixin


class CalculationOptionsPanel(_OptionsTabBuildersMixin, _OptionsSyncApplyMixin, QWidget):
    """CP2K-manual-aligned curated calculation setup forms synchronized with DocumentController."""

    def __init__(self, controller: DocumentController, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("panelSurface")
        self.controller = controller
        self._loading = False
        self._tr_labels: List[Tuple[str, QLabel]] = []
        self._spec_bindings: List[Tuple[QWidget, Optional[QLabel], str]] = []
        self._active_spec_path: Optional[str] = None

        self.setMinimumWidth(0)
        self.setMinimumHeight(140)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.tabs = AnimatedTabWidget(self)
        self.tabs.setMinimumWidth(0)
        self.tabs.tabBar().setExpanding(False)
        self.tabs.tabBar().setUsesScrollButtons(True)
        self.tabs.addTab(_wrap_scroll(self._build_task_dft_tab()), "")
        self.tabs.addTab(_wrap_scroll(self._build_scf_grid_tab()), "")
        self.tabs.addTab(_wrap_scroll(self._build_motion_tab()), "")
        self.tabs.addTab(self._build_kinds_tab(), "")
        layout.addWidget(self.tabs, 1)

        # Compact live CP2K Manual Default Hint Strip (shown on curated Tabs 1–4)
        self._hint_bar = QFrame(self)
        self._hint_bar.setObjectName("dockHeader")
        hint_row = QHBoxLayout(self._hint_bar)
        hint_row.setContentsMargins(12, 3, 12, 3)
        hint_row.setSpacing(6)
        self.lbl_default_hint = QLabel(self._hint_bar)
        self.lbl_default_hint.setObjectName("muted")
        self.lbl_default_hint.setWordWrap(False)
        self.lbl_default_hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        hint_row.addWidget(self.lbl_default_hint, 1)
        layout.addWidget(self._hint_bar)
        self.tabs.currentChanged.connect(lambda idx: self._hint_bar.setVisible(idx < 4))

        self.retranslate_ui()

    def _section_heading(self, key: str, parent: QWidget) -> QLabel:
        lbl = QLabel(parent)
        lbl.setObjectName("sectionHeading")
        self._tr_labels.append((key, lbl))
        return lbl

    def _bind_param_spec(self, widget: QWidget, label: Optional[QLabel], full_path: str) -> None:
        self._spec_bindings.append((widget, label, full_path))
        widget.setProperty("_cp2k_spec_path", full_path)
        widget.installEventFilter(self)
        if isinstance(widget, QComboBox) and widget.lineEdit() is not None:
            le = widget.lineEdit()
            le.setProperty("_cp2k_spec_path", full_path)
            le.installEventFilter(self)
        if label is not None:
            label.setProperty("_cp2k_spec_path", full_path)
            label.installEventFilter(self)

    def _add_form_row(
        self,
        form: QFormLayout,
        key: str,
        field,
        parent: QWidget,
        *,
        spec_path: Optional[str] = None,
    ) -> QLabel:
        lbl = QLabel(parent)
        self._tr_labels.append((key, lbl))
        if isinstance(field, (QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox)):
            field.setMinimumWidth(0)
        if isinstance(field, QComboBox):
            field.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        if isinstance(field, (QSpinBox, QDoubleSpinBox)) and field.lineEdit() is not None:
            field.lineEdit().setTextMargins(9, 0, 0, 0)
        form.addRow(lbl, field)
        if spec_path and isinstance(field, QWidget):
            self._bind_param_spec(field, lbl, spec_path)
        return lbl

    def eventFilter(self, watched, event: QEvent) -> bool:
        etype = event.type()
        if etype in (QEvent.Type.Enter, QEvent.Type.FocusIn):
            path = watched.property("_cp2k_spec_path")
            if isinstance(path, str) and path:
                self._show_spec_hint(path)
        return super().eventFilter(watched, event)

    def _show_spec_hint(self, full_path: str) -> None:
        spec = get_param_spec(full_path)
        if spec is None:
            return
        self._active_spec_path = full_path
        self.lbl_default_hint.setText(self._format_inline_hint(spec))

    @staticmethod
    def _format_inline_hint(spec: ParamSpec) -> str:
        desc = spec.description()
        base = tr("options.default_hint_fmt", path=spec.full_path, default=spec.default)
        return f"{base}  ·  {desc}" if desc else base

    def _refresh_tooltips_and_hint(self) -> None:
        for widget, label, full_path in self._spec_bindings:
            spec = get_param_spec(full_path)
            if spec is None:
                continue
            tip = spec.format_tooltip()
            widget.setToolTip(tip)
            if label is not None:
                label.setToolTip(tip)
        if self._active_spec_path:
            self._show_spec_hint(self._active_spec_path)
        else:
            self.lbl_default_hint.setText(tr("options.default_hint_idle"))

    def retranslate_ui(self) -> None:
        self.tabs.setTabText(0, tr("options.tab.task_dft").replace("&", "&&"))
        self.tabs.setTabText(1, tr("options.tab.scf_grid").replace("&", "&&"))
        self.tabs.setTabText(2, tr("options.tab.motion").replace("&", "&&"))
        self.tabs.setTabText(3, tr("options.tab.kinds").replace("&", "&&"))

        for key, lbl in self._tr_labels:
            lbl.setText(tr(key))

        self.chk_uks.setText(tr("options.chk.uks"))
        self.chk_smear.setText(tr("options.chk.smear"))
        self.chk_keep_angles.setText(tr("options.chk.keep_angles"))
        self.chk_keep_sym.setText(tr("options.chk.keep_sym"))
        self.btn_fix_from_sel.setText(tr("options.btn.fix_selection"))
        self.btn_unfix_from_sel.setText(tr("options.btn.unfix_selection"))
        self.btn_clear_fix.setText(tr("options.btn.clear"))

        self.cb_kpoints.blockSignals(True)
        try:
            self.cb_kpoints.setItemText(0, tr("options.kpoint.gamma_only"))
        finally:
            self.cb_kpoints.blockSignals(False)

        self.cb_solver.blockSignals(True)
        try:
            self.cb_solver.setItemText(0, tr("options.solver.ot"))
            self.cb_solver.setItemText(1, tr("options.solver.diag"))
        finally:
            self.cb_solver.blockSignals(False)

        self.kinds_table.setHorizontalHeaderLabels([
            tr("options.kinds.col.species"),
            tr("options.kinds.col.basis"),
            tr("options.kinds.col.potential"),
            tr("options.kinds.col.mag"),
        ])
        self._refresh_fixed_label()
        self._refresh_tooltips_and_hint()

    def _refresh_fixed_label(self) -> None:
        st = self.controller.state
        fixed_str = format_fixed_atoms_list(st.structure.fixed_indices)
        if fixed_str:
            self.lbl_fixed_list.setText(
                tr("options.fixed.list", fixed_str=fixed_str, count=len(st.structure.fixed_indices))
            )
        else:
            self.lbl_fixed_list.setText(tr("options.fixed.none"))
