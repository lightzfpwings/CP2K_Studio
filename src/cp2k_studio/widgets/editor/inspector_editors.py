"""Schema-guided inline value editor helpers for SectionInspectorPanel."""

from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import QLocale, Qt
from PySide6.QtGui import QDoubleValidator
from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QLineEdit, QSpinBox, QStackedWidget, QWidget

from cp2k_studio.core.i18n import tr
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


def build_inline_value_widget(
    parent: QWidget,
    sec_path: str,
    key: str,
    raw_val: str,
    spec: ParamSpec,
    on_change: Callable[[str, str], None],
) -> Optional[QWidget]:
    """Build a schema-guided cell editor widget for an existing inspector table row."""
    full_path = f"{sec_path}.{key}"
    if spec.kind in ("enum", "bool"):
        cb = QComboBox(parent)
        cb.setMinimumWidth(0)
        cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        choices = list(spec.options) if spec.options else (["TRUE", "FALSE"] if spec.kind == "bool" else [])
        cb.addItems(choices)
        val_norm = norm_bool(raw_val) if spec.kind == "bool" else raw_val.strip().upper()
        idx = cb.findText(val_norm, Qt.MatchFlag.MatchFixedString)
        if idx >= 0:
            cb.setCurrentIndex(idx)
        elif raw_val.strip():
            cb.addItem(raw_val.strip())
            cb.setCurrentIndex(cb.count() - 1)
        cb.setToolTip(spec.format_tooltip())
        cb.currentTextChanged.connect(lambda new_v, p=full_path: on_change(p, new_v))
        return cb

    if spec.kind == "int":
        sp = QSpinBox(parent)
        sp.setMinimumWidth(0)
        lo = int(spec.min_val) if spec.min_val is not None else -1000000
        hi = int(spec.max_val) if spec.max_val is not None else 10000000
        sp.setRange(lo, hi)
        sp.setSingleStep(max(1, int(spec.step)))
        if spec.unit:
            sp.setSuffix(f" {spec.unit}")
        if sp.lineEdit() is not None:
            sp.lineEdit().setTextMargins(7, 0, 0, 0)
        sp.setValue(parse_int(raw_val, parse_int(spec.default_value_token(), 0)))
        sp.setToolTip(spec.format_tooltip())
        sp.valueChanged.connect(lambda new_v, p=full_path: on_change(p, str(new_v)))
        return sp

    if spec.kind == "float":
        sp = QDoubleSpinBox(parent)
        sp.setMinimumWidth(0)
        lo = float(spec.min_val) if spec.min_val is not None else -1e6
        hi = float(spec.max_val) if spec.max_val is not None else 1e7
        sp.setRange(lo, hi)
        sp.setSingleStep(float(spec.step))
        sp.setDecimals(int(spec.decimals))
        if spec.unit:
            sp.setSuffix(f" {spec.unit}")
        if sp.lineEdit() is not None:
            sp.lineEdit().setTextMargins(7, 0, 0, 0)
        sp.setValue(parse_float(raw_val, parse_float(spec.default_value_token(), 0.0)))
        sp.setToolTip(spec.format_tooltip())
        sp.valueChanged.connect(
            lambda new_v, dec=spec.decimals, p=full_path: on_change(p, f"{new_v:.{dec}f}")
        )
        return sp

    if spec.kind == "sci":
        cb = QComboBox(parent)
        cb.setMinimumWidth(0)
        cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        cb.setProperty("numeric", True)
        cb.setEditable(True)
        cb.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        if spec.options:
            cb.addItems(list(spec.options))
        val_s = raw_val.strip() or spec.default_value_token()
        idx = cb.findText(val_s, Qt.MatchFlag.MatchFixedString)
        if idx >= 0:
            cb.setCurrentIndex(idx)
        else:
            cb.setEditText(val_s)
        validator = QDoubleValidator(1e-18, 1e6, 8, cb)
        validator.setNotation(QDoubleValidator.Notation.ScientificNotation)
        validator.setLocale(QLocale.c())
        if cb.lineEdit() is not None:
            cb.lineEdit().setValidator(validator)
            cb.lineEdit().setTextMargins(0, 0, 0, 0)
            cb.lineEdit().editingFinished.connect(
                lambda c=cb, p=full_path: on_change(p, c.currentText().strip())
            )
        cb.activated.connect(lambda _i, c=cb, p=full_path: on_change(p, c.currentText().strip()))
        cb.setToolTip(spec.format_tooltip())
        return cb

    return None


def configure_add_value_stack(
    spec: Optional[ParamSpec],
    val_stack: QStackedWidget,
    cb_add_enum: QComboBox,
    sp_add_int: QSpinBox,
    sp_add_float: QDoubleSpinBox,
    cb_add_sci: QComboBox,
    ed_add_str: QLineEdit,
) -> None:
    """Configure the inspector's bottom add-parameter value stack for `spec`."""
    if spec is None:
        val_stack.setCurrentWidget(ed_add_str)
        ed_add_str.clear()
        return
    if spec.kind in ("enum", "bool"):
        cb_add_enum.clear()
        cb_add_enum.addItems(list(spec.options) if spec.options else ["TRUE", "FALSE"])
        idx = cb_add_enum.findText(spec.default_value_token(), Qt.MatchFlag.MatchFixedString)
        if idx >= 0:
            cb_add_enum.setCurrentIndex(idx)
        cb_add_enum.setToolTip(spec.format_tooltip())
        val_stack.setCurrentWidget(cb_add_enum)
    elif spec.kind == "int":
        lo = int(spec.min_val) if spec.min_val is not None else -1000000
        hi = int(spec.max_val) if spec.max_val is not None else 10000000
        sp_add_int.setRange(lo, hi)
        sp_add_int.setSingleStep(max(1, int(spec.step)))
        sp_add_int.setSuffix(f" {spec.unit}" if spec.unit else "")
        sp_add_int.setValue(parse_int(spec.default_value_token(), max(lo, 0)))
        sp_add_int.setToolTip(spec.format_tooltip())
        val_stack.setCurrentWidget(sp_add_int)
    elif spec.kind == "float":
        lo = float(spec.min_val) if spec.min_val is not None else -1e6
        hi = float(spec.max_val) if spec.max_val is not None else 1e7
        sp_add_float.setRange(lo, hi)
        sp_add_float.setSingleStep(float(spec.step))
        sp_add_float.setDecimals(int(spec.decimals))
        sp_add_float.setSuffix(f" {spec.unit}" if spec.unit else "")
        sp_add_float.setValue(parse_float(spec.default_value_token(), max(lo, 0.0)))
        sp_add_float.setToolTip(spec.format_tooltip())
        val_stack.setCurrentWidget(sp_add_float)
    elif spec.kind == "sci":
        cb_add_sci.clear()
        if spec.options:
            cb_add_sci.addItems(list(spec.options))
        def_tok = spec.default_value_token()
        idx = cb_add_sci.findText(def_tok, Qt.MatchFlag.MatchFixedString)
        if idx >= 0:
            cb_add_sci.setCurrentIndex(idx)
        elif def_tok:
            cb_add_sci.setEditText(def_tok)
        cb_add_sci.setToolTip(spec.format_tooltip())
        val_stack.setCurrentWidget(cb_add_sci)
    else:
        ed_add_str.clear()
        ed_add_str.setPlaceholderText(spec.default or tr("inspector.val_placeholder"))
        ed_add_str.setToolTip(spec.format_tooltip())
        val_stack.setCurrentWidget(ed_add_str)


def read_add_value_stack(
    spec: Optional[ParamSpec],
    val_stack: QStackedWidget,
    cb_add_enum: QComboBox,
    sp_add_int: QSpinBox,
    sp_add_float: QDoubleSpinBox,
    cb_add_sci: QComboBox,
    ed_add_str: QLineEdit,
) -> str:
    """Read the formatted parameter value from the active add-parameter widget."""
    cur = val_stack.currentWidget()
    if cur is cb_add_enum:
        return cb_add_enum.currentText().strip()
    if cur is sp_add_int:
        return str(sp_add_int.value())
    if cur is sp_add_float:
        dec = spec.decimals if spec is not None else 3
        return f"{sp_add_float.value():.{dec}f}"
    if cur is cb_add_sci:
        return cb_add_sci.currentText().strip()
    return ed_add_str.text().strip()
