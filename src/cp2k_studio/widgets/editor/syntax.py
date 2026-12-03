"""CP2K input file syntax highlighter for QPlainTextEdit."""

from __future__ import annotations

import re
from typing import List, Tuple

from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat

from cp2k_studio.widgets.themes import EditorPalette


def _make_format(
    color: str,
    *,
    weight: QFont.Weight = QFont.Weight.Normal,
    bold: bool = False,
    italic: bool = False,
) -> QTextCharFormat:
    fmt = QTextCharFormat()
    fmt.setForeground(QColor(color))
    if bold and weight == QFont.Weight.Normal:
        weight = QFont.Weight.DemiBold
    if weight != QFont.Weight.Normal:
        fmt.setFontWeight(weight)
    if italic:
        fmt.setFontItalic(True)
    return fmt


class CP2KSyntaxHighlighter(QSyntaxHighlighter):
    """Highlights CP2K sections, preprocessor directives, units, numbers, variables, and comments."""

    _RE_SECTION = re.compile(r"^\s*(&(?:END\b(?:\s+[A-Za-z0-9_]+)?|[A-Za-z0-9_]+))", re.IGNORECASE)
    _RE_DIRECTIVE = re.compile(r"^\s*(@(?:SET|INCLUDE|IF|ELSE|ENDIF|PRINT))\b", re.IGNORECASE)
    _RE_KEYWORD = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_\-]*)")
    _RE_VARIABLE = re.compile(r"\$\{[^}]+\}|\$[A-Za-z_][A-Za-z0-9_]*")
    _RE_UNIT = re.compile(r"\[[^\]]+\]")
    _RE_BOOLEAN = re.compile(r"\b(\.TRUE\.|\.FALSE\.|TRUE|FALSE|ON|OFF|YES|NO)\b", re.IGNORECASE)
    _RE_NUMBER = re.compile(r"(?<![A-Za-z0-9_])[+-]?(?:\d+\.?\d*|\.\d+)(?:[EeDd][+-]?\d+)?(?![A-Za-z0-9_])")
    _RE_STRING = re.compile(r'"[^"]*"|\'[^\']*\'')
    _RE_COMMENT = re.compile(r"[#!].*$")

    def __init__(self, document, palette: EditorPalette) -> None:
        super().__init__(document)
        self._palette = palette
        self._build_formats()

    def set_palette(self, palette: EditorPalette) -> None:
        self._palette = palette
        self._build_formats()
        self.rehighlight()

    def _build_formats(self) -> None:
        p = self._palette
        self._fmt_section = _make_format(p.section_fg, weight=QFont.Weight.DemiBold)
        self._fmt_directive = _make_format(p.directive_fg, weight=QFont.Weight.DemiBold)
        self._fmt_keyword = _make_format(p.keyword_fg)
        self._fmt_variable = _make_format(p.variable_fg)
        self._fmt_unit = _make_format(p.unit_fg, italic=True)
        self._fmt_boolean = _make_format(p.boolean_fg)
        self._fmt_number = _make_format(p.number_fg)
        self._fmt_string = _make_format(p.string_fg)
        self._fmt_comment = _make_format(p.comment_fg, italic=True)

        self._inline_rules: List[Tuple[re.Pattern[str], QTextCharFormat]] = [
            (self._RE_UNIT, self._fmt_unit),
            (self._RE_NUMBER, self._fmt_number),
            (self._RE_BOOLEAN, self._fmt_boolean),
            (self._RE_STRING, self._fmt_string),
            (self._RE_VARIABLE, self._fmt_variable),
        ]

    def highlightBlock(self, text: str) -> None:
        if not text:
            return

        comment_match = self._RE_COMMENT.search(text)
        code_end = comment_match.start() if comment_match else len(text)
        code_part = text[:code_end]

        sec_m = self._RE_SECTION.match(code_part)
        dir_m = self._RE_DIRECTIVE.match(code_part) if not sec_m else None

        if sec_m:
            self.setFormat(sec_m.start(1), sec_m.end(1) - sec_m.start(1), self._fmt_section)
        elif dir_m:
            self.setFormat(dir_m.start(1), dir_m.end(1) - dir_m.start(1), self._fmt_directive)
        else:
            kw_m = self._RE_KEYWORD.match(code_part)
            if kw_m:
                self.setFormat(kw_m.start(1), kw_m.end(1) - kw_m.start(1), self._fmt_keyword)

        for pattern, fmt in self._inline_rules:
            for m in pattern.finditer(code_part):
                # Do not override the leading keyword/section/directive token
                if sec_m and m.start() < sec_m.end(1):
                    continue
                if dir_m and m.start() < dir_m.end(1):
                    continue
                self.setFormat(m.start(), m.end() - m.start(), fmt)

        if comment_match:
            self.setFormat(
                comment_match.start(),
                len(text) - comment_match.start(),
                self._fmt_comment,
            )
