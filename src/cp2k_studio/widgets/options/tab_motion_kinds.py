"""Curated CP2K Motion/Fixed-Atoms and Basis/Potential (Kinds) tab builders."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from cp2k_studio.core.document import SyncSource
from cp2k_studio.core.schema import BASIS_SET_FILE_OPTIONS, POTENTIAL_FILE_OPTIONS

from .helpers import (
    _CELL_OPT_TYPES,
    _FIX_COMPONENTS,
    _MD_ENSEMBLES,
    _OPTIMIZERS,
    _THERMOSTATS,
    _enum_options,
    _make_form,
    _make_sci_combo,
    _v_divider,
)


class _OptionsMotionKindsTabsMixin:
    """Builds Tab 3 (Motion & Fixed Atoms) and Tab 4 (Basis & Potential Kinds)."""

    def _build_motion_tab(self) -> QWidget:
        page = QWidget()
        page.setObjectName("panelSurface")
        row = QHBoxLayout(page)
        row.setContentsMargins(10, 6, 10, 6)
        row.setSpacing(10)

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
