"""Inline schema-driven value widgets and precision-group definitions for PredefinedParametersDialog."""

from __future__ import annotations

from typing import Callable, Optional, Tuple

from PySide6.QtCore import QLocale, Qt
from PySide6.QtGui import QDoubleValidator
from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QLineEdit, QSpinBox, QTreeWidget, QWidget

from cp2k_studio.core.schema import ParamSpec

PRECISION_GROUPS: Tuple[Tuple[str, str, Tuple[Tuple[str, str], ...]], ...] = (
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


def build_predefined_value_editor(
    tree: QTreeWidget,
    display_key: str,
    raw_val: str,
    spec: Optional[ParamSpec],
    on_change: Callable[[str], None],
) -> QWidget:
    """Create a typed inline editor widget for a predefined template/precision row."""
    clean_val = raw_val.strip()
    upper_val = clean_val.upper()

    if display_key == "@PARAM" and upper_val in ("ON", "OFF") and (spec is None or not spec.options):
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
            cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            choices = list(spec.options) if spec.options else (["TRUE", "FALSE"] if spec.kind == "bool" else [])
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
