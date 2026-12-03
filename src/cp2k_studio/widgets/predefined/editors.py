"""Parameter tree population, value editor factory, and filtering for PredefinedParametersDialog."""

from __future__ import annotations

from collections import Counter
from typing import Callable, List, Optional, Tuple

from cp2k_studio.core.inp import KeyValueNode, SectionNode
from PySide6.QtCore import QLocale, QSize, Qt
from PySide6.QtGui import QDoubleValidator, QFont
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QSpinBox,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

from cp2k_studio.core.i18n import tr
from cp2k_studio.core.schema import ParamSpec, canonical_schema_keyword, lookup_param_spec
from cp2k_studio.core.templates import (
    is_excluded_predefined_keyword,
    is_excluded_predefined_section,
    is_precision_managed_keyword,
)

_ROLE_KIND = Qt.ItemDataRole.UserRole
_ROLE_SEARCH = Qt.ItemDataRole.UserRole + 1

# Ordered grouping for the Precision Preset structured parameter table
_PRECISION_GROUPS: Tuple[Tuple[str, str, Tuple[Tuple[str, str], ...]], ...] = (
    (
        "&MGRID",
        "FORCE_EVAL.DFT.MGRID",
        (
            ("CUTOFF", "FORCE_EVAL.DFT.MGRID.CUTOFF"),
            ("REL_CUTOFF", "FORCE_EVAL.DFT.MGRID.REL_CUTOFF"),
            ("NGRIDS", "FORCE_EVAL.DFT.MGRID.NGRIDS"),
        ),
    ),
    (
        "&QS",
        "FORCE_EVAL.DFT.QS",
        (("EPS_DEFAULT", "FORCE_EVAL.DFT.QS.EPS_DEFAULT"),),
    ),
    (
        "&SCF (Inner SCF Loops)",
        "FORCE_EVAL.DFT.SCF",
        (
            ("EPS_SCF", "FORCE_EVAL.DFT.SCF.EPS_SCF"),
            ("MAX_SCF", "FORCE_EVAL.DFT.SCF.MAX_SCF"),
            ("MAX_SCF_HISTORY", "FORCE_EVAL.DFT.SCF.MAX_SCF_HISTORY"),
            ("MAX_DIIS", "FORCE_EVAL.DFT.SCF.MAX_DIIS"),
        ),
    ),
    (
        "&SCF / &OUTER_SCF (Outer SCF Loops)",
        "FORCE_EVAL.DFT.SCF.OUTER_SCF",
        (
            ("EPS_SCF", "FORCE_EVAL.DFT.SCF.OUTER_SCF.EPS_SCF"),
            ("MAX_SCF", "FORCE_EVAL.DFT.SCF.OUTER_SCF.MAX_SCF"),
        ),
    ),
    (
        "&OPT_CONVERGENCE (GEO_OPT / CELL_OPT / BAND)",
        "MOTION.GEO_OPT",
        (
            ("MAX_FORCE", "MOTION.GEO_OPT.MAX_FORCE"),
            ("RMS_FORCE", "MOTION.GEO_OPT.RMS_FORCE"),
            ("MAX_DR", "MOTION.GEO_OPT.MAX_DR"),
            ("RMS_DR", "MOTION.GEO_OPT.RMS_DR"),
        ),
    ),
)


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



class _PredefinedEditorMixin:
    """Tree builder, inline schema-driven value editors, and search filtering."""

    @staticmethod
    def _create_param_tree(parent: QWidget) -> QTreeWidget:
        tree = QTreeWidget(parent)
        tree.setColumnCount(3)
        tree.setHeaderLabels(
            [
                tr("predefined.col.param"),
                tr("predefined.col.value"),
                tr("predefined.col.default"),
            ]
        )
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

                    # 1. Section parameter (e.g. &XC_FUNCTIONAL PBE, &SMEAR ON)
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

                    # 2. Direct KeyValueNode children (excluding Basis/Cell/Structure & Precision keys)
                    for sub in ch.children:
                        if not isinstance(sub, KeyValueNode):
                            continue
                        canon_kw = canonical_schema_keyword(sec_path, sub.canonical_key)
                        if is_excluded_predefined_keyword(sec_path, sub.canonical_key):
                            continue
                        if is_excluded_predefined_keyword(sec_path, canon_kw):
                            continue
                        if is_precision_managed_keyword(sec_path, canon_kw):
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

                    # 3. Nested subsections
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

            for group_label, sec_path, entries in _PRECISION_GROUPS:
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

        editor = self._build_value_editor(tree, display_key, raw_val, spec, on_change)
        container = QWidget(tree)
        row = QHBoxLayout(container)
        row.setContentsMargins(2, 1, 4, 1)
        row.setSpacing(4)
        row.addWidget(editor, 1)
        return item, container

    @staticmethod
    def _build_value_editor(
        tree: QTreeWidget,
        display_key: str,
        raw_val: str,
        spec: Optional[ParamSpec],
        on_change: Callable[[str], None],
    ) -> QWidget:
        clean_val = raw_val.strip()
        upper_val = clean_val.upper()

        if display_key == "@PARAM" and upper_val in ("ON", "OFF") and (
            spec is None or not spec.options
        ):
            cb = QComboBox(tree)
            cb.addItems(["ON", "OFF"])
            cb.setCurrentIndex(0 if upper_val == "ON" else 1)
            cb.currentTextChanged.connect(on_change)
            return cb

        if spec is not None:
            tip = spec.format_tooltip()
            if spec.kind in ("enum", "bool"):
                cb = QComboBox(tree)
                cb.setMinimumWidth(0)
                cb.setSizeAdjustPolicy(
                    QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
                )
                choices = (
                    list(spec.options)
                    if spec.options
                    else (["TRUE", "FALSE"] if spec.kind == "bool" else [])
                )
                cb.addItems(choices)
                target = _norm_bool(clean_val) if spec.kind == "bool" else upper_val
                idx = cb.findText(target, Qt.MatchFlag.MatchFixedString)
                if idx >= 0:
                    cb.setCurrentIndex(idx)
                elif clean_val:
                    cb.addItem(clean_val)
                    cb.setCurrentIndex(cb.count() - 1)
                cb.setToolTip(tip)
                cb.currentTextChanged.connect(on_change)
                return cb

            if spec.kind == "int":
                sp = QSpinBox(tree)
                sp.setMinimumWidth(0)
                lo = int(spec.min_val) if spec.min_val is not None else -1000000
                hi = int(spec.max_val) if spec.max_val is not None else 10000000
                sp.setRange(lo, hi)
                sp.setSingleStep(max(1, int(spec.step)))
                if spec.unit:
                    sp.setSuffix(f" {spec.unit}")
                if sp.lineEdit() is not None:
                    sp.lineEdit().setTextMargins(6, 0, 0, 0)
                sp.setValue(_parse_int(clean_val, 0))
                sp.setToolTip(tip)
                sp.valueChanged.connect(lambda v: on_change(str(v)))
                return sp

            if spec.kind == "float":
                sp = QDoubleSpinBox(tree)
                sp.setMinimumWidth(0)
                sp.setLocale(QLocale.c())
                lo = float(spec.min_val) if spec.min_val is not None else -1e6
                hi = float(spec.max_val) if spec.max_val is not None else 1e7
                sp.setRange(lo, hi)
                sp.setSingleStep(float(spec.step))
                sp.setDecimals(int(spec.decimals))
                if spec.unit:
                    sp.setSuffix(f" {spec.unit}")
                if sp.lineEdit() is not None:
                    sp.lineEdit().setTextMargins(6, 0, 0, 0)
                sp.setValue(_parse_float(clean_val, 0.0))
                sp.setToolTip(tip)
                sp.valueChanged.connect(lambda v, dec=int(spec.decimals): on_change(f"{v:.{dec}f}"))
                return sp

            if spec.kind == "sci":
                cb = QComboBox(tree)
                cb.setMinimumWidth(0)
                cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
                cb.setProperty("numeric", True)
                cb.setEditable(True)
                cb.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
                if spec.options:
                    cb.addItems(list(spec.options))
                validator = QDoubleValidator(1e-20, 1e8, 10, cb)
                validator.setNotation(QDoubleValidator.Notation.ScientificNotation)
                validator.setLocale(QLocale.c())
                le = cb.lineEdit()
                if le is not None:
                    le.setValidator(validator)
                    le.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                cb.setEditText(clean_val)
                if le is not None:
                    le.setCursorPosition(0)
                cb.setToolTip(tip)
                cb.editTextChanged.connect(lambda txt: txt.strip() and on_change(txt.strip()))
                return cb

        if upper_val in ("TRUE", "FALSE", "T", "F", ".TRUE.", ".FALSE."):
            cb = QComboBox(tree)
            cb.addItems(["TRUE", "FALSE"])
            cb.setCurrentIndex(0 if _norm_bool(clean_val) == "TRUE" else 1)
            cb.currentTextChanged.connect(on_change)
            return cb

        ed = QLineEdit(clean_val, tree)
        ed.setCursorPosition(0)
        if spec is not None:
            ed.setToolTip(spec.format_tooltip())
        ed.textChanged.connect(on_change)
        return ed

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
                else:
                    if _filter_item(ch):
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
