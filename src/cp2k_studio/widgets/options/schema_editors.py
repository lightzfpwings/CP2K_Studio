"""Typed inline editor widget factory and value synchronizer for SchemaBrowserPanel."""

from __future__ import annotations

from typing import Callable, Dict, Set, Tuple

from PySide6.QtCore import QLocale, Qt
from PySide6.QtGui import QDoubleValidator
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QLineEdit,
    QSpinBox,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

from cp2k_studio.core.schema import ParamSpec


def parse_int(raw: str, fallback: int) -> int:
    try:
        return int(float(raw.strip().split()[0]))
    except (ValueError, IndexError):
        return fallback


def parse_float(raw: str, fallback: float) -> float:
    try:
        return float(raw.strip().split()[0].replace("D", "E").replace("d", "e"))
    except (ValueError, IndexError):
        return fallback


def norm_bool(raw: str) -> str:
    s = (raw or "").strip().upper()
    if s in ("", "T", "TRUE", ".TRUE.", "YES", "ON", "1"):
        return "TRUE"
    return "FALSE"


def create_schema_editor_widget(
    spec: ParamSpec,
    effective_val: str,
    parent: QWidget,
    on_commit: Callable[[str, str], None],
) -> QWidget:
    """Create a schema-typed inline widget (`enum`/`bool`/`int`/`float`/`sci`/`str`)."""
    full_path = spec.full_path
    if spec.kind in ("enum", "bool"):
        cb = QComboBox(parent)
        cb.setMinimumWidth(0)
        cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        choices = list(spec.options) if spec.options else (["TRUE", "FALSE"] if spec.kind == "bool" else [])
        cb.addItems(choices)
        val_norm = norm_bool(effective_val) if spec.kind == "bool" else effective_val.strip().upper()
        idx = cb.findText(val_norm, Qt.MatchFlag.MatchFixedString)
        if idx >= 0:
            cb.setCurrentIndex(idx)
        elif effective_val.strip():
            cb.addItem(effective_val.strip())
            cb.setCurrentIndex(cb.count() - 1)
        cb.setToolTip(spec.format_tooltip())
        cb.currentTextChanged.connect(lambda v, p=full_path: on_commit(p, v))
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
        sp.setValue(parse_int(effective_val, parse_int(spec.default_value_token(), 0)))
        if sp.lineEdit() is not None:
            sp.lineEdit().setTextMargins(6, 0, 0, 0)
            sp.lineEdit().setCursorPosition(0)
        sp.setToolTip(spec.format_tooltip())
        sp.valueChanged.connect(lambda v, p=full_path: on_commit(p, str(v)))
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
        sp.setValue(parse_float(effective_val, parse_float(spec.default_value_token(), 0.0)))
        if sp.lineEdit() is not None:
            sp.lineEdit().setTextMargins(6, 0, 0, 0)
            sp.lineEdit().setCursorPosition(0)
        sp.setToolTip(spec.format_tooltip())
        sp.valueChanged.connect(
            lambda v, p=full_path, d=int(spec.decimals): on_commit(p, f"{v:.{d}f}")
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
        cb.activated.connect(lambda _i, c=cb, p=full_path: on_commit(p, c.currentText().strip()))
        if cb.lineEdit() is not None:
            cb.lineEdit().editingFinished.connect(
                lambda c=cb, p=full_path: on_commit(p, c.currentText().strip())
            )
        return cb

    ed = QLineEdit(parent)
    ed.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    ed.setText(effective_val)
    ed.setCursorPosition(0)
    ed.setToolTip(spec.format_tooltip())
    ed.editingFinished.connect(lambda e=ed, p=full_path: on_commit(p, e.text().strip()))
    return ed


def sync_schema_editor_value(widget: QWidget, spec: ParamSpec, effective_val: str) -> None:
    """Update an inline schema editor widget silently without firing change signals."""
    widget.blockSignals(True)
    try:
        if isinstance(widget, QComboBox):
            if spec.kind == "bool":
                target = norm_bool(effective_val)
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
            widget.setValue(parse_int(effective_val, parse_int(spec.default_value_token(), 0)))
            if widget.lineEdit() is not None:
                widget.lineEdit().setCursorPosition(0)
        elif isinstance(widget, QDoubleSpinBox):
            widget.setValue(parse_float(effective_val, parse_float(spec.default_value_token(), 0.0)))
            if widget.lineEdit() is not None:
                widget.lineEdit().setCursorPosition(0)
        elif isinstance(widget, QLineEdit):
            widget.setText(effective_val)
            widget.setCursorPosition(0)
    finally:
        widget.blockSignals(False)


def filter_schema_tree(
    tree: QTreeWidget,
    param_items: Dict[str, Tuple[QTreeWidgetItem, ParamSpec]],
    modified_paths: Set[str],
    query: str,
    mod_only: bool,
    role_kind: int,
    role_path: int,
) -> None:
    """Filter section/parameter tree items by text query and modified-only toggle."""
    q = query.strip().lower()

    def _filter_node(item: QTreeWidgetItem) -> bool:
        kind = item.data(0, role_kind)
        if kind == "param":
            full_path = str(item.data(0, role_path) or "")
            if mod_only and full_path not in modified_paths:
                item.setHidden(True)
                return False
            if not q:
                item.setHidden(False)
                return True
            _, spec = param_items[full_path]
            hay = f"{full_path} {spec.default} {spec.desc_en} {spec.desc_zh}".lower()
            matched = q in hay
            item.setHidden(not matched)
            return matched

        sec_path = str(item.data(0, role_path) or "")
        sec_matches_query = bool(q) and (q in sec_path.lower())
        any_visible = False
        for i in range(item.childCount()):
            ch = item.child(i)
            if sec_matches_query and not mod_only:
                ch.setHidden(False)
                if ch.data(0, role_kind) == "section":
                    _filter_node(ch)
                any_visible = True
            elif _filter_node(ch):
                any_visible = True
        item.setHidden(not any_visible)
        if (q or mod_only) and any_visible:
            item.setExpanded(True)
        return any_visible

    root = tree.invisibleRootItem()
    for i in range(root.childCount()):
        _filter_node(root.child(i))
