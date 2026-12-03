"""CP2K Studio flagship design system (palettes, icons, light/dark QSS themes, font scaling)."""

from __future__ import annotations

from functools import lru_cache
from typing import Optional

from PySide6.QtWidgets import QApplication

from .font_scale import (
    DEFAULT_FONT_SCALE,
    FONT_SCALE_PRESETS,
    FONT_SCALE_STEP,
    MAX_FONT_SCALE,
    MIN_FONT_SCALE,
    FontScaleSliderWidget,
    SymbolButton,
    clamp_font_scale,
    configure_smooth_font,
    get_font_scale,
    parse_font_scale_arg,
    scale_qss_fonts,
    set_font_scale_value,
)
from .palettes import (
    DARK_PALETTE,
    DISPLAY_FONT_CSS,
    LIGHT_PALETTE,
    MONO_FONT_CSS,
    MONO_FONT_FAMILIES,
    UI_FONT_CJK_CSS,
    UI_FONT_LATIN_CSS,
    EditorPalette,
    ThemeName,
    get_palette,
    icon_path,
    load_app_icon,
    make_monospace_font,
    make_ui_font,
)
from .qss_layout import build_layout_qss
from .qss_tokens import theme_tokens
from .qss_views import build_views_qss


@lru_cache(maxsize=8)
def build_theme_qss(theme: ThemeName, *, prefer_cjk: bool = False) -> str:
    tokens = theme_tokens(theme, prefer_cjk=prefer_cjk)
    return build_layout_qss(tokens) + build_views_qss(tokens)


def apply_theme(
    app: QApplication,
    theme: ThemeName,
    *,
    prefer_cjk: bool = False,
    font_scale: Optional[float] = None,
) -> EditorPalette:
    scale = set_font_scale_value(get_font_scale() if font_scale is None else font_scale)
    app.setFont(make_ui_font(10.2, prefer_cjk=prefer_cjk, scale=scale))
    qss = scale_qss_fonts(build_theme_qss(theme, prefer_cjk=prefer_cjk), scale)
    if app.styleSheet() != qss:
        app.setStyleSheet(qss)
    return get_palette(theme)


__all__ = [
    "DARK_PALETTE",
    "DEFAULT_FONT_SCALE",
    "DISPLAY_FONT_CSS",
    "FONT_SCALE_PRESETS",
    "FONT_SCALE_STEP",
    "LIGHT_PALETTE",
    "MAX_FONT_SCALE",
    "MIN_FONT_SCALE",
    "MONO_FONT_CSS",
    "MONO_FONT_FAMILIES",
    "UI_FONT_CJK_CSS",
    "UI_FONT_LATIN_CSS",
    "EditorPalette",
    "FontScaleSliderWidget",
    "SymbolButton",
    "ThemeName",
    "apply_theme",
    "build_theme_qss",
    "clamp_font_scale",
    "configure_smooth_font",
    "get_font_scale",
    "get_palette",
    "icon_path",
    "load_app_icon",
    "make_monospace_font",
    "make_ui_font",
    "parse_font_scale_arg",
    "scale_qss_fonts",
    "set_font_scale_value",
]
