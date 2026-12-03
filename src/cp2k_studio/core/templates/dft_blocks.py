"""Shared Multiwfn-style DFT/SUBSYS block builders and BSSE fragment detection."""

from __future__ import annotations

from typing import List, Optional, Tuple

from cp2k_studio.core.structure_bridge import (
    StructureData,
    compute_bonds,
    compute_periodic_bonds,
    find_molecule_component,
    format_fixed_atoms_list,
)

_DEFAULT_WATER_SUBSYS = """  &SUBSYS
    &CELL
      A     12.00000000      0.00000000      0.00000000
      B      0.00000000     12.00000000      0.00000000
      C      0.00000000      0.00000000     12.00000000
      PERIODIC XYZ
    &END CELL
    &COORD
      O      6.00000000      6.00000000      6.00000000
      H      6.75700000      6.58600000      6.00000000
      H      5.24300000      6.58600000      6.00000000
    &END COORD
    &KIND O
      BASIS_SET DZVP-MOLOPT-SR-GTH-q6
      POTENTIAL GTH-PBE-q6
    &END KIND
    &KIND H
      BASIS_SET DZVP-MOLOPT-SR-GTH-q1
      POTENTIAL GTH-PBE-q1
    &END KIND
  &END SUBSYS"""

_DEFAULT_DIMER_SUBSYS = """  &SUBSYS
    &CELL
      A     14.00000000      0.00000000      0.00000000
      B      0.00000000     14.00000000      0.00000000
      C      0.00000000      0.00000000     14.00000000
      PERIODIC NONE
    &END CELL
    &COORD
      O      5.00000000      7.00000000      7.00000000
      H      5.75700000      7.58600000      7.00000000
      H      4.24300000      7.58600000      7.00000000
      O      8.20000000      7.00000000      7.00000000
      H      8.95700000      7.58600000      7.00000000
      H      7.44300000      7.58600000      7.00000000
    &END COORD
    &KIND O
      BASIS_SET DZVP-MOLOPT-SR-GTH-q6
      POTENTIAL GTH-PBE-q6
    &END KIND
    &KIND H
      BASIS_SET DZVP-MOLOPT-SR-GTH-q1
      POTENTIAL GTH-PBE-q1
    &END KIND
  &END SUBSYS"""


def _dft_block(
    *,
    eps_scf: str = "1.0E-6",
    max_scf: int = 25,
    use_diag: bool = False,
    use_smear: bool = True,
    poisson_none: bool = False,
    poisson_periodic: Optional[str] = None,
    print_analysis: bool = False,
    print_molden_only: bool = False,
    print_moments: bool = False,
    include_c9_option: bool = True,
    extrapolation_order: Optional[int] = None,
) -> str:
    eff_poisson = poisson_periodic if poisson_periodic is not None else ("NONE" if poisson_none else None)
    poisson_part = ""
    if eff_poisson and eff_poisson.upper() != "XYZ":
        poisson_part = f"""    &POISSON
      PERIODIC {eff_poisson.upper()}
      POISSON_SOLVER MT
    &END POISSON
"""
    if use_diag:
        smear_part = (
            """      &SMEAR ON
        METHOD FERMI_DIRAC
        ELECTRONIC_TEMPERATURE 300.0
      &END SMEAR
"""
            if use_smear
            else ""
        )
        scf_part = f"""    &SCF
      SCF_GUESS ATOMIC
      EPS_SCF {eps_scf}
      MAX_SCF {max_scf}
      MAX_DIIS 8
      ADDED_MOS 20
      CHOLESKY RESTORE
      &DIAGONALIZATION
        ALGORITHM STANDARD
      &END DIAGONALIZATION
{smear_part}      &MIXING
        METHOD BROYDEN_MIXING
        ALPHA 0.4
        BETA 1.5
        NBUFFER 8
      &END MIXING
    &END SCF"""
    else:
        # Multiwfn OT paradigm: compact inner MAX_SCF (25) + OUTER_SCF (20) preconditioner refresh,
        # ENERGY_GAP 0.01 Ha for preconditioner stability; omits MAX_DIIS & DIIS-unused LINESEARCH
        scf_part = f"""    &SCF
      SCF_GUESS ATOMIC
      EPS_SCF {eps_scf}
      MAX_SCF {max_scf}
      &OT
        MINIMIZER DIIS
        PRECONDITIONER FULL_SINGLE_INVERSE
        ENERGY_GAP 0.010
        ALGORITHM STRICT
      &END OT
      &OUTER_SCF
        EPS_SCF {eps_scf}
        MAX_SCF 20
      &END OUTER_SCF
    &END SCF"""

    print_sections: List[str] = []
    if print_analysis:
        print_sections.append(
            """      &PDOS
        NLUMO -1
        COMPONENTS TRUE
      &END PDOS
      &MO_CUBES
        WRITE_CUBE FALSE
        NHOMO 2
        NLUMO 2
      &END MO_CUBES
      &MO_MOLDEN
        NDIGITS 6
        GTO_KIND SPHERICAL
      &END MO_MOLDEN"""
        )
    elif print_molden_only:
        print_sections.append(
            """      &MO_MOLDEN
        NDIGITS 6
        GTO_KIND SPHERICAL
      &END MO_MOLDEN"""
        )
    if print_moments:
        mom_per = "FALSE" if (eff_poisson and eff_poisson.upper() != "XYZ") else "TRUE"
        print_sections.append(
            f"""      &MOMENTS
        PERIODIC {mom_per}
      &END MOMENTS"""
        )
    print_part = (
        "    &PRINT\n" + "\n".join(print_sections) + "\n    &END PRINT\n"
        if print_sections
        else ""
    )

    c9_line = "\n          CALCULATE_C9_TERM FALSE" if include_c9_option else ""
    extrap_order_line = (
        f"\n      EXTRAPOLATION_ORDER {extrapolation_order}"
        if extrapolation_order is not None
        else ""
    )

    return f"""  &DFT
    BASIS_SET_FILE_NAME BASIS_MOLOPT
    POTENTIAL_FILE_NAME GTH_POTENTIALS
    CHARGE 0
    MULTIPLICITY 1
    UKS FALSE
    &MGRID
      CUTOFF 400
      REL_CUTOFF 55
      NGRIDS 4
    &END MGRID
    &QS
      METHOD GPW
      EPS_DEFAULT 1.0E-10
      EXTRAPOLATION ASPC{extrap_order_line}
    &END QS
{poisson_part}{scf_part}
    &XC
      &XC_FUNCTIONAL PBE
      &END XC_FUNCTIONAL
      &VDW_POTENTIAL
        POTENTIAL_TYPE PAIR_POTENTIAL
        &PAIR_POTENTIAL
          TYPE DFTD3(BJ)
          PARAMETER_FILE_NAME dftd3.dat
          REFERENCE_FUNCTIONAL PBE
          R_CUTOFF 16.00{c9_line}
        &END PAIR_POTENTIAL
      &END VDW_POTENTIAL
    &END XC
{print_part}  &END DFT"""


def _detect_bsse_fragments(structure: Optional[StructureData]) -> Tuple[str, str]:
    """Partition a multi-molecule structure into two fragment 1-based LIST strings for &BSSE."""
    if structure is None or structure.natoms < 2:
        return ("1..3", "4..6")
    n = structure.natoms
    bonds = (
        compute_periodic_bonds(structure)
        if (structure.has_cell and any(structure.pbc))
        else compute_bonds(structure)
    )
    comp0 = find_molecule_component(n, 0, bonds)
    if 0 < len(comp0) < n:
        comp0_set = set(comp0)
        rest = [i for i in range(n) if i not in comp0_set]
        return (format_fixed_atoms_list(comp0), format_fixed_atoms_list(rest))
    half = max(1, n // 2)
    return (
        format_fixed_atoms_list(range(0, half)),
        format_fixed_atoms_list(range(half, n)),
    )
