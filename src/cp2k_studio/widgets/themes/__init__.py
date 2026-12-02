"""CP2K Studio flagship design system (palettes, icons, light/dark QSS themes)."""

from __future__ import annotations

from PySide6.QtWidgets import QApplication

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
)
from .qss_dark import _build_dark_qss
from .qss_light import _build_light_qss


def apply_theme(app: QApplication, theme: ThemeName, *, prefer_cjk: bool = False) -> EditorPalette:
    qss = (
        _build_dark_qss(prefer_cjk=prefer_cjk)
        if theme == "dark"
        else _build_light_qss(prefer_cjk=prefer_cjk)
    )
    if app.styleSheet() != qss:
        app.setStyleSheet(qss)
    return get_palette(theme)


__all__ = [
    "DARK_PALETTE",
    "DISPLAY_FONT_CSS",
    "LIGHT_PALETTE",
    "MONO_FONT_CSS",
    "MONO_FONT_FAMILIES",
    "UI_FONT_CJK_CSS",
    "UI_FONT_LATIN_CSS",
    "EditorPalette",
    "ThemeName",
    "apply_theme",
    "get_palette",
    "icon_path",
    "load_app_icon",
    "make_monospace_font",
]
