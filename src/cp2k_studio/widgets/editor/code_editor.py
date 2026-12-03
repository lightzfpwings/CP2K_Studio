"""CP2K code editor with line numbers, syntax highlighting, diagnostic markers, and debounce."""

from __future__ import annotations

from typing import Dict, List, Sequence

from cp2k_studio.core.inp import Diagnostic
from PySide6.QtCore import QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QTextCharFormat, QTextCursor, QTextFormat
from PySide6.QtWidgets import QPlainTextEdit, QTextEdit, QWidget

from .syntax import CP2KSyntaxHighlighter
from cp2k_studio.widgets.themes import (
    LIGHT_PALETTE,
    MONO_FONT_CSS,
    EditorPalette,
    clamp_font_scale,
    get_font_scale,
    make_monospace_font,
)


class _LineNumberArea(QWidget):
    def __init__(self, editor: "CP2KCodeEditor") -> None:
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self._editor.line_number_area_width(), 0)

    def paintEvent(self, event) -> None:
        self._editor.paint_line_number_area(event)


class CP2KCodeEditor(QPlainTextEdit):
    """Line-numbered CP2K editor emitting debounced user edits and displaying diagnostics."""

    user_text_committed = Signal(str)
    cursor_line_changed = Signal(int, int)  # (1-based line, 1-based column)

    def __init__(self, parent=None, *, debounce_ms: int = 300) -> None:
        super().__init__(parent)
        self.setObjectName("codeEditor")
        self._palette: EditorPalette = LIGHT_PALETTE
        self._font_scale: float = get_font_scale()
        self._suppress_signal = False
        self._line_severities: Dict[int, str] = {}
        self._diagnostics: List[Diagnostic] = []

        self.setFont(make_monospace_font(10.5, scale=self._font_scale))
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 2)

        self._line_number_area = _LineNumberArea(self)
        self._highlighter = CP2KSyntaxHighlighter(self.document(), self._palette)

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(debounce_ms)
        self._debounce.timeout.connect(self._flush_user_edit)

        self.blockCountChanged.connect(self._update_line_number_area_width)
        self.updateRequest.connect(self._update_line_number_area)
        self.cursorPositionChanged.connect(self._on_cursor_moved)
        self.textChanged.connect(self._on_text_changed)

        self._update_line_number_area_width(0)
        self.apply_palette(self._palette)

    # ------------------------------------------------------------------
    # Theme & Visuals
    # ------------------------------------------------------------------
    def set_font_scale(self, scale: float) -> None:
        self._font_scale = clamp_font_scale(scale)
        self.apply_palette(self._palette)

    def apply_palette(self, palette: EditorPalette) -> None:
        self._palette = palette
        pt = 10.5 * self._font_scale
        self.setFont(make_monospace_font(10.5, scale=self._font_scale))
        self.setStyleSheet(
            f"QPlainTextEdit {{"
            f" background-color: {palette.background};"
            f" color: {palette.foreground};"
            f" border: 0px;"
            f" font-family: {MONO_FONT_CSS};"
            f" font-size: {pt:.2f}pt;"
            f" font-weight: 400;"
            f" selection-background-color: {palette.accent_fg};"
            f" selection-color: #ffffff;"
            f"}}"
        )
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 2)
        self._update_line_number_area_width(0)
        self._highlighter.set_palette(palette)
        self._refresh_extra_selections()
        self._line_number_area.update()

    # ------------------------------------------------------------------
    # Programmatic Sync (Loop-Free)
    # ------------------------------------------------------------------
    def set_text_programmatic(self, text: str) -> None:
        """Replace buffer from external sources (LOAD/FORM/PRESET/UNDO) without emitting user edit."""
        if self.toPlainText() == text:
            return
        self._debounce.stop()
        v_scroll = self.verticalScrollBar().value()
        old_cursor = self.textCursor()
        old_block = old_cursor.blockNumber()
        old_col = old_cursor.positionInBlock()

        self._suppress_signal = True
        try:
            self.setPlainText(text)
            block = self.document().findBlockByNumber(min(old_block, max(0, self.blockCount() - 1)))
            if block.isValid():
                new_cursor = QTextCursor(block)
                new_cursor.movePosition(
                    QTextCursor.MoveOperation.Right,
                    QTextCursor.MoveMode.MoveAnchor,
                    min(old_col, max(0, block.length() - 1)),
                )
                self.setTextCursor(new_cursor)
            self.verticalScrollBar().setValue(min(v_scroll, self.verticalScrollBar().maximum()))
        finally:
            self._suppress_signal = False
        self._refresh_extra_selections()

    def flush_pending_edits(self) -> None:
        """Immediately emit any pending debounced text change (e.g. before Save or Preset)."""
        if self._debounce.isActive():
            self._debounce.stop()
            self._flush_user_edit()

    def set_diagnostics(self, diagnostics: Sequence[Diagnostic]) -> None:
        self._diagnostics = list(diagnostics)
        sev_rank = {"info": 1, "warning": 2, "error": 3}
        by_line: Dict[int, str] = {}
        for diag in self._diagnostics:
            if diag.line is None or diag.line <= 0:
                continue
            prev = by_line.get(diag.line)
            if prev is None or sev_rank.get(diag.severity, 0) > sev_rank.get(prev, 0):
                by_line[diag.line] = diag.severity
        self._line_severities = by_line
        self._refresh_extra_selections()
        self._line_number_area.update()

    def goto_line(self, line_number: int) -> None:
        """Jump cursor and center viewport on a 1-based line number."""
        if line_number <= 0:
            return
        block = self.document().findBlockByNumber(min(line_number - 1, max(0, self.blockCount() - 1)))
        if not block.isValid():
            return
        cursor = QTextCursor(block)
        self.setTextCursor(cursor)
        self.centerCursor()
        self.setFocus()

    # ------------------------------------------------------------------
    # Line Number Gutter
    # ------------------------------------------------------------------
    def line_number_area_width(self) -> int:
        digits = max(3, len(str(max(1, self.blockCount()))))
        return 18 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_line_number_area_width(self, _new_block_count: int) -> None:
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def _update_line_number_area(self, rect: QRect, dy: int) -> None:
        if dy:
            self._line_number_area.scroll(0, dy)
        else:
            self._line_number_area.update(0, rect.y(), self._line_number_area.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_line_number_area_width(0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        cr = self.contentsRect()
        self._line_number_area.setGeometry(
            QRect(cr.left(), cr.top(), self.line_number_area_width(), cr.height())
        )

    def paint_line_number_area(self, event) -> None:
        painter = QPainter(self._line_number_area)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setFont(self.font())
        painter.fillRect(event.rect(), QColor(self._palette.gutter_bg))

        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())
        line_h = self.fontMetrics().height()

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                line_no = block_number + 1
                sev = self._line_severities.get(line_no)
                if sev in ("error", "warning"):
                    dot_color = (
                        self._palette.error_underline
                        if sev == "error"
                        else self._palette.warning_underline
                    )
                    painter.setBrush(QColor(dot_color))
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.drawEllipse(4, top + max(2, (line_h - 7) // 2), 7, 7)

                painter.setPen(QColor(self._palette.gutter_fg))
                painter.drawText(
                    0,
                    top,
                    self._line_number_area.width() - 6,
                    line_h,
                    Qt.AlignmentFlag.AlignRight,
                    str(line_no),
                )

            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            block_number += 1

    # ------------------------------------------------------------------
    # Extra Selections & Events
    # ------------------------------------------------------------------
    def _refresh_extra_selections(self) -> None:
        selections: List[QTextEdit.ExtraSelection] = []

        # Current line highlight
        cur_sel = QTextEdit.ExtraSelection()
        cur_sel.format.setBackground(QColor(self._palette.current_line_bg))
        cur_sel.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
        cur_sel.cursor = self.textCursor()
        cur_sel.cursor.clearSelection()
        selections.append(cur_sel)

        # Diagnostic underlines
        for line_no, sev in self._line_severities.items():
            if sev not in ("error", "warning"):
                continue
            block = self.document().findBlockByNumber(line_no - 1)
            if not block.isValid():
                continue
            sel = QTextEdit.ExtraSelection()
            sel.cursor = QTextCursor(block)
            sel.cursor.select(QTextCursor.SelectionType.LineUnderCursor)
            sel.format.setUnderlineStyle(QTextCharFormat.UnderlineStyle.WaveUnderline)
            sel.format.setUnderlineColor(
                QColor(
                    self._palette.error_underline
                    if sev == "error"
                    else self._palette.warning_underline
                )
            )
            selections.append(sel)

        self.setExtraSelections(selections)

    def _on_cursor_moved(self) -> None:
        self._refresh_extra_selections()
        cursor = self.textCursor()
        self.cursor_line_changed.emit(cursor.blockNumber() + 1, cursor.positionInBlock() + 1)

    def _on_text_changed(self) -> None:
        if self._suppress_signal:
            return
        self._debounce.start()

    def _flush_user_edit(self) -> None:
        if not self._suppress_signal:
            self.user_text_committed.emit(self.toPlainText())
