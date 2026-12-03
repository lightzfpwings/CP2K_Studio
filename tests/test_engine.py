"""Unit tests for CP2KEngine lossless facade over cp2k_studio.core.inp."""

from __future__ import annotations

from cp2k_studio.core.document import CP2KEngine, build_section_path, format_section_segment

SAMPLE_INP = """# Header comment must stay intact
@SET PROJ water_test

&GLOBAL
  PROJECT ${PROJ}
  RUN_TYPE GEO_OPT
&END GLOBAL

&FORCE_EVAL
  METHOD Quickstep
  &DFT
    &MGRID
      CUTOFF 400 # keep inline comment
      REL_CUTOFF 50
    &END MGRID
    &SCF
      EPS_SCF 1.0E-6
      &OT
        MINIMIZER DIIS
      &END OT
    &END SCF
  &END DFT
  &SUBSYS
    &CELL
      ABC   10.000   10.000   10.000
    &END CELL
    &COORD
      O     5.000000     5.000000     5.000000
      H     5.757000     5.586000     5.000000
    &END COORD
    &KIND O
      BASIS_SET DZVP-MOLOPT-SR-GTH-q6
      POTENTIAL GTH-PBE-q6
    &END KIND
    &KIND H
      BASIS_SET DZVP-MOLOPT-SR-GTH-q1
      POTENTIAL GTH-PBE-q1
    &END KIND
  &END SUBSYS
&END FORCE_EVAL
"""


def test_section_path_helpers() -> None:
    assert format_section_segment("kind", "O") == "KIND[O]"
    assert format_section_segment("scf", None) == "SCF"
    assert (
        build_section_path([("FORCE_EVAL", None), ("SUBSYS", None), ("KIND", "O")])
        == "FORCE_EVAL.SUBSYS.KIND[O]"
    )


def test_engine_preserves_comments_directives_and_coord_alignment() -> None:
    engine = CP2KEngine()
    new_text, changes = engine.set_parameter(SAMPLE_INP, "FORCE_EVAL.DFT.MGRID.CUTOFF", "600")
    assert len(changes) == 1
    assert "CUTOFF 600" in new_text
    assert "# Header comment must stay intact" in new_text
    assert "@SET PROJ water_test" in new_text
    assert "O     5.000000     5.000000     5.000000" in new_text


def test_engine_inspect_validate_and_expand() -> None:
    engine = CP2KEngine()
    val = engine.validate(SAMPLE_INP)
    assert val.detection.task == "geo_opt"
    assert val.detection.solver == "ot"
    assert val.variables["PROJ"] == "water_test"

    expanded = engine.expand_text(SAMPLE_INP)
    assert "PROJECT water_test" in expanded.expanded_text
    assert "@SET" not in expanded.expanded_text


def test_engine_ast_dict_format_delete_and_diff() -> None:
    engine = CP2KEngine()
    doc = engine.parse(SAMPLE_INP)
    ast_dict = engine.to_ast_dict(doc)
    assert [c["name"] for c in ast_dict["children"] if c["type"] == "section"] == ["GLOBAL", "FORCE_EVAL"]

    deleted_text, changes = engine.delete_parameter(SAMPLE_INP, "FORCE_EVAL.DFT.MGRID.REL_CUTOFF")
    assert len(changes) == 1
    assert "REL_CUTOFF" not in deleted_text
    assert "# Header comment must stay intact" in deleted_text

    diff = engine.unified_diff(SAMPLE_INP, deleted_text, label="sample.inp")
    assert "-      REL_CUTOFF 50" in diff
