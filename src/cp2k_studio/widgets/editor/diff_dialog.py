"""Colored unified-diff preview dialog for Presets, Format, and Directive Expansion."""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from cp2k_studio.core.i18n import tr
from cp2k_studio.widgets.themes import (
    DARK_PALETTE,
    MONO_FONT_CSS,
    EditorPalette,
    get_font_scale,
    make_monospace_font,
)


class _DiffHighlighter(QSyntaxHighlighter):
    def __init__(self, document, palette: EditorPalette) -> None:
        super().__init__(document)
        self._fmt_add = QTextCharFormat()
        self._fmt_add.setForeground(QColor(palette.diff_add_fg))
        self._fmt_add.setBackground(QColor(palette.diff_add_bg))

        self._fmt_del = QTextCharFormat()
        self._fmt_del.setForeground(QColor(palette.diff_del_fg))
        self._fmt_del.setBackground(QColor(palette.diff_del_bg))

        self._fmt_hunk = QTextCharFormat()
        self._fmt_hunk.setForeground(QColor(palette.diff_hunk_fg))
        self._fmt_hunk.setFontWeight(QFont.Weight.DemiBold)

    def highlightBlock(self, text: str) -> None:
        if text.startswith("+++") or text.startswith("---") or text.startswith("@@"):
            self.setFormat(0, len(text), self._fmt_hunk)
        elif text.startswith("+"):
            self.setFormat(0, len(text), self._fmt_add)
        elif text.startswith("-"):
            self.setFormat(0, len(text), self._fmt_del)


class DiffPreviewDialog(QDialog):
    """Modal dialog showing a syntax-colored unified diff before applying changes."""

    def __init__(
        self,
        *,
        title: str,
        summary: str,
        diff_text: str,
        palette: EditorPalette = DARK_PALETTE,
        allow_apply: bool = True,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(820, 560)

        layout = QVBoxLayout(self)
        layout.setSpacing(8)

        summary_label = QLabel(summary, self)
        summary_label.setWordWrap(True)
        summary_label.setObjectName("panelSummary")
        layout.addWidget(summary_label)

        scale = get_font_scale()
        pt = 10.5 * scale
        self.viewer = QPlainTextEdit(self)
        self.viewer.setObjectName("diffViewer")
        self.viewer.setReadOnly(True)
        self.viewer.setFont(make_monospace_font(10.5, scale=scale))
        self.viewer.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.viewer.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {palette.background}; color: {palette.foreground};"
            f" font-family: {MONO_FONT_CSS}; font-size: {pt:.2f}pt; font-weight: 400; }}"
        )
        self._highlighter = _DiffHighlighter(self.viewer.document(), palette)

        has_changes = bool(diff_text.strip())
        self.viewer.setPlainText(diff_text if has_changes else tr("diff.no_changes"))
        layout.addWidget(self.viewer, 1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)

        cancel_btn = QPushButton(tr("diff.btn.close") if not allow_apply else tr("diff.btn.cancel"), self)
        cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(cancel_btn)

        if allow_apply:
            self.apply_btn = QPushButton(tr("diff.btn.apply"), self)
            self.apply_btn.setProperty("accent", True)
            self.apply_btn.setEnabled(has_changes)
            self.apply_btn.clicked.connect(self.accept)
            buttons.addWidget(self.apply_btn)

        layout.addLayout(buttons)
