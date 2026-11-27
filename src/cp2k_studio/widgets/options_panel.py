"""Editorial Calculation Setup panel aligned with the official CP2K 2026 manual.

Design principles:
- Tabs 1–4 expose high-frequency CP2K parameters using selectable dropdowns for all enum /
  library choices and validated numeric controls for numeric quantities.
- Every parameter displays its official CP2K manual default value & description both in hover
  tooltips and in a live bottom default-hint strip.
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from cp2k_tools import Document
from PySide6.QtCore import QEvent, QLocale, Qt
from PySide6.QtGui import QDoubleValidator
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cp2k_studio.core.controller import DocumentController
from cp2k_studio.core.cp2k_schema import (
    BASIS_SET_FILE_OPTIONS,
    POTENTIAL_FILE_OPTIONS,
    ParamSpec,
    get_param_spec,
    suggest_basis_sets,
    suggest_potentials,
)
from cp2k_studio.core.i18n import tr
from cp2k_studio.core.state import SyncSource
from cp2k_studio.core.structure_bridge import format_fixed_atoms_list
from cp2k_studio.widgets.motion import AnimatedTabWidget


def _enum_options(full_path: str, fallback: Tuple[str, ...]) -> List[str]:
    spec = get_param_spec(full_path)
    return list(spec.options) if (spec and spec.options) else list(fallback)


_RUN_TYPES = _enum_options("GLOBAL.RUN_TYPE", ("ENERGY", "ENERGY_FORCE", "GEO_OPT", "CELL_OPT", "MD"))
_PRINT_LEVELS = _enum_options("GLOBAL.PRINT_LEVEL", ("SILENT", "LOW", "MEDIUM", "HIGH", "DEBUG"))
_STRESS_MODES = _enum_options("FORCE_EVAL.STRESS_TENSOR", ("NONE", "ANALYTICAL", "NUMERICAL"))
_FUNCTIONALS = _enum_options(
    "FORCE_EVAL.DFT.XC.XC_FUNCTIONAL.@PARAM",
    ("PBE", "revPBE", "PBEsol", "BLYP", "BP", "LDA", "PADE", "PBE0", "B3LYP", "HSE06", "OLYP", "TPSS", "SCAN"),
)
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
        return xcf.param.strip().upper()
    pbe = xcf.find_section("PBE")
    if pbe is not None:
        param = (pbe.get_value("PARAMETRIZATION") or "").strip().upper()
        if param == "REVPBE":
            return "revPBE"
        if param == "PBESOL":
            return "PBEsol"
        return "PBE"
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


class CalculationOptionsPanel(QWidget):
    """CP2K-manual-aligned curated calculation setup forms synchronized with DocumentController."""

    def __init__(self, controller: DocumentController, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("panelSurface")
        self.controller = controller
        self._loading = False
        self._tr_labels: List[Tuple[str, QLabel]] = []
        self._spec_bindings: List[Tuple[QWidget, Optional[QLabel], str]] = []
        self._active_spec_path: Optional[str] = None

        self.setMinimumWidth(0)
        self.setMinimumHeight(140)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.tabs = AnimatedTabWidget(self)
        self.tabs.setMinimumWidth(0)
        self.tabs.tabBar().setExpanding(False)
        self.tabs.tabBar().setUsesScrollButtons(True)
        self.tabs.addTab(_wrap_scroll(self._build_task_dft_tab()), "")
        self.tabs.addTab(_wrap_scroll(self._build_scf_grid_tab()), "")
        self.tabs.addTab(_wrap_scroll(self._build_motion_tab()), "")
        self.tabs.addTab(self._build_kinds_tab(), "")
        layout.addWidget(self.tabs, 1)

        # Compact live CP2K Manual Default Hint Strip (shown on curated Tabs 1–4)
        self._hint_bar = QFrame(self)
        self._hint_bar.setObjectName("dockHeader")
        hint_row = QHBoxLayout(self._hint_bar)
        hint_row.setContentsMargins(12, 3, 12, 3)
        hint_row.setSpacing(6)
        self.lbl_default_hint = QLabel(self._hint_bar)
        self.lbl_default_hint.setObjectName("muted")
        self.lbl_default_hint.setWordWrap(False)
        self.lbl_default_hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        hint_row.addWidget(self.lbl_default_hint, 1)
        layout.addWidget(self._hint_bar)
        self.tabs.currentChanged.connect(lambda idx: self._hint_bar.setVisible(idx < 4))

        self.retranslate_ui()

    def _section_heading(self, key: str, parent: QWidget) -> QLabel:
        lbl = QLabel(parent)
        lbl.setObjectName("sectionHeading")
        self._tr_labels.append((key, lbl))
        return lbl

    def _bind_param_spec(self, widget: QWidget, label: Optional[QLabel], full_path: str) -> None:
        self._spec_bindings.append((widget, label, full_path))
        widget.setProperty("_cp2k_spec_path", full_path)
        widget.installEventFilter(self)
        if isinstance(widget, QComboBox) and widget.lineEdit() is not None:
            le = widget.lineEdit()
            le.setProperty("_cp2k_spec_path", full_path)
            le.installEventFilter(self)
        if label is not None:
            label.setProperty("_cp2k_spec_path", full_path)
            label.installEventFilter(self)

    def _add_form_row(
        self,
        form: QFormLayout,
        key: str,
        field,
        parent: QWidget,
        *,
        spec_path: Optional[str] = None,
    ) -> QLabel:
        lbl = QLabel(parent)
        self._tr_labels.append((key, lbl))
        if isinstance(field, (QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox)):
            field.setMinimumWidth(0)
        if isinstance(field, QComboBox):
            field.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        if isinstance(field, (QSpinBox, QDoubleSpinBox)) and field.lineEdit() is not None:
            field.lineEdit().setTextMargins(9, 0, 0, 0)
        form.addRow(lbl, field)
        if spec_path and isinstance(field, QWidget):
            self._bind_param_spec(field, lbl, spec_path)
        return lbl

    def eventFilter(self, watched, event: QEvent) -> bool:
        etype = event.type()
        if etype in (QEvent.Type.Enter, QEvent.Type.FocusIn):
            path = watched.property("_cp2k_spec_path")
            if isinstance(path, str) and path:
                self._show_spec_hint(path)
        return super().eventFilter(watched, event)

    def _show_spec_hint(self, full_path: str) -> None:
        spec = get_param_spec(full_path)
        if spec is None:
            return
        self._active_spec_path = full_path
        self.lbl_default_hint.setText(self._format_inline_hint(spec))

    @staticmethod
    def _format_inline_hint(spec: ParamSpec) -> str:
        desc = spec.description()
        base = tr("options.default_hint_fmt", path=spec.full_path, default=spec.default)
        return f"{base}  ·  {desc}" if desc else base

    def _refresh_tooltips_and_hint(self) -> None:
        for widget, label, full_path in self._spec_bindings:
            spec = get_param_spec(full_path)
            if spec is None:
                continue
            tip = spec.format_tooltip()
            widget.setToolTip(tip)
            if label is not None:
                label.setToolTip(tip)
        if self._active_spec_path:
            self._show_spec_hint(self._active_spec_path)
        else:
            self.lbl_default_hint.setText(tr("options.default_hint_idle"))

    def retranslate_ui(self) -> None:
        self.tabs.setTabText(0, tr("options.tab.task_dft").replace("&", "&&"))
        self.tabs.setTabText(1, tr("options.tab.scf_grid").replace("&", "&&"))
        self.tabs.setTabText(2, tr("options.tab.motion").replace("&", "&&"))
        self.tabs.setTabText(3, tr("options.tab.kinds").replace("&", "&&"))

        for key, lbl in self._tr_labels:
            lbl.setText(tr(key))

        self.chk_uks.setText(tr("options.chk.uks"))
        self.chk_smear.setText(tr("options.chk.smear"))
        self.chk_keep_angles.setText(tr("options.chk.keep_angles"))
        self.chk_keep_sym.setText(tr("options.chk.keep_sym"))
        self.btn_fix_from_sel.setText(tr("options.btn.fix_selection"))
        self.btn_unfix_from_sel.setText(tr("options.btn.unfix_selection"))
        self.btn_clear_fix.setText(tr("options.btn.clear"))

        self.cb_kpoints.blockSignals(True)
        try:
            self.cb_kpoints.setItemText(0, tr("options.kpoint.gamma_only"))
        finally:
            self.cb_kpoints.blockSignals(False)

        self.cb_solver.blockSignals(True)
        try:
            self.cb_solver.setItemText(0, tr("options.solver.ot"))
            self.cb_solver.setItemText(1, tr("options.solver.diag"))
        finally:
            self.cb_solver.blockSignals(False)

        self.kinds_table.setHorizontalHeaderLabels([
            tr("options.kinds.col.species"),
            tr("options.kinds.col.basis"),
            tr("options.kinds.col.potential"),
            tr("options.kinds.col.mag"),
        ])
        self._refresh_fixed_label()
        self._refresh_tooltips_and_hint()

    def _refresh_fixed_label(self) -> None:
        st = self.controller.state
        fixed_str = format_fixed_atoms_list(st.structure.fixed_indices)
        if fixed_str:
            self.lbl_fixed_list.setText(
                tr("options.fixed.list", fixed_str=fixed_str, count=len(st.structure.fixed_indices))
            )
        else:
            self.lbl_fixed_list.setText(tr("options.fixed.none"))

    # ------------------------------------------------------------------
    # Tab 1: Task & DFT (3-column horizontal layout)
    # ------------------------------------------------------------------
    def _build_task_dft_tab(self) -> QWidget:
        page = QWidget()
        page.setObjectName("panelSurface")
        row = QHBoxLayout(page)
        row.setContentsMargins(10, 6, 10, 6)
        row.setSpacing(10)

        # Column 1: General Task
        col1 = QVBoxLayout()
        col1.setSpacing(6)
        col1.addWidget(self._section_heading("options.sec.task", page))
        f_task = _make_form()

        self.ed_project = QLineEdit(page)
        self.ed_project.setPlaceholderText("PROJECT")
        self.ed_project.editingFinished.connect(self._apply_task_dft)

        self.cb_run_type = QComboBox(page)
        self.cb_run_type.addItems(_RUN_TYPES)
        self.cb_run_type.currentTextChanged.connect(lambda _: self._apply_task_dft())

        self.cb_print_level = QComboBox(page)
        self.cb_print_level.addItems(_PRINT_LEVELS)
        self.cb_print_level.currentTextChanged.connect(lambda _: self._apply_task_dft())

        self.cb_stress = QComboBox(page)
        self.cb_stress.addItems(_STRESS_MODES)
        self.cb_stress.currentTextChanged.connect(lambda _: self._apply_task_dft())

        self._add_form_row(f_task, "options.lbl.project", self.ed_project, page, spec_path="GLOBAL.PROJECT")
        self._add_form_row(f_task, "options.lbl.run_type", self.cb_run_type, page, spec_path="GLOBAL.RUN_TYPE")
        self._add_form_row(f_task, "options.lbl.print_level", self.cb_print_level, page, spec_path="GLOBAL.PRINT_LEVEL")
        self._add_form_row(f_task, "options.lbl.stress", self.cb_stress, page, spec_path="FORCE_EVAL.STRESS_TENSOR")
        col1.addLayout(f_task)
        col1.addStretch(1)

        # Column 2: Functional, Dispersion & Poisson
        col2 = QVBoxLayout()
        col2.setSpacing(6)
        col2.addWidget(self._section_heading("options.sec.xc", page))
        f_xc = _make_form()

        self.cb_xc = QComboBox(page)
        self.cb_xc.addItems(_FUNCTIONALS)
        self.cb_xc.currentTextChanged.connect(lambda _: self._apply_xc_vdw())

        self.cb_vdw = QComboBox(page)
        self.cb_vdw.addItems(_DISPERSIONS)
        self.cb_vdw.currentTextChanged.connect(lambda _: self._apply_xc_vdw())

        self.cb_poisson_solver = QComboBox(page)
        self.cb_poisson_solver.addItems(_POISSON_SOLVERS)
        self.cb_poisson_solver.currentTextChanged.connect(lambda _: self._apply_poisson())

        self.cb_poisson_periodic = QComboBox(page)
        self.cb_poisson_periodic.addItems(_POISSON_PERIODIC)
        self.cb_poisson_periodic.currentTextChanged.connect(lambda _: self._apply_poisson())

        self._add_form_row(
            f_xc, "options.lbl.xc", self.cb_xc, page, spec_path="FORCE_EVAL.DFT.XC.XC_FUNCTIONAL.@PARAM"
        )
        self._add_form_row(
            f_xc,
            "options.lbl.vdw",
            self.cb_vdw,
            page,
            spec_path="FORCE_EVAL.DFT.XC.VDW_POTENTIAL.PAIR_POTENTIAL.TYPE",
        )
        self._add_form_row(
            f_xc, "options.lbl.poisson_solver", self.cb_poisson_solver, page, spec_path="FORCE_EVAL.DFT.POISSON.POISSON_SOLVER"
        )
        self._add_form_row(
            f_xc, "options.lbl.poisson_periodic", self.cb_poisson_periodic, page, spec_path="FORCE_EVAL.DFT.POISSON.PERIODIC"
        )
        col2.addLayout(f_xc)
        col2.addStretch(1)

        # Column 3: Quickstep & Electronic State
        col3 = QVBoxLayout()
        col3.setSpacing(6)
        col3.addWidget(self._section_heading("options.sec.spin", page))
        f_spin = _make_form()

        self.cb_qs_method = QComboBox(page)
        self.cb_qs_method.addItems(_QS_METHODS)
        self.cb_qs_method.currentTextChanged.connect(lambda _: self._apply_task_dft())

        self.sp_charge = QSpinBox(page)
        self.sp_charge.setRange(-30, 30)
        self.sp_charge.valueChanged.connect(lambda _: self._apply_task_dft())

        self.sp_mult = QSpinBox(page)
        self.sp_mult.setRange(1, 21)
        self.sp_mult.valueChanged.connect(lambda _: self._apply_task_dft())

        self.chk_uks = QCheckBox(page)
        self.chk_uks.toggled.connect(lambda _: self._apply_task_dft())
        self._bind_param_spec(self.chk_uks, None, "FORCE_EVAL.DFT.UKS")

        self._add_form_row(f_spin, "options.lbl.qs_method", self.cb_qs_method, page, spec_path="FORCE_EVAL.DFT.QS.METHOD")
        self._add_form_row(f_spin, "options.lbl.charge", self.sp_charge, page, spec_path="FORCE_EVAL.DFT.CHARGE")
        self._add_form_row(f_spin, "options.lbl.mult", self.sp_mult, page, spec_path="FORCE_EVAL.DFT.MULTIPLICITY")
        f_spin.addRow(self.chk_uks)
        col3.addLayout(f_spin)
        col3.addStretch(1)

        row.addLayout(col1, 1)
        row.addWidget(_v_divider(page))
        row.addLayout(col2, 1)
        row.addWidget(_v_divider(page))
        row.addLayout(col3, 1)
        return page

    # ------------------------------------------------------------------
    # Tab 2: Grid, SCF & k-Points (3-column horizontal layout)
    # ------------------------------------------------------------------
    def _build_scf_grid_tab(self) -> QWidget:
        page = QWidget()
        page.setObjectName("panelSurface")
        row = QHBoxLayout(page)
        row.setContentsMargins(10, 6, 10, 6)
        row.setSpacing(10)

        # Column 1: MGRID & KPOINTS
        col1 = QVBoxLayout()
        col1.setSpacing(6)
        col1.addWidget(self._section_heading("options.sec.grid", page))
        f_grid = _make_form()

        self.sp_cutoff = QSpinBox(page)
        self.sp_cutoff.setRange(50, 2500)
        self.sp_cutoff.setSingleStep(50)
        self.sp_cutoff.setSuffix(" Ry")
        self.sp_cutoff.valueChanged.connect(lambda _: self._apply_grid_scf())

        self.sp_rel_cutoff = QSpinBox(page)
        self.sp_rel_cutoff.setRange(10, 400)
        self.sp_rel_cutoff.setSingleStep(10)
        self.sp_rel_cutoff.setSuffix(" Ry")
        self.sp_rel_cutoff.valueChanged.connect(lambda _: self._apply_grid_scf())

        self.sp_ngrids = QSpinBox(page)
        self.sp_ngrids.setRange(1, 10)
        self.sp_ngrids.setValue(4)
        self.sp_ngrids.valueChanged.connect(lambda _: self._apply_grid_scf())

        eps_def_opts = _enum_options("FORCE_EVAL.DFT.QS.EPS_DEFAULT", ("1.0E-8", "1.0E-10", "1.0E-12", "1.0E-14"))
        self.cb_eps_default = _make_sci_combo(page, eps_def_opts, "1.0E-10")
        self.cb_eps_default.activated.connect(lambda _: self._apply_grid_scf())
        if self.cb_eps_default.lineEdit() is not None:
            self.cb_eps_default.lineEdit().editingFinished.connect(self._apply_grid_scf)

        self.cb_kpoints = QComboBox(page)
        self.cb_kpoints.addItems(["Gamma-only (None)", "MONKHORST-PACK", "GAMMA", "MACDONALD"])
        self.cb_kpoints.currentIndexChanged.connect(lambda _: self._apply_kpoints())

        kp_row = QHBoxLayout()
        kp_row.setSpacing(4)
        self.sp_kx = QSpinBox(page)
        self.sp_ky = QSpinBox(page)
        self.sp_kz = QSpinBox(page)
        for sp in (self.sp_kx, self.sp_ky, self.sp_kz):
            sp.setRange(1, 32)
            sp.setValue(1)
            if sp.lineEdit() is not None:
                sp.lineEdit().setTextMargins(9, 0, 0, 0)
            sp.valueChanged.connect(lambda _: self._apply_kpoints())
            kp_row.addWidget(sp)

        self._add_form_row(f_grid, "options.lbl.cutoff", self.sp_cutoff, page, spec_path="FORCE_EVAL.DFT.MGRID.CUTOFF")
        self._add_form_row(f_grid, "options.lbl.rel_cutoff", self.sp_rel_cutoff, page, spec_path="FORCE_EVAL.DFT.MGRID.REL_CUTOFF")
        self._add_form_row(f_grid, "options.lbl.ngrids", self.sp_ngrids, page, spec_path="FORCE_EVAL.DFT.MGRID.NGRIDS")
        self._add_form_row(f_grid, "options.lbl.eps_default", self.cb_eps_default, page, spec_path="FORCE_EVAL.DFT.QS.EPS_DEFAULT")
        self._add_form_row(f_grid, "options.lbl.kpoint_scheme", self.cb_kpoints, page, spec_path="FORCE_EVAL.DFT.KPOINTS.SCHEME")
        self._add_form_row(f_grid, "options.lbl.kpoint_mesh", kp_row, page)
        col1.addLayout(f_grid)
        col1.addStretch(1)

        # Column 2: SCF Core
        col2 = QVBoxLayout()
        col2.setSpacing(6)
        col2.addWidget(self._section_heading("options.sec.scf", page))
        f_scf = _make_form()

        self.cb_solver = QComboBox(page)
        self.cb_solver.addItems(["OT (Orbital Transform)", "Diagonalization (DIIS / Smear)"])
        self.cb_solver.currentIndexChanged.connect(self._on_solver_mode_changed)

        eps_scf_opts = _enum_options("FORCE_EVAL.DFT.SCF.EPS_SCF", ("1.0E-5", "1.0E-6", "1.0E-7", "1.0E-8"))
        self.cb_eps_scf = _make_sci_combo(page, eps_scf_opts, "1.0E-5")
        self.cb_eps_scf.activated.connect(lambda _: self._apply_grid_scf())
        if self.cb_eps_scf.lineEdit() is not None:
            self.cb_eps_scf.lineEdit().editingFinished.connect(self._apply_grid_scf)

        self.sp_max_scf = QSpinBox(page)
        self.sp_max_scf.setRange(1, 2000)
        self.sp_max_scf.valueChanged.connect(lambda _: self._apply_grid_scf())

        self.cb_scf_guess = QComboBox(page)
        self.cb_scf_guess.addItems(_SCF_GUESSES)
        self.cb_scf_guess.currentTextChanged.connect(lambda _: self._apply_grid_scf())

        self._add_form_row(f_scf, "options.lbl.solver_mode", self.cb_solver, page)
        self._add_form_row(f_scf, "options.lbl.eps_scf", self.cb_eps_scf, page, spec_path="FORCE_EVAL.DFT.SCF.EPS_SCF")
        self._add_form_row(f_scf, "options.lbl.max_scf", self.sp_max_scf, page, spec_path="FORCE_EVAL.DFT.SCF.MAX_SCF")
        self._add_form_row(f_scf, "options.lbl.scf_guess", self.cb_scf_guess, page, spec_path="FORCE_EVAL.DFT.SCF.SCF_GUESS")
        col2.addLayout(f_scf)
        col2.addStretch(1)

        # Column 3: Solver-specific options (OT vs Diagonalization)
        col3 = QVBoxLayout()
        col3.setSpacing(6)
        col3.addWidget(self._section_heading("options.sec.solver", page))

        self.g_ot = QWidget(page)
        f_ot = _make_form()
        self.g_ot.setLayout(f_ot)
        self.cb_ot_min = QComboBox(self.g_ot)
        self.cb_ot_min.addItems(_OT_MINIMIZERS)
        self.cb_ot_min.currentTextChanged.connect(lambda _: self._apply_grid_scf())
        self.cb_ot_precond = QComboBox(self.g_ot)
        self.cb_ot_precond.addItems(_OT_PRECONDS)
        self.cb_ot_precond.currentTextChanged.connect(lambda _: self._apply_grid_scf())
        self.cb_ot_linesearch = QComboBox(self.g_ot)
        self.cb_ot_linesearch.addItems(_OT_LINESEARCH)
        self.cb_ot_linesearch.currentTextChanged.connect(lambda _: self._apply_grid_scf())
        self.sp_outer_scf = QSpinBox(self.g_ot)
        self.sp_outer_scf.setRange(0, 500)
        self.sp_outer_scf.valueChanged.connect(lambda _: self._apply_grid_scf())
        self._add_form_row(f_ot, "options.lbl.ot_min", self.cb_ot_min, self.g_ot, spec_path="FORCE_EVAL.DFT.SCF.OT.MINIMIZER")
        self._add_form_row(
            f_ot, "options.lbl.ot_precond", self.cb_ot_precond, self.g_ot, spec_path="FORCE_EVAL.DFT.SCF.OT.PRECONDITIONER"
        )
        self._add_form_row(
            f_ot, "options.lbl.ot_linesearch", self.cb_ot_linesearch, self.g_ot, spec_path="FORCE_EVAL.DFT.SCF.OT.LINESEARCH"
        )
        self._add_form_row(
            f_ot, "options.lbl.outer_scf", self.sp_outer_scf, self.g_ot, spec_path="FORCE_EVAL.DFT.SCF.OUTER_SCF.MAX_SCF"
        )
        col3.addWidget(self.g_ot)

        self.g_diag = QWidget(page)
        f_diag = _make_form()
        self.g_diag.setLayout(f_diag)
        self.cb_diag_algo = QComboBox(self.g_diag)
        self.cb_diag_algo.addItems(_DIAG_ALGOS)
        self.cb_diag_algo.currentTextChanged.connect(lambda _: self._apply_grid_scf())
        self.sp_added_mos = QSpinBox(self.g_diag)
        self.sp_added_mos.setRange(0, 2000)
        self.sp_added_mos.valueChanged.connect(lambda _: self._apply_grid_scf())
        self.chk_smear = QCheckBox(self.g_diag)
        self.chk_smear.toggled.connect(lambda _: self._apply_grid_scf())
        self._bind_param_spec(self.chk_smear, None, "FORCE_EVAL.DFT.SCF.SMEAR.METHOD")
        self.cb_smear_method = QComboBox(self.g_diag)
        self.cb_smear_method.addItems(_SMEAR_METHODS)
        self.cb_smear_method.currentTextChanged.connect(lambda _: self._apply_grid_scf())
        self.sp_smear_temp = QDoubleSpinBox(self.g_diag)
        self.sp_smear_temp.setRange(10.0, 5000.0)
        self.sp_smear_temp.setValue(300.0)
        self.sp_smear_temp.setSuffix(" K")
        self.sp_smear_temp.valueChanged.connect(lambda _: self._apply_grid_scf())
        self.cb_mixing = QComboBox(self.g_diag)
        self.cb_mixing.addItems(_MIXING_METHODS)
        self.cb_mixing.currentTextChanged.connect(lambda _: self._apply_grid_scf())
        self.sp_mixing_alpha = QDoubleSpinBox(self.g_diag)
        self.sp_mixing_alpha.setRange(0.01, 1.0)
        self.sp_mixing_alpha.setSingleStep(0.05)
        self.sp_mixing_alpha.setDecimals(2)
        self.sp_mixing_alpha.setValue(0.40)
        self.sp_mixing_alpha.valueChanged.connect(lambda _: self._apply_grid_scf())

        self._add_form_row(
            f_diag, "options.lbl.diag_algo", self.cb_diag_algo, self.g_diag, spec_path="FORCE_EVAL.DFT.SCF.DIAGONALIZATION.ALGORITHM"
        )
        self._add_form_row(
            f_diag, "options.lbl.added_mos", self.sp_added_mos, self.g_diag, spec_path="FORCE_EVAL.DFT.SCF.ADDED_MOS"
        )
        f_diag.addRow(self.chk_smear)
        self._add_form_row(
            f_diag, "options.lbl.smear_method", self.cb_smear_method, self.g_diag, spec_path="FORCE_EVAL.DFT.SCF.SMEAR.METHOD"
        )
        self._add_form_row(
            f_diag,
            "options.lbl.smear_temp",
            self.sp_smear_temp,
            self.g_diag,
            spec_path="FORCE_EVAL.DFT.SCF.SMEAR.ELECTRONIC_TEMPERATURE",
        )
        self._add_form_row(
            f_diag, "options.lbl.mixing", self.cb_mixing, self.g_diag, spec_path="FORCE_EVAL.DFT.SCF.MIXING.METHOD"
        )
        self._add_form_row(
            f_diag, "options.lbl.mixing_alpha", self.sp_mixing_alpha, self.g_diag, spec_path="FORCE_EVAL.DFT.SCF.MIXING.ALPHA"
        )
        col3.addWidget(self.g_diag)
        col3.addStretch(1)

        row.addLayout(col1, 1)
        row.addWidget(_v_divider(page))
        row.addLayout(col2, 1)
        row.addWidget(_v_divider(page))
        row.addLayout(col3, 1)
        return page

    # ------------------------------------------------------------------
    # Tab 3: Motion & Fixed Atoms (3-column horizontal layout)
    # ------------------------------------------------------------------
    def _build_motion_tab(self) -> QWidget:
        page = QWidget()
        page.setObjectName("panelSurface")
        row = QHBoxLayout(page)
        row.setContentsMargins(10, 6, 10, 6)
        row.setSpacing(10)

        # Column 1: GEO_OPT / CELL_OPT
        col1 = QVBoxLayout()
        col1.setSpacing(6)
        col1.addWidget(self._section_heading("options.sec.opt", page))
        f_opt = _make_form()

        self.cb_optimizer = QComboBox(page)
        self.cb_optimizer.addItems(_OPTIMIZERS)
        self.cb_optimizer.currentTextChanged.connect(lambda _: self._apply_motion())

        self.cb_cell_opt_type = QComboBox(page)
        self.cb_cell_opt_type.addItems(_CELL_OPT_TYPES)
        self.cb_cell_opt_type.currentTextChanged.connect(lambda _: self._apply_motion())

        self.sp_opt_iter = QSpinBox(page)
        self.sp_opt_iter.setRange(1, 10000)
        self.sp_opt_iter.setSingleStep(50)
        self.sp_opt_iter.setValue(200)
        self.sp_opt_iter.valueChanged.connect(lambda _: self._apply_motion())

        max_f_opts = _enum_options("MOTION.GEO_OPT.MAX_FORCE", ("1.0E-3", "4.5E-4", "3.0E-4", "1.0E-4", "5.0E-5"))
        self.cb_max_force = _make_sci_combo(page, max_f_opts, "4.5E-4")
        self.cb_max_force.activated.connect(lambda _: self._apply_motion())
        if self.cb_max_force.lineEdit() is not None:
            self.cb_max_force.lineEdit().editingFinished.connect(self._apply_motion)

        self.chk_keep_angles = QCheckBox(page)
        self.chk_keep_angles.toggled.connect(lambda _: self._apply_motion())
        self._bind_param_spec(self.chk_keep_angles, None, "MOTION.CELL_OPT.KEEP_ANGLES")

        self.chk_keep_sym = QCheckBox(page)
        self.chk_keep_sym.toggled.connect(lambda _: self._apply_motion())
        self._bind_param_spec(self.chk_keep_sym, None, "MOTION.CELL_OPT.KEEP_SYMMETRY")

        self._add_form_row(f_opt, "options.lbl.optimizer", self.cb_optimizer, page, spec_path="MOTION.GEO_OPT.OPTIMIZER")
        self._add_form_row(f_opt, "options.lbl.cell_opt_type", self.cb_cell_opt_type, page, spec_path="MOTION.CELL_OPT.TYPE")
        self._add_form_row(f_opt, "options.lbl.max_iter", self.sp_opt_iter, page, spec_path="MOTION.GEO_OPT.MAX_ITER")
        self._add_form_row(f_opt, "options.lbl.max_force", self.cb_max_force, page, spec_path="MOTION.GEO_OPT.MAX_FORCE")
        f_opt.addRow(self.chk_keep_angles)
        f_opt.addRow(self.chk_keep_sym)
        col1.addLayout(f_opt)
        col1.addStretch(1)

        # Column 2: MD & Thermostat
        col2 = QVBoxLayout()
        col2.setSpacing(6)
        col2.addWidget(self._section_heading("options.sec.md", page))
        f_md = _make_form()
        self.cb_ensemble = QComboBox(page)
        self.cb_ensemble.addItems(_MD_ENSEMBLES)
        self.cb_ensemble.currentTextChanged.connect(lambda _: self._apply_md())

        self.sp_md_steps = QSpinBox(page)
        self.sp_md_steps.setRange(1, 10000000)
        self.sp_md_steps.setSingleStep(100)
        self.sp_md_steps.setValue(1000)
        self.sp_md_steps.valueChanged.connect(lambda _: self._apply_md())

        self.sp_md_dt = QDoubleSpinBox(page)
        self.sp_md_dt.setRange(0.05, 10.0)
        self.sp_md_dt.setSingleStep(0.1)
        self.sp_md_dt.setDecimals(2)
        self.sp_md_dt.setValue(0.5)
        self.sp_md_dt.setSuffix(" fs")
        self.sp_md_dt.valueChanged.connect(lambda _: self._apply_md())

        self.sp_md_temp = QDoubleSpinBox(page)
        self.sp_md_temp.setRange(1.0, 10000.0)
        self.sp_md_temp.setSingleStep(10.0)
        self.sp_md_temp.setDecimals(1)
        self.sp_md_temp.setValue(300.0)
        self.sp_md_temp.setSuffix(" K")
        self.sp_md_temp.valueChanged.connect(lambda _: self._apply_md())

        self.cb_thermostat = QComboBox(page)
        self.cb_thermostat.addItems(_THERMOSTATS)
        self.cb_thermostat.currentTextChanged.connect(lambda _: self._apply_md())

        self._add_form_row(f_md, "options.lbl.ensemble", self.cb_ensemble, page, spec_path="MOTION.MD.ENSEMBLE")
        self._add_form_row(f_md, "options.lbl.md_steps", self.sp_md_steps, page, spec_path="MOTION.MD.STEPS")
        self._add_form_row(f_md, "options.lbl.md_dt", self.sp_md_dt, page, spec_path="MOTION.MD.TIMESTEP")
        self._add_form_row(f_md, "options.lbl.md_temp", self.sp_md_temp, page, spec_path="MOTION.MD.TEMPERATURE")
        self._add_form_row(f_md, "options.lbl.thermostat", self.cb_thermostat, page, spec_path="MOTION.MD.THERMOSTAT.TYPE")
        col2.addLayout(f_md)
        col2.addStretch(1)

        # Column 3: Fixed Atoms
        col3 = QVBoxLayout()
        col3.setSpacing(8)
        col3.addWidget(self._section_heading("options.sec.fixed", page))
        self.lbl_fixed_list = QLabel(page)
        self.lbl_fixed_list.setObjectName("muted")
        self.lbl_fixed_list.setWordWrap(True)
        col3.addWidget(self.lbl_fixed_list)

        fix_row = QHBoxLayout()
        fix_row.setSpacing(6)
        self.cb_fix_comp = QComboBox(page)
        self.cb_fix_comp.addItems(_FIX_COMPONENTS)
        self._bind_param_spec(self.cb_fix_comp, None, "MOTION.CONSTRAINT.FIXED_ATOMS.COMPONENTS_TO_FIX")
        self.btn_fix_from_sel = QPushButton(page)
        self.btn_fix_from_sel.setProperty("accent", True)
        self.btn_fix_from_sel.clicked.connect(self._on_fix_from_selection)
        self.btn_unfix_from_sel = QPushButton(page)
        self.btn_unfix_from_sel.clicked.connect(self._on_unfix_from_selection)
        self.btn_clear_fix = QPushButton(page)
        self.btn_clear_fix.clicked.connect(
            lambda: self.controller.set_fixed_atoms([], source=SyncSource.FORM)
        )
        lbl_axes = QLabel(page)
        self._tr_labels.append(("options.lbl.axes", lbl_axes))
        fix_row.addWidget(lbl_axes)
        fix_row.addWidget(self.cb_fix_comp)
        fix_row.addWidget(self.btn_fix_from_sel, 1)
        fix_row.addWidget(self.btn_unfix_from_sel)
        fix_row.addWidget(self.btn_clear_fix)
        col3.addLayout(fix_row)
        col3.addStretch(1)

        row.addLayout(col1, 1)
        row.addWidget(_v_divider(page))
        row.addLayout(col2, 1)
        row.addWidget(_v_divider(page))
        row.addLayout(col3, 1)
        return page

    # ------------------------------------------------------------------
    # Tab 4: Kinds (Selectable library files left + selectable per-species table right)
    # ------------------------------------------------------------------
    def _build_kinds_tab(self) -> QWidget:
        page = QWidget()
        page.setObjectName("panelSurface")
        row = QHBoxLayout(page)
        row.setContentsMargins(16, 10, 16, 10)
        row.setSpacing(16)

        left_col = QVBoxLayout()
        left_col.setSpacing(6)
        left_col.addWidget(self._section_heading("options.sec.kinds", page))
        files_form = _make_form()

        self.cb_basis_file = QComboBox(page)
        self.cb_basis_file.addItems(list(BASIS_SET_FILE_OPTIONS))
        self.cb_basis_file.currentTextChanged.connect(lambda _: self._apply_kind_files())

        self.cb_pot_file = QComboBox(page)
        self.cb_pot_file.addItems(list(POTENTIAL_FILE_OPTIONS))
        self.cb_pot_file.currentTextChanged.connect(lambda _: self._apply_kind_files())

        self._add_form_row(
            files_form, "options.lbl.basis_file", self.cb_basis_file, page, spec_path="FORCE_EVAL.DFT.BASIS_SET_FILE_NAME"
        )
        self._add_form_row(
            files_form, "options.lbl.pot_file", self.cb_pot_file, page, spec_path="FORCE_EVAL.DFT.POTENTIAL_FILE_NAME"
        )
        left_col.addLayout(files_form)

        hint = QLabel(page)
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        self._tr_labels.append(("options.kinds.hint", hint))
        left_col.addWidget(hint)
        left_col.addStretch(1)

        right_col = QVBoxLayout()
        right_col.setSpacing(4)
        self.kinds_table = QTableWidget(0, 4, page)
        self.kinds_table.setAlternatingRowColors(True)
        self.kinds_table.verticalHeader().setVisible(False)
        self.kinds_table.verticalHeader().setDefaultSectionSize(36)
        hdr = self.kinds_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        right_col.addWidget(self.kinds_table, 1)

        row.addLayout(left_col, 1)
        row.addWidget(_v_divider(page))
        row.addLayout(right_col, 2)
        return page

    # ------------------------------------------------------------------
    # Sync Controller State -> Form Controls
    # ------------------------------------------------------------------
    def sync_from_state(self) -> None:
        self._loading = True
        try:
            st = self.controller.state
            doc = st.document
            gp = self.controller.get_parameter

            self.ed_project.setText(gp("GLOBAL.PROJECT") or gp("GLOBAL.PROJECT_NAME") or "")
            rt = (gp("GLOBAL.RUN_TYPE") or "ENERGY_FORCE").strip().upper()
            _set_combo_value(self.cb_run_type, rt)

            pl = (gp("GLOBAL.PRINT_LEVEL") or "MEDIUM").strip().upper()
            _set_combo_value(self.cb_print_level, pl if pl in _PRINT_LEVELS else "MEDIUM")

            stress = (gp("FORCE_EVAL.STRESS_TENSOR") or "NONE").strip().upper()
            _set_combo_value(self.cb_stress, stress if stress in _STRESS_MODES else "NONE")

            xc_name = _detect_xc_functional(doc)
            _set_combo_value(self.cb_xc, xc_name)
            _set_combo_value(self.cb_vdw, _detect_dispersion(doc))

            psolver = (gp("FORCE_EVAL.DFT.POISSON.POISSON_SOLVER") or "PERIODIC").strip().upper()
            _set_combo_value(self.cb_poisson_solver, psolver if psolver in _POISSON_SOLVERS else "PERIODIC")
            pperiodic = (gp("FORCE_EVAL.DFT.POISSON.PERIODIC") or "XYZ").strip().upper()
            _set_combo_value(self.cb_poisson_periodic, pperiodic if pperiodic in _POISSON_PERIODIC else "XYZ")

            qs_method = (gp("FORCE_EVAL.DFT.QS.METHOD") or "GPW").strip().upper()
            _set_combo_value(self.cb_qs_method, qs_method if qs_method in _QS_METHODS else "GPW")
            self.sp_charge.setValue(_safe_int(gp("FORCE_EVAL.DFT.CHARGE"), 0))
            self.sp_mult.setValue(max(1, _safe_int(gp("FORCE_EVAL.DFT.MULTIPLICITY"), 1)))
            self.chk_uks.setChecked(
                _is_truthy(gp("FORCE_EVAL.DFT.UKS")) or _is_truthy(gp("FORCE_EVAL.DFT.LSD"))
            )

            self.sp_cutoff.setValue(_safe_int(gp("FORCE_EVAL.DFT.MGRID.CUTOFF"), 280))
            self.sp_rel_cutoff.setValue(_safe_int(gp("FORCE_EVAL.DFT.MGRID.REL_CUTOFF"), 40))
            self.sp_ngrids.setValue(_safe_int(gp("FORCE_EVAL.DFT.MGRID.NGRIDS"), 4))
            _set_combo_value(self.cb_eps_default, gp("FORCE_EVAL.DFT.QS.EPS_DEFAULT") or "1.0E-10")

            is_diag = st.detection is not None and st.detection.solver == "diis"
            self.cb_solver.setCurrentIndex(1 if is_diag else 0)
            self.g_ot.setVisible(not is_diag)
            self.g_diag.setVisible(is_diag)

            _set_combo_value(self.cb_eps_scf, gp("FORCE_EVAL.DFT.SCF.EPS_SCF") or "1.0E-5")
            self.sp_max_scf.setValue(_safe_int(gp("FORCE_EVAL.DFT.SCF.MAX_SCF"), 50))
            guess = (gp("FORCE_EVAL.DFT.SCF.SCF_GUESS") or "ATOMIC").strip().upper()
            _set_combo_value(self.cb_scf_guess, guess if guess in _SCF_GUESSES else "ATOMIC")

            ot_min = (gp("FORCE_EVAL.DFT.SCF.OT.MINIMIZER") or "CG").strip().upper()
            _set_combo_value(self.cb_ot_min, ot_min if ot_min in _OT_MINIMIZERS else "CG")
            ot_pre = (gp("FORCE_EVAL.DFT.SCF.OT.PRECONDITIONER") or "FULL_KINETIC").strip().upper()
            _set_combo_value(self.cb_ot_precond, ot_pre if ot_pre in _OT_PRECONDS else "FULL_KINETIC")
            ot_ls = (gp("FORCE_EVAL.DFT.SCF.OT.LINESEARCH") or "2PNT").strip().upper()
            _set_combo_value(self.cb_ot_linesearch, ot_ls if ot_ls in _OT_LINESEARCH else "2PNT")
            outer_sec = self.controller.find_section("FORCE_EVAL.DFT.SCF.OUTER_SCF")
            self.sp_outer_scf.setValue(
                _safe_int(gp("FORCE_EVAL.DFT.SCF.OUTER_SCF.MAX_SCF"), 50 if outer_sec is not None else 0)
            )

            diag_algo = (gp("FORCE_EVAL.DFT.SCF.DIAGONALIZATION.ALGORITHM") or "STANDARD").strip().upper()
            _set_combo_value(self.cb_diag_algo, diag_algo if diag_algo in _DIAG_ALGOS else "STANDARD")
            self.sp_added_mos.setValue(_safe_int(gp("FORCE_EVAL.DFT.SCF.ADDED_MOS"), 0))
            smear_sec = self.controller.find_section("FORCE_EVAL.DFT.SCF.SMEAR")
            smear_on = smear_sec is not None and (smear_sec.param or "").upper() != "OFF"
            self.chk_smear.setChecked(smear_on)
            smear_m = (gp("FORCE_EVAL.DFT.SCF.SMEAR.METHOD") or "FERMI_DIRAC").strip().upper()
            _set_combo_value(self.cb_smear_method, smear_m if smear_m in _SMEAR_METHODS else "FERMI_DIRAC")
            self.cb_smear_method.setEnabled(smear_on)
            self.sp_smear_temp.setValue(_safe_float(gp("FORCE_EVAL.DFT.SCF.SMEAR.ELECTRONIC_TEMPERATURE"), 300.0))
            self.sp_smear_temp.setEnabled(smear_on)
            mix_m = (gp("FORCE_EVAL.DFT.SCF.MIXING.METHOD") or "DIRECT_P_MIXING").strip().upper()
            _set_combo_value(self.cb_mixing, mix_m if mix_m in _MIXING_METHODS else "DIRECT_P_MIXING")
            self.sp_mixing_alpha.setValue(_safe_float(gp("FORCE_EVAL.DFT.SCF.MIXING.ALPHA"), 0.4))

            kp_scheme = (gp("FORCE_EVAL.DFT.KPOINTS.SCHEME") or "").strip().upper()
            if not kp_scheme or kp_scheme.startswith("NONE"):
                self.cb_kpoints.setCurrentIndex(0)
                for sp in (self.sp_kx, self.sp_ky, self.sp_kz):
                    sp.setEnabled(False)
            else:
                parts = kp_scheme.split()
                scheme_idx = {"MONKHORST-PACK": 1, "GAMMA": 2, "MACDONALD": 3}.get(parts[0], 1)
                self.cb_kpoints.setCurrentIndex(scheme_idx)
                for sp in (self.sp_kx, self.sp_ky, self.sp_kz):
                    sp.setEnabled(True)
                if len(parts) >= 4:
                    self.sp_kx.setValue(_safe_int(parts[1], 1))
                    self.sp_ky.setValue(_safe_int(parts[2], 1))
                    self.sp_kz.setValue(_safe_int(parts[3], 1))

            opt_block = "CELL_OPT" if rt == "CELL_OPT" else "GEO_OPT"
            opt_name = (gp(f"MOTION.{opt_block}.OPTIMIZER") or "BFGS").strip().upper()
            _set_combo_value(self.cb_optimizer, opt_name if opt_name in _OPTIMIZERS else "BFGS")
            co_type = (gp("MOTION.CELL_OPT.TYPE") or "DIRECT_CELL_OPT").strip().upper()
            _set_combo_value(self.cb_cell_opt_type, co_type if co_type in _CELL_OPT_TYPES else "DIRECT_CELL_OPT")
            self.sp_opt_iter.setValue(_safe_int(gp(f"MOTION.{opt_block}.MAX_ITER"), 200))
            _set_combo_value(self.cb_max_force, gp(f"MOTION.{opt_block}.MAX_FORCE") or "4.5E-4")
            self.chk_keep_angles.setChecked(_is_truthy(gp("MOTION.CELL_OPT.KEEP_ANGLES")))
            self.chk_keep_sym.setChecked(_is_truthy(gp("MOTION.CELL_OPT.KEEP_SYMMETRY")))

            ens = (gp("MOTION.MD.ENSEMBLE") or "NVE").strip().upper()
            _set_combo_value(self.cb_ensemble, ens if ens in _MD_ENSEMBLES else "NVE")
            self.sp_md_steps.setValue(_safe_int(gp("MOTION.MD.STEPS"), 1000))
            self.sp_md_dt.setValue(_safe_float(gp("MOTION.MD.TIMESTEP"), 0.5))
            self.sp_md_temp.setValue(_safe_float(gp("MOTION.MD.TEMPERATURE"), 300.0))
            th_type = (gp("MOTION.MD.THERMOSTAT.TYPE") or "NOSE").strip().upper()
            _set_combo_value(self.cb_thermostat, th_type if th_type in _THERMOSTATS else "NOSE")
            self.cb_thermostat.setEnabled(ens not in ("NVE", "NPE_F", "NPE_I", "REFTRAJ"))

            self._refresh_fixed_label()
            comp = (gp("MOTION.CONSTRAINT.FIXED_ATOMS.COMPONENTS_TO_FIX") or "XYZ").strip().upper()
            _set_combo_value(self.cb_fix_comp, comp if comp in _FIX_COMPONENTS else "XYZ")

            _set_combo_value(self.cb_basis_file, gp("FORCE_EVAL.DFT.BASIS_SET_FILE_NAME") or "BASIS_MOLOPT")
            _set_combo_value(self.cb_pot_file, gp("FORCE_EVAL.DFT.POTENTIAL_FILE_NAME") or "GTH_POTENTIALS")
            self._populate_kinds_table(doc, xc_name)
        finally:
            self._loading = False

    def _populate_kinds_table(self, doc: Optional[Document], xc_name: str = "PBE") -> None:
        self.kinds_table.setRowCount(0)
        if doc is None:
            return
        fe = doc.find_section("FORCE_EVAL")
        subsys = fe.find_section("SUBSYS") if fe else None
        if subsys is None:
            return
        kinds = subsys.iter_sections("KIND")
        self.kinds_table.setRowCount(len(kinds))
        basis_spec = get_param_spec("FORCE_EVAL.SUBSYS.KIND.BASIS_SET")
        pot_spec = get_param_spec("FORCE_EVAL.SUBSYS.KIND.POTENTIAL")
        mag_spec = get_param_spec("FORCE_EVAL.SUBSYS.KIND.MAGNETIZATION")

        for r, ksec in enumerate(kinds):
            kname = (ksec.param or "").strip()
            basis = (ksec.get_value("BASIS_SET") or "").strip()
            pot = (ksec.get_value("POTENTIAL") or "").strip()
            mag_raw = (ksec.get_value("MAGNETIZATION") or "").strip()

            it_k = QTableWidgetItem(kname)
            it_k.setFlags(it_k.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.kinds_table.setItem(r, 0, it_k)

            cb_basis = QComboBox(self.kinds_table)
            cb_basis.setMinimumWidth(0)
            cb_basis.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            cb_basis.addItems(suggest_basis_sets(kname, basis))
            if basis:
                _set_combo_value(cb_basis, basis)
            if basis_spec is not None:
                cb_basis.setToolTip(basis_spec.format_tooltip())
            cb_basis.currentTextChanged.connect(
                lambda val, kn=kname: self._on_kind_field_changed(kn, "BASIS_SET", val)
            )
            self.kinds_table.setCellWidget(r, 1, cb_basis)

            cb_pot = QComboBox(self.kinds_table)
            cb_pot.setMinimumWidth(0)
            cb_pot.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            cb_pot.addItems(suggest_potentials(kname, xc_name, pot))
            if pot:
                _set_combo_value(cb_pot, pot)
            if pot_spec is not None:
                cb_pot.setToolTip(pot_spec.format_tooltip())
            cb_pot.currentTextChanged.connect(
                lambda val, kn=kname: self._on_kind_field_changed(kn, "POTENTIAL", val)
            )
            self.kinds_table.setCellWidget(r, 2, cb_pot)

            sp_mag = QDoubleSpinBox(self.kinds_table)
            sp_mag.setMinimumWidth(0)
            sp_mag.setRange(-10.0, 10.0)
            sp_mag.setSingleStep(0.5)
            sp_mag.setDecimals(2)
            sp_mag.setValue(_safe_float(mag_raw, 0.0))
            if sp_mag.lineEdit() is not None:
                sp_mag.lineEdit().setTextMargins(7, 0, 0, 0)
            if mag_spec is not None:
                sp_mag.setToolTip(mag_spec.format_tooltip())
            sp_mag.valueChanged.connect(
                lambda val, kn=kname: self._on_kind_mag_changed(kn, val)
            )
            self.kinds_table.setCellWidget(r, 3, sp_mag)

    # ------------------------------------------------------------------
    # Form Controls -> DocumentController
    # ------------------------------------------------------------------
    def _apply_task_dft(self) -> None:
        if self._loading:
            return
        rt = self.cb_run_type.currentText().strip().upper()
        sets: List[Tuple[str, str]] = [
            ("GLOBAL.RUN_TYPE", rt),
            ("GLOBAL.PRINT_LEVEL", self.cb_print_level.currentText().strip().upper()),
            ("FORCE_EVAL.DFT.QS.METHOD", self.cb_qs_method.currentText().strip().upper()),
            ("FORCE_EVAL.DFT.CHARGE", str(self.sp_charge.value())),
            ("FORCE_EVAL.DFT.MULTIPLICITY", str(self.sp_mult.value())),
        ]
        proj = self.ed_project.text().strip()
        if proj:
            sets.append(("GLOBAL.PROJECT", proj))
        deletes: List[str] = []
        if self.chk_uks.isChecked():
            sets.append(("FORCE_EVAL.DFT.UKS", "T"))
        else:
            deletes.append("FORCE_EVAL.DFT.UKS")

        stress = self.cb_stress.currentText().strip().upper()
        if rt == "CELL_OPT" and stress == "NONE":
            stress = "ANALYTICAL"
        if stress == "NONE":
            deletes.append("FORCE_EVAL.STRESS_TENSOR")
        else:
            sets.append(("FORCE_EVAL.STRESS_TENSOR", stress))

        self.controller.apply_batch_parameters(sets, deletes, description=f"Update Task ({rt})")

    def _apply_xc_vdw(self) -> None:
        if self._loading:
            return
        xc_choice = self.cb_xc.currentText().strip()
        vdw_choice = self.cb_vdw.currentText().strip()

        sets: List[Tuple[str, str]] = []
        deletes: List[str] = ["FORCE_EVAL.DFT.XC.XC_FUNCTIONAL"]

        if xc_choice == "revPBE":
            sets.append(("FORCE_EVAL.DFT.XC.XC_FUNCTIONAL.PBE.PARAMETRIZATION", "REVPBE"))
            ref_func = "revPBE"
        elif xc_choice == "PBEsol":
            sets.append(("FORCE_EVAL.DFT.XC.XC_FUNCTIONAL.PBE.PARAMETRIZATION", "PBESOL"))
            ref_func = "PBEsol"
        else:
            sets.append(("FORCE_EVAL.DFT.XC.XC_FUNCTIONAL.@PARAM", xc_choice.upper()))
            ref_func = xc_choice

        if vdw_choice == "None":
            deletes.append("FORCE_EVAL.DFT.XC.VDW_POTENTIAL")
        else:
            sets.extend([
                ("FORCE_EVAL.DFT.XC.VDW_POTENTIAL.POTENTIAL_TYPE", "PAIR_POTENTIAL"),
                ("FORCE_EVAL.DFT.XC.VDW_POTENTIAL.PAIR_POTENTIAL.TYPE", vdw_choice),
                ("FORCE_EVAL.DFT.XC.VDW_POTENTIAL.PAIR_POTENTIAL.REFERENCE_FUNCTIONAL", ref_func),
            ])
            if vdw_choice in ("DFTD3", "DFTD3(BJ)"):
                sets.append(("FORCE_EVAL.DFT.XC.VDW_POTENTIAL.PAIR_POTENTIAL.PARAMETER_FILE_NAME", "dftd3.dat"))

        self.controller.apply_batch_parameters(
            sets, deletes, description=f"Set XC={xc_choice}, vdW={vdw_choice}"
        )

    def _apply_poisson(self) -> None:
        if self._loading:
            return
        solver = self.cb_poisson_solver.currentText().strip().upper()
        periodic = self.cb_poisson_periodic.currentText().strip().upper()
        if solver == "PERIODIC" and periodic == "XYZ":
            # Only write explicitly if section already exists, otherwise keep minimal default
            if self.controller.find_section("FORCE_EVAL.DFT.POISSON") is None:
                return
        self.controller.apply_batch_parameters(
            [
                ("FORCE_EVAL.DFT.POISSON.POISSON_SOLVER", solver),
                ("FORCE_EVAL.DFT.POISSON.PERIODIC", periodic),
            ],
            (),
            description=f"Set Poisson ({solver}/{periodic})",
        )

    def _on_solver_mode_changed(self, idx: int) -> None:
        is_diag = idx == 1
        self.g_ot.setVisible(not is_diag)
        self.g_diag.setVisible(is_diag)
        if not self._loading:
            self._apply_grid_scf()

    def _apply_grid_scf(self) -> None:
        if self._loading:
            return
        is_diag = self.cb_solver.currentIndex() == 1
        eps_def = self.cb_eps_default.currentText().strip()
        eps_scf = self.cb_eps_scf.currentText().strip()

        sets: List[Tuple[str, str]] = [
            ("FORCE_EVAL.DFT.MGRID.CUTOFF", str(self.sp_cutoff.value())),
            ("FORCE_EVAL.DFT.MGRID.REL_CUTOFF", str(self.sp_rel_cutoff.value())),
            ("FORCE_EVAL.DFT.MGRID.NGRIDS", str(self.sp_ngrids.value())),
            ("FORCE_EVAL.DFT.SCF.MAX_SCF", str(self.sp_max_scf.value())),
            ("FORCE_EVAL.DFT.SCF.SCF_GUESS", self.cb_scf_guess.currentText()),
        ]
        if eps_def:
            sets.append(("FORCE_EVAL.DFT.QS.EPS_DEFAULT", eps_def))
        if eps_scf:
            sets.append(("FORCE_EVAL.DFT.SCF.EPS_SCF", eps_scf))

        deletes: List[str] = []
        if is_diag:
            deletes.extend(["FORCE_EVAL.DFT.SCF.OT", "FORCE_EVAL.DFT.SCF.OUTER_SCF"])
            sets.append(("FORCE_EVAL.DFT.SCF.DIAGONALIZATION.ALGORITHM", self.cb_diag_algo.currentText()))
            sets.append(("FORCE_EVAL.DFT.SCF.MIXING.METHOD", self.cb_mixing.currentText()))
            sets.append(("FORCE_EVAL.DFT.SCF.MIXING.ALPHA", f"{self.sp_mixing_alpha.value():.2f}"))
            if self.sp_added_mos.value() > 0:
                sets.append(("FORCE_EVAL.DFT.SCF.ADDED_MOS", str(self.sp_added_mos.value())))
            if self.chk_smear.isChecked():
                sets.extend([
                    ("FORCE_EVAL.DFT.SCF.SMEAR.@PARAM", "ON"),
                    ("FORCE_EVAL.DFT.SCF.SMEAR.METHOD", self.cb_smear_method.currentText()),
                    ("FORCE_EVAL.DFT.SCF.SMEAR.ELECTRONIC_TEMPERATURE", f"{self.sp_smear_temp.value():.1f}"),
                ])
            else:
                deletes.append("FORCE_EVAL.DFT.SCF.SMEAR")
        else:
            deletes.extend([
                "FORCE_EVAL.DFT.SCF.DIAGONALIZATION",
                "FORCE_EVAL.DFT.SCF.SMEAR",
                "FORCE_EVAL.DFT.SCF.MIXING",
                "FORCE_EVAL.DFT.SCF.ADDED_MOS",
            ])
            sets.extend([
                ("FORCE_EVAL.DFT.SCF.OT.MINIMIZER", self.cb_ot_min.currentText()),
                ("FORCE_EVAL.DFT.SCF.OT.PRECONDITIONER", self.cb_ot_precond.currentText()),
                ("FORCE_EVAL.DFT.SCF.OT.LINESEARCH", self.cb_ot_linesearch.currentText()),
            ])
            if self.sp_outer_scf.value() > 0:
                sets.extend([
                    ("FORCE_EVAL.DFT.SCF.OUTER_SCF.MAX_SCF", str(self.sp_outer_scf.value())),
                    ("FORCE_EVAL.DFT.SCF.OUTER_SCF.EPS_SCF", eps_scf or "1.0E-6"),
                ])
            else:
                deletes.append("FORCE_EVAL.DFT.SCF.OUTER_SCF")

        self.controller.apply_batch_parameters(sets, deletes, description="Update Grid & SCF")

    def _apply_kpoints(self) -> None:
        if self._loading:
            return
        idx = self.cb_kpoints.currentIndex()
        if idx == 0:
            self.controller.apply_batch_parameters(
                (), ("FORCE_EVAL.DFT.KPOINTS",), description="Disable k-Points (Gamma-only)"
            )
            return
        scheme = {1: "MONKHORST-PACK", 2: "GAMMA", 3: "MACDONALD"}.get(idx, "MONKHORST-PACK")
        val = f"{scheme} {self.sp_kx.value()} {self.sp_ky.value()} {self.sp_kz.value()}"
        self.controller.apply_batch_parameters(
            [("FORCE_EVAL.DFT.KPOINTS.SCHEME", val)],
            (),
            description=f"Set KPOINTS {val}",
        )

    def _apply_motion(self) -> None:
        if self._loading:
            return
        rt = self.cb_run_type.currentText().strip().upper()
        block = "CELL_OPT" if rt == "CELL_OPT" else "GEO_OPT"
        sets: List[Tuple[str, str]] = [
            (f"MOTION.{block}.OPTIMIZER", self.cb_optimizer.currentText()),
            (f"MOTION.{block}.MAX_ITER", str(self.sp_opt_iter.value())),
        ]
        max_f = self.cb_max_force.currentText().strip()
        if max_f:
            sets.append((f"MOTION.{block}.MAX_FORCE", max_f))
        if block == "CELL_OPT":
            sets.append(("MOTION.CELL_OPT.TYPE", self.cb_cell_opt_type.currentText()))
            sets.append(("MOTION.CELL_OPT.KEEP_ANGLES", "T" if self.chk_keep_angles.isChecked() else "F"))
            sets.append(("MOTION.CELL_OPT.KEEP_SYMMETRY", "T" if self.chk_keep_sym.isChecked() else "F"))
        self.controller.apply_batch_parameters(sets, (), description=f"Update {block}")

    def _apply_md(self) -> None:
        if self._loading:
            return
        ens = self.cb_ensemble.currentText()
        sets: List[Tuple[str, str]] = [
            ("MOTION.MD.ENSEMBLE", ens),
            ("MOTION.MD.STEPS", str(self.sp_md_steps.value())),
            ("MOTION.MD.TIMESTEP", f"{self.sp_md_dt.value():.2f}"),
            ("MOTION.MD.TEMPERATURE", f"{self.sp_md_temp.value():.1f}"),
        ]
        deletes: List[str] = []
        if ens in ("NVE", "NPE_F", "NPE_I", "REFTRAJ"):
            deletes.append("MOTION.MD.THERMOSTAT")
        else:
            sets.append(("MOTION.MD.THERMOSTAT.TYPE", self.cb_thermostat.currentText()))
        self.controller.apply_batch_parameters(sets, deletes, description="Update MD Settings")

    def _on_fix_from_selection(self) -> None:
        sel = list(self.controller.state.selected_atom_indices)
        if not sel:
            return
        self.controller.add_fixed_atoms(
            sel,
            components=self.cb_fix_comp.currentText(),
            source=SyncSource.FORM,
        )

    def _on_unfix_from_selection(self) -> None:
        sel = list(self.controller.state.selected_atom_indices)
        if not sel:
            return
        self.controller.remove_fixed_atoms(
            sel,
            components=self.cb_fix_comp.currentText(),
            source=SyncSource.FORM,
        )

    def _apply_kind_files(self) -> None:
        if self._loading:
            return
        sets: List[Tuple[str, str]] = []
        bf = self.cb_basis_file.currentText().strip()
        pf = self.cb_pot_file.currentText().strip()
        if bf:
            sets.append(("FORCE_EVAL.DFT.BASIS_SET_FILE_NAME", bf))
        if pf:
            sets.append(("FORCE_EVAL.DFT.POTENTIAL_FILE_NAME", pf))
        if sets:
            self.controller.apply_batch_parameters(sets, (), description="Update Basis/Potential Files")

    def _on_kind_field_changed(self, kind_name: str, key: str, value: str) -> None:
        if self._loading:
            return
        val = value.strip()
        path_expr = f"FORCE_EVAL.SUBSYS.KIND[{kind_name}].{key}"
        if val:
            self.controller.set_parameter(path_expr, val, source=SyncSource.FORM)
        else:
            self.controller.delete_parameter(path_expr, source=SyncSource.FORM)

    def _on_kind_mag_changed(self, kind_name: str, value: float) -> None:
        if self._loading:
            return
        path_expr = f"FORCE_EVAL.SUBSYS.KIND[{kind_name}].MAGNETIZATION"
        if abs(value) < 1e-6:
            self.controller.delete_parameter(path_expr, source=SyncSource.FORM)
        else:
            self.controller.set_parameter(path_expr, f"{value:.2f}", source=SyncSource.FORM)
