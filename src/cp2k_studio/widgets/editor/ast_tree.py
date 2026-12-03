"""CP2K AST explorer tree with live search and line navigation."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHeaderView, QLineEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from cp2k_studio.core.document import build_section_path
from cp2k_studio.core.i18n import tr

_ROLE_LINE = Qt.ItemDataRole.UserRole
_ROLE_SECTION_PATH = Qt.ItemDataRole.UserRole + 1
_ROLE_NODE_TYPE = Qt.ItemDataRole.UserRole + 2


class AstTreeWidget(QWidget):
    """Displays the CP2K Document AST hierarchy and emits navigation / selection events."""

    line_requested = Signal(int)
    section_selected = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._ast_dict: Dict[str, Any] = {"children": []}
        self._selected_path: Optional[str] = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        self.search_input = QLineEdit(self)
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._apply_filter)

        self.tree = QTreeWidget(self)
        self.tree.setColumnCount(3)
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(True)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.setColumnWidth(1, 96)
        self.tree.itemClicked.connect(self._on_item_activated)
        self.tree.itemActivated.connect(self._on_item_activated)

        layout.addWidget(self.search_input)
        layout.addWidget(self.tree)

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self.search_input.setPlaceholderText(tr("ast.search_placeholder"))
        self.tree.setHeaderLabels([tr("ast.col.node"), tr("ast.col.info"), tr("ast.col.line")])
        if self._ast_dict.get("children"):
            self.set_ast(self._ast_dict, selected_section_path=self._selected_path)

    def set_ast(self, ast_dict: Dict[str, Any], *, selected_section_path: Optional[str] = None) -> None:
        expanded = self._capture_expanded_paths()
        self._ast_dict = ast_dict or {"children": []}
        self._selected_path = selected_section_path

        self.tree.blockSignals(True)
        try:
            self.tree.clear()
            self._populate(self.tree.invisibleRootItem(), self._ast_dict.get("children", []), [])
            if expanded:
                self._restore_expanded_paths(expanded)
            else:
                self.tree.expandToDepth(1)
            if selected_section_path:
                self._select_by_path(selected_section_path)
        finally:
            self.tree.blockSignals(False)

        if self.search_input.text().strip():
            self._apply_filter(self.search_input.text())

    def _populate(
        self,
        parent_item: QTreeWidgetItem,
        nodes: List[Dict[str, Any]],
        ancestors: List[Tuple[str, Optional[str]]],
    ) -> None:
        for node in nodes:
            ntype = node.get("type")
            if ntype == "section":
                name = str(node.get("name", ""))
                param = node.get("param")
                path_segments = ancestors + [(name, param)]
                sec_path = build_section_path(path_segments)
                label = f"&{name} {param}".strip() if param else f"&{name}"
                line = int(node.get("line", 0) or 0)
                child_count = sum(
                    1 for c in node.get("children", []) if c.get("type") in ("section", "keyword")
                )
                info = tr("ast.items_count", count=child_count) + (
                    tr("ast.preserved_tag") if node.get("preserved") else ""
                )
                item = QTreeWidgetItem([label, info, str(line) if line else ""])
                item.setData(0, _ROLE_LINE, line)
                item.setData(0, _ROLE_SECTION_PATH, sec_path)
                item.setData(0, _ROLE_NODE_TYPE, "section")
                parent_item.addChild(item)
                if not node.get("preserved"):
                    self._populate(item, node.get("children", []), path_segments)
            elif ntype == "keyword":
                key = str(node.get("raw_key") or node.get("key") or "")
                val = str(node.get("value", ""))
                line = int(node.get("line", 0) or 0)
                sec_path = build_section_path(ancestors) if ancestors else ""
                item = QTreeWidgetItem([key, val, str(line) if line else ""])
                item.setData(0, _ROLE_LINE, line)
                item.setData(0, _ROLE_SECTION_PATH, sec_path)
                item.setData(0, _ROLE_NODE_TYPE, "keyword")
                parent_item.addChild(item)
            elif ntype == "directive":
                raw_text = str(node.get("raw_text", ""))
                line = int(node.get("line", 0) or 0)
                item = QTreeWidgetItem([raw_text, "directive", str(line) if line else ""])
                item.setData(0, _ROLE_LINE, line)
                item.setData(0, _ROLE_SECTION_PATH, build_section_path(ancestors) if ancestors else "")
                item.setData(0, _ROLE_NODE_TYPE, "directive")
                parent_item.addChild(item)

    def _capture_expanded_paths(self) -> Set[str]:
        expanded: Set[str] = set()

        def _walk(item: QTreeWidgetItem) -> None:
            for idx in range(item.childCount()):
                child = item.child(idx)
                path = child.data(0, _ROLE_SECTION_PATH)
                if child.data(0, _ROLE_NODE_TYPE) == "section" and child.isExpanded() and path:
                    expanded.add(str(path))
                _walk(child)

        _walk(self.tree.invisibleRootItem())
        return expanded

    def _restore_expanded_paths(self, expanded: Set[str]) -> None:
        def _walk(item: QTreeWidgetItem) -> None:
            for idx in range(item.childCount()):
                child = item.child(idx)
                path = child.data(0, _ROLE_SECTION_PATH)
                if child.data(0, _ROLE_NODE_TYPE) == "section" and path in expanded:
                    child.setExpanded(True)
                _walk(child)

        _walk(self.tree.invisibleRootItem())

    def _select_by_path(self, target_path: str) -> None:
        def _walk(item: QTreeWidgetItem) -> bool:
            for idx in range(item.childCount()):
                child = item.child(idx)
                if (
                    child.data(0, _ROLE_NODE_TYPE) == "section"
                    and child.data(0, _ROLE_SECTION_PATH) == target_path
                ):
                    self.tree.setCurrentItem(child)
                    return True
                if _walk(child):
                    return True
            return False

        _walk(self.tree.invisibleRootItem())

    def _apply_filter(self, query: str) -> None:
        needle = query.strip().lower()

        def _filter_item(item: QTreeWidgetItem) -> bool:
            text_blob = f"{item.text(0)} {item.text(1)}".lower()
            own_match = (not needle) or (needle in text_blob)
            child_match = False
            for idx in range(item.childCount()):
                if _filter_item(item.child(idx)):
                    child_match = True
            visible = own_match or child_match
            item.setHidden(not visible)
            if needle and child_match:
                item.setExpanded(True)
            return visible

        root = self.tree.invisibleRootItem()
        for i in range(root.childCount()):
            _filter_item(root.child(i))

    def _on_item_activated(self, item: QTreeWidgetItem, _column: int = 0) -> None:
        line = item.data(0, _ROLE_LINE)
        sec_path = item.data(0, _ROLE_SECTION_PATH)
        if isinstance(sec_path, str) and sec_path:
            self._selected_path = sec_path
            self.section_selected.emit(sec_path)
        if isinstance(line, int) and line > 0:
            self.line_requested.emit(line)
