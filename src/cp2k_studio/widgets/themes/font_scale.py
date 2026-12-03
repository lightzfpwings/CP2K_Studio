"""Smooth antialiased font scaling helpers, QSS font scaler, and inline slider widget."""

from __future__ import annotations

import math
import re
from typing import Literal, Optional

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QPainter, QPalette, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSlider, QStyle, QStyleOptionButton, QWidget

MIN_FONT_SCALE: float = 0.75
MAX_FONT_SCALE: float = 1.60
DEFAULT_FONT_SCALE: float = 1.00
FONT_SCALE_STEP: float = 0.05
FONT_SCALE_PRESETS: tuple[float, ...] = (0.80, 0.90, 1.00, 1.10, 1.20, 1.30, 1.40, 1.50)

_ACTIVE_FONT_SCALE: float = DEFAULT_FONT_SCALE
_FONT_PT_RE = re.compile(r"(font-size\s*:\s*)([0-9]+(?:\.[0-9]+)?)(pt\b)")
_MIN_HEIGHT_PX_RE = re.compile(r"(min-height\s*:\s*)([0-9]+(?:\.[0-9]+)?)(px\b)")


def clamp_font_scale(scale: float) -> float:
    """Clamp a font scale multiplier to `[0.75, 1.60]` with 1% (0.01) precision."""
    try:
        val = float(scale)
    except (TypeError, ValueError):
        return DEFAULT_FONT_SCALE
    if not (val == val):  # NaN guard
        return DEFAULT_FONT_SCALE
    clamped = min(MAX_FONT_SCALE, max(MIN_FONT_SCALE, val))
    return round(clamped, 2)


def parse_font_scale_arg(raw: object) -> float:
    """Parse CLI/settings font scale values (`1.2`, `'1.2'`, `'120'`, `'120%'`) into a clamped float."""
    if isinstance(raw, (int, float)):
        val = float(raw)
        if val > 5.0:
            val /= 100.0
        return clamp_font_scale(val)
    text = str(raw or "").strip()
    if not text:
        return DEFAULT_FONT_SCALE
    is_pct = text.endswith("%")
    if is_pct:
        text = text[:-1].strip()
    try:
        val = float(text)
    except ValueError:
        return DEFAULT_FONT_SCALE
    if is_pct or val > 5.0:
        val /= 100.0
    return clamp_font_scale(val)


def get_font_scale() -> float:
    """Return the active global UI & content font scale factor."""
    return _ACTIVE_FONT_SCALE


def set_font_scale_value(scale: float) -> float:
    """Store and return the clamped global font scale factor."""
    global _ACTIVE_FONT_SCALE
    _ACTIVE_FONT_SCALE = clamp_font_scale(scale)
    return _ACTIVE_FONT_SCALE


def configure_smooth_font(font: QFont) -> QFont:
    """Enable vector subpixel antialiasing and disable grid-snapping hinting for smooth scaling."""
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias | QFont.StyleStrategy.PreferQuality)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return font


def scale_qss_fonts(qss: str, scale: float) -> str:
    """Proportionally scale all `font-size: Xpt` and control `min-height: Npx` rules in QSS."""
    s = clamp_font_scale(scale)
    if abs(s - 1.0) < 1e-4:
        return qss

    def _scale_pt(match: re.Match) -> str:
        base_pt = float(match.group(2))
        scaled = max(5.5, base_pt * s)
        return f"{match.group(1)}{scaled:.2f}{match.group(3)}"

    def _scale_min_h(match: re.Match) -> str:
        base_px = float(match.group(2))
        if base_px < 14.0:
            return match.group(0)
        scaled_px = max(14, int(round(base_px * s)))
        return f"{match.group(1)}{scaled_px}{match.group(3)}"

    out = _FONT_PT_RE.sub(_scale_pt, qss)
    return _MIN_HEIGHT_PX_RE.sub(_scale_min_h, out)


class SymbolButton(QPushButton):
    """Square icon button that draws geometrically centered antialiased vector symbols."""

    def __init__(self, symbol: Literal["minus", "plus", "reset"], parent: Optional[QWidget] = None) -> None:
        super().__init__("", parent)
        self._symbol = symbol
        self.setProperty("compactIcon", True)
        self.setFixedSize(26, 26)
        self.setAccessibleName(symbol)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        super().paintEvent(event)
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        group = QPalette.ColorGroup.Active if self.isEnabled() else QPalette.ColorGroup.Disabled
        color = opt.palette.color(group, QPalette.ColorRole.ButtonText)
        if not self.isEnabled():
            color.setAlpha(130)
        elif bool(opt.state & QStyle.StateFlag.State_MouseOver):
            # Subtle tint boost when hovered while honoring active Light/Dark QSS button palette.
            color = opt.palette.color(QPalette.ColorGroup.Active, QPalette.ColorRole.ButtonText)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(color, 1.75)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)

        cx = self.width() * 0.5
        cy = self.height() * 0.5
        if self._symbol == "minus":
            r = 4.4
            painter.drawLine(QPointF(cx - r, cy), QPointF(cx + r, cy))
        elif self._symbol == "plus":
            r = 4.4
            painter.drawLine(QPointF(cx - r, cy), QPointF(cx + r, cy))
            painter.drawLine(QPointF(cx, cy - r), QPointF(cx, cy + r))
        else:
            r = 4.6
            arc_rect = QRectF(cx - r, cy - r, 2.0 * r, 2.0 * r)
            # Counter-clockwise arc from 215 deg through bottom/right/top to 140 deg (285 deg span).
            painter.drawArc(arc_rect, int(215 * 16), int(285 * 16))
            tip_angle = math.radians(140.0)
            tx = cx + r * math.cos(tip_angle)
            ty = cy - r * math.sin(tip_angle)
            # Backward tangent along the arc at 140 deg is (sin(140), cos(140)).
            back_angle = math.atan2(math.cos(tip_angle), math.sin(tip_angle))
            barb = 2.8
            for offset_deg in (-22.0, 48.0):
                ang = back_angle + math.radians(offset_deg)
                painter.drawLine(
                    QPointF(tx, ty),
                    QPointF(tx + barb * math.cos(ang), ty + barb * math.sin(ang)),
                )
        painter.end()


class FontScaleSliderWidget(QWidget):
    """Compact live slider control embedded in View -> Font Scale for smooth real-time scaling."""

    scale_changed = Signal(float)

    def __init__(self, initial_scale: float = DEFAULT_FONT_SCALE, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._syncing = False
        self._pending_scale = clamp_font_scale(initial_scale)

        self._coalesce_timer = QTimer(self)
        self._coalesce_timer.setSingleShot(True)
        self._coalesce_timer.setInterval(24)
        self._coalesce_timer.timeout.connect(self._emit_pending)

        row = QHBoxLayout(self)
        row.setContentsMargins(10, 6, 10, 6)
        row.setSpacing(6)

        self.btn_dec = SymbolButton("minus", self)
        self.btn_dec.clicked.connect(lambda: self._step(-FONT_SCALE_STEP))

        self.slider = QSlider(Qt.Orientation.Horizontal, self)
        self.slider.setRange(int(round(MIN_FONT_SCALE * 100)), int(round(MAX_FONT_SCALE * 100)))
        self.slider.setSingleStep(5)
        self.slider.setPageStep(10)
        self.slider.setMinimumWidth(132)
        self.slider.valueChanged.connect(self._on_slider_moved)
        self.slider.sliderReleased.connect(self._flush_now)

        self.btn_inc = SymbolButton("plus", self)
        self.btn_inc.clicked.connect(lambda: self._step(FONT_SCALE_STEP))

        self.lbl_value = QLabel(self)
        self.lbl_value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.lbl_value.setMinimumWidth(48)

        self.btn_reset = SymbolButton("reset", self)
        self.btn_reset.clicked.connect(lambda: self._apply_immediate(DEFAULT_FONT_SCALE))

        row.addWidget(self.btn_dec)
        row.addWidget(self.slider, 1)
        row.addWidget(self.btn_inc)
        row.addWidget(self.lbl_value)
        row.addWidget(self.btn_reset)

        self.set_scale(initial_scale)

    def set_tooltips(self, *, decrease: str, increase: str, reset: str) -> None:
        self.btn_dec.setToolTip(decrease)
        self.btn_inc.setToolTip(increase)
        self.btn_reset.setToolTip(reset)

    def set_scale(self, scale: float) -> None:
        s = clamp_font_scale(scale)
        self._pending_scale = s
        pct = int(round(s * 100))
        self._syncing = True
        try:
            self.slider.setValue(pct)
            self.lbl_value.setText(f"{pct}%")
        finally:
            self._syncing = False

    def _step(self, delta: float) -> None:
        self._apply_immediate(self._pending_scale + delta)

    def _apply_immediate(self, scale: float) -> None:
        self._coalesce_timer.stop()
        s = clamp_font_scale(scale)
        self.set_scale(s)
        self.scale_changed.emit(s)

    def _on_slider_moved(self, pct: int) -> None:
        if self._syncing:
            return
        self._pending_scale = clamp_font_scale(pct / 100.0)
        self.lbl_value.setText(f"{int(round(self._pending_scale * 100))}%")
        self._coalesce_timer.start()

    def _flush_now(self) -> None:
        if self._coalesce_timer.isActive():
            self._coalesce_timer.stop()
            self._emit_pending()

    def _emit_pending(self) -> None:
        self.scale_changed.emit(self._pending_scale)
