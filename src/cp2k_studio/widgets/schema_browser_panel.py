"""Expandable CP2K Official Parameter Tree (Schema Browser) alongside Advanced AST.

Allows users to step-by-step expand all collapsed CP2K sections and inspect/adjust every
default or unset official parameter:
- Unmodified parameters (or parameters reset back equal to their CP2K official default) are
  NOT written to the `.inp` input file (and are automatically removed if reset to default).
- Any parameter adjusted away from its CP2K official default is immediately written into the
  `.inp` input file (auto-creating parent sections as needed) and highlighted as Modified.
"""

from __future__ import annotations

from typing import Dict, Optional, Tuple

from PySide6.QtCore import QLocale, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QDoubleValidator, QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cp2k_studio.core.cp2k_schema import (
    ParamSpec,
    is_equal_to_cp2k_default,
    list_all_schema_sections,
    list_section_param_specs,
)
from cp2k_studio.core.i18n import tr

# Repeatable/parameterized sections edited per instance in Tab 4 (Basis & Potential) or Tab 5 (AST)
_SKIP_PARAMETERIZED_SECTIONS = {
    "FORCE_EVAL.SUBSYS.KIND",
    "FORCE_EVAL.BSSE.FRAGMENT",
}

_ROLE_NODE_KIND = Qt.ItemDataRole.UserRole  # "section" | "param"
_ROLE_PATH = Qt.ItemDataRole.UserRole + 1  # section_path or full_path


def _parse_int(raw: str, fallback: int) -> int:
    try:
        return int(float(raw.strip().split()[0]))
    except (ValueError, IndexError):
        return fallback


def _parse_float(raw: str, fallback: float) -> float:
    try:
        return float(raw.strip().split()[0].replace("D", "E").replace("d", "e"))
    except (ValueError, IndexError):
        return fallback


def _norm_bool(raw: str) -> str:
    s = (raw or "").strip().upper()
    if s in ("", "T", "TRUE", ".TRUE.", "YES", "ON", "1"):
        return "TRUE"
    return "FALSE"


class SchemaBrowserPanel(QWidget):
    """Step-by-step expandable CP2K official parameter tree with default-omission semantics."""

    param_changed = Signal(str, str)  # (full_path, new_non_default_value)
    param_reset_to_default = Signal(str)  # (full_path)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("panelSurface")
        self._controller = None
        self._syncing = False
        self._section_items: Dict[str, QTreeWidgetItem] = {}
        self._param_items: Dict[str, Tuple[QTreeWidgetItem, ParamSpec]] = {}
        self._row_widgets: Dict[str, QWidget] = {}
        self._row_reset_btns: Dict[str, QPushButton] = {}
        self._modified_paths: set[str] = set()

        root = QVBoxLayout(self)
        root.setContentsMargins(6, 4, 6, 4)
        root.setSpacing(4)

        # Compact toolbar: Search | Modified only | Expand / Collapse | Summary badge
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(6)

        self.search_input = QLineEdit(self)
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setMinimumWidth(180)
        self.search_input.textChanged.connect(self._apply_filter)

        self.chk_modified_only = QCheckBox(self)
        self.chk_modified_only.toggled.connect(lambda _: self._apply_filter())

        self.btn_expand_all = QPushButton(self)
        self.btn_expand_all.setStyleSheet("padding: 3px 9px; font-size: 9.0pt;")
        self.btn_expand_all.clicked.connect(self._expand_all_sections)

        self.btn_collapse_all = QPushButton(self)
        self.btn_collapse_all.setStyleSheet("padding: 3px 9px; font-size: 9.0pt;")
        self.btn_collapse_all.clicked.connect(self.tree_collapse_all)

        self.lbl_counts = QLabel(self)
        self.lbl_counts.setObjectName("muted")

        top_row.addWidget(self.search_input, 1)
        top_row.addWidget(self.chk_modified_only)
        top_row.addWidget(self.btn_expand_all)
        top_row.addWidget(self.btn_collapse_all)
        root.addLayout(top_row)

        # 4-Column Expandable Schema Tree: Section/Parameter | Value | CP2K Default | Status
        self.tree = QTreeWidget(self)
        self.tree.setColumnCount(4)
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(False)
        self.tree.setMinimumHeight(40)
        hdr = self.tree.header()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.setColumnWidth(0, 260)
        self.tree.setIndentation(14)
        self.tree.itemExpanded.connect(self._on_item_expanded)
        self.tree.currentItemChanged.connect(self._on_current_item_changed)
        root.addWidget(self.tree, 1)

        # Compact bottom description strip + live modified/total counter
        bottom_row = QHBoxLayout()
        bottom_row.setContentsMargins(0, 0, 0, 0)
        bottom_row.setSpacing(10)
        self.lbl_desc = QLabel(self)
        self.lbl_desc.setObjectName("muted")
        self.lbl_desc.setWordWrap(False)
        self.lbl_desc.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        bottom_row.addWidget(self.lbl_desc, 1)
        bottom_row.addWidget(self.lbl_counts)
        root.addLayout(bottom_row)

        self._build_schema_tree()
        self.retranslate_ui()

    def tree_collapse_all(self) -> None:
        self.tree.collapseAll()

    def _expand_all_sections(self) -> None:
        for item in self._section_items.values():
            item.setExpanded(True)

    def _build_schema_tree(self) -> None:
        """Build the full official CP2K hierarchy (all sections start collapsed)."""
        self.tree.clear()
        self._section_items.clear()
        self._param_items.clear()
        self._row_widgets.clear()
        self._row_reset_btns.clear()

        bold_font = QFont(self.font())
        bold_font.setWeight(QFont.Weight.DemiBold)

        def _ensure_section_item(sec_path: str) -> QTreeWidgetItem:
            if sec_path in self._section_items:
                return self._section_items[sec_path]
            parts = sec_path.split(".")
            name = f"&{parts[-1]}"
            if len(parts) == 1:
                parent_item = self.tree.invisibleRootItem()
            else:
                parent_item = _ensure_section_item(".".join(parts[:-1]))
            item = QTreeWidgetItem(parent_item, [name, "", "", ""])
            item.setData(0, _ROLE_NODE_KIND, "section")
            item.setData(0, _ROLE_PATH, sec_path)
            item.setFont(0, bold_font)
            item.setExpanded(False)
            self._section_items[sec_path] = item
            return item

        for sec_path in list_all_schema_sections():
            if sec_path in _SKIP_PARAMETERIZED_SECTIONS:
                continue
            specs = [
                sp
                for sp in list_section_param_specs(sec_path)
                if sp.keyword != "@PARAM" and not sp.default.lower().startswith("none (required)")
            ]
            if not specs:
                continue
            sec_item = _ensure_section_item(sec_path)
            for spec in specs:
                p_item = QTreeWidgetItem(
                    sec_item,
                    [spec.keyword, spec.default_value_token() or spec.default, spec.default, ""],
                )
                p_item.setData(0, _ROLE_NODE_KIND, "param")
                p_item.setData(0, _ROLE_PATH, spec.full_path)
                p_item.setToolTip(0, spec.format_tooltip())
                p_item.setToolTip(2, spec.format_tooltip())
                self._param_items[spec.full_path] = (p_item, spec)

        # Ensure every section starts strictly collapsed
        self.tree.collapseAll()

    def retranslate_ui(self) -> None:
        self.search_input.setPlaceholderText(tr("schema_browser.search_placeholder"))
        self.chk_modified_only.setText(tr("schema_browser.modified_only"))
        self.btn_expand_all.setText(tr("schema_browser.expand_all"))
        self.btn_collapse_all.setText(tr("schema_browser.collapse_all"))
        self.tree.setHeaderLabels([
            tr("schema_browser.col.param"),
            tr("schema_browser.col.value"),
            tr("schema_browser.col.default"),
            tr("schema_browser.col.status"),
        ])
        for full_path, (item, spec) in self._param_items.items():
            tip = spec.format_tooltip()
            item.setToolTip(0, tip)
            item.setToolTip(2, tip)
            btn = self._row_reset_btns.get(full_path)
            if btn is not None:
                btn.setToolTip(tr("schema_browser.tip.reset"))
        self._refresh_status_labels()
        self._on_current_item_changed(self.tree.currentItem(), None)

    def _on_item_expanded(self, item: QTreeWidgetItem) -> None:
        if item.data(0, _ROLE_NODE_KIND) != "section":
            return
        for i in range(item.childCount()):
            child = item.child(i)
            if child.data(0, _ROLE_NODE_KIND) == "param":
                full_path = str(child.data(0, _ROLE_PATH) or "")
                if full_path:
                    self.ensure_row_widget(full_path)

    def ensure_row_widget(self, full_path: str) -> Optional[QWidget]:
        """Lazily build and attach the typed inline editor for `full_path`."""
        if full_path in self._row_widgets:
            return self._row_widgets[full_path]
        entry = self._param_items.get(full_path)
        if entry is None:
            return None
        item, spec = entry
        raw_val = self._read_current_raw_value(full_path)
        effective_val = raw_val if raw_val is not None else spec.default_value_token()

        container = QWidget(self.tree)
        h = QHBoxLayout(container)
        h.setContentsMargins(2, 1, 2, 1)
        h.setSpacing(4)

        editor = self._create_editor_widget(spec, effective_val, container)
        reset_btn = QPushButton("↺", container)
        reset_btn.setFixedSize(22, 22)
        reset_btn.setStyleSheet("padding: 0px; font-size: 9.5pt;")
        reset_btn.setToolTip(tr("schema_browser.tip.reset"))
        reset_btn.setVisible(full_path in self._modified_paths)
        reset_btn.clicked.connect(lambda _chk=False, p=full_path: self._on_reset_clicked(p))

        h.addWidget(editor, 1)
        h.addWidget(reset_btn)

        self._row_widgets[full_path] = editor
        self._row_reset_btns[full_path] = reset_btn
        item.setSizeHint(1, QSize(0, 30))
        self.tree.setItemWidget(item, 1, container)
        item.setText(1, "")
        return editor

    def _create_editor_widget(self, spec: ParamSpec, effective_val: str, parent: QWidget) -> QWidget:
        full_path = spec.full_path
        if spec.kind in ("enum", "bool"):
            cb = QComboBox(parent)
            cb.setMinimumWidth(0)
            cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            choices = list(spec.options) if spec.options else (["TRUE", "FALSE"] if spec.kind == "bool" else [])
            cb.addItems(choices)
            val_norm = _norm_bool(effective_val) if spec.kind == "bool" else effective_val.strip().upper()
            idx = cb.findText(val_norm, Qt.MatchFlag.MatchFixedString)
            if idx >= 0:
                cb.setCurrentIndex(idx)
            elif effective_val.strip():
                cb.addItem(effective_val.strip())
                cb.setCurrentIndex(cb.count() - 1)
            cb.setToolTip(spec.format_tooltip())
            cb.currentTextChanged.connect(lambda v, p=full_path: self._on_editor_committed(p, v))
            return cb

        if spec.kind == "int":
            sp = QSpinBox(parent)
            sp.setMinimumWidth(0)
            sp.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            lo = int(spec.min_val) if spec.min_val is not None else -1000000
            hi = int(spec.max_val) if spec.max_val is not None else 10000000
            sp.setRange(lo, hi)
            sp.setSingleStep(max(1, int(spec.step)))
            if spec.unit:
                sp.setSuffix(f" {spec.unit}")
            sp.setValue(_parse_int(effective_val, _parse_int(spec.default_value_token(), 0)))
            if sp.lineEdit() is not None:
                sp.lineEdit().setTextMargins(6, 0, 0, 0)
                sp.lineEdit().setCursorPosition(0)
            sp.setToolTip(spec.format_tooltip())
            sp.valueChanged.connect(lambda v, p=full_path: self._on_editor_committed(p, str(v)))
            return sp

        if spec.kind == "float":
            sp = QDoubleSpinBox(parent)
            sp.setMinimumWidth(0)
            sp.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            lo = float(spec.min_val) if spec.min_val is not None else -1e6
            hi = float(spec.max_val) if spec.max_val is not None else 1e9
            sp.setRange(lo, hi)
            sp.setSingleStep(float(spec.step))
            sp.setDecimals(int(spec.decimals))
            if spec.unit:
                sp.setSuffix(f" {spec.unit}")
            sp.setValue(_parse_float(effective_val, _parse_float(spec.default_value_token(), 0.0)))
            if sp.lineEdit() is not None:
                sp.lineEdit().setTextMargins(6, 0, 0, 0)
                sp.lineEdit().setCursorPosition(0)
            sp.setToolTip(spec.format_tooltip())
            sp.valueChanged.connect(
                lambda v, p=full_path, d=int(spec.decimals): self._on_editor_committed(p, f"{v:.{d}f}")
            )
            return sp

        if spec.kind == "sci":
            cb = QComboBox(parent)
            cb.setProperty("numeric", True)
            cb.setEditable(True)
            cb.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            cb.setMinimumWidth(0)
            cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            if spec.options:
                cb.addItems(list(spec.options))
            val = QDoubleValidator(1e-18, 1e8, 8, cb)
            val.setNotation(QDoubleValidator.Notation.ScientificNotation)
            val.setLocale(QLocale.c())
            if cb.lineEdit() is not None:
                cb.lineEdit().setValidator(val)
                cb.lineEdit().setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                cb.lineEdit().setTextMargins(0, 0, 0, 0)
            cb.setCurrentText(effective_val.strip() or spec.default_value_token())
            if cb.lineEdit() is not None:
                cb.lineEdit().setCursorPosition(0)
            cb.setToolTip(spec.format_tooltip())
            cb.activated.connect(lambda _i, c=cb, p=full_path: self._on_editor_committed(p, c.currentText().strip()))
            if cb.lineEdit() is not None:
                cb.lineEdit().editingFinished.connect(
                    lambda c=cb, p=full_path: self._on_editor_committed(p, c.currentText().strip())
                )
            return cb

        ed = QLineEdit(parent)
        ed.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        ed.setText(effective_val)
        ed.setCursorPosition(0)
        ed.setToolTip(spec.format_tooltip())
        ed.editingFinished.connect(lambda e=ed, p=full_path: self._on_editor_committed(p, e.text().strip()))
        return ed

    def _read_current_raw_value(self, full_path: str) -> Optional[str]:
        if self._controller is None:
            return None
        return self._controller.get_parameter(full_path)

    def _on_editor_committed(self, full_path: str, new_val: str) -> None:
        if self._syncing:
            return
        entry = self._param_items.get(full_path)
        if entry is None:
            return
        _, spec = entry
        val = (new_val or "").strip()
        # Core rule: if adjusted back to CP2K default (or empty), REMOVE from .inp; otherwise write to .inp!
        if not val or is_equal_to_cp2k_default(spec, val):
            self.param_reset_to_default.emit(full_path)
        else:
            self.param_changed.emit(full_path, val)

    def _on_reset_clicked(self, full_path: str) -> None:
        if self._syncing:
            return
        self.param_reset_to_default.emit(full_path)

    def _sync_widget_value(self, full_path: str, spec: ParamSpec, effective_val: str) -> None:
        widget = self._row_widgets.get(full_path)
        if widget is None:
            return
        widget.blockSignals(True)
        try:
            if isinstance(widget, QComboBox):
                if spec.kind == "bool":
                    target = _norm_bool(effective_val)
                elif spec.kind == "enum":
                    target = effective_val.strip().upper()
                else:
                    target = effective_val.strip()
                idx = widget.findText(target, Qt.MatchFlag.MatchFixedString)
                if idx >= 0:
                    widget.setCurrentIndex(idx)
                elif widget.isEditable():
                    widget.setCurrentText(target)
                elif target:
                    widget.addItem(target)
                    widget.setCurrentIndex(widget.count() - 1)
                if widget.isEditable() and widget.lineEdit() is not None:
                    widget.lineEdit().setCursorPosition(0)
            elif isinstance(widget, QSpinBox):
                widget.setValue(_parse_int(effective_val, _parse_int(spec.default_value_token(), 0)))
                if widget.lineEdit() is not None:
                    widget.lineEdit().setCursorPosition(0)
            elif isinstance(widget, QDoubleSpinBox):
                widget.setValue(_parse_float(effective_val, _parse_float(spec.default_value_token(), 0.0)))
                if widget.lineEdit() is not None:
                    widget.lineEdit().setCursorPosition(0)
            elif isinstance(widget, QLineEdit):
                widget.setText(effective_val)
                widget.setCursorPosition(0)
        finally:
            widget.blockSignals(False)

    def sync_from_controller(self, controller) -> None:
        """Refresh all parameter values and Default/Modified badges from the live CP2K document."""
        self._controller = controller
        self._syncing = True
        try:
            flat_map = (
                controller.collect_flat_parameter_map()
                if (controller is not None and hasattr(controller, "collect_flat_parameter_map"))
                else {}
            )
            self._modified_paths.clear()
            for full_path, (item, spec) in self._param_items.items():
                raw = flat_map.get(full_path)
                is_present = raw is not None and bool(raw.strip())
                is_modified = is_present and not is_equal_to_cp2k_default(spec, raw)
                effective = raw.strip() if is_present else (spec.default_value_token() or spec.default)
                if is_modified:
                    self._modified_paths.add(full_path)

                if full_path in self._row_widgets:
                    self._sync_widget_value(full_path, spec, effective)
                    btn = self._row_reset_btns.get(full_path)
                    if btn is not None:
                        btn.setVisible(is_present)
                elif item.text(1) != effective:
                    item.setText(1, effective)
            self._refresh_status_labels()
            if self.search_input.text().strip() or self.chk_modified_only.isChecked():
                self._apply_filter()
        finally:
            self._syncing = False

    def _refresh_status_labels(self) -> None:
        accent_brush = QBrush(QColor("#1E5B58"))
        muted_brush = QBrush(QColor("#7B8280"))
        bold_font = QFont(self.font())
        bold_font.setWeight(QFont.Weight.DemiBold)
        normal_font = QFont(self.font())

        for full_path, (item, _spec) in self._param_items.items():
            is_mod = full_path in self._modified_paths
            item.setText(3, tr("schema_browser.status.modified") if is_mod else tr("schema_browser.status.default"))
            item.setForeground(3, accent_brush if is_mod else muted_brush)
            item.setFont(0, bold_font if is_mod else normal_font)
            if full_path not in self._row_widgets:
                item.setForeground(1, accent_brush if is_mod else muted_brush)

        # Roll up modified counts onto parent section items
        def _count_subtree(sec_item: QTreeWidgetItem) -> Tuple[int, int]:
            mod_cnt = 0
            tot_cnt = 0
            for i in range(sec_item.childCount()):
                ch = sec_item.child(i)
                kind = ch.data(0, _ROLE_NODE_KIND)
                if kind == "param":
                    tot_cnt += 1
                    if str(ch.data(0, _ROLE_PATH) or "") in self._modified_paths:
                        mod_cnt += 1
                elif kind == "section":
                    cm, ct = _count_subtree(ch)
                    mod_cnt += cm
                    tot_cnt += ct
            if mod_cnt > 0:
                sec_item.setText(3, tr("schema_browser.sec_modified", mod=mod_cnt, total=tot_cnt))
                sec_item.setForeground(3, accent_brush)
            else:
                sec_item.setText(3, tr("schema_browser.sec_default", total=tot_cnt))
                sec_item.setForeground(3, muted_brush)
            return mod_cnt, tot_cnt

        root = self.tree.invisibleRootItem()
        for i in range(root.childCount()):
            _count_subtree(root.child(i))

        self.lbl_counts.setText(
            tr("schema_browser.counts", mod=len(self._modified_paths), total=len(self._param_items))
        )

    def _apply_filter(self) -> None:
        query = self.search_input.text().strip().lower()
        mod_only = self.chk_modified_only.isChecked()

        def _filter_node(item: QTreeWidgetItem) -> bool:
            kind = item.data(0, _ROLE_NODE_KIND)
            if kind == "param":
                full_path = str(item.data(0, _ROLE_PATH) or "")
                if mod_only and full_path not in self._modified_paths:
                    item.setHidden(True)
                    return False
                if not query:
                    item.setHidden(False)
                    return True
                _, spec = self._param_items[full_path]
                hay = f"{full_path} {spec.default} {spec.desc_en} {spec.desc_zh}".lower()
                matched = query in hay
                item.setHidden(not matched)
                return matched

            # Section node
            sec_path = str(item.data(0, _ROLE_PATH) or "")
            sec_matches_query = bool(query) and (query in sec_path.lower())
            any_visible = False
            for i in range(item.childCount()):
                ch = item.child(i)
                if sec_matches_query and not mod_only:
                    ch.setHidden(False)
                    if ch.data(0, _ROLE_NODE_KIND) == "section":
                        _filter_node(ch)
                    any_visible = True
                else:
                    if _filter_node(ch):
                        any_visible = True
            item.setHidden(not any_visible)
            if (query or mod_only) and any_visible:
                item.setExpanded(True)
            return any_visible

        root = self.tree.invisibleRootItem()
        for i in range(root.childCount()):
            _filter_node(root.child(i))

    def _on_current_item_changed(self, current: Optional[QTreeWidgetItem], _prev) -> None:
        if current is None:
            self.lbl_desc.setText(tr("schema_browser.hint_idle"))
            return
        kind = current.data(0, _ROLE_NODE_KIND)
        path = str(current.data(0, _ROLE_PATH) or "")
        if kind == "param" and path in self._param_items:
            _, spec = self._param_items[path]
            self.lbl_desc.setText(f"{spec.full_path}  ·  CP2K Default: {spec.default}  —  {spec.description()}")
        else:
            self.lbl_desc.setText(tr("schema_browser.hint_section", path=path))
