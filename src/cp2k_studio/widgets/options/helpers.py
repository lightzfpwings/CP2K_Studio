"""CP2K enum option tables, form layout helpers, and XC/dispersion detectors."""

from __future__ import annotations

from typing import List, Optional, Tuple

from cp2k_studio.core.inp import Document
from PySide6.QtCore import QLocale, Qt
from PySide6.QtGui import QDoubleValidator
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QFrame,
    QScrollArea,
    QWidget,
)

from cp2k_studio.core.cp2k_schema import get_param_spec

def _enum_options(full_path: str, fallback: Tuple[str, ...]) -> List[str]:
    spec = get_param_spec(full_path)
    return list(spec.options) if (spec and spec.options) else list(fallback)


_RUN_TYPES = _enum_options("GLOBAL.RUN_TYPE", ("ENERGY", "ENERGY_FORCE", "GEO_OPT", "CELL_OPT", "MD"))
_PRINT_LEVELS = _enum_options("GLOBAL.PRINT_LEVEL", ("SILENT", "LOW", "MEDIUM", "HIGH", "DEBUG"))
_STRESS_MODES = _enum_options("FORCE_EVAL.STRESS_TENSOR", ("NONE", "ANALYTICAL", "NUMERICAL"))
_FUNCTIONALS = [
    "PBE",
    "revPBE",
    "PBEsol",
    "BLYP",
    "BP",
    "LDA",
    "PADE",
    "PBE0",
    "B3LYP",
    "OLYP",
    "TPSS",
    "HCTH120",
    "BEEFVDW",
]
_DISPERSIONS = ["None", *_enum_options("FORCE_EVAL.DFT.XC.VDW_POTENTIAL.PAIR_POTENTIAL.TYPE", ("DFTD2", "DFTD3", "DFTD3(BJ)", "DFTD4"))]
_POISSON_SOLVERS = _enum_options("FORCE_EVAL.DFT.POISSON.POISSON_SOLVER", ("PERIODIC", "ANALYTIC", "MT", "MULTIPOLE", "WAVELET", "IMPLICIT"))
_POISSON_PERIODIC = _enum_options("FORCE_EVAL.DFT.POISSON.PERIODIC", ("XYZ", "XY", "XZ", "YZ", "X", "Y", "Z", "NONE"))
_QS_METHODS = _enum_options("FORCE_EVAL.DFT.QS.METHOD", ("GPW", "GAPW", "GAPW_XC", "LRIGPW", "XTB", "DFTB"))
_SCF_GUESSES = _enum_options("FORCE_EVAL.DFT.SCF.SCF_GUESS", ("ATOMIC", "RESTART", "CORE", "MOPAC", "RANDOM", "SPARSE", "NONE"))
_OT_MINIMIZERS = _enum_options("FORCE_EVAL.DFT.SCF.OT.MINIMIZER", ("CG", "DIIS", "SD", "BROYDEN", "IRAC"))
_OT_PRECONDS = _enum_options(
    "FORCE_EVAL.DFT.SCF.OT.PRECONDITIONER",
    ("FULL_SINGLE_INVERSE", "FULL_ALL", "FULL_SINGLE", "FULL_KINETIC", "FULL_S_INVERSE", "NONE"),
)
_OT_LINESEARCH = _enum_options("FORCE_EVAL.DFT.SCF.OT.LINESEARCH", ("2PNT", "3PNT", "GOLD", "ADAPT", "NONE"))
_DIAG_ALGOS = _enum_options("FORCE_EVAL.DFT.SCF.DIAGONALIZATION.ALGORITHM", ("STANDARD", "OT", "LANCZOS", "DAVIDSON", "FILTER_MATRIX"))
_SMEAR_METHODS = _enum_options("FORCE_EVAL.DFT.SCF.SMEAR.METHOD", ("FERMI_DIRAC", "ENERGY_WINDOW", "LIST"))
_MIXING_METHODS = _enum_options(
    "FORCE_EVAL.DFT.SCF.MIXING.METHOD",
    ("DIRECT_P_MIXING", "BROYDEN_MIXING", "MODIFIED_BROYDEN_MIXING", "PULAY_MIXING", "NEW_PULAY_MIXING", "KERKER_MIXING", "MULTISECANT_MIXING", "NONE"),
)
_OPTIMIZERS = _enum_options("MOTION.GEO_OPT.OPTIMIZER", ("BFGS", "LBFGS", "CG"))
_CELL_OPT_TYPES = _enum_options("MOTION.CELL_OPT.TYPE", ("DIRECT_CELL_OPT", "GEO_OPT", "MD"))
_MD_ENSEMBLES = _enum_options("MOTION.MD.ENSEMBLE", ("NVE", "NVT", "NPT_I", "NPT_F", "LANGEVIN"))
_THERMOSTATS = _enum_options("MOTION.MD.THERMOSTAT.TYPE", ("NOSE", "CSVR", "GLE", "AD_LANGEVIN"))
_FIX_COMPONENTS = _enum_options("MOTION.CONSTRAINT.FIXED_ATOMS.COMPONENTS_TO_FIX", ("XYZ", "XY", "XZ", "YZ", "X", "Y", "Z"))


def _wrap_scroll(widget: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QScrollArea.Shape.NoFrame)
    area.setWidget(widget)
    return area


def _v_divider(parent: QWidget) -> QFrame:
    line = QFrame(parent)
    line.setObjectName("pillSeparator")
    line.setFrameShape(QFrame.Shape.VLine)
    return line


def _make_form() -> QFormLayout:
    form = QFormLayout()
    form.setContentsMargins(0, 4, 0, 2)
    form.setVerticalSpacing(7)
    form.setHorizontalSpacing(8)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    return form


def _make_sci_combo(parent: QWidget, presets: Sequence[str], default_placeholder: str) -> QComboBox:
    """Selectable scientific-notation preset combobox allowing only numeric manual fine-tuning."""
    cb = QComboBox(parent)
    cb.setProperty("numeric", True)
    cb.setEditable(True)
    cb.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
    cb.addItems(list(presets))
    cb.setMinimumWidth(0)
    validator = QDoubleValidator(1e-18, 1e6, 8, cb)
    validator.setNotation(QDoubleValidator.Notation.ScientificNotation)
    validator.setLocale(QLocale.c())
    le = cb.lineEdit()
    if le is not None:
        le.setValidator(validator)
        le.setPlaceholderText(default_placeholder)
        le.setTextMargins(0, 0, 0, 0)
    return cb


def _safe_float(raw: Optional[str], default: float) -> float:
    if not raw:
        return default
    tok = raw.strip().split()[0].replace("D", "E").replace("d", "e")
    try:
        return float(tok)
    except ValueError:
        return default


def _safe_int(raw: Optional[str], default: int) -> int:
    if not raw:
        return default
    tok = raw.strip().split()[0]
    try:
        return int(float(tok))
    except ValueError:
        return default


def _is_truthy(raw: Optional[str]) -> bool:
    return (raw or "").strip().upper() in ("T", "TRUE", ".TRUE.", "YES", "ON", "1")


def _set_combo_value(cb: QComboBox, value: str, *, allow_add: bool = True) -> None:
    text = (value or "").strip()
    if not text:
        return
    idx = cb.findText(text, Qt.MatchFlag.MatchFixedString)
    if idx >= 0:
        cb.setCurrentIndex(idx)
    elif cb.isEditable():
        cb.setEditText(text)
    elif allow_add:
        cb.addItem(text)
        cb.setCurrentIndex(cb.count() - 1)


def _detect_xc_functional(doc: Optional[Document]) -> str:
    if doc is None:
        return "PBE"
    fe = doc.find_section("FORCE_EVAL")
    dft = fe.find_section("DFT") if fe else None
    xc = dft.find_section("XC") if dft else None
    xcf = xc.find_section("XC_FUNCTIONAL") if xc else None
    if xcf is None:
        return "PBE"
    if xcf.param and xcf.param.strip():
        raw = xcf.param.strip().upper()
        if raw == "REVPBE":
            return "revPBE"
        if raw == "PBESOL":
            return "PBEsol"
        if raw not in ("NO_SHORTCUT", "NONE"):
            return raw
    pbe = xcf.find_section("PBE")
    if pbe is not None:
        param = (pbe.get_value("PARAMETRIZATION") or "").strip().upper()
        if param == "REVPBE":
            return "revPBE"
        if param == "PBESOL":
            return "PBEsol"
        return "PBE"
    for libxc in xcf.iter_sections("LIBXC"):
        lfunc = (libxc.get_value("FUNCTIONAL") or "").strip().upper()
        if "SCAN" in lfunc:
            return "SCAN"
    for name in ("BLYP", "BP", "LDA", "PADE", "PBE0", "B3LYP", "HSE06", "SCAN", "OLYP", "TPSS", "HCTH120"):
        if xcf.find_section(name) is not None:
            return name
    return "PBE"


def _detect_dispersion(doc: Optional[Document]) -> str:
    if doc is None:
        return "None"
    fe = doc.find_section("FORCE_EVAL")
    dft = fe.find_section("DFT") if fe else None
    xc = dft.find_section("XC") if dft else None
    vdw = xc.find_section("VDW_POTENTIAL") if xc else None
    pp = vdw.find_section("PAIR_POTENTIAL") if vdw else None
    if pp is None:
        return "None"
    t = (pp.get_value("TYPE") or "").strip().upper()
    if "D4" in t:
        return "DFTD4"
    if "BJ" in t:
        return "DFTD3(BJ)"
    if "D2" in t:
        return "DFTD2"
    if "D3" in t:
        return "DFTD3"
    return "None"
