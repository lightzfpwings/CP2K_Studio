"""Expandable CP2K Official Parameter Tree (Schema Browser) alongside Advanced AST."""

from __future__ import annotations

from typing import Dict, Optional, Tuple

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cp2k_studio.core.i18n import tr
from cp2k_studio.core.schema import (
    ParamSpec,
    is_equal_to_cp2k_default,
    list_all_schema_sections,
    list_section_param_specs,
)
from cp2k_studio.widgets.themes import SymbolButton, clamp_font_scale, get_font_scale, make_ui_font

from .schema_editors import (
    create_schema_editor_widget,
    filter_schema_tree,
    sync_schema_editor_value,
)

_SKIP_PARAMETERIZED_SECTIONS = {
    "FORCE_EVAL.SUBSYS.KIND",
    "FORCE_EVAL.BSSE.FRAGMENT",
}

_ROLE_NODE_KIND = Qt.ItemDataRole.UserRole
_ROLE_PATH = Qt.ItemDataRole.UserRole + 1


class SchemaBrowserPanel(QWidget):
    """Step-by-step expandable CP2K official parameter tree with default-omission semantics."""

    param_changed = Signal(str, str)
    param_reset_to_default = Signal(str)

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
        self.btn_expand_all.setProperty("compact", True)
        self.btn_expand_all.clicked.connect(self._expand_all_sections)

        self.btn_collapse_all = QPushButton(self)
        self.btn_collapse_all.setProperty("compact", True)
        self.btn_collapse_all.clicked.connect(self.tree_collapse_all)

        self.lbl_counts = QLabel(self)
        self.lbl_counts.setObjectName("muted")

        top_row.addWidget(self.search_input, 1)
        top_row.addWidget(self.chk_modified_only)
        top_row.addWidget(self.btn_expand_all)
        top_row.addWidget(self.btn_collapse_all)
        root.addLayout(top_row)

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

    def set_font_scale(self, scale: float) -> None:
        s = clamp_font_scale(scale)
        bold_font = make_ui_font(10.0, QFont.Weight.DemiBold, scale=s)
        for sec_item in self._section_items.values():
            sec_item.setFont(0, bold_font)
        row_h = max(26, int(round(30 * s)))
        btn_sz = max(22, int(round(24 * s)))
        for full_path, btn in self._row_reset_btns.items():
            btn.setFixedSize(btn_sz, btn_sz)
            entry = self._param_items.get(full_path)
            if entry is not None:
                entry[0].setSizeHint(1, QSize(0, row_h))
        self._refresh_status_labels()

    def tree_collapse_all(self) -> None:
        self.tree.collapseAll()

    def _expand_all_sections(self) -> None:
        for item in self._section_items.values():
            item.setExpanded(True)

    def _build_schema_tree(self) -> None:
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
            parent_item = (
                self.tree.invisibleRootItem()
                if len(parts) == 1
                else _ensure_section_item(".".join(parts[:-1]))
            )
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

        editor = create_schema_editor_widget(spec, effective_val, container, self._on_editor_committed)
        s = get_font_scale()
        btn_sz = max(22, int(round(24 * s)))
        reset_btn = SymbolButton("reset", container)
        reset_btn.setFixedSize(btn_sz, btn_sz)
        reset_btn.setToolTip(tr("schema_browser.tip.reset"))
        reset_btn.setVisible(full_path in self._modified_paths)
        reset_btn.clicked.connect(lambda _chk=False, p=full_path: self._on_reset_clicked(p))

        h.addWidget(editor, 1)
        h.addWidget(reset_btn)

        self._row_widgets[full_path] = editor
        self._row_reset_btns[full_path] = reset_btn
        item.setSizeHint(1, QSize(0, max(26, int(round(30 * s)))))
        self.tree.setItemWidget(item, 1, container)
        item.setText(1, "")
        return editor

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
        if not val or is_equal_to_cp2k_default(spec, val):
            self.param_reset_to_default.emit(full_path)
        else:
            self.param_changed.emit(full_path, val)

    def _on_reset_clicked(self, full_path: str) -> None:
        if self._syncing:
            return
        self.param_reset_to_default.emit(full_path)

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

                widget = self._row_widgets.get(full_path)
                if widget is not None:
                    sync_schema_editor_value(widget, spec, effective)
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
        s = get_font_scale()
        bold_font = make_ui_font(10.0, QFont.Weight.DemiBold, scale=s)
        normal_font = make_ui_font(10.0, QFont.Weight.Normal, scale=s)

        for full_path, (item, _spec) in self._param_items.items():
            is_mod = full_path in self._modified_paths
            item.setText(3, tr("schema_browser.status.modified") if is_mod else tr("schema_browser.status.default"))
            item.setForeground(3, accent_brush if is_mod else muted_brush)
            item.setFont(0, bold_font if is_mod else normal_font)
            if full_path not in self._row_widgets:
                item.setForeground(1, accent_brush if is_mod else muted_brush)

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
        filter_schema_tree(
            self.tree,
            self._param_items,
            self._modified_paths,
            self.search_input.text(),
            self.chk_modified_only.isChecked(),
            _ROLE_NODE_KIND,
            _ROLE_PATH,
        )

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
