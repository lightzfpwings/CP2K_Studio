"""Bidirectional state synchronization and controller write-back handlers for CalculationOptionsPanel."""

from __future__ import annotations

from typing import List, Tuple

from cp2k_studio.core.inp import Document
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QTableWidgetItem

from cp2k_studio.core.cp2k_schema import get_param_spec, suggest_basis_sets, suggest_potentials
from cp2k_studio.core.state import SyncSource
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


class _OptionsSyncApplyMixin:
    """Syncs UI controls from ProjectState and commits edited CP2K parameters."""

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
            co_type = self.cb_cell_opt_type.currentText().strip().upper()
            deletes: List[str] = []
            if co_type == "DIRECT_CELL_OPT":
                # CP2K 2026.1 removed MOTION/CELL_OPT/TYPE (always DIRECT_CELL_OPT)
                deletes.append("MOTION.CELL_OPT.TYPE")
            else:
                sets.append(("MOTION.CELL_OPT.TYPE", co_type))
            sets.append(("MOTION.CELL_OPT.KEEP_ANGLES", "T" if self.chk_keep_angles.isChecked() else "F"))
            sets.append(("MOTION.CELL_OPT.KEEP_SYMMETRY", "T" if self.chk_keep_sym.isChecked() else "F"))
            self.controller.apply_batch_parameters(sets, deletes, description=f"Update {block}")
            return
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
