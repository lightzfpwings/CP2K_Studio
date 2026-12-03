"""Parameter tree population and filtering for PredefinedParametersDialog."""

from __future__ import annotations

from collections import Counter
from typing import Callable, List, Optional, Tuple

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QHBoxLayout, QHeaderView, QTreeWidget, QTreeWidgetItem, QWidget

from cp2k_studio.core.i18n import tr
from cp2k_studio.core.inp import KeyValueNode, SectionNode
from cp2k_studio.core.schema import ParamSpec, canonical_schema_keyword, lookup_param_spec
from cp2k_studio.core.templates import (
    is_excluded_predefined_keyword,
    is_excluded_predefined_section,
    is_precision_managed_keyword,
)

from .value_widgets import PRECISION_GROUPS, build_predefined_value_editor

_ROLE_KIND = Qt.ItemDataRole.UserRole
_ROLE_SEARCH = Qt.ItemDataRole.UserRole + 1


class _PredefinedEditorMixin:
    """Tree builder, inline schema-driven value editors, and search filtering."""

    @staticmethod
    def _create_param_tree(parent: QWidget) -> QTreeWidget:
        tree = QTreeWidget(parent)
        tree.setColumnCount(3)
        tree.setHeaderLabels([
            tr("predefined.col.param"),
            tr("predefined.col.value"),
            tr("predefined.col.default"),
        ])
        tree.setAlternatingRowColors(True)
        tree.setUniformRowHeights(False)
        tree.setIndentation(16)
        hdr = tree.header()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        tree.setColumnWidth(0, 300)
        return tree

    def _populate_mode_tree(self) -> None:
        self.mode_tree.setUpdatesEnabled(False)
        try:
            self.mode_tree.clear()
            self._mode_param_count = 0

            sec_font = QFont(self.font())
            sec_font.setWeight(QFont.Weight.DemiBold)

            def _build_section_items(
                parent_nodes: List,
                prefix: str,
            ) -> List[Tuple[QTreeWidgetItem, List[Tuple[QTreeWidgetItem, QWidget]]]]:
                built: List[Tuple[QTreeWidgetItem, List[Tuple[QTreeWidgetItem, QWidget]]]] = []
                sec_counts = Counter(
                    ch.canonical_name for ch in parent_nodes if isinstance(ch, SectionNode)
                )
                sec_seen: Counter[str] = Counter()

                for ch in parent_nodes:
                    if not isinstance(ch, SectionNode):
                        continue
                    sec_name = ch.canonical_name
                    sec_seen[sec_name] += 1
                    sec_path = f"{prefix}.{sec_name}" if prefix else sec_name
                    if is_excluded_predefined_section(sec_path):
                        continue

                    label = f"&{sec_name}"
                    if sec_counts[sec_name] > 1:
                        label = f"&{sec_name} [{sec_seen[sec_name]}]"

                    sec_item = QTreeWidgetItem([label, "", ""])
                    sec_item.setData(0, _ROLE_KIND, "section")
                    sec_item.setData(0, _ROLE_SEARCH, f"{sec_path} {label}".lower())
                    sec_item.setFont(0, sec_font)
                    sec_item.setSizeHint(0, QSize(0, 28))

                    pending_widgets: List[Tuple[QTreeWidgetItem, QWidget]] = []

                    if ch.param and ch.param.strip():
                        spec = lookup_param_spec(sec_path, "@PARAM")

                        def _on_param_edit(val: str, node: SectionNode = ch) -> None:
                            node.param = val.strip()
                            self._mode_dirty = True

                        p_item, editor = self._create_param_row(
                            tree=self.mode_tree,
                            sec_path=sec_path,
                            display_key="@PARAM",
                            raw_val=ch.param.strip(),
                            spec=spec,
                            on_change=_on_param_edit,
                        )
                        sec_item.addChild(p_item)
                        pending_widgets.append((p_item, editor))
                        self._mode_param_count += 1

                    for sub in ch.children:
                        if not isinstance(sub, KeyValueNode):
                            continue
                        canon_kw = canonical_schema_keyword(sec_path, sub.canonical_key)
                        if (
                            is_excluded_predefined_keyword(sec_path, sub.canonical_key)
                            or is_excluded_predefined_keyword(sec_path, canon_kw)
                            or is_precision_managed_keyword(sec_path, canon_kw)
                        ):
                            continue
                        spec = lookup_param_spec(sec_path, canon_kw) or lookup_param_spec(
                            sec_path, sub.canonical_key
                        )

                        def _on_kv_edit(val: str, kv: KeyValueNode = sub) -> None:
                            kv.value = val.strip()
                            self._mode_dirty = True

                        p_item, editor = self._create_param_row(
                            tree=self.mode_tree,
                            sec_path=sec_path,
                            display_key=canon_kw,
                            raw_val=sub.value,
                            spec=spec,
                            on_change=_on_kv_edit,
                        )
                        sec_item.addChild(p_item)
                        pending_widgets.append((p_item, editor))
                        self._mode_param_count += 1

                    for child_sec_item, child_widgets in _build_section_items(ch.children, sec_path):
                        sec_item.addChild(child_sec_item)
                        pending_widgets.extend(child_widgets)

                    if sec_item.childCount() > 0:
                        built.append((sec_item, pending_widgets))

                return built

            for sec_item, widgets in _build_section_items(self._mode_doc.children, ""):
                self.mode_tree.addTopLevelItem(sec_item)
                for p_item, editor in widgets:
                    self.mode_tree.setItemWidget(p_item, 1, editor)

            self.mode_tree.expandAll()
        finally:
            self.mode_tree.setUpdatesEnabled(True)

    def _populate_precision_tree(self) -> None:
        self.precision_tree.setUpdatesEnabled(False)
        try:
            self.precision_tree.clear()
            self._precision_param_count = 0

            sec_font = QFont(self.font())
            sec_font.setWeight(QFont.Weight.DemiBold)

            for group_label, sec_path, entries in PRECISION_GROUPS:
                sec_item = QTreeWidgetItem([group_label, "", ""])
                sec_item.setData(0, _ROLE_KIND, "section")
                sec_item.setData(0, _ROLE_SEARCH, f"{sec_path} {group_label}".lower())
                sec_item.setFont(0, sec_font)
                sec_item.setSizeHint(0, QSize(0, 28))

                pending: List[Tuple[QTreeWidgetItem, QWidget]] = []
                for kw, full_path in entries:
                    raw_val = self._precision_params.get(full_path, "")
                    spec = lookup_param_spec(sec_path, kw)

                    def _on_prec_edit(val: str, path_key: str = full_path) -> None:
                        self._precision_params[path_key] = val.strip()
                        self._precision_dirty = True

                    p_item, editor = self._create_param_row(
                        tree=self.precision_tree,
                        sec_path=sec_path,
                        display_key=kw,
                        raw_val=raw_val,
                        spec=spec,
                        on_change=_on_prec_edit,
                    )
                    sec_item.addChild(p_item)
                    pending.append((p_item, editor))
                    self._precision_param_count += 1

                self.precision_tree.addTopLevelItem(sec_item)
                for p_item, editor in pending:
                    self.precision_tree.setItemWidget(p_item, 1, editor)

            self.precision_tree.expandAll()
        finally:
            self.precision_tree.setUpdatesEnabled(True)

    def _create_param_row(
        self,
        *,
        tree: QTreeWidget,
        sec_path: str,
        display_key: str,
        raw_val: str,
        spec: Optional[ParamSpec],
        on_change: Callable[[str], None],
    ) -> Tuple[QTreeWidgetItem, QWidget]:
        default_str = spec.default if spec is not None else "—"
        item = QTreeWidgetItem([display_key, "", default_str])
        item.setData(0, _ROLE_KIND, "param")
        item.setData(0, _ROLE_SEARCH, f"{sec_path}.{display_key} {raw_val} {default_str}".lower())
        item.setSizeHint(0, QSize(0, 30))
        item.setSizeHint(1, QSize(0, 30))
        if spec is not None:
            tip = spec.format_tooltip()
            item.setToolTip(0, tip)
            item.setToolTip(2, tip)

        editor = build_predefined_value_editor(tree, display_key, raw_val, spec, on_change)
        container = QWidget(tree)
        row = QHBoxLayout(container)
        row.setContentsMargins(2, 1, 4, 1)
        row.setSpacing(4)
        row.addWidget(editor, 1)
        return item, container

    def _apply_tree_filter(self, tree: QTreeWidget, raw_query: str) -> None:
        query = raw_query.strip().lower()

        def _filter_item(item: QTreeWidgetItem) -> bool:
            kind = item.data(0, _ROLE_KIND)
            search_blob = str(item.data(0, _ROLE_SEARCH) or "")
            if kind == "param":
                vis = (not query) or (query in search_blob)
                item.setHidden(not vis)
                return vis

            sec_direct_match = bool(query and query in search_blob)
            any_child_vis = False
            for i in range(item.childCount()):
                ch = item.child(i)
                if sec_direct_match:
                    self._show_subtree(ch)
                    any_child_vis = True
                elif _filter_item(ch):
                    any_child_vis = True
            item.setHidden(not any_child_vis)
            if any_child_vis:
                item.setExpanded(True)
            return any_child_vis

        for i in range(tree.topLevelItemCount()):
            _filter_item(tree.topLevelItem(i))

    def _show_subtree(self, item: QTreeWidgetItem) -> None:
        item.setHidden(False)
        if item.data(0, _ROLE_KIND) == "section":
            item.setExpanded(True)
        for i in range(item.childCount()):
            self._show_subtree(item.child(i))
