"""State -> UI form synchronization and kinds table builder for CalculationOptionsPanel."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QTableWidgetItem

from cp2k_studio.core.inp import Document
from cp2k_studio.core.schema import get_param_spec, suggest_basis_sets, suggest_potentials

from .helpers import (
    _CELL_OPT_TYPES,
    _DIAG_ALGOS,
    _FIX_COMPONENTS,
    _MD_ENSEMBLES,
    _MIXING_METHODS,
    _OPTIMIZERS,
    _OT_LINESEARCH,
    _OT_MINIMIZERS,
    _OT_PRECONDS,
    _POISSON_PERIODIC,
    _POISSON_SOLVERS,
    _PRINT_LEVELS,
    _QS_METHODS,
    _SCF_GUESSES,
    _SMEAR_METHODS,
    _STRESS_MODES,
    _THERMOSTATS,
    _detect_dispersion,
    _detect_xc_functional,
    _is_truthy,
    _safe_float,
    _safe_int,
    _set_combo_value,
)


class _OptionsSyncLoadMixin:
    """Loads active ProjectState values into the 4 CalculationOptionsPanel tabs."""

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
