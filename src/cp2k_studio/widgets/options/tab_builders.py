"""Curated CP2K Task/DFT and Grid/SCF tab builders."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLineEdit,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .helpers import (
    _DIAG_ALGOS,
    _DISPERSIONS,
    _FUNCTIONALS,
    _MIXING_METHODS,
    _OT_LINESEARCH,
    _OT_MINIMIZERS,
    _OT_PRECONDS,
    _POISSON_PERIODIC,
    _POISSON_SOLVERS,
    _PRINT_LEVELS,
    _QS_METHODS,
    _RUN_TYPES,
    _SCF_GUESSES,
    _SMEAR_METHODS,
    _STRESS_MODES,
    _enum_options,
    _make_form,
    _make_sci_combo,
    _v_divider,
)
from .tab_motion_kinds import _OptionsMotionKindsTabsMixin


class _OptionsTabBuildersMixin(_OptionsMotionKindsTabsMixin):
    """Builds the 4 curated calculation-setup tabs."""

    def _build_task_dft_tab(self) -> QWidget:
        page = QWidget()
        page.setObjectName("panelSurface")
        row = QHBoxLayout(page)
        row.setContentsMargins(10, 6, 10, 6)
        row.setSpacing(10)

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

    def _build_scf_grid_tab(self) -> QWidget:
        page = QWidget()
        page.setObjectName("panelSurface")
        row = QHBoxLayout(page)
        row.setContentsMargins(10, 6, 10, 6)
        row.setSpacing(10)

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
