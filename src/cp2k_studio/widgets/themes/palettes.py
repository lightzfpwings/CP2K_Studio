"""CP2K Studio flagship design system: Swiss Editorial Warm Alabaster × Mineral Teal.

Distinct from generic dark IDEs and from OrcaView's burgundy palette:
- Primary Light Theme: Warm Alabaster Canvas (#FCFBF8), Soft Linen Chrome (#F5F2EC),
  Hairline Warm Stone Borders (#E3DDD4), ETH-Swiss Mineral Teal Accent (#1E5B58),
  Muted Sage-Mist Selection (#E7F1EF), Warm Amber Accent (#C67D38).
- Refined Dark Theme: Warm Obsidian Slate (#1A1C1D), Mineral Mint-Teal (#5AAFA9).
- Custom crisp SVG chevrons & checkboxes so native Qt controls never look dated.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import sys
from typing import Literal

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from .font_scale import clamp_font_scale, configure_smooth_font, get_font_scale

ThemeName = Literal["light", "dark"]

# Typography stacks tuned for crisp Windows / macOS / Linux rendering:
# - Default English UI leads with Segoe UI (native crisp Regular 400 + Semibold 600 on Windows).
# - External CJK language packs lead with Medium-capable CJK sans faces (PingFang SC /
#   HarmonyOS Sans SC / MiSans / Noto Sans SC) and cap UI emphasis weight at 500 so stock
#   Windows Microsoft YaHei UI never jumps to its overly thick 700 Bold face.
UI_FONT_LATIN_FAMILIES = (
    "Segoe UI",
    "PingFang SC",
    "HarmonyOS Sans SC",
    "MiSans",
    "Noto Sans SC",
    "Microsoft YaHei UI",
)
UI_FONT_CJK_FAMILIES = (
    "PingFang SC",
    "HarmonyOS Sans SC",
    "MiSans",
    "Noto Sans SC",
    "Segoe UI",
    "Microsoft YaHei UI",
)
UI_FONT_LATIN_CSS = (
    '"Segoe UI", "PingFang SC", "HarmonyOS Sans SC", "MiSans", "Noto Sans SC", '
    '"Microsoft YaHei UI", sans-serif'
)
UI_FONT_CJK_CSS = (
    '"PingFang SC", "HarmonyOS Sans SC", "MiSans", "Noto Sans SC", '
    '"Segoe UI", "Microsoft YaHei UI", sans-serif'
)
DISPLAY_FONT_CSS = UI_FONT_LATIN_CSS
MONO_FONT_FAMILIES = ("Cascadia Mono", "Consolas", "JetBrains Mono", "Courier New")
MONO_FONT_CSS = '"Cascadia Mono", "Consolas", "JetBrains Mono", monospace'


def make_ui_font(
    point_size: float = 10.2,
    weight: QFont.Weight = QFont.Weight.Normal,
    *,
    prefer_cjk: bool = False,
    scale: float | None = None,
) -> QFont:
    """Create a smooth antialiased cross-platform UI sans-serif QFont."""
    s = get_font_scale() if scale is None else clamp_font_scale(scale)
    font = QFont()
    font.setFamilies(list(UI_FONT_CJK_FAMILIES if prefer_cjk else UI_FONT_LATIN_FAMILIES))
    font.setStyleHint(QFont.StyleHint.SansSerif)
    font.setPointSizeF(max(5.5, float(point_size) * s))
    font.setWeight(weight)
    return configure_smooth_font(font)


def make_monospace_font(
    point_size: float = 10.5,
    weight: QFont.Weight = QFont.Weight.Normal,
    *,
    scale: float | None = None,
) -> QFont:
    """Create a smooth antialiased cross-platform monospace QFont with reliable Windows fallback."""
    s = get_font_scale() if scale is None else clamp_font_scale(scale)
    font = QFont()
    font.setFamilies(list(MONO_FONT_FAMILIES))
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setPointSizeF(max(5.5, float(point_size) * s))
    font.setWeight(weight)
    return configure_smooth_font(font)


def _resolve_icons_dir() -> Path:
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            cand = Path(meipass) / "cp2k_studio" / "resources" / "icons"
            if cand.is_dir():
                return cand
    return Path(__file__).resolve().parents[2] / "resources" / "icons"


_ICONS_DIR = _resolve_icons_dir()


@lru_cache(maxsize=64)
def icon_path(filename: str) -> str:
    """Return a QSS-safe forward-slash absolute path to a bundled SVG icon."""
    return (_ICONS_DIR / filename).as_posix()


def load_app_icon() -> QIcon:
    """Build a crisp multi-resolution application/taskbar QIcon from the bundled vector icon."""
    svg_file = _ICONS_DIR / "cp2k-app-icon.svg"
    if svg_file.is_file():
        renderer = QSvgRenderer(str(svg_file))
        if renderer.isValid():
            icon = QIcon()
            for size in (16, 20, 24, 32, 48, 64, 128, 256):
                pm = QPixmap(size, size)
                pm.fill(Qt.GlobalColor.transparent)
                painter = QPainter(pm)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
                renderer.render(painter)
                painter.end()
                icon.addPixmap(pm)
            return icon
    ico_file = _ICONS_DIR / "cp2k-app-icon.ico"
    if ico_file.is_file():
        return QIcon(str(ico_file))
    return QIcon(icon_path("cp2k-logo.svg"))


@dataclass(frozen=True)
class EditorPalette:
    canvas_bg: str
    background: str
    foreground: str
    muted_fg: str
    accent_fg: str
    accent_soft_bg: str
    border_hairline: str
    gutter_bg: str
    gutter_fg: str
    current_line_bg: str
    section_fg: str
    directive_fg: str
    variable_fg: str
    keyword_fg: str
    unit_fg: str
    number_fg: str
    boolean_fg: str
    comment_fg: str
    string_fg: str
    error_underline: str
    warning_underline: str
    diff_add_bg: str
    diff_add_fg: str
    diff_del_bg: str
    diff_del_fg: str
    diff_hunk_fg: str


LIGHT_PALETTE = EditorPalette(
    canvas_bg="#FCFBF8",
    background="#FFFFFF",
    foreground="#232828",
    muted_fg="#69706E",
    accent_fg="#1E5B58",
    accent_soft_bg="#E7F1EF",
    border_hairline="#E3DDD4",
    gutter_bg="#F6F3ED",
    gutter_fg="#8E9492",
    current_line_bg="#F2F7F6",
    section_fg="#1E5B58",
    directive_fg="#7D4F8A",
    variable_fg="#B36B2C",
    keyword_fg="#2B674F",
    unit_fg="#336B9B",
    number_fg="#336B9B",
    boolean_fg="#B36B2C",
    comment_fg="#8B918F",
    string_fg="#2B674F",
    error_underline="#C73E3A",
    warning_underline="#C67D38",
    diff_add_bg="#E5F3EC",
    diff_add_fg="#1D5B42",
    diff_del_bg="#FBEAE9",
    diff_del_fg="#B0322E",
    diff_hunk_fg="#1E5B58",
)

DARK_PALETTE = EditorPalette(
    canvas_bg="#191B1C",
    background="#1F2224",
    foreground="#E6E9E8",
    muted_fg="#969E9C",
    accent_fg="#5AAFA9",
    accent_soft_bg="#243837",
    border_hairline="#303537",
    gutter_bg="#232729",
    gutter_fg="#78807E",
    current_line_bg="#263132",
    section_fg="#6AC0BA",
    directive_fg="#C29AD4",
    variable_fg="#DFAB72",
    keyword_fg="#7EC49E",
    unit_fg="#7BB0DB",
    number_fg="#7BB0DB",
    boolean_fg="#DFAB72",
    comment_fg="#7C8583",
    string_fg="#7EC49E",
    error_underline="#E56B6F",
    warning_underline="#DFAB72",
    diff_add_bg="#1F362C",
    diff_add_fg="#8CD1AA",
    diff_del_bg="#3A2325",
    diff_del_fg="#EB9195",
    diff_hunk_fg="#6AC0BA",
)



def get_palette(theme: ThemeName) -> EditorPalette:
    return DARK_PALETTE if theme == "dark" else LIGHT_PALETTE
