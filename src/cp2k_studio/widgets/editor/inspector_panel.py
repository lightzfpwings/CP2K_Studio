"""Schema-driven Advanced AST Section Inspector aligned with the official CP2K manual."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QLocale, Qt, Signal
from PySide6.QtGui import QDoubleValidator
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cp2k_studio.core.i18n import tr
from cp2k_studio.core.inp import SectionNode
from cp2k_studio.core.schema import ParamSpec, list_section_param_specs, lookup_param_spec

from .inspector_editors import (
    build_inline_value_widget,
    configure_add_value_stack,
    read_add_value_stack,
)


class SectionInspectorPanel(QWidget):
    """Schema-aware AST parameter inspector with dropdown enums, numeric editors & CP2K defaults."""

    param_changed = Signal(str, str)
    param_deleted = Signal(str)
    line_requested = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._section_path: Optional[str] = None
        self._section: Optional[SectionNode] = None
        self._section_line: int = 0
        self._is_preserved = False
        self._populating = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(4)

        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(8)
        self.title_label = QLabel(self)
        self.title_label.setObjectName("panelSummary")
        self.hint_label = QLabel(self)
        self.hint_label.setObjectName("muted")
        self.hint_label.setWordWrap(False)
        self.hint_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.jump_btn = QPushButton(self)
        self.jump_btn.setProperty("compact", True)
        self.jump_btn.setEnabled(False)
        self.jump_btn.clicked.connect(self._on_jump_clicked)
        header_row.addWidget(self.title_label)
        header_row.addWidget(self.hint_label, 1)
        header_row.addWidget(self.jump_btn)
        layout.addLayout(header_row)

        self.table = QTableWidget(0, 4, self)
        self.table.setMinimumHeight(36)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(36)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.currentCellChanged.connect(self._on_table_row_selected)
        layout.addWidget(self.table, 1)

        add_row = QHBoxLayout()
        add_row.setSpacing(6)

        self.cb_add_key = QComboBox(self)
        self.cb_add_key.setMinimumWidth(0)
        self.cb_add_key.setMaximumHeight(28)
        self.cb_add_key.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cb_add_key.currentTextChanged.connect(self._on_add_key_changed)

        self.val_stack = QStackedWidget(self)
        self.val_stack.setMinimumWidth(0)
        self.val_stack.setMaximumHeight(28)

        self.cb_add_enum = QComboBox(self.val_stack)
        self.cb_add_enum.setMinimumWidth(0)
        self.cb_add_enum.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.val_stack.addWidget(self.cb_add_enum)

        self.sp_add_int = QSpinBox(self.val_stack)
        self.sp_add_int.setRange(-1000000, 10000000)
        if self.sp_add_int.lineEdit() is not None:
            self.sp_add_int.lineEdit().setTextMargins(9, 0, 0, 0)
        self.val_stack.addWidget(self.sp_add_int)

        self.sp_add_float = QDoubleSpinBox(self.val_stack)
        self.sp_add_float.setRange(-1e6, 1e7)
        self.sp_add_float.setDecimals(3)
        if self.sp_add_float.lineEdit() is not None:
            self.sp_add_float.lineEdit().setTextMargins(9, 0, 0, 0)
        self.val_stack.addWidget(self.sp_add_float)

        self.cb_add_sci = QComboBox(self.val_stack)
        self.cb_add_sci.setProperty("numeric", True)
        self.cb_add_sci.setEditable(True)
        self.cb_add_sci.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        sci_val = QDoubleValidator(1e-18, 1e6, 8, self.cb_add_sci)
        sci_val.setNotation(QDoubleValidator.Notation.ScientificNotation)
        sci_val.setLocale(QLocale.c())
        if self.cb_add_sci.lineEdit() is not None:
            self.cb_add_sci.lineEdit().setValidator(sci_val)
            self.cb_add_sci.lineEdit().setTextMargins(0, 0, 0, 0)
        self.val_stack.addWidget(self.cb_add_sci)

        self.ed_add_str = QLineEdit(self.val_stack)
        self.val_stack.addWidget(self.ed_add_str)

        self.add_btn = QPushButton(self)
        self.add_btn.setProperty("accent", True)
        self.add_btn.setProperty("compact", True)
        self.add_btn.clicked.connect(self._on_add_param)

        self.del_btn = QPushButton(self)
        self.del_btn.setProperty("compact", True)
        self.del_btn.clicked.connect(self._on_delete_selected)

        add_row.addWidget(self.cb_add_key, 2)
        add_row.addWidget(self.val_stack, 2)
        add_row.addWidget(self.add_btn)
        add_row.addWidget(self.del_btn)
        layout.addLayout(add_row)

        self.lbl_default_hint = QLabel(self)
        self.lbl_default_hint.setObjectName("muted")
        self.lbl_default_hint.setWordWrap(False)
        self.lbl_default_hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.lbl_default_hint)

        self._set_controls_enabled(False)
        self.retranslate_ui()

    def set_font_scale(self, scale: float) -> None:
        s = max(0.75, min(1.60, float(scale)))
        self.table.verticalHeader().setDefaultSectionSize(max(28, int(round(36 * s))))
        ctl_h = max(24, int(round(28 * s)))
        self.cb_add_key.setMaximumHeight(ctl_h)
        self.val_stack.setMaximumHeight(ctl_h)

    def retranslate_ui(self) -> None:
        self.jump_btn.setText(tr("inspector.goto_line"))
        self.table.setHorizontalHeaderLabels([
            tr("inspector.col.keyword"),
            tr("inspector.col.value"),
            tr("inspector.col.default"),
            tr("inspector.col.line"),
        ])
        self.ed_add_str.setPlaceholderText(tr("inspector.val_placeholder"))
        self.add_btn.setText(tr("inspector.btn.set"))
        self.del_btn.setText(tr("inspector.btn.delete"))
        self.set_section(self._section_path, self._section)

    def _set_controls_enabled(self, enabled: bool) -> None:
        self.cb_add_key.setEnabled(enabled)
        self.val_stack.setEnabled(enabled)
        self.add_btn.setEnabled(enabled)
        self.del_btn.setEnabled(enabled)

    def _emit_widget_change(self, full_path: str, new_val: str) -> None:
        if self._populating or not new_val:
            return
        self.param_changed.emit(full_path, new_val)

    def _populate_add_key_choices(self) -> None:
        self.cb_add_key.blockSignals(True)
        try:
            self.cb_add_key.clear()
            if not self._section_path:
                self.cb_add_key.setEditable(False)
                return
            specs = list_section_param_specs(self._section_path)
            if specs:
                self.cb_add_key.setEditable(False)
                for sp in specs:
                    self.cb_add_key.addItem(sp.keyword, sp)
            else:
                self.cb_add_key.setEditable(True)
                if self.cb_add_key.lineEdit() is not None:
                    self.cb_add_key.lineEdit().setPlaceholderText(tr("inspector.key_placeholder"))
        finally:
            self.cb_add_key.blockSignals(False)
        self._on_add_key_changed(self.cb_add_key.currentText())

    def _configure_add_editor_for_spec(self, spec: Optional[ParamSpec]) -> None:
        configure_add_value_stack(
            spec,
            self.val_stack,
            self.cb_add_enum,
            self.sp_add_int,
            self.sp_add_float,
            self.cb_add_sci,
            self.ed_add_str,
        )
        self._update_default_hint(spec)

    def _update_default_hint(self, spec: Optional[ParamSpec]) -> None:
        if spec is None:
            self.lbl_default_hint.setText(tr("inspector.default_unknown"))
            return
        desc = spec.description()
        base = tr("inspector.default_hint_fmt", key=spec.keyword, default=spec.default)
        self.lbl_default_hint.setText(f"{base}  ·  {desc}" if desc else base)

    def _on_add_key_changed(self, key_text: str) -> None:
        if not self._section_path or not key_text.strip():
            self._configure_add_editor_for_spec(None)
            return
        self._configure_add_editor_for_spec(lookup_param_spec(self._section_path, key_text.strip()))

    def _on_table_row_selected(self, row: int, _col: int, _prev_row: int, _prev_col: int) -> None:
        if row < 0 or not self._section_path:
            return
        key_item = self.table.item(row, 0)
        if key_item is None:
            return
        key = str(key_item.data(Qt.ItemDataRole.UserRole) or key_item.text()).strip()
        spec = lookup_param_spec(self._section_path, key)
        if spec is not None:
            self._update_default_hint(spec)

    def set_section(self, section_path: Optional[str], section: Optional[SectionNode]) -> None:
        self._section_path = section_path
        self._section = section
        self._populating = True
        try:
            self.table.setRowCount(0)
            if not section_path or section is None:
                self._section_line = 0
                self._is_preserved = False
                self.title_label.setText(tr("inspector.no_selection"))
                self.hint_label.setText(tr("inspector.hint_default"))
                self.lbl_default_hint.setText("")
                self.jump_btn.setEnabled(False)
                self._set_controls_enabled(False)
                return

            self._section_line = section.line
            self._is_preserved = section.preserved
            self.title_label.setText(section_path)
            self.jump_btn.setEnabled(section.line > 0)

            if section.preserved:
                self.hint_label.setText(tr("inspector.hint_preserved", name=section.canonical_name))
                self.lbl_default_hint.setText("")
                self._set_controls_enabled(False)
                return

            self.hint_label.setText(
                tr("inspector.hint_editable", start=section.line, end=section.end_line)
            )
            self._set_controls_enabled(True)

            rows = []
            if section.param is not None:
                rows.append(("@PARAM", section.param, section.line))
            for kv in section.iter_keywords():
                rows.append((kv.raw_key or kv.canonical_key, kv.value, kv.line))

            self.table.setRowCount(len(rows))
            for r_idx, (key, val, line_no) in enumerate(rows):
                spec = lookup_param_spec(section_path, key)
                tip = spec.format_tooltip() if spec is not None else ""

                key_item = QTableWidgetItem(key)
                key_item.setFlags(key_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                key_item.setData(Qt.ItemDataRole.UserRole, key.upper())
                if tip:
                    key_item.setToolTip(tip)
                self.table.setItem(r_idx, 0, key_item)

                editor_widget = (
                    build_inline_value_widget(
                        self.table, section_path, key.upper(), val, spec, self._emit_widget_change
                    )
                    if spec is not None
                    else None
                )
                if editor_widget is not None:
                    self.table.setCellWidget(r_idx, 1, editor_widget)
                else:
                    val_item = QTableWidgetItem(val)
                    val_item.setData(Qt.ItemDataRole.UserRole, val)
                    if tip:
                        val_item.setToolTip(tip)
                    self.table.setItem(r_idx, 1, val_item)

                def_item = QTableWidgetItem(spec.default if spec is not None else "—")
                def_item.setFlags(def_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if tip:
                    def_item.setToolTip(tip)
                self.table.setItem(r_idx, 2, def_item)

                line_item = QTableWidgetItem(str(line_no) if line_no else "")
                line_item.setFlags(line_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                line_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(r_idx, 3, line_item)

            self._populate_add_key_choices()
        finally:
            self._populating = False

    def _on_jump_clicked(self) -> None:
        if self._section_line > 0:
            self.line_requested.emit(self._section_line)

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if self._populating or not self._section_path or item.column() != 1:
            return
        key_item = self.table.item(item.row(), 0)
        if key_item is None:
            return
        key = str(key_item.data(Qt.ItemDataRole.UserRole) or key_item.text()).strip()
        old_val = str(item.data(Qt.ItemDataRole.UserRole) or "")
        new_val = item.text().strip()
        if new_val == old_val:
            return
        item.setData(Qt.ItemDataRole.UserRole, new_val)
        self.param_changed.emit(f"{self._section_path}.{key}", new_val)

    def _read_current_add_value(self, spec: Optional[ParamSpec]) -> str:
        return read_add_value_stack(
            spec,
            self.val_stack,
            self.cb_add_enum,
            self.sp_add_int,
            self.sp_add_float,
            self.cb_add_sci,
            self.ed_add_str,
        )

    def _on_add_param(self) -> None:
        if not self._section_path or self._is_preserved:
            return
        key = self.cb_add_key.currentText().strip().upper()
        if not key:
            return
        spec = lookup_param_spec(self._section_path, key)
        val = self._read_current_add_value(spec)
        if not val:
            return
        self.param_changed.emit(f"{self._section_path}.{key}", val)

    def _on_delete_selected(self) -> None:
        if not self._section_path or self._is_preserved:
            return
        row = self.table.currentRow()
        if row < 0:
            return
        key_item = self.table.item(row, 0)
        if key_item is None:
            return
        key = str(key_item.data(Qt.ItemDataRole.UserRole) or key_item.text()).strip()
        if key == "@PARAM":
            return
        self.param_deleted.emit(f"{self._section_path}.{key}")
