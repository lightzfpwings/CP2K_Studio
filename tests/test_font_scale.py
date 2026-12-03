"""Unit and GUI tests for smooth antialiased UI & display font scaling."""

from __future__ import annotations

import math

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from cp2k_studio.app import build_arg_parser
from cp2k_studio.core import CP2KEngine, DocumentController
from cp2k_studio.widgets.main_window import MainWindow
from cp2k_studio.widgets.themes import (
    DEFAULT_FONT_SCALE,
    MAX_FONT_SCALE,
    MIN_FONT_SCALE,
    clamp_font_scale,
    get_font_scale,
    make_monospace_font,
    make_ui_font,
    parse_font_scale_arg,
    scale_qss_fonts,
    set_font_scale_value,
)


def test_font_scale_clamping_and_arg_parsing() -> None:
    assert clamp_font_scale(0.1) == MIN_FONT_SCALE
    assert clamp_font_scale(3.5) == MAX_FONT_SCALE
    assert clamp_font_scale(1.126) == 1.13
    assert clamp_font_scale(float("nan")) == DEFAULT_FONT_SCALE

    assert parse_font_scale_arg("1.25") == 1.25
    assert parse_font_scale_arg("125%") == 1.25
    assert parse_font_scale_arg("130") == 1.30
    assert parse_font_scale_arg(90) == 0.90
    assert parse_font_scale_arg("invalid") == DEFAULT_FONT_SCALE

    args = build_arg_parser().parse_args(["--font-scale", "125%"])
    assert parse_font_scale_arg(args.font_scale) == 1.25


def test_smooth_antialiased_font_factories_and_qss_scaler() -> None:
    ui_f = make_ui_font(10.0, scale=1.25)
    mono_f = make_monospace_font(10.5, scale=1.25)

    for f, expected_pt in ((ui_f, 12.5), (mono_f, 13.125)):
        assert math.isclose(f.pointSizeF(), expected_pt, rel_tol=1e-3)
        strat = f.styleStrategy()
        assert bool(strat & QFont.StyleStrategy.PreferAntialias)
        assert bool(strat & QFont.StyleStrategy.PreferQuality)
        assert f.hintingPreference() == QFont.HintingPreference.PreferNoHinting

    sample_qss = (
        "QWidget { font-size: 10.2pt; }\n"
        "QComboBox { min-height: 20px; }\n"
        "QLineEdit { min-height: 0px; height: 1px; }\n"
    )
    scaled = scale_qss_fonts(sample_qss, 1.25)
    assert "font-size: 12.75pt;" in scaled
    assert "min-height: 25px;" in scaled
    assert "min-height: 0px;" in scaled
    assert "height: 1px;" in scaled


def test_main_window_smooth_font_scale_synchronizes_all_views(qtbot) -> None:
    ctrl = DocumentController(CP2KEngine())
    win = MainWindow(
        controller=ctrl,
        initial_theme="light",
        initial_font_scale=1.0,
        restore_settings=False,
        confirm_on_close=False,
    )
    qtbot.addWidget(win)
    win.show()

    try:
        assert win.status_scale_btn.text() == "Aa 100%"
        assert win._font_scale_actions[100].isChecked()

        # Scale up to 125% smoothly
        applied = win.set_font_scale(1.25)
        assert applied == 1.25
        assert get_font_scale() == 1.25
        assert win.status_scale_btn.text() == "Aa 125%"
        assert win.font_scale_slider.slider.value() == 125

        app = QApplication.instance()
        assert isinstance(app, QApplication)
        assert math.isclose(app.font().pointSizeF(), 10.2 * 1.25, rel_tol=1e-2)
        assert app.font().hintingPreference() == QFont.HintingPreference.PreferNoHinting
        assert "font-size: 12.75pt;" in app.styleSheet()

        # Code editor, structure panel, inspector, and 3D viewport all scale smoothly with AA
        assert math.isclose(win.editor.font().pointSizeF(), 10.5 * 1.25, rel_tol=1e-2)
        assert win.editor.font().hintingPreference() == QFont.HintingPreference.PreferNoHinting
        assert math.isclose(win.structure_panel._idx_font.pointSizeF(), 8.8 * 1.25, rel_tol=1e-2)
        assert win.structure_panel.atom_table.verticalHeader().defaultSectionSize() == int(round(28 * 1.25))
        assert math.isclose(win.viewport._raster_canvas._mono_font.pointSizeF(), 9.5 * 1.25, rel_tol=1e-2)
        assert math.isclose(win.viewport._raster_canvas._ui_font.pointSizeF(), 9.8 * 1.25, rel_tol=1e-2)

        # Incremental step & preset actions
        win.act_font_increase.trigger()
        assert win._font_scale == 1.30
        assert win._font_scale_actions[130].isChecked()

        win.act_font_decrease.trigger()
        assert win._font_scale == 1.25

        win.act_font_reset.trigger()
        assert win._font_scale == 1.00
        assert win.status_scale_btn.text() == "Aa 100%"
        assert win._font_scale_actions[100].isChecked()
    finally:
        set_font_scale_value(DEFAULT_FONT_SCALE)
        win.set_font_scale(DEFAULT_FONT_SCALE, show_feedback=False)
