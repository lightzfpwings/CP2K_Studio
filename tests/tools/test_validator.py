"""Tests for CP2K semantic, CP2K 2025/2026 deprecation, and XML schema validator."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cp2k_studio.tools.validator import CP2KXmlSchema, validate_text


class TestValidator(unittest.TestCase):
    def test_ot_incompatibilities_and_missing_kind(self) -> None:
        src = (
            "&GLOBAL\n"
            "  PROJECT bad\n"
            "  RUN_TYPE CELL_OPT\n"
            "&END GLOBAL\n"
            "&FORCE_EVAL\n"
            "  METHOD QS\n"
            "  &SUBSYS\n"
            "    &COORD\n"
            "      C 0.0 0.0 0.0\n"
            "      Fe 1.0 0.0 0.0\n"
            "    &END COORD\n"
            "    &KIND C\n"
            "      POTENTIAL_TYPE GTH-PBE\n"
            "    &END KIND\n"
            "  &END SUBSYS\n"
            "  &DFT\n"
            "    &KPOINTS\n"
            "      SCHEME MONKHORST-PACK 2 2 2\n"
            "    &END KPOINTS\n"
            "    &SCF\n"
            "      ADDED_MOS 10\n"
            "      EPS_SCF 1.0E-05\n"
            "      &OT\n"
            "        MINIMIZER CG\n"
            "      &END OT\n"
            "      &DIAGONALIZATION\n"
            "        ALGORITHM STANDARD\n"
            "      &END DIAGONALIZATION\n"
            "      &SMEAR\n"
            "        METHOD QS\n"
            "      &END SMEAR\n"
            "      &OUTER_SCF\n"
            "        EPS_SCF 1.0E-06\n"
            "      &END OUTER_SCF\n"
            "    &END SCF\n"
            "    &PRINT\n"
            "      &MO_MOLDEN\n"
            "        NDIGITS 9\n"
            "      &END MO_MOLDEN\n"
            "    &END PRINT\n"
            "  &END DFT\n"
            "&END FORCE_EVAL\n"
        )
        diags, _, _ = validate_text(src)
        codes = {d.code for d in diags}
        for code in ("SEM001", "SEM002", "SEM003", "SEM004", "SEM005", "SEM006", "SEM007", "SEM008", "SEM010", "DEP003"):
            self.assertIn(code, codes)

    def test_cp2k_2026_deprecations(self) -> None:
        src = (
            "&GLOBAL\n"
            "  PROJECT old2024\n"
            "  RUN_TYPE CELL_OPT\n"
            "&END GLOBAL\n"
            "&FORCE_EVAL\n"
            "  METHOD QS\n"
            "  STRESS_TENSOR ANALYTICAL\n"
            "  &DFT\n"
            "    SINGLE_PRECISION_MATRICES T\n"
            "    &SCF\n"
            "      &MIXING\n"
            "        METHOD BROYDEN_MIXING_NEW\n"
            "      &END MIXING\n"
            "    &END SCF\n"
            "  &END DFT\n"
            "&END FORCE_EVAL\n"
            "&MOTION\n"
            "  &CELL_OPT\n"
            "    TYPE DIRECT_CELL_OPT\n"
            "  &END CELL_OPT\n"
            "  &MD\n"
            "    &REFTRAJ\n"
            "      EVAL_ENERGY_FORCES T\n"
            "    &END REFTRAJ\n"
            "  &END MD\n"
            "&END MOTION\n"
        )
        diags, _, _ = validate_text(src)
        codes = {d.code for d in diags}
        self.assertIn("DEP001", codes)
        self.assertIn("DEP002", codes)
        self.assertIn("DEP004", codes)

    def test_optional_xml_schema_validation(self) -> None:
        xml_content = """<CP2K_INPUT>
  <SECTION>
    <NAME>GLOBAL</NAME>
    <KEYWORD><NAME>PROJECT</NAME></KEYWORD>
    <KEYWORD><NAME>RUN_TYPE</NAME></KEYWORD>
  </SECTION>
</CP2K_INPUT>
"""
        with tempfile.TemporaryDirectory() as tmp:
            xml_path = Path(tmp) / "cp2k.xml"
            xml_path.write_text(xml_content, encoding="utf-8")
            schema = CP2KXmlSchema.from_file(xml_path)
            src = "&GLOBAL\n  PROJECT ok\n  TYPO_KEY 123\n&END GLOBAL\n&UNKNOWN_ROOT\n&END UNKNOWN_ROOT\n"
            diags, _, _ = validate_text(src, schema=schema)
            codes = {d.code for d in diags}
            self.assertIn("SCH001", codes)
            self.assertIn("SCH002", codes)


if __name__ == "__main__":
    unittest.main()
