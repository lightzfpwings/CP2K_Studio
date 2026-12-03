"""CP2K conflict shield guards and lossless Multiwfn-style template merging."""

from __future__ import annotations

import copy
from typing import List, Optional

from cp2k_studio.core.inp import Document, KeyValueNode, SectionNode, delete_param, set_param
from cp2k_studio.core.structure_bridge import apply_fixed_atoms_to_document, apply_structure_to_document

from .catalog import (
    DEFAULT_PRECISION_ID,
    is_excluded_predefined_keyword,
    is_excluded_predefined_section,
)
from .persistence import apply_precision_to_document

_D3_COMPATIBLE_FUNCTIONALS: frozenset[str] = frozenset(
    {
        "PBE",
        "REVPBE",
        "PBESOL",
        "BLYP",
        "BP",
        "PBE0",
        "B3LYP",
        "HSE06",
        "OLYP",
        "TPSS",
        "SCAN",
        "HCTH120",
    }
)


def _format_cell_matrix_nodes(cell_mat, periodic_str: str) -> List[KeyValueNode]:
    """Build Multiwfn-style 3x3 Cartesian lattice matrix nodes (`A`, `B`, `C`, `PERIODIC`)."""
    return [
        KeyValueNode(
            key="A",
            raw_key="A",
            value=f"{cell_mat[0, 0]:14.8f} {cell_mat[0, 1]:14.8f} {cell_mat[0, 2]:14.8f}",
            raw_body=f"      A  {cell_mat[0, 0]:14.8f} {cell_mat[0, 1]:14.8f} {cell_mat[0, 2]:14.8f}",
        ),
        KeyValueNode(
            key="B",
            raw_key="B",
            value=f"{cell_mat[1, 0]:14.8f} {cell_mat[1, 1]:14.8f} {cell_mat[1, 2]:14.8f}",
            raw_body=f"      B  {cell_mat[1, 0]:14.8f} {cell_mat[1, 1]:14.8f} {cell_mat[1, 2]:14.8f}",
        ),
        KeyValueNode(
            key="C",
            raw_key="C",
            value=f"{cell_mat[2, 0]:14.8f} {cell_mat[2, 1]:14.8f} {cell_mat[2, 2]:14.8f}",
            raw_body=f"      C  {cell_mat[2, 0]:14.8f} {cell_mat[2, 1]:14.8f} {cell_mat[2, 2]:14.8f}",
        ),
        KeyValueNode(
            key="PERIODIC",
            raw_key="PERIODIC",
            value=periodic_str,
            raw_body=f"      PERIODIC {periodic_str}",
        ),
    ]


def _ensure_subsys_before_dft_in_force_eval(force_eval: SectionNode) -> None:
    """Position `&SUBSYS` (`&CELL`, `&COORD`, `&KIND`) before `&DFT` (Multiwfn convention)."""
    subsys_idx = next(
        (i for i, ch in enumerate(force_eval.children) if isinstance(ch, SectionNode) and ch.canonical_name == "SUBSYS"),
        None,
    )
    dft_idx = next(
        (i for i, ch in enumerate(force_eval.children) if isinstance(ch, SectionNode) and ch.canonical_name == "DFT"),
        None,
    )
    if subsys_idx is not None and dft_idx is not None and subsys_idx > dft_idx:
        node = force_eval.children.pop(subsys_idx)
        force_eval.children.insert(dft_idx, node)


def sanitize_cp2k_template_conflicts(
    doc: Document,
    *,
    structure: Optional[StructureData] = None,
) -> Document:
    """Resolve known CP2K manual & forum parameter conflicts and enforce Multiwfn layout in-place.

    Rules enforced:
    1. Multiwfn layout: `&SUBSYS` (`&CELL` 3x3 matrix + `&COORD` + `&KIND`) placed before `&DFT`.
    2. `&OT` vs `&DIAGONALIZATION` mutual exclusion:
       - Direct `&OT` strips `&DIAGONALIZATION`, `&MIXING`, `&SMEAR`, `ADDED_MOS`, `CHOLESKY`, `MAX_DIIS`.
       - `&OT` with `MINIMIZER DIIS`/`BROYDEN` strips unused `LINESEARCH` (CG/SD only).
       - `&DIAGONALIZATION` (without `&OT`) strips `&OUTER_SCF`.
    3. Spin consistency: `MULTIPLICITY > 1` forces `UKS TRUE` (unless `ROKS TRUE`).
    4. XC / vdW consistency: `POTENTIAL_TYPE NONE` strips `&PAIR_POTENTIAL`/`&NON_LOCAL`; `LDA`/`PADE`
       strip `&VDW_POTENTIAL` (absent from `dftd3.dat`); `STRESS_TENSOR ANALYTICAL` forces
       `CALCULATE_C9_TERM FALSE`.
    5. Periodicity consistency: `&CELL PERIODIC` syncs `&POISSON`; periodic `&MOTION/&BAND` (CI-NEB)
       disables `ROTATE_FRAMES` and `ALIGN_FRAMES`.
    6. Vibrational IR intensities: `&VIBRATIONAL_ANALYSIS / INTENSITIES TRUE` ensures
       `&FORCE_EVAL / &DFT / &PRINT / &MOMENTS` exists with matching `PERIODIC`.
    7. Legacy `&DFT / &PRINT / &MOLDEN` is upgraded to official `&MO_MOLDEN`.
    """
    glob = doc.find_section("GLOBAL")
    run_type = (glob.get_value("RUN_TYPE") or "").strip().upper() if glob is not None else ""

    fe = doc.find_section("FORCE_EVAL")
    if fe is None:
        return doc

    # 1. Multiwfn layout: &SUBSYS before &DFT, and 3x3 matrix &CELL when cell matrix is known
    _ensure_subsys_before_dft_in_force_eval(fe)
    subsys = fe.find_section("SUBSYS")
    cell_sec = subsys.find_section("CELL") if subsys is not None else None
    cell_periodic = "XYZ"
    if cell_sec is not None:
        raw_per = (cell_sec.get_value("PERIODIC") or "XYZ").strip().upper()
        cell_periodic = raw_per or "XYZ"
        if (
            structure is not None
            and structure.has_cell
            and structure.cell is not None
            and cell_sec.get_value("A") is None
        ):
            cell_sec.preserved = True
            cell_sec.children = _format_cell_matrix_nodes(structure.cell, cell_periodic)
    elif structure is not None and structure.has_cell:
        axes = "".join(ax for ax, flag in zip("XYZ", structure.pbc) if flag)
        cell_periodic = axes or "NONE"
    is_non_periodic = cell_periodic == "NONE"
    is_partial_periodic = cell_periodic in ("X", "Y", "Z", "XY", "XZ", "YZ")
    is_3d_periodic = not is_non_periodic and not is_partial_periodic

    dft = fe.find_section("DFT")
    if dft is not None:
        # 2. Spin / Multiplicity consistency (MULTIPLICITY > 1 requires UKS TRUE or ROKS TRUE)
        mult_raw = (dft.get_value("MULTIPLICITY") or "").strip()
        try:
            mult_val = int(float(mult_raw.split()[0])) if mult_raw else 1
        except (ValueError, IndexError):
            mult_val = 1
        roks_raw = (dft.get_value("ROKS") or "FALSE").strip().upper()
        if mult_val > 1 and roks_raw not in ("T", "TRUE", ".TRUE.", "YES", "ON", "1"):
            set_param(doc, "FORCE_EVAL.DFT.UKS", "TRUE", create_missing=True, source="studio")

        # 3. SCF OT vs Diagonalization mutual exclusion
        scf = dft.find_section("SCF")
        if scf is not None:
            ot = scf.find_section("OT")
            diag = scf.find_section("DIAGONALIZATION")
            if ot is not None:
                scf.children = [
                    ch
                    for ch in scf.children
                    if not (
                        (isinstance(ch, SectionNode) and ch.canonical_name in ("DIAGONALIZATION", "MIXING", "SMEAR"))
                        or (isinstance(ch, KeyValueNode) and ch.canonical_key in ("ADDED_MOS", "CHOLESKY", "MAX_DIIS"))
                    )
                ]
                ot_min = (ot.get_value("MINIMIZER") or "CG").strip().upper()
                if ot_min in ("DIIS", "BROYDEN"):
                    ot.children = [
                        ch
                        for ch in ot.children
                        if not (isinstance(ch, KeyValueNode) and ch.canonical_key == "LINESEARCH")
                    ]
            elif diag is not None:
                scf.children = [
                    ch
                    for ch in scf.children
                    if not (isinstance(ch, SectionNode) and ch.canonical_name == "OUTER_SCF")
                ]

        # 4. XC Functional / vdW Dispersion / Analytical Stress Tensor conflicts
        stress_val = (fe.get_value("STRESS_TENSOR") or "NONE").strip().upper()
        analytical_stress = stress_val in ("ANALYTICAL", "DIAGONAL_ANALYTICAL")
        xc = dft.find_section("XC")
        if xc is not None:
            xc_func = xc.find_section("XC_FUNCTIONAL")
            xc_name = ""
            xc_display = ""
            if xc_func is not None:
                raw_xc_param = (xc_func.param or "").strip()
                raw_xc_upper = raw_xc_param.upper()
                # Normalize invalid CP2K shortcuts (revPBE / PBEsol) into valid nested &PBE/PARAMETRIZATION
                if raw_xc_upper in ("REVPBE", "PBESOL"):
                    xc_func.param = None
                    set_param(
                        doc,
                        "FORCE_EVAL.DFT.XC.XC_FUNCTIONAL.PBE.PARAMETRIZATION",
                        raw_xc_upper,
                        create_missing=True,
                        source="studio",
                    )
                    xc_name = raw_xc_upper
                    xc_display = "revPBE" if raw_xc_upper == "REVPBE" else "PBEsol"
                elif raw_xc_upper and raw_xc_upper not in ("NO_SHORTCUT", "NONE"):
                    xc_name = raw_xc_upper
                    xc_display = raw_xc_param
                else:
                    pbe_sec = xc_func.find_section("PBE")
                    if pbe_sec is not None:
                        pbe_param = (pbe_sec.get_value("PARAMETRIZATION") or "ORIG").strip().upper()
                        if pbe_param == "REVPBE":
                            xc_name, xc_display = "REVPBE", "revPBE"
                        elif pbe_param == "PBESOL":
                            xc_name, xc_display = "PBESOL", "PBEsol"
                        else:
                            xc_name, xc_display = "PBE", "PBE"
                    else:
                        for libxc_sec in xc_func.iter_sections("LIBXC"):
                            lfunc = (libxc_sec.get_value("FUNCTIONAL") or "").strip().upper()
                            if "SCAN" in lfunc:
                                xc_name, xc_display = "SCAN", "SCAN"
                                break

            vdw = xc.find_section("VDW_POTENTIAL")
            if vdw is not None:
                pot_type = (vdw.get_value("POTENTIAL_TYPE") or "").strip().upper()
                if xc_name in ("LDA", "PADE"):
                    # LDA/PADE have no entries in dftd3.dat -> CP2K aborts if DFT-D3 is enabled
                    xc.children = [ch for ch in xc.children if ch is not vdw]
                elif pot_type == "NONE":
                    vdw.children = [
                        ch
                        for ch in vdw.children
                        if not (isinstance(ch, SectionNode) and ch.canonical_name in ("PAIR_POTENTIAL", "NON_LOCAL"))
                    ]
                else:
                    pair = vdw.find_section("PAIR_POTENTIAL")
                    if pair is not None:
                        if analytical_stress:
                            c9_raw = (pair.get_value("CALCULATE_C9_TERM") or "").strip().upper()
                            if c9_raw in ("T", "TRUE", ".TRUE.", "YES", "ON", "1"):
                                set_param(
                                    doc,
                                    "FORCE_EVAL.DFT.XC.VDW_POTENTIAL.PAIR_POTENTIAL.CALCULATE_C9_TERM",
                                    "FALSE",
                                    create_missing=False,
                                    source="studio",
                                )
                        if xc_name in _D3_COMPATIBLE_FUNCTIONALS and pair.get_value("REFERENCE_FUNCTIONAL"):
                            ref_raw = (pair.get_value("REFERENCE_FUNCTIONAL") or "").strip().upper()
                            if ref_raw != xc_name:
                                set_param(
                                    doc,
                                    "FORCE_EVAL.DFT.XC.VDW_POTENTIAL.PAIR_POTENTIAL.REFERENCE_FUNCTIONAL",
                                    xc_display or "PBE",
                                    create_missing=False,
                                    source="studio",
                                )

        # 5. Cell periodicity vs Poisson solver (0D NONE, 1D/2D partial e.g. XY slab, 3D XYZ bulk)
        poisson = dft.find_section("POISSON")
        if is_non_periodic or is_partial_periodic:
            if run_type != "CELL_OPT":
                if poisson is None:
                    set_param(doc, "FORCE_EVAL.DFT.POISSON.PERIODIC", cell_periodic, create_missing=True, source="studio")
                    set_param(doc, "FORCE_EVAL.DFT.POISSON.POISSON_SOLVER", "MT", create_missing=True, source="studio")
                else:
                    set_param(doc, "FORCE_EVAL.DFT.POISSON.PERIODIC", cell_periodic, create_missing=True, source="studio")
                    sol = (poisson.get_value("POISSON_SOLVER") or "").strip().upper()
                    if sol in ("", "PERIODIC"):
                        set_param(doc, "FORCE_EVAL.DFT.POISSON.POISSON_SOLVER", "MT", create_missing=True, source="studio")
        else:
            if poisson is not None:
                p_per = (poisson.get_value("PERIODIC") or "").strip().upper()
                p_sol = (poisson.get_value("POISSON_SOLVER") or "").strip().upper()
                if p_per == "NONE" or p_sol in ("MT", "ANALYTIC", "MULTIPOLE"):
                    dft.children = [ch for ch in dft.children if ch is not poisson]

        # 6. Upgrade legacy &DFT/&PRINT/&MOLDEN -> official &MO_MOLDEN
        dft_print = dft.find_section("PRINT")
        if dft_print is not None:
            for ch in dft_print.children:
                if isinstance(ch, SectionNode) and ch.canonical_name == "MOLDEN":
                    ch.name = "MO_MOLDEN"
                    ch.raw_name = "MO_MOLDEN"

    # 7. Vibrational Analysis: INTENSITIES TRUE requires &FORCE_EVAL/&DFT/&PRINT/&MOMENTS
    vib = doc.find_section("VIBRATIONAL_ANALYSIS")
    if vib is not None and dft is not None:
        int_raw = (vib.get_value("INTENSITIES") or "FALSE").strip().upper()
        if int_raw in ("T", "TRUE", ".TRUE.", "YES", "ON", "1"):
            mom_per = "TRUE" if is_3d_periodic else "FALSE"
            set_param(
                doc,
                "FORCE_EVAL.DFT.PRINT.MOMENTS.PERIODIC",
                mom_per,
                create_missing=True,
                source="studio",
            )

    # Prune completely empty &FORCE_EVAL/&DFT/&PRINT section
    if dft is not None:
        dft_print = dft.find_section("PRINT")
        if dft_print is not None and not any(
            isinstance(ch, (SectionNode, KeyValueNode)) for ch in dft_print.children
        ):
            dft.children = [ch for ch in dft.children if ch is not dft_print]

    # 8. Strip CP2K 2026.1 removed MOTION/CELL_OPT/TYPE and enforce periodic CI-NEB flags
    motion = doc.find_section("MOTION")
    cell_opt = motion.find_section("CELL_OPT") if motion is not None else None
    if cell_opt is not None:
        cell_opt.children = [
            ch for ch in cell_opt.children if not (isinstance(ch, KeyValueNode) and ch.canonical_key == "TYPE")
        ]
    band = motion.find_section("BAND") if motion is not None else None
    if band is not None and not is_non_periodic:
        set_param(doc, "MOTION.BAND.ROTATE_FRAMES", "FALSE", create_missing=False, source="studio")
        set_param(doc, "MOTION.BAND.ALIGN_FRAMES", "FALSE", create_missing=False, source="studio")

    # 9. TDDFPT conflicts: RKS_TRIPLETS requires closed-shell RKS (UKS FALSE); &SMEAR conflicts with TDDFPT
    props = fe.find_section("PROPERTIES")
    tddft = props.find_section("TDDFPT") if props is not None else None
    if tddft is not None and dft is not None:
        uks_raw = (dft.get_value("UKS") or "FALSE").strip().upper()
        if uks_raw in ("T", "TRUE", ".TRUE.", "YES", "ON", "1"):
            set_param(doc, "FORCE_EVAL.PROPERTIES.TDDFPT.RKS_TRIPLETS", "FALSE", create_missing=False, source="studio")
        scf = dft.find_section("SCF")
        if scf is not None:
            scf.children = [
                ch for ch in scf.children if not (isinstance(ch, SectionNode) and ch.canonical_name == "SMEAR")
            ]

    return doc


def merge_predefined_document_preserving_system(
    predefined_doc: Document,
    current_doc: Optional[Document],
    current_structure: Optional[StructureData],
) -> Document:
    """Merge a predefined calculation `Document` while keeping Project Name, Structure, Basis Sets, and Cell."""
    merged = copy.deepcopy(predefined_doc)

    # 0. Preserve current GLOBAL.PROJECT / PROJECT_NAME (never managed or overwritten by templates)
    cur_global = current_doc.find_section("GLOBAL") if current_doc is not None else None
    new_global = merged.find_section("GLOBAL")
    if cur_global is not None and new_global is not None:
        cur_proj_kvs = [
            copy.deepcopy(ch)
            for ch in cur_global.children
            if isinstance(ch, KeyValueNode) and ch.canonical_key in ("PROJECT", "PROJECT_NAME")
        ]
        new_global.children = [
            ch
            for ch in new_global.children
            if not (
                isinstance(ch, KeyValueNode) and ch.canonical_key in ("PROJECT", "PROJECT_NAME")
            )
        ]
        if cur_proj_kvs:
            new_global.children = cur_proj_kvs + new_global.children

    cur_fe = current_doc.find_section("FORCE_EVAL") if current_doc is not None else None
    new_fe = merged.find_section("FORCE_EVAL")

    # 1. Preserve current BASIS_SET_FILE_NAME and POTENTIAL_FILE_NAME in &DFT if present
    cur_dft = cur_fe.find_section("DFT") if cur_fe is not None else None
    new_dft = new_fe.find_section("DFT") if new_fe is not None else None
    if cur_dft is not None and new_dft is not None:
        for file_kw in ("BASIS_SET_FILE_NAME", "POTENTIAL_FILE_NAME"):
            cur_kvs = [copy.deepcopy(kv) for kv in cur_dft.iter_keywords(file_kw)]
            if cur_kvs:
                new_dft.children = [
                    ch
                    for ch in new_dft.children
                    if not (isinstance(ch, KeyValueNode) and ch.canonical_key == file_kw)
                ]
                new_dft.children = cur_kvs + new_dft.children

    # 2. Preserve current &SUBSYS (&CELL 3x3 matrix, &COORD, &TOPOLOGY, &KIND basis/potentials) above &DFT
    cur_subsys = cur_fe.find_section("SUBSYS") if cur_fe is not None else None
    if new_fe is not None:
        if cur_subsys is not None:
            subsys_copy = copy.deepcopy(cur_subsys)
            replaced = False
            updated_children = []
            for ch in new_fe.children:
                if isinstance(ch, SectionNode) and ch.canonical_name == "SUBSYS":
                    if not replaced:
                        updated_children.append(subsys_copy)
                        replaced = True
                else:
                    updated_children.append(ch)
            if not replaced:
                updated_children.append(subsys_copy)
            new_fe.children = updated_children
        elif current_structure is not None and current_structure.natoms > 0:
            subsys = new_fe.find_section("SUBSYS")
            if subsys is not None:
                subsys.children = [
                    ch
                    for ch in subsys.children
                    if not (isinstance(ch, SectionNode) and ch.canonical_name == "KIND")
                ]
            apply_structure_to_document(merged, current_structure)

    # 3. Preserve active fixed-atom constraints (&MOTION/&CONSTRAINT/&FIXED_ATOMS)
    if current_structure is not None and current_structure.fixed_indices:
        comp = "XYZ"
        if current_doc is not None:
            cur_motion = current_doc.find_section("MOTION")
            cur_const = cur_motion.find_section("CONSTRAINT") if cur_motion is not None else None
            cur_fa = cur_const.find_section("FIXED_ATOMS") if cur_const is not None else None
            if cur_fa is not None:
                raw_comp = cur_fa.get_value("COMPONENTS_TO_FIX")
                if raw_comp and raw_comp.strip():
                    comp = raw_comp.strip().upper()
        apply_fixed_atoms_to_document(merged, sorted(current_structure.fixed_indices), components=comp)

    return sanitize_cp2k_template_conflicts(merged, structure=current_structure)
