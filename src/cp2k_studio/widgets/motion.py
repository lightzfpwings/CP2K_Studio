"""Tactile, 60 FPS micro-animation primitives for CP2K Studio (sliding tab bar, fade tabs, toast)."""

from __future__ import annotations

import os
from typing import Optional

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPropertyAnimation, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QLabel,
    QTabBar,
    QTabWidget,
    QWidget,
)


class NoWheelChangeFilter(QObject):
    """Block mouse-wheel value mutations on QComboBox / QSpinBox / QDoubleSpinBox.

    Ignores the wheel event on the input control so enclosing QScrollArea / QTableWidget
    containers continue scrolling smoothly without accidental parameter changes.
    """

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Wheel and isinstance(watched, (QComboBox, QAbstractSpinBox)):
            event.ignore()
            return True
        return False


def install_no_wheel_change_filter(app: Optional[QApplication]) -> None:
    """Install NoWheelChangeFilter once on the active QApplication."""
    if app is None or app.property("_cp2k_no_wheel_filter_installed"):
        return
    flt = NoWheelChangeFilter(app)
    app.installEventFilter(flt)
    app.setProperty("_cp2k_no_wheel_filter_installed", True)
    app._cp2k_no_wheel_filter = flt  # keep Python reference alive


def animations_enabled() -> bool:
    """Disable heavy timers in headless offscreen tests for deterministic instant completion."""
    return os.environ.get("QT_QPA_PLATFORM", "").lower() not in ("offscreen", "minimal")


def apply_subtle_shadow(
    widget: QWidget,
    *,
    blur: float = 16.0,
    y_offset: float = 4.0,
    alpha: int = 24,
) -> QGraphicsDropShadowEffect:
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0.0, y_offset)
    effect.setColor(QColor(24, 30, 30, alpha))
    widget.setGraphicsEffect(effect)
    return effect


class AnimatedTabBar(QTabBar):
    """QTabBar with a smooth, easing-interpolated sliding accent indicator bar."""

    def __init__(self, parent=None, *, indicator_color: str = "#1E5B58") -> None:
        super().__init__(parent)
        self._indicator_color = QColor(indicator_color)
        self._indicator_x: float = 0.0
        self._indicator_w: float = 0.0
        self._initialized = False

        self._anim_x = QVariantAnimation(self)
        self._anim_x.setDuration(210)
        self._anim_x.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim_x.valueChanged.connect(self._on_x_changed)

        self._anim_w = QVariantAnimation(self)
        self._anim_w.setDuration(210)
        self._anim_w.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim_w.valueChanged.connect(self._on_w_changed)

        self.currentChanged.connect(self._animate_to_current)

    def set_indicator_color(self, hex_color: str) -> None:
        self._indicator_color = QColor(hex_color)
        self.update()

    def _target_rect(self, index: int) -> QRectF:
        if index < 0 or index >= self.count():
            return QRectF(0.0, 0.0, 0.0, 0.0)
        r = self.tabRect(index)
        inset = min(10.0, max(4.0, r.width() * 0.14))
        return QRectF(r.left() + inset, r.bottom() - 2.4, max(8.0, r.width() - 2.0 * inset), 2.4)

    def _snap_to_current(self) -> None:
        rect = self._target_rect(self.currentIndex())
        self._indicator_x = rect.left()
        self._indicator_w = rect.width()
        self._initialized = rect.width() > 0.0
        self.update()

    def _animate_to_current(self, index: int) -> None:
        rect = self._target_rect(index)
        if not self._initialized or not animations_enabled() or rect.width() <= 0:
            self._snap_to_current()
            return
        self._anim_x.stop()
        self._anim_x.setStartValue(self._indicator_x)
        self._anim_x.setEndValue(rect.left())
        self._anim_x.start()

        self._anim_w.stop()
        self._anim_w.setStartValue(self._indicator_w)
        self._anim_w.setEndValue(rect.width())
        self._anim_w.start()

    def _on_x_changed(self, value) -> None:
        self._indicator_x = float(value)
        self.update()

    def _on_w_changed(self, value) -> None:
        self._indicator_w = float(value)
        self.update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._snap_to_current()

    def tabLayoutChange(self) -> None:
        super().tabLayoutChange()
        self._snap_to_current()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self.count() <= 0 or self.currentIndex() < 0:
            return
        if not self._initialized:
            self._snap_to_current()
        if self._indicator_w <= 0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._indicator_color)
        y = float(self.height()) - 2.6
        painter.drawRoundedRect(QRectF(self._indicator_x, y, self._indicator_w, 2.6), 1.3, 1.3)


class AnimatedTabWidget(QTabWidget):
    """QTabWidget pairing AnimatedTabBar with subtle content cross-fade on tab switches."""

    def __init__(self, parent=None, *, indicator_color: str = "#1E5B58") -> None:
        super().__init__(parent)
        self._animated_bar = AnimatedTabBar(self, indicator_color=indicator_color)
        self.setTabBar(self._animated_bar)
        self._fade_anim: Optional[QPropertyAnimation] = None
        self.currentChanged.connect(self._on_tab_changed)

    def set_indicator_color(self, hex_color: str) -> None:
        self._animated_bar.set_indicator_color(hex_color)

    def _on_tab_changed(self, index: int) -> None:
        if not animations_enabled():
            return
        page = self.widget(index)
        if page is None:
            return
        effect = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(155)
        anim.setStartValue(0.42)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.finished.connect(lambda p=page: p.setGraphicsEffect(None))
        self._fade_anim = anim
        anim.start()


class FloatingToast(QLabel):
    """Subtle non-intrusive floating toast pill anchored inside a host widget."""

    def __init__(self, parent: QWidget, *, bottom_margin: int = 46) -> None:
        super().__init__(parent)
        self._bottom_margin = bottom_margin
        self.setObjectName("floatingToast")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.hide()

        self._opacity = QGraphicsOpacityEffect(self)
        self._opacity.setOpacity(0.0)
        self.setGraphicsEffect(self._opacity)

        self._anim = QPropertyAnimation(self._opacity, b"opacity", self)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._fade_out)

    def show_message(self, text: str, *, duration_ms: int = 2400) -> None:
        self.setText(text)
        self.adjustSize()
        self.reposition()
        self.raise_()
        self.show()

        if not animations_enabled():
            self._opacity.setOpacity(1.0)
            return

        self._hide_timer.stop()
        self._anim.stop()
        try:
            self._anim.finished.disconnect()
        except RuntimeError:
            pass
        self._anim.setDuration(180)
        self._anim.setStartValue(self._opacity.opacity())
        self._anim.setEndValue(1.0)
        self._anim.start()
        self._hide_timer.start(duration_ms)

    def _fade_out(self) -> None:
        self._anim.stop()
        self._anim.setDuration(260)
        self._anim.setStartValue(self._opacity.opacity())
        self._anim.setEndValue(0.0)
        self._anim.finished.connect(self.hide)
        self._anim.start()

    def reposition(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        w = min(max(self.sizeHint().width() + 28, 160), parent.width() - 32)
        h = self.sizeHint().height() + 12
        x = (parent.width() - w) // 2
        y = max(12, parent.height() - h - self._bottom_margin)
        self.setGeometry(x, y, w, h)
