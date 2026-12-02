"""Unit tests for CP2K <-> ASE structure bridge, cell/coord parsing, fixed atoms, and geometry math."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from cp2k_studio.core import (
    CP2KEngine,
    DocumentController,
    StructureData,
    build_display_scene,
    compute_bonds,
    compute_periodic_bonds,
    format_fixed_atoms_list,
    measure_angle,
    measure_distance,
    parse_fixed_atoms_list,
    should_auto_complete_bonds,
)

SCALED_INP = """&GLOBAL
  PROJECT si_test
  RUN_TYPE ENERGY
&END GLOBAL
&FORCE_EVAL
  METHOD Quickstep
  &SUBSYS
    &CELL
      ABC 5.43 5.43 5.43
      ALPHA_BETA_GAMMA 90.0 90.0 90.0
      PERIODIC XYZ
    &END CELL
    &COORD
      SCALED T
      Si1 0.00 0.00 0.00
      Si1 0.25 0.25 0.25
    &END COORD
    &KIND Si1
      ELEMENT Si
      BASIS_SET DZVP-MOLOPT-SR-GTH-q4
      POTENTIAL GTH-PBE-q4
    &END KIND
  &END SUBSYS
&END FORCE_EVAL
&MOTION
  &CONSTRAINT
    &FIXED_ATOMS
      COMPONENTS_TO_FIX XYZ
      LIST 1..2
    &END FIXED_ATOMS
  &END CONSTRAINT
&END MOTION
"""


def test_parse_and_format_fixed_atoms_ranges() -> None:
    indices = parse_fixed_atoms_list(["1..4", "7", "10..12"])
    assert indices == {0, 1, 2, 3, 6, 9, 10, 11}
    assert format_fixed_atoms_list(indices) == "1..4 7 10..12"


def test_extract_scaled_coords_abc_cell_and_fixed_atoms() -> None:
    ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
    ctrl.new_document(SCALED_INP)
    st = ctrl.state.structure

    assert st.natoms == 2
    assert st.symbols == ["Si", "Si"]
    assert st.has_cell
    assert st.pbc == (True, True, True)
    assert st.fixed_indices == {0, 1}
    np.testing.assert_allclose(st.positions[1], [1.3575, 1.3575, 1.3575], atol=1e-4)

    d = measure_distance(st.positions, 0, 1)
    assert pytest.approx(d, abs=1e-3) == np.linalg.norm([1.3575, 1.3575, 1.3575])
    assert compute_bonds(st) == [(0, 1)]


def test_import_export_structure_roundtrip_and_undo(tmp_path: Path) -> None:
    xyz = tmp_path / "water.xyz"
    xyz.write_text(
        "3\nWater molecule\nO 0.0 0.0 0.0\nH 0.757 0.586 0.0\nH -0.757 0.586 0.0\n",
        encoding="utf-8",
    )

    ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
    ctrl.new_document(SCALED_INP)
    imported = ctrl.import_structure(xyz)

    assert imported.natoms == 3
    assert imported.formula == "H2O"
    assert imported.formula_pretty == "H₂O"
    assert set(imported.symbols) == {"O", "H"}
    assert "&KIND O" in ctrl.state.text
    assert "&KIND H" in ctrl.state.text

    ang = measure_angle(imported.positions, 1, 0, 2)
    assert 103.0 < ang < 106.0

    # Export to CIF/XYZ
    out_xyz = tmp_path / "exported.xyz"
    ctrl.export_structure(out_xyz)
    assert out_xyz.is_file()

    # Undo restores original Si structure
    assert ctrl.undo() is True
    assert ctrl.state.structure.symbols == ["Si", "Si"]


def test_set_fixed_atoms_updates_cp2k_input() -> None:
    ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
    ctrl.new_document(SCALED_INP)
    ctrl.set_fixed_atoms([0], components="Z")
    assert ctrl.state.structure.fixed_indices == {0}
    assert "COMPONENTS_TO_FIX Z" in ctrl.state.text
    assert "LIST 1" in ctrl.state.text

    ctrl.set_fixed_atoms([])
    assert ctrl.state.structure.fixed_indices == set()


def test_extract_forcefield_charges_from_cp2k_input() -> None:
    charged_inp = """&GLOBAL
  PROJECT charged_co2
  RUN_TYPE ENERGY
&END GLOBAL
&FORCE_EVAL
  METHOD FIST
  &MM
    &FORCEFIELD
      &CHARGE
        ATOM C
        CHARGE +0.84
      &END CHARGE
      &CHARGE
        ATOM O
        CHARGE -0.42
      &END CHARGE
    &END FORCEFIELD
  &END MM
  &SUBSYS
    &CELL
      ABC 12.0 12.0 12.0
    &END CELL
    &COORD
      C  0.000  0.000  0.000
      O  1.162  0.000  0.000
      O -1.162  0.000  0.000
    &END COORD
  &END SUBSYS
&END FORCE_EVAL
"""
    ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
    ctrl.new_document(charged_inp)
    st = ctrl.state.structure
    assert len(st.charges) == 3
    assert pytest.approx(st.charges[0], abs=1e-6) == 0.84
    assert pytest.approx(st.charges[1], abs=1e-6) == -0.42
    assert pytest.approx(st.charges[2], abs=1e-6) == -0.42


def test_parse_real_sibling_cof_test_inp() -> None:
    sample = Path(__file__).resolve().parent / "fixtures" / "Test.inp"
    if not sample.is_file():
        pytest.skip("Test fixture tests/fixtures/Test.inp not available")

    ctrl = DocumentController(CP2KEngine())
    ctrl.open_file(sample)
    st = ctrl.state.structure
    assert st.natoms > 100
    assert st.has_cell
    a, b, c, alpha, beta, gamma, vol = st.cell_lengths_angles()
    assert a > 40.0 and b > 40.0 and 7.5 < c < 8.5
    assert 115.0 < gamma < 125.0
    assert vol > 10000.0
    bonds = compute_bonds(st)
    assert len(bonds) > 100

    # Periodic bond perception & completion on real COF structure
    pbc_bonds = compute_periodic_bonds(st)
    cross_bonds = [b for b in pbc_bonds if b[2] != (0, 0, 0)]
    assert len(cross_bonds) > 0
    assert should_auto_complete_bonds(st, pbc_bonds) is True

    raw_scene = build_display_scene(st, repeat=(1, 1, 1), complete_bonds=False, pbc_bonds=pbc_bonds)
    whole_scene = build_display_scene(st, repeat=(1, 1, 1), complete_bonds=True, pbc_bonds=pbc_bonds)
    assert len(raw_scene.symbols) == st.natoms
    assert len(whole_scene.symbols) > st.natoms  # completed severed rings across boundaries
    assert len(whole_scene.bonds) > len(raw_scene.bonds)
    # Every displayed atom in complete mode must have at least 1 bond (no floating detached H atoms!)
    deg = [0] * len(whole_scene.symbols)
    for i, j in whole_scene.bonds:
        deg[i] += 1
        deg[j] += 1
    assert min(deg) >= 1

    # Supercell 2x1x1 must connect adjacent tiles across the periodic boundary
    sc_scene = build_display_scene(st, repeat=(2, 1, 1), complete_bonds=False, pbc_bonds=pbc_bonds)
    assert len(sc_scene.symbols) == 2 * st.natoms
    assert len(sc_scene.bonds) > 2 * len(raw_scene.bonds)


def test_pbc_bonds_unwrap_split_molecule_without_duplication() -> None:
    # Water molecule split across x=0/10 periodic boundary: O at x=0.20, H1 at x=9.443, H2 at x=0.957
    st = StructureData(
        symbols=["O", "H", "H"],
        kinds=["O", "H", "H"],
        positions=np.array(
            [
                [0.200, 5.000, 5.000],
                [9.443, 5.586, 5.000],
                [0.957, 5.586, 5.000],
            ],
            dtype=float,
        ),
        cell=np.diag([10.0, 10.0, 10.0]),
        pbc=(True, True, True),
    )
    assert len(compute_bonds(st)) == 1  # H1 is wrapped across boundary
    pbc_bonds = compute_periodic_bonds(st)
    assert len(pbc_bonds) == 2

    scene = build_display_scene(st, repeat=(1, 1, 1), complete_bonds=True, pbc_bonds=pbc_bonds)
    # 0D finite molecule unwraps completely with ZERO duplicate atoms and both O-H bonds intact!
    assert len(scene.symbols) == 3
    assert len(scene.bonds) == 2
    assert all(r == 0 for r in scene.roles)
    d1 = float(np.linalg.norm(scene.positions[1] - scene.positions[0]))
    d2 = float(np.linalg.norm(scene.positions[2] - scene.positions[0]))
    assert pytest.approx(d1, abs=1e-2) == 0.957
    assert pytest.approx(d2, abs=1e-2) == 0.957
    assert should_auto_complete_bonds(st, pbc_bonds) is True


def test_should_auto_complete_bonds_rules() -> None:
    cell = np.diag([10.0, 10.0, 10.0])

    # 1. Intact H2O completely inside cell -> no isolated atoms -> False
    st_inside = StructureData(
        symbols=["O", "H", "H"],
        kinds=["O", "H", "H"],
        positions=np.array([[5.0, 5.0, 5.0], [5.757, 5.586, 5.0], [4.243, 5.586, 5.0]]),
        cell=cell,
        pbc=(True, True, True),
    )
    assert should_auto_complete_bonds(st_inside) is False

    # 2. Isolated atom (intra_deg == 0) that bonds after periodic expansion -> True
    st_split = StructureData(
        symbols=["O", "H", "H"],
        kinds=["O", "H", "H"],
        positions=np.array([[0.200, 5.0, 5.0], [9.443, 5.586, 5.0], [0.957, 5.586, 5.0]]),
        cell=cell,
        pbc=(True, True, True),
    )
    assert should_auto_complete_bonds(st_split) is True

    # 3. True isolated monatomic species (unbonded even after periodic expansion) -> False
    st_guest = StructureData(
        symbols=["O", "H", "H", "Ar"],
        kinds=["O", "H", "H", "Ar"],
        positions=np.array(
            [
                [5.0, 5.0, 5.0],
                [5.757, 5.586, 5.0],
                [4.243, 5.586, 5.0],
                [1.0, 1.0, 1.0],
            ]
        ),
        cell=cell,
        pbc=(True, True, True),
    )
    assert should_auto_complete_bonds(st_guest) is False

    # 4. Atom protruding outside unit cell with >= 1 intra-cell bond -> must NOT complete (False)
    st_out_bonded = StructureData(
        symbols=["O", "H", "H"],
        kinds=["O", "H", "H"],
        positions=np.array([[9.8, 5.0, 5.0], [10.557, 5.586, 5.0], [9.043, 5.586, 5.0]]),
        cell=cell,
        pbc=(True, True, True),
    )
    assert should_auto_complete_bonds(st_out_bonded) is False

    # 5. Even if another atom is isolated across PBC, an out-of-cell bonded atom vetoes auto-complete -> False
    st_mixed = StructureData(
        symbols=["O", "H", "H", "O", "H", "H"],
        kinds=["O", "H", "H", "O", "H", "H"],
        positions=np.array(
            [
                [0.200, 2.0, 5.0],
                [9.443, 2.586, 5.0],
                [0.957, 2.586, 5.0],
                [9.800, 7.0, 5.0],
                [10.557, 7.586, 5.0],
                [9.043, 7.586, 5.0],
            ]
        ),
        cell=cell,
        pbc=(True, True, True),
    )
    assert should_auto_complete_bonds(st_mixed) is False


def test_universal_input_file_recognition_and_non_periodic_cubic_cell(tmp_path: Path) -> None:
    from cp2k_studio.core import (
        apply_centered_cubic_cell,
        compute_non_periodic_cubic_cell_size,
        detect_input_file_kind,
        import_structure_file,
        is_structure_missing_periodicity,
    )

    # 1. XYZ (non-periodic)
    xyz = tmp_path / "ethanol_frag.xyz"
    xyz.write_text(
        "3\nWater shifted\n"
        "O  10.000  -2.000   1.000\n"
        "H  10.757  -1.414   1.000\n"
        "H   9.243  -1.414   4.000\n",
        encoding="utf-8",
    )
    assert detect_input_file_kind(xyz) == "structure"
    st_xyz = import_structure_file(xyz)
    assert st_xyz.symbols == ["O", "H", "H"]
    assert is_structure_missing_periodicity(st_xyz) is True
    # Spans: dx = 1.514, dy = 0.586, dz = 3.000 -> MAX = 3.000 -> L = 3.000 + 5.0 = 8.000 Å
    assert compute_non_periodic_cubic_cell_size(st_xyz, padding=5.0) == pytest.approx(8.0, abs=1e-6)
    wrapped = apply_centered_cubic_cell(st_xyz, padding=5.0)
    assert wrapped.has_cell
    assert wrapped.pbc == (False, False, False)
    assert np.allclose(wrapped.cell, np.diag([8.0, 8.0, 8.0]), atol=1e-6)
    # Bounding-box center sits strictly at (L/2, L/2, L/2) = (4.0, 4.0, 4.0)
    bbox_center = 0.5 * (wrapped.positions.min(axis=0) + wrapped.positions.max(axis=0))
    assert np.allclose(bbox_center, [4.0, 4.0, 4.0], atol=1e-6)
    # Longest axis (Z) has exact 2.5 Å clearance on both sides
    assert wrapped.positions[:, 2].min() == pytest.approx(2.5, abs=1e-6)
    assert wrapped.positions[:, 2].max() == pytest.approx(5.5, abs=1e-6)

    # 2. Gaussian GJF (with freeze flag -1 and atomic number 8)
    gjf = tmp_path / "water.gjf"
    gjf.write_text(
        "%chk=water.chk\n"
        "#p B3LYP/6-31G* opt\n\n"
        "Gaussian Water\n\n"
        "0 1\n"
        "8   -1   0.000000   0.000000   0.117300\n"
        "H    0   0.000000   0.757200  -0.469200\n"
        "H    0   0.000000  -0.757200  -0.469200\n\n",
        encoding="utf-8",
    )
    assert detect_input_file_kind(gjf) == "structure"
    st_gjf = import_structure_file(gjf)
    assert st_gjf.symbols == ["O", "H", "H"]
    assert is_structure_missing_periodicity(st_gjf) is True

    # 3. SDF (V2000 non-periodic)
    sdf = tmp_path / "water.sdf"
    sdf.write_text(
        "Water\n  CP2K_Studio\n\n"
        "  3  2  0  0  0  0  0  0  0  0999 V2000\n"
        "    0.0000    0.0000    0.1173 O   0  0  0  0  0  0  0  0  0  0  0  0\n"
        "    0.0000    0.7572   -0.4692 H   0  0  0  0  0  0  0  0  0  0  0  0\n"
        "    0.0000   -0.7572   -0.4692 H   0  0  0  0  0  0  0  0  0  0  0  0\n"
        "  1  2  1  0\n"
        "  1  3  1  0\n"
        "M  END\n$$$$\n",
        encoding="utf-8",
    )
    assert detect_input_file_kind(sdf) == "structure"
    st_sdf = import_structure_file(sdf)
    assert st_sdf.symbols == ["O", "H", "H"]
    assert is_structure_missing_periodicity(st_sdf) is True

    # 4. PDB with dummy 1x1x1 CRYST1 -> detected as non-periodic
    pdb_non_per = tmp_path / "water_dummy.pdb"
    pdb_non_per.write_text(
        "CRYST1    1.000    1.000    1.000  90.00  90.00  90.00 P 1           1\n"
        "ATOM      1  O   HOH A   1       0.000   0.000   0.117  1.00  0.00           O\n"
        "ATOM      2  H1  HOH A   1       0.000   0.757  -0.469  1.00  0.00           H\n"
        "ATOM      3  H2  HOH A   1       0.000  -0.757  -0.469  1.00  0.00           H\n"
        "END\n",
        encoding="utf-8",
    )
    assert detect_input_file_kind(pdb_non_per) == "structure"
    st_pdb = import_structure_file(pdb_non_per)
    assert st_pdb.symbols == ["O", "H", "H"]
    assert is_structure_missing_periodicity(st_pdb) is True

    # 5. Sybyl MOL2 (non-periodic)
    mol2 = tmp_path / "water.mol2"
    mol2.write_text(
        "@<TRIPOS>MOLECULE\nwater\n3 2 0 0 0\nSMALL\nGASTEIGER\n\n"
        "@<TRIPOS>ATOM\n"
        "  1 O1  0.0000  0.0000  0.1173 O.3  1 HOH -0.820\n"
        "  2 H1  0.0000  0.7572 -0.4692 H    1 HOH  0.410\n"
        "  3 H2  0.0000 -0.7572 -0.4692 H    1 HOH  0.410\n",
        encoding="utf-8",
    )
    assert detect_input_file_kind(mol2) == "structure"
    st_mol2 = import_structure_file(mol2)
    assert st_mol2.symbols == ["O", "H", "H"]
    assert is_structure_missing_periodicity(st_mol2) is True
    assert len(st_mol2.charges) == 3

    # 6. CIF (periodic crystal) -> has periodicity, NOT missing periodicity
    from ase import Atoms
    from ase.io import write as ase_write

    cif = tmp_path / "bulk_cu.cif"
    ase_write(str(cif), Atoms("Cu", positions=[[0, 0, 0]], cell=[3.6, 3.6, 3.6], pbc=True))
    assert detect_input_file_kind(cif) == "structure"
    st_cif = import_structure_file(cif)
    assert st_cif.symbols == ["Cu"]
    assert is_structure_missing_periodicity(st_cif) is False
    assert st_cif.pbc == (True, True, True)

    # 7. CP2K .inp file (even with .txt extension) -> detected as cp2k, and import_structure_file can extract coords
    cp2k_inp = tmp_path / "run.inp"
    cp2k_inp.write_text(
        "&GLOBAL\n  PROJECT demo\n  RUN_TYPE ENERGY\n&END GLOBAL\n"
        "&FORCE_EVAL\n  METHOD Quickstep\n  &SUBSYS\n"
        "    &CELL\n      ABC 10.0 10.0 10.0\n      PERIODIC XYZ\n    &END CELL\n"
        "    &COORD\n      O 5.0 5.0 5.0\n    &END COORD\n"
        "  &END SUBSYS\n&END FORCE_EVAL\n",
        encoding="utf-8",
    )
    assert detect_input_file_kind(cp2k_inp) == "cp2k"
    st_cp2k = import_structure_file(cp2k_inp)
    assert st_cp2k.symbols == ["O"] and st_cp2k.has_cell

    # ORCA .inp is distinguished from CP2K .inp and parsed as a non-periodic structure
    orca_inp = tmp_path / "orca_calc.inp"
    orca_inp.write_text("! B3LYP def2-SVP\n* xyz 0 1\nO 0.0 0.0 0.0\nH 0.757 0.586 0.0\nH -0.757 0.586 0.0\n*\n", encoding="utf-8")
    assert detect_input_file_kind(orca_inp) == "structure"
    st_orca = import_structure_file(orca_inp)
    assert st_orca.symbols == ["O", "H", "H"]
    assert is_structure_missing_periodicity(st_orca) is True
