"""Tests for CP2K parser and formatter."""

from __future__ import annotations

import unittest

from cp2k_studio.tools.parser import FormatOptions, format_document, parse_text


class TestParserFormatter(unittest.TestCase):
    def test_comments_quotes_bare_end_and_case_insensitivity(self) -> None:
        src = (
            "# Multiwfn header\r\n"
            "! Fortran style comment\r\n"
            "&global\r\n"
            "  PROJECT   'my#proj!1'  ! inline comment\r\n"
            "  RUN_TYPE   ENERGY # another comment\r\n"
            "&end\r\n"
        )
        doc = parse_text(src)
        self.assertEqual(doc.diagnostics, [])
        out = format_document(doc, FormatOptions(strip_comments=True, strip_blank_lines=True))
        expected = (
            "&GLOBAL\n"
            "  PROJECT 'my#proj!1'\n"
            "  RUN_TYPE ENERGY\n"
            "&END GLOBAL\n"
        )
        self.assertEqual(out, expected)

    def test_keep_comments_and_blank_lines(self) -> None:
        src = (
            "# top comment\n"
            "&GLOBAL\n"
            "  PROJECT test # inline\n"
            "&END GLOBAL\n"
            "\n"
            "&FORCE_EVAL\n"
            "  METHOD QS\n"
            "&END FORCE_EVAL\n"
        )
        doc = parse_text(src)
        out = format_document(doc, FormatOptions(strip_comments=False, strip_blank_lines=False))
        self.assertIn("# top comment", out)
        self.assertIn("PROJECT test # inline", out)
        self.assertIn("&END GLOBAL\n\n&FORCE_EVAL", out)

    def test_preserve_cell_and_coord_alignment_and_strip_trailing_space(self) -> None:
        src = (
            "&FORCE_EVAL\n"
            "  &SUBSYS\n"
            "    &CELL\n"
            "      A    44.64084317     0.00000000     0.00000000\n"
            "      B   -22.19529085    38.73492341     0.00000000\n"
            "      PERIODIC XYZ # inline comment\n"
            "    &END\n"
            "    &COORD\n"
            "      C          12.46971171   20.04394311    3.97119777\n"
            "      H           5.55519291   23.84672920    4.01109412  ! comment\n"
            "    &END COORD\n"
            "  &END SUBSYS\n"
            "&END FORCE_EVAL\n"
        )
        doc = parse_text(src)
        self.assertEqual(doc.diagnostics, [])
        out = format_document(doc)
        lines = out.splitlines()
        self.assertIn("      A    44.64084317     0.00000000     0.00000000", lines)
        self.assertIn("      PERIODIC XYZ", lines)
        self.assertIn("      C          12.46971171   20.04394311    3.97119777", lines)
        self.assertIn("      H           5.55519291   23.84672920    4.01109412", lines)
        for line in lines:
            self.assertEqual(line, line.rstrip(), f"Trailing space found in: {line!r}")

    def test_line_continuation_and_units(self) -> None:
        src = (
            "&MOTION\n"
            "  &MD\n"
            "    TIMESTEP [fs] \\\n"
            "      0.5\n"
            "  &END MD\n"
            "&END MOTION\n"
        )
        doc = parse_text(src)
        self.assertEqual(doc.diagnostics, [])
        out = format_document(doc)
        self.assertIn("    TIMESTEP [fs] 0.5\n", out)

    def test_syntax_errors_detected(self) -> None:
        src = "&GLOBAL\n  PROJECT broken\n&END FORCE_EVAL\n"
        doc = parse_text(src)
        codes = {d.code for d in doc.diagnostics}
        self.assertIn("SYN002", codes)
        self.assertIn("SYN003", codes)


if __name__ == "__main__":
    unittest.main()
