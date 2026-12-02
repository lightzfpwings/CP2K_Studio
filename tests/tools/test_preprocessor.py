"""Tests for CP2K preprocessor (@SET, @INCLUDE, @IF/@ELSE/@ENDIF, ${VAR})."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cp2k_studio.tools.preprocessor import preprocess_file, preprocess_text


class TestPreprocessor(unittest.TestCase):
    def test_set_and_recursive_variable_expansion_with_defaults(self) -> None:
        src = (
            "@set BASE 500\n"
            "@SET CUT ${BASE}\n"
            "&FORCE_EVAL\n"
            "  &DFT\n"
            "    &MGRID\n"
            "      CUTOFF $CUT\n"
            "      REL_CUTOFF ${REL-50}\n"
            "    &END MGRID\n"
            "  &END DFT\n"
            "&END FORCE_EVAL\n"
        )
        res = preprocess_text(src)
        self.assertEqual(res.diagnostics, [])
        self.assertIn("CUTOFF 500", res.text)
        self.assertIn("REL_CUTOFF 50", res.text)

    def test_undefined_and_invalid_var_names(self) -> None:
        src = "@SET 1BAD foo\n&GLOBAL\n  PROJECT ${MISSING_VAR}\n&END GLOBAL\n"
        res = preprocess_text(src)
        codes = {d.code for d in res.diagnostics}
        self.assertIn("PP001", codes)
        self.assertIn("PP002", codes)

    def test_if_else_endif_and_nesting_forbidden(self) -> None:
        src = (
            "@SET MODE OT\n"
            "@IF ${MODE} == OT\n"
            "  MINIMIZER CG\n"
            "@ELSE\n"
            "  ALGORITHM STANDARD\n"
            "@ENDIF\n"
            "@IF ${MODE} /= DIIS\n"
            "  OK_NEQ T\n"
            "@ENDIF\n"
            "@IF 0\n"
            "  SHOULD_SKIP T\n"
            "@ENDIF\n"
        )
        res = preprocess_text(src)
        self.assertEqual(res.diagnostics, [])
        self.assertIn("MINIMIZER CG", res.text)
        self.assertNotIn("ALGORITHM STANDARD", res.text)
        self.assertIn("OK_NEQ T", res.text)
        self.assertNotIn("SHOULD_SKIP", res.text)

        nested = "@IF 1\n@IF 1\nX 1\n@ENDIF\n@ENDIF\n"
        self.assertIn("PP010", {d.code for d in preprocess_text(nested).diagnostics})

    def test_include_and_recursive_include_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inc = root / "coord block.inc"
            inc.write_text("&COORD\n  H 0.0 0.0 0.0\n&END COORD\n", encoding="utf-8")
            main_inp = root / "main.inp"
            main_inp.write_text(
                "@SET SUB 'coord block.inc'\n"
                "&FORCE_EVAL\n"
                "  &SUBSYS\n"
                "    @INCLUDE ${SUB}\n"
                "  &END SUBSYS\n"
                "&END FORCE_EVAL\n",
                encoding="utf-8",
            )
            res = preprocess_file(main_inp)
            self.assertEqual(res.diagnostics, [])
            self.assertIn("H 0.0 0.0 0.0", res.text)
            self.assertEqual(len(res.included_files), 1)

            a = root / "a.inc"
            b = root / "b.inc"
            a.write_text("@INCLUDE 'b.inc'\n", encoding="utf-8")
            b.write_text("@INCLUDE 'a.inc'\n", encoding="utf-8")
            self.assertIn("PP008", {d.code for d in preprocess_file(a).diagnostics})


if __name__ == "__main__":
    unittest.main()
