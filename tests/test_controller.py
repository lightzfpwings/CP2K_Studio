"""Pure-Python unit tests for DocumentController, CommandStack, and SSOT sync."""

from __future__ import annotations

from pathlib import Path
from typing import List

from cp2k_studio.core import ChangeEvent, CP2KEngine, DocumentController, SyncSource

MINIMAL_INP = """# User comment
&GLOBAL
  PROJECT demo
  RUN_TYPE ENERGY
&END GLOBAL

&FORCE_EVAL
  METHOD Quickstep
  &DFT
    &MGRID
      CUTOFF 400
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
      ABC 10.0 10.0 10.0
    &END CELL
    &COORD
      O  5.000  5.000  5.000
    &END COORD
    &KIND O
      BASIS_SET DZVP-MOLOPT-SR-GTH-q6
      POTENTIAL GTH-PBE-q6
    &END KIND
  &END SUBSYS
&END FORCE_EVAL
"""


def test_controller_ssot_param_edit_undo_redo() -> None:
    ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
    events: List[ChangeEvent] = []
    ctrl.add_listener(events.append)

    ctrl.new_document(MINIMAL_INP)
    assert not ctrl.state.is_dirty
    assert events[-1].source == SyncSource.LOAD
    assert ctrl.get_parameter("FORCE_EVAL.DFT.MGRID.CUTOFF") == "400"

    changed = ctrl.set_parameter("FORCE_EVAL.DFT.MGRID.CUTOFF", "550", source=SyncSource.FORM)
    assert changed is True
    assert ctrl.state.is_dirty
    assert events[-1].source == SyncSource.FORM
    assert ctrl.get_parameter("FORCE_EVAL.DFT.MGRID.CUTOFF") == "550"
    assert "# User comment" in ctrl.state.text
    assert ctrl.undo_stack.can_undo

    assert ctrl.undo() is True
    assert events[-1].source == SyncSource.UNDO
    assert ctrl.get_parameter("FORCE_EVAL.DFT.MGRID.CUTOFF") == "400"
    assert not ctrl.state.is_dirty

    assert ctrl.redo() is True
    assert events[-1].source == SyncSource.REDO
    assert ctrl.get_parameter("FORCE_EVAL.DFT.MGRID.CUTOFF") == "550"


def test_controller_delete_parameter_and_find_section() -> None:
    ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
    ctrl.new_document(MINIMAL_INP)

    kind_o = ctrl.find_section("FORCE_EVAL.SUBSYS.KIND[O]")
    assert kind_o is not None
    assert kind_o.param == "O"

    assert ctrl.set_parameter("FORCE_EVAL.DFT.MGRID.REL_CUTOFF", "60")
    assert ctrl.get_parameter("FORCE_EVAL.DFT.MGRID.REL_CUTOFF") == "60"

    assert ctrl.delete_parameter("FORCE_EVAL.DFT.MGRID.REL_CUTOFF")
    assert ctrl.get_parameter("FORCE_EVAL.DFT.MGRID.REL_CUTOFF") is None


def test_controller_typing_merge_and_loop_guard() -> None:
    ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
    ctrl.new_document(MINIMAL_INP)

    reentrant_calls = 0

    def bad_listener(ev: ChangeEvent) -> None:
        nonlocal reentrant_calls
        if ev.source == SyncSource.EDITOR and reentrant_calls == 0:
            reentrant_calls += 1
            # Re-entrant call while dispatching must not cause infinite recursion
            ctrl.select_section("GLOBAL")

    ctrl.add_listener(bad_listener)

    ctrl.update_text(MINIMAL_INP + "\n# edit 1\n", source=SyncSource.EDITOR)
    ctrl.update_text(MINIMAL_INP + "\n# edit 1\n# edit 2\n", source=SyncSource.EDITOR)

    # Consecutive rapid typing bursts coalesce into one undo entry
    assert ctrl.undo_stack.depth == 1
    assert ctrl.undo() is True
    assert ctrl.state.text == MINIMAL_INP


def test_controller_open_save_roundtrip(tmp_path: Path) -> None:
    src = tmp_path / "water.inp"
    src.write_text(MINIMAL_INP, encoding="utf-8")

    ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
    ctrl.open_file(src)
    assert ctrl.state.file_path == src.resolve()
    assert not ctrl.state.is_dirty

    ctrl.set_parameter("GLOBAL.PROJECT", "water_updated")
    assert ctrl.state.is_dirty

    ctrl.save_file()
    assert not ctrl.state.is_dirty
    assert "PROJECT water_updated" in src.read_text(encoding="utf-8")


def test_controller_diagnostics_detect_missing_kind() -> None:
    broken = MINIMAL_INP.replace("O  5.000  5.000  5.000", "O  5.000  5.000  5.000\n      Fe 1.0 1.0 1.0")
    ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
    ctrl.new_document(broken)
    codes = {d.code for d in ctrl.state.diagnostics}
    assert "SEM007" in codes
    assert ctrl.state.error_count >= 1
