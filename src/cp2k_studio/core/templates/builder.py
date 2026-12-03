"""Factory mode template generator and high-level `build_template_document_text` entry point."""

from __future__ import annotations

from typing import Optional

from cp2k_studio.tools import CP2KPlugin, Document, SectionNode, format_document, set_param
from cp2k_studio.core.structure_bridge import (
    StructureData,
    apply_fixed_atoms_to_document,
    apply_structure_to_document,
    format_fixed_atoms_list,
)
from .catalog import DEFAULT_PRECISION_ID, _TEMPLATE_BY_ID, get_predefined_template
from .conflicts import (
    _ensure_subsys_before_dft_in_force_eval,
    _format_cell_matrix_nodes,
    merge_predefined_document_preserving_system,
    sanitize_cp2k_template_conflicts,
)
from .dft_blocks import _DEFAULT_DIMER_SUBSYS, _DEFAULT_WATER_SUBSYS, _detect_bsse_fragments, _dft_block
from .persistence import apply_precision_to_document, load_user_template_overrides

def build_factory_mode_text(
    template_id: str,
    *,
    current_structure: Optional[StructureData] = None,
    project_name: Optional[str] = None,
    preserve_structure: bool = True,
) -> str:
    """Build the built-in factory CP2K text for calculation mode `template_id`."""
    if template_id not in _TEMPLATE_BY_ID:
        raise ValueError(f"Unknown CP2K template id: {template_id}")

    has_live_struct = preserve_structure and current_structure is not None and current_structure.natoms > 0
    if has_live_struct and current_structure is not None and current_structure.has_cell:
        cell_periodic = "".join(ax for ax, flag in zip("XYZ", current_structure.pbc) if flag) or "NONE"
    else:
        cell_periodic = "XYZ"
    non_periodic = cell_periodic == "NONE"
    poisson_periodic = cell_periodic if cell_periodic != "XYZ" else None
    proj = (project_name or "").strip() or f"cp2k_{template_id}"

    if template_id == "energy":
        return f"""&GLOBAL
  PROJECT {proj}
  RUN_TYPE ENERGY
  PRINT_LEVEL LOW
  EXTENDED_FFT_LENGTHS TRUE
&END GLOBAL

&FORCE_EVAL
  METHOD Quickstep
{_DEFAULT_WATER_SUBSYS}
{_dft_block(eps_scf="1.0E-6", max_scf=25, poisson_periodic=poisson_periodic)}
&END FORCE_EVAL
"""
    if template_id == "geo_opt":
        return f"""&GLOBAL
  PROJECT {proj}
  RUN_TYPE GEO_OPT
  PRINT_LEVEL LOW
  EXTENDED_FFT_LENGTHS TRUE
&END GLOBAL

&FORCE_EVAL
  METHOD Quickstep
{_DEFAULT_WATER_SUBSYS}
{_dft_block(eps_scf="1.0E-6", max_scf=25, poisson_periodic=poisson_periodic, extrapolation_order=3)}
&END FORCE_EVAL

&MOTION
  &GEO_OPT
    TYPE MINIMIZATION
    OPTIMIZER BFGS
    MAX_ITER 200
    MAX_DR 3.0E-3
    RMS_DR 1.5E-3
    MAX_FORCE 4.5E-4
    RMS_FORCE 3.0E-4
  &END GEO_OPT
  &PRINT
    &TRAJECTORY
      FORMAT XYZ
    &END TRAJECTORY
  &END PRINT
&END MOTION
"""
    if template_id == "cell_opt":
        # Note: STRESS_TENSOR ANALYTICAL conflicts with DFT-D3 CALCULATE_C9_TERM TRUE -> omit C9 option.
        # CP2K 2026.1 removed MOTION/CELL_OPT/TYPE (CELL_OPT now always uses DIRECT_CELL_OPT).
        return f"""&GLOBAL
  PROJECT {proj}
  RUN_TYPE CELL_OPT
  PRINT_LEVEL LOW
  EXTENDED_FFT_LENGTHS TRUE
&END GLOBAL

&FORCE_EVAL
  METHOD Quickstep
  STRESS_TENSOR ANALYTICAL
{_DEFAULT_WATER_SUBSYS}
{_dft_block(eps_scf="1.0E-6", max_scf=25, poisson_periodic=None, include_c9_option=False, extrapolation_order=3)}
  &PRINT
    &STRESS_TENSOR ON
    &END STRESS_TENSOR
  &END PRINT
&END FORCE_EVAL

&MOTION
  &CELL_OPT
    OPTIMIZER BFGS
    MAX_ITER 200
    EXTERNAL_PRESSURE 0.0
    PRESSURE_TOLERANCE 100.0
    KEEP_ANGLES FALSE
    KEEP_SYMMETRY FALSE
    MAX_DR 3.0E-3
    RMS_DR 1.5E-3
    MAX_FORCE 4.5E-4
    RMS_FORCE 3.0E-4
  &END CELL_OPT
  &PRINT
    &TRAJECTORY
      FORMAT XYZ
    &END TRAJECTORY
  &END PRINT
&END MOTION
"""
    if template_id == "tddft":
        # Multiwfn TDDFPT workflow: Diagonalization + ADDED_MOS without &SMEAR (CP2K TDDFPT incompatible with SMEAR)
        return f"""&GLOBAL
  PROJECT {proj}
  RUN_TYPE ENERGY
  PRINT_LEVEL LOW
  EXTENDED_FFT_LENGTHS TRUE
&END GLOBAL

&FORCE_EVAL
  METHOD Quickstep
{_DEFAULT_WATER_SUBSYS}
{_dft_block(eps_scf="1.0E-6", max_scf=128, use_diag=True, use_smear=False, poisson_periodic=poisson_periodic, print_molden_only=True)}
  &PROPERTIES
    &TDDFPT
      KERNEL FULL
      NSTATES 10
      MAX_ITER 50
      CONVERGENCE 1.0E-5
      RKS_TRIPLETS FALSE
    &END TDDFPT
  &END PROPERTIES
&END FORCE_EVAL
"""
    if template_id == "ci_neb":
        # CP2K manual: ROTATE_FRAMES & ALIGN_FRAMES must be FALSE for periodic systems
        frame_flag = "TRUE" if non_periodic else "FALSE"
        return f"""&GLOBAL
  PROJECT {proj}
  RUN_TYPE BAND
  PRINT_LEVEL LOW
  EXTENDED_FFT_LENGTHS TRUE
&END GLOBAL

&FORCE_EVAL
  METHOD Quickstep
{_DEFAULT_WATER_SUBSYS}
{_dft_block(eps_scf="1.0E-6", max_scf=25, poisson_periodic=poisson_periodic, extrapolation_order=3)}
&END FORCE_EVAL

&MOTION
  &BAND
    BAND_TYPE CI-NEB
    NUMBER_OF_REPLICA 7
    NPROC_REP 1
    K_SPRING 0.05
    ROTATE_FRAMES {frame_flag}
    ALIGN_FRAMES {frame_flag}
    &CI_NEB
      NSTEPS_IT 5
    &END CI_NEB
    &OPTIMIZE_BAND
      OPT_TYPE DIIS
      OPTIMIZE_END_POINTS FALSE
    &END OPTIMIZE_BAND
    &CONVERGENCE_CONTROL
      MAX_DR 3.0E-3
      MAX_FORCE 1.0E-3
    &END CONVERGENCE_CONTROL
    &REPLICA
      COORD_FILE_NAME init.xyz
    &END REPLICA
    &REPLICA
      COORD_FILE_NAME final.xyz
    &END REPLICA
  &END BAND
&END MOTION
"""
    if template_id == "bsse":
        frag1, frag2 = _detect_bsse_fragments(current_structure if has_live_struct else None)
        bsse_poisson = "NONE" if (non_periodic or not has_live_struct) else poisson_periodic
        return f"""&GLOBAL
  PROJECT {proj}
  RUN_TYPE BSSE
  PRINT_LEVEL LOW
  EXTENDED_FFT_LENGTHS TRUE
&END GLOBAL

&FORCE_EVAL
  METHOD Quickstep
  &BSSE
    &FRAGMENT
      LIST {frag1}
    &END FRAGMENT
    &FRAGMENT
      LIST {frag2}
    &END FRAGMENT
  &END BSSE
{_DEFAULT_DIMER_SUBSYS}
{_dft_block(eps_scf="1.0E-6", max_scf=25, poisson_periodic=bsse_poisson)}
&END FORCE_EVAL
"""
    if template_id == "md_nvt":
        return f"""&GLOBAL
  PROJECT {proj}
  RUN_TYPE MD
  PRINT_LEVEL LOW
  EXTENDED_FFT_LENGTHS TRUE
&END GLOBAL

&FORCE_EVAL
  METHOD Quickstep
{_DEFAULT_WATER_SUBSYS}
{_dft_block(eps_scf="1.0E-6", max_scf=25, poisson_periodic=poisson_periodic, extrapolation_order=3)}
&END FORCE_EVAL

&MOTION
  &MD
    ENSEMBLE NVT
    STEPS 2000
    TIMESTEP 0.5
    TEMPERATURE 298.15
    &THERMOSTAT
      TYPE CSVR
      &CSVR
        TIMECON 50.0
      &END CSVR
    &END THERMOSTAT
  &END MD
  &PRINT
    &TRAJECTORY
      FORMAT XYZ
    &END TRAJECTORY
  &END PRINT
&END MOTION
"""
    if template_id == "freq_vib":
        fully_per = "TRUE" if cell_periodic == "XYZ" else "FALSE"
        return f"""&GLOBAL
  PROJECT {proj}
  RUN_TYPE VIBRATIONAL_ANALYSIS
  PRINT_LEVEL LOW
  EXTENDED_FFT_LENGTHS TRUE
&END GLOBAL

&FORCE_EVAL
  METHOD Quickstep
{_DEFAULT_WATER_SUBSYS}
{_dft_block(eps_scf="1.0E-7", max_scf=30, poisson_periodic=poisson_periodic, print_moments=True)}
&END FORCE_EVAL

&VIBRATIONAL_ANALYSIS
  DX 0.01
  NPROC_REP 4
  PROC_DIST_TYPE BLOCKED
  FULLY_PERIODIC {fully_per}
  INTENSITIES TRUE
  THERMOCHEMISTRY TRUE
  TC_TEMPERATURE 298.15
  TC_PRESSURE 101325.0
  &PRINT
    &MOLDEN_VIB
      FILENAME vib_modes
    &END MOLDEN_VIB
  &END PRINT
&END VIBRATIONAL_ANALYSIS
"""
    # pdos_multiwfn
    return f"""&GLOBAL
  PROJECT {proj}
  RUN_TYPE ENERGY
  PRINT_LEVEL LOW
  EXTENDED_FFT_LENGTHS TRUE
&END GLOBAL

&FORCE_EVAL
  METHOD Quickstep
{_DEFAULT_WATER_SUBSYS}
{_dft_block(eps_scf="1.0E-6", max_scf=128, use_diag=True, use_smear=True, poisson_periodic=poisson_periodic, print_analysis=True)}
&END FORCE_EVAL
"""


def get_effective_mode_text(
    template_id: str,
    *,
    current_structure: Optional[StructureData] = None,
    project_name: Optional[str] = None,
    preserve_structure: bool = True,
    use_factory: bool = False,
) -> str:
    """Return the active mode template text (user-saved override if present, else factory default)."""
    if not use_factory:
        saved = load_user_template_overrides()["mode_templates"].get(template_id)
        if saved:
            return saved
    return build_factory_mode_text(
        template_id,
        current_structure=current_structure,
        project_name=project_name,
        preserve_structure=preserve_structure,
    )


def build_template_document_text(
    template_id: str,
    *,
    precision_id: Optional[str] = None,
    current_structure: Optional[StructureData] = None,
    current_doc: Optional[Document] = None,
    project_name: Optional[str] = None,
    preserve_structure: bool = True,
    use_factory: bool = False,
) -> str:
    """Generate a valid CP2K input text combining Calculation Mode `template_id` and `precision_id`.

    When `preserve_structure=True`, preserves the active project's `&CELL`, `&COORD`, `&TOPOLOGY`,
    `&KIND` basis/potential settings, `BASIS_SET_FILE_NAME`, `POTENTIAL_FILE_NAME`, and `&FIXED_ATOMS`.
    """
    if template_id not in _TEMPLATE_BY_ID:
        raise ValueError(f"Unknown CP2K template id: {template_id}")

    base_text = get_effective_mode_text(
        template_id,
        current_structure=current_structure,
        project_name=project_name,
        preserve_structure=preserve_structure,
        use_factory=use_factory,
    )

    plugin = CP2KPlugin(no_default_discovery=True)
    doc = plugin.parse(text=base_text)

    # Apply Precision Preset overlay when specified (or when user saved precision overrides)
    if precision_id is not None:
        apply_precision_to_document(doc, precision_id, use_factory=use_factory)

    # Keep current project name if provided and mode came from a saved override
    if project_name and project_name.strip():
        set_param(doc, "GLOBAL.PROJECT", project_name.strip(), create_missing=False, source="studio")

    if preserve_structure:
        has_live_doc = current_doc is not None and current_doc.find_section("FORCE_EVAL") is not None
        has_live_struct = current_structure is not None and current_structure.natoms > 0
        if has_live_doc:
            doc = merge_predefined_document_preserving_system(doc, current_doc, current_structure)
        elif has_live_struct and current_structure is not None:
            fe = doc.find_section("FORCE_EVAL")
            subsys = fe.find_section("SUBSYS") if fe is not None else None
            if subsys is not None:
                subsys.children = [
                    ch
                    for ch in subsys.children
                    if not (isinstance(ch, SectionNode) and ch.canonical_name == "KIND")
                ]
            apply_structure_to_document(doc, current_structure)
            if current_structure.fixed_indices:
                apply_fixed_atoms_to_document(doc, sorted(current_structure.fixed_indices))
            sanitize_cp2k_template_conflicts(doc, structure=current_structure)
    else:
        sanitize_cp2k_template_conflicts(doc, structure=None)

    return format_document(doc)
