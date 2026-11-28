"""Verify every bundled file in Examples/ opens and parses cleanly in CP2K Studio."""

from __future__ import annotations

from pathlib import Path

from cp2k_studio.core import (
    CP2KEngine,
    DocumentController,
    evaluate_molden_orbital,
    import_structure_file,
    parse_molden_file,
)

EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "Examples"


def test_examples_structures_import_cleanly() -> None:
    expected = {
        "01_water_molecule.xyz": (3, "H2O", False),
        "02_benzene_molecule.xyz": (12, "C6H6", False),
        "03_ethanol_molecule.xyz": (9, "C2H6O", False),
        "04_silicon_diamond.cif": (8, "Si8", True),
        "05_graphene_sheet.cif": (2, "C2", True),
        "06_nacl_rocksalt.cif": (8, "Cl4Na4", True),
        "07_pt111_slab_co.vasp": (14, "COPt12", True),
    }
    for fname, (natoms, formula, has_cell) in expected.items():
        fpath = EXAMPLES_DIR / fname
        assert fpath.is_file(), f"Missing example file: {fname}"
        st = import_structure_file(fpath)
        assert st.natoms == natoms, f"{fname}: expected {natoms} atoms, got {st.natoms}"
        assert st.formula == formula, f"{fname}: expected formula {formula}, got {st.formula}"
        assert st.has_cell == has_cell, f"{fname}: expected has_cell={has_cell}"


def test_examples_cp2k_inputs_parse_with_zero_errors() -> None:
    ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
    for fname, expected_atoms in (
        ("08_water_geo_opt.inp", 3),
        ("09_silicon_cell_opt.inp", 8),
    ):
        fpath = EXAMPLES_DIR / fname
        assert fpath.is_file(), f"Missing example input: {fname}"
        text = fpath.read_text(encoding="utf-8")
        assert text.index("&SUBSYS") < text.index("&DFT")
        ctrl.new_document(text)
        errors = [d for d in ctrl.state.diagnostics if d.severity.lower() == "error"]
        assert errors == [], f"{fname} validation errors: {errors}"
        assert ctrl.state.structure.natoms == expected_atoms


def test_examples_molden_orbitals_parse_and_evaluate() -> None:
    fpath = EXAMPLES_DIR / "10_water_orbitals.molden"
    assert fpath.is_file()
    molden = parse_molden_file(fpath)
    assert molden.structure.natoms == 3
    assert len(molden.mos) == 3
    grid = evaluate_molden_orbital(molden, molden.default_mo_index, grid_points=24, padding_ang=2.5)
    assert grid.values.ndim == 3
    assert grid.is_signed is True
