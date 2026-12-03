"""Form -> DocumentController write-back handlers for CalculationOptionsPanel."""

from __future__ import annotations

from typing import List, Tuple

from cp2k_studio.core.document import SyncSource

from .sync_load import _OptionsSyncLoadMixin


class _OptionsSyncApplyMixin(_OptionsSyncLoadMixin):
    """Commits edited CP2K parameters from CalculationOptionsPanel back to DocumentController."""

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
