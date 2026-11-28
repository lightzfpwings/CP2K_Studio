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
from PySide6.QtWidgets import QApplication

ThemeName = Literal["light", "dark"]

# Typography stacks tuned for crisp Windows / macOS / Linux rendering:
# - Default English UI leads with Segoe UI (native crisp Regular 400 + Semibold 600 on Windows).
# - External CJK language packs lead with Medium-capable CJK sans faces (PingFang SC /
#   HarmonyOS Sans SC / MiSans / Noto Sans SC) and cap UI emphasis weight at 500 so stock
#   Windows Microsoft YaHei UI never jumps to its overly thick 700 Bold face.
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


def make_monospace_font(
    point_size: float = 10.5,
    weight: QFont.Weight = QFont.Weight.Normal,
) -> QFont:
    """Create a cross-platform crisp monospace QFont with reliable Windows fallback."""
    font = QFont()
    font.setFamilies(list(MONO_FONT_FAMILIES))
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setPointSizeF(point_size)
    font.setWeight(weight)
    return font


def _resolve_icons_dir() -> Path:
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            cand = Path(meipass) / "cp2k_studio" / "resources" / "icons"
            if cand.is_dir():
                return cand
    return Path(__file__).resolve().parents[1] / "resources" / "icons"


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


@lru_cache(maxsize=4)
def _build_light_qss(*, prefer_cjk: bool = False) -> str:
    down = icon_path("chevron-down.svg")
    up = icon_path("chevron-up.svg")
    tree_right = icon_path("tree-chevron-right.svg")
    tree_down = icon_path("tree-chevron-down.svg")
    chk = icon_path("check-white.svg")
    ui_font = UI_FONT_CJK_CSS if prefer_cjk else UI_FONT_LATIN_CSS
    em_weight = 500 if prefer_cjk else 600
    atom_hdr_size = "8.0pt" if prefer_cjk else "7.2pt"
    return f"""
QMainWindow, QDialog, QScrollArea, QWidget#panelSurface {{
    background-color: #F5F2EC;
    color: #232828;
}}
QMainWindow::separator {{
    background-color: #E3DDD4;
    width: 1px;
    height: 1px;
}}
QMainWindow::separator:hover {{
    background-color: #7FAEA9;
}}
QWidget {{
    color: #232828;
    font-family: {ui_font};
    font-size: 10.2pt;
    font-weight: 400;
    selection-background-color: #1E5B58;
    selection-color: #FFFFFF;
}}
QWidget#structureWorkspace {{
    background-color: #FCFBF8;
}}
QMenuBar, QMenu, QToolBar {{
    background-color: #FCFBF8;
}}
QMenuBar {{
    padding: 4px 10px;
    border-bottom: 1px solid #E7E1D8;
}}
QMenuBar::item {{
    padding: 5px 11px;
    border-radius: 5px;
    color: #3C4242;
}}
QMenuBar::item:selected, QMenu::item:selected {{
    background-color: #E7F1EF;
    color: #1E5B58;
}}
QMenu {{
    border: 1px solid #DFD9CF;
    border-radius: 7px;
    padding: 5px;
}}
QMenu::item {{
    padding: 6px 24px 6px 14px;
    border-radius: 5px;
}}
QMenu::separator {{
    height: 1px;
    background: #EAE4DC;
    margin: 4px 8px;
}}
QToolBar {{
    padding: 8px 14px;
    spacing: 8px;
    border-bottom: 1px solid #E3DDD4;
}}
QLabel#brand {{
    font-family: {DISPLAY_FONT_CSS};
    font-size: 15.5pt;
    font-weight: 600;
    color: #1B4F4C;
    letter-spacing: -0.1px;
    padding-right: 14px;
}}
QLabel#platformBadge {{
    color: #1E5B58;
    font-family: {MONO_FONT_CSS};
    font-size: 9.2pt;
    font-weight: 500;
    padding: 5px 12px;
    background-color: #EBF3F1;
    border: 1px solid #D1E3DF;
    border-radius: 12px;
}}
QLabel#heading {{
    font-family: {DISPLAY_FONT_CSS};
    font-size: 15.5pt;
    font-weight: 600;
    color: #1E2424;
    letter-spacing: -0.1px;
}}
QLabel#formulaTitle {{
    font-family: {DISPLAY_FONT_CSS};
    font-size: 13.5pt;
    font-weight: 600;
    color: #1E2424;
    letter-spacing: 0.1px;
}}
QLabel#sectionHeading {{
    font-size: 10.8pt;
    font-weight: {em_weight};
    color: #1A2222;
    padding: 2px 0px 2px 8px;
    border-left: 3px solid #1E5B58;
}}
QLabel#panelSummary {{
    font-size: 10.2pt;
    font-weight: {em_weight};
    color: #1E2424;
}}
QLabel#muted {{
    color: #69706E;
    font-size: 9.5pt;
    font-weight: 400;
}}
QLabel#monoValue {{
    font-family: {MONO_FONT_CSS};
    font-size: 9.6pt;
    font-weight: 400;
    color: #232828;
}}
QLabel#floatingToast {{
    background-color: rgba(30, 91, 88, 0.94);
    color: #FFFFFF;
    border-radius: 16px;
    padding: 7px 18px;
    font-weight: {em_weight};
    font-size: 10pt;
}}
QFrame#dockHeader {{
    background-color: #F5F2EC;
    border-bottom: 1px solid #E6E0D7;
}}
QLabel#dockHeaderTitle {{
    color: #505856;
    font-size: 9.2pt;
    font-weight: {em_weight};
    letter-spacing: 0.4px;
}}
QPushButton#dockCloseBtn {{
    background: transparent;
    border: none;
    color: #888F8D;
    border-radius: 4px;
    padding: 2px 6px;
    font-weight: 400;
}}
QPushButton#dockCloseBtn:hover {{
    background: #EAE4DC;
    color: #232828;
}}
QFrame#floatingPill {{
    background-color: rgba(252, 251, 248, 0.93);
    border: 1px solid #E1DBD1;
    border-radius: 10px;
}}
QFrame#floatingPill QCheckBox {{
    font-size: 9.1pt;
    spacing: 5px;
}}
QFrame#floatingPill QCheckBox::indicator {{
    width: 14px;
    height: 14px;
}}
QFrame#floatingPill QLabel#muted {{
    font-size: 9.0pt;
}}
QFrame#floatingPill QSpinBox, QFrame#floatingPill QDoubleSpinBox {{
    padding: 2px 16px 2px 5px;
    min-height: 18px;
    font-size: 9.1pt;
}}
QFrame#floatingPill QComboBox {{
    padding: 2px 20px 2px 7px;
    min-height: 18px;
    font-size: 9.0pt;
}}
QFrame#floatingPill QComboBox::drop-down {{
    width: 18px;
}}
QFrame#floatingPill QSpinBox::up-button, QFrame#floatingPill QSpinBox::down-button,
QFrame#floatingPill QDoubleSpinBox::up-button, QFrame#floatingPill QDoubleSpinBox::down-button {{
    width: 15px;
}}
QFrame#infoCard {{
    background-color: #FCFBF8;
    border: 1px solid #E6E0D7;
    border-radius: 8px;
}}
QFrame#hairline {{
    background-color: #E5DFD6;
    color: #E5DFD6;
    max-height: 1px;
    margin: 4px 0px;
}}
QFrame#pillSeparator {{
    background-color: #E2DBD1;
    color: #E2DBD1;
    max-width: 1px;
    margin: 4px 3px;
}}
QPushButton {{
    background-color: #FCFBF8;
    border: 1px solid #DDD7CE;
    border-radius: 6px;
    padding: 6px 13px;
    color: #2A3030;
    font-weight: 400;
}}
QPushButton:hover {{
    background-color: #EEF5F4;
    border-color: #9BC0BC;
    color: #194E4B;
}}
QPushButton:pressed {{
    background-color: #DFECE9;
}}
QPushButton[accent="true"] {{
    background-color: #1E5B58;
    border: 1px solid #1E5B58;
    color: #FFFFFF;
    font-weight: {em_weight};
}}
QPushButton[accent="true"]:hover {{
    background-color: #174946;
    border-color: #174946;
    color: #FFFFFF;
}}
QPushButton[accent="true"]:pressed {{
    background-color: #123B39;
}}
QPushButton[pill="true"] {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 4px 7px;
    color: #5A6160;
    font-size: 9.1pt;
    font-weight: 400;
}}
QPushButton[pill="true"]:hover {{
    background-color: #EFECE6;
    color: #1E2424;
}}
QPushButton[pill="true"]:pressed {{
    background-color: #DFECE9;
    border-color: #BDD8D4;
    color: #1E5B58;
}}
QPushButton[pill="true"]:checked {{
    background-color: #E7F1EF;
    border-color: #BDD8D4;
    color: #1E5B58;
    font-weight: {em_weight};
}}
QPushButton:disabled, QPushButton[accent="true"]:disabled {{
    color: #9FA5A3;
    background-color: #EFECE6;
    border-color: #E3DDD4;
}}
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{
    background-color: #FFFFFF;
    border: 1px solid #DDD7CE;
    border-radius: 6px;
    padding: 5px 10px;
    color: #232828;
    min-height: 20px;
}}
QComboBox {{
    padding-right: 24px;
}}
QComboBox:editable {{
    padding-left: 8px;
}}
QComboBox QLineEdit {{
    background: transparent;
    border: none;
    padding: 0px;
    margin: 0px;
    min-height: 0px;
    color: #232828;
}}
QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover, QLineEdit:hover {{
    border-color: #C4BDB2;
}}
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus {{
    border-color: #1E5B58;
}}
QComboBox::drop-down {{
    subcontrol-origin: border;
    subcontrol-position: center right;
    width: 22px;
    border-left: 1px solid #EDE8E0;
    border-top-right-radius: 6px;
    border-bottom-right-radius: 6px;
}}
QComboBox::down-arrow {{
    image: url({down});
    width: 11px;
    height: 11px;
}}
QComboBox QAbstractItemView {{
    background-color: #FFFFFF;
    color: #232828;
    border: 1px solid #DDD7CE;
    border-radius: 6px;
    padding: 3px;
    outline: 0;
    selection-background-color: #E7F1EF;
    selection-color: #1E5B58;
}}
QSpinBox, QDoubleSpinBox,
QComboBox[numeric="true"],
QComboBox[numeric="true"] QLineEdit,
QComboBox[numeric="true"] QAbstractItemView {{
    font-family: {MONO_FONT_CSS};
    font-weight: 400;
}}
QSpinBox, QDoubleSpinBox {{
    padding-right: 24px;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button {{
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 22px;
    border-left: 1px solid #EDE8E0;
    border-top-right-radius: 6px;
    background: transparent;
}}
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 22px;
    border-left: 1px solid #EDE8E0;
    border-bottom-right-radius: 6px;
    background: transparent;
}}
QSpinBox::up-button:hover, QSpinBox::down-button:hover,
QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover {{
    background: #F0ECE5;
}}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
    image: url({up});
    width: 9px;
    height: 9px;
}}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
    image: url({down});
    width: 9px;
    height: 9px;
}}
QCheckBox {{
    spacing: 7px;
    color: #2A3030;
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1.2px solid #C8C1B6;
    background-color: #FFFFFF;
}}
QCheckBox::indicator:hover {{
    border-color: #1E5B58;
}}
QCheckBox::indicator:checked {{
    background-color: #1E5B58;
    border-color: #1E5B58;
    image: url({chk});
}}
QTabWidget::pane {{
    border: none;
    border-top: 1px solid #E3DDD4;
    background-color: #F5F2EC;
}}
QTabBar {{
    qproperty-drawBase: 0;
    background: transparent;
}}
QTabBar::tab {{
    background-color: transparent;
    color: #69706E;
    padding: 8px 14px 10px 14px;
    border: none;
    font-weight: 400;
}}
QTabBar::tab:hover {{
    color: #1E2424;
}}
QTabBar::tab:selected {{
    color: #1E5B58;
    font-weight: {em_weight};
}}
QTabWidget#bottomTabs::pane {{
    border: none;
    border-top: 1px solid #E3DDD4;
    background-color: #FFFFFF;
}}
QTreeWidget, QTableWidget, QListWidget {{
    background-color: #FCFBF8;
    alternate-background-color: #F7F4EE;
    border: 1px solid #E6E0D7;
    border-radius: 7px;
    gridline-color: #EFEAE2;
    selection-background-color: #E7F1EF;
    selection-color: #1A504D;
    show-decoration-selected: 1;
    outline: 0;
}}
QTreeWidget::item, QTableWidget::item {{
    padding: 4px 6px;
    border: none;
}}
QTableWidget#atomTable::item {{
    padding: 2px 0px;
}}
QTreeWidget::item:hover, QTableWidget::item:hover {{
    background-color: #F1F6F5;
    color: #232828;
}}
QTreeWidget::item:selected, QTableWidget::item:selected {{
    background-color: #E7F1EF;
    color: #1A504D;
}}
QTreeWidget::item:selected:!active, QTableWidget::item:selected:!active {{
    background-color: #ECF3F1;
    color: #1A504D;
}}
QTreeWidget::branch {{
    background: transparent;
}}
QTreeWidget::branch:hover {{
    background-color: #F1F6F5;
}}
QTreeWidget::branch:selected {{
    background-color: #E7F1EF;
}}
QTreeWidget::branch:selected:!active {{
    background-color: #ECF3F1;
}}
QTreeWidget::branch:has-children:!has-siblings:closed,
QTreeWidget::branch:closed:has-children:has-siblings {{
    image: url({tree_right});
}}
QTreeWidget::branch:open:has-children:!has-siblings,
QTreeWidget::branch:open:has-children:has-siblings {{
    image: url({tree_down});
}}
QTableWidget QComboBox, QTableWidget QSpinBox, QTableWidget QDoubleSpinBox,
QTreeWidget QComboBox, QTreeWidget QSpinBox, QTreeWidget QDoubleSpinBox {{
    padding: 1px 22px 1px 8px;
    min-height: 18px;
    border-radius: 5px;
    margin: 2px 3px;
}}
QTreeWidget QLineEdit {{
    padding: 1px 8px 1px 8px;
    min-height: 18px;
    border-radius: 5px;
    margin: 2px 3px;
}}
QTableWidget QComboBox:editable, QTreeWidget QComboBox:editable {{
    padding-left: 4px;
}}
QTableWidget QComboBox QLineEdit,
QTableWidget QSpinBox QLineEdit,
QTableWidget QDoubleSpinBox QLineEdit,
QTreeWidget QComboBox QLineEdit,
QTreeWidget QSpinBox QLineEdit,
QTreeWidget QDoubleSpinBox QLineEdit {{
    background: transparent;
    border: none;
    padding: 0px;
    margin: 0px;
    min-height: 0px;
}}
QTableWidget QComboBox::drop-down,
QTableWidget QSpinBox::up-button, QTableWidget QSpinBox::down-button,
QTableWidget QDoubleSpinBox::up-button, QTableWidget QDoubleSpinBox::down-button,
QTreeWidget QComboBox::drop-down,
QTreeWidget QSpinBox::up-button, QTreeWidget QSpinBox::down-button,
QTreeWidget QDoubleSpinBox::up-button, QTreeWidget QDoubleSpinBox::down-button {{
    width: 20px;
}}
QHeaderView::section {{
    background-color: #F6F3ED;
    color: #5C6462;
    padding: 6px 7px;
    border: none;
    border-bottom: 1px solid #E3DDD4;
    border-right: 1px solid #EFEAE2;
    font-weight: {em_weight};
    font-size: 9.3pt;
}}
QTableWidget#atomTable QHeaderView::section {{
    padding: 5px 0px;
    font-weight: 500;
    font-size: {atom_hdr_size};
}}
QPlainTextEdit#codeEditor, QPlainTextEdit#diffViewer {{
    font-family: {MONO_FONT_CSS};
    font-size: 10.5pt;
    font-weight: 400;
}}
QStatusBar {{
    background-color: #F5F2EC;
    color: #69706E;
    border-top: 1px solid #E3DDD4;
    padding: 3px 8px;
}}
QStatusBar QLabel {{
    color: #69706E;
    font-size: 9.2pt;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px 1px;
}}
QScrollBar::handle:vertical {{
    background: #D4CEC4;
    min-height: 28px;
    border-radius: 4px;
}}
QScrollBar::handle:vertical:hover {{
    background: #B4ADA2;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 8px;
    margin: 1px 2px;
}}
QScrollBar::handle:horizontal {{
    background: #D4CEC4;
    min-width: 28px;
    border-radius: 4px;
}}
QScrollBar::handle:horizontal:hover {{
    background: #B4ADA2;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}
"""


@lru_cache(maxsize=4)
def _build_dark_qss(*, prefer_cjk: bool = False) -> str:
    down = icon_path("chevron-down-dark.svg")
    up = icon_path("chevron-up-dark.svg")
    tree_right = icon_path("tree-chevron-right-dark.svg")
    tree_down = icon_path("tree-chevron-down-dark.svg")
    chk = icon_path("check-white.svg")
    ui_font = UI_FONT_CJK_CSS if prefer_cjk else UI_FONT_LATIN_CSS
    em_weight = 500 if prefer_cjk else 600
    atom_hdr_size = "8.0pt" if prefer_cjk else "7.2pt"
    return f"""
QMainWindow, QDialog, QScrollArea, QWidget#panelSurface {{
    background-color: #1D2021;
    color: #E6E9E8;
}}
QMainWindow::separator {{
    background-color: #2E3335;
    width: 1px;
    height: 1px;
}}
QMainWindow::separator:hover {{
    background-color: #5AAFA9;
}}
QWidget {{
    color: #E6E9E8;
    font-family: {ui_font};
    font-size: 10.2pt;
    font-weight: 400;
    selection-background-color: #2C6F6B;
    selection-color: #FFFFFF;
}}
QWidget#structureWorkspace {{
    background-color: #181A1B;
}}
QMenuBar, QMenu, QToolBar {{
    background-color: #212527;
}}
QMenuBar {{
    padding: 4px 10px;
    border-bottom: 1px solid #2E3335;
}}
QMenuBar::item {{
    padding: 5px 11px;
    border-radius: 5px;
}}
QMenuBar::item:selected, QMenu::item:selected {{
    background-color: #243938;
    color: #7AD1CA;
}}
QMenu {{
    border: 1px solid #353B3D;
    border-radius: 7px;
    padding: 5px;
}}
QMenu::item {{
    padding: 6px 24px 6px 14px;
    border-radius: 5px;
}}
QMenu::separator {{
    height: 1px;
    background: #303638;
    margin: 4px 8px;
}}
QToolBar {{
    padding: 8px 14px;
    spacing: 8px;
    border-bottom: 1px solid #2E3335;
}}
QLabel#brand {{
    font-family: {DISPLAY_FONT_CSS};
    font-size: 15.5pt;
    font-weight: 600;
    color: #6FC2BC;
    letter-spacing: -0.1px;
    padding-right: 14px;
}}
QLabel#platformBadge {{
    color: #7AD1CA;
    font-family: {MONO_FONT_CSS};
    font-size: 9.2pt;
    font-weight: 500;
    padding: 5px 12px;
    background-color: #223433;
    border: 1px solid #314D4B;
    border-radius: 12px;
}}
QLabel#heading {{
    font-family: {DISPLAY_FONT_CSS};
    font-size: 15.5pt;
    font-weight: 600;
    color: #F0F3F2;
    letter-spacing: -0.1px;
}}
QLabel#formulaTitle {{
    font-family: {DISPLAY_FONT_CSS};
    font-size: 13.5pt;
    font-weight: 600;
    color: #F0F3F2;
    letter-spacing: 0.1px;
}}
QLabel#sectionHeading {{
    font-size: 10.8pt;
    font-weight: {em_weight};
    color: #EDF1F0;
    padding: 2px 0px 2px 8px;
    border-left: 3px solid #5AAFA9;
}}
QLabel#panelSummary {{
    font-size: 10.2pt;
    font-weight: {em_weight};
    color: #EDF1F0;
}}
QLabel#muted {{
    color: #939B99;
    font-size: 9.5pt;
    font-weight: 400;
}}
QLabel#monoValue {{
    font-family: {MONO_FONT_CSS};
    font-size: 9.6pt;
    font-weight: 400;
    color: #E6E9E8;
}}
QLabel#floatingToast {{
    background-color: rgba(44, 111, 107, 0.95);
    color: #FFFFFF;
    border-radius: 16px;
    padding: 7px 18px;
    font-weight: {em_weight};
    font-size: 10pt;
}}
QFrame#dockHeader {{
    background-color: #212527;
    border-bottom: 1px solid #2E3335;
}}
QLabel#dockHeaderTitle {{
    color: #9AA2A0;
    font-size: 9.2pt;
    font-weight: {em_weight};
    letter-spacing: 0.4px;
}}
QPushButton#dockCloseBtn {{
    background: transparent;
    border: none;
    color: #848C8A;
    border-radius: 4px;
    padding: 2px 6px;
    font-weight: 400;
}}
QPushButton#dockCloseBtn:hover {{
    background: #303638;
    color: #FFFFFF;
}}
QFrame#floatingPill {{
    background-color: rgba(31, 35, 37, 0.92);
    border: 1px solid #343A3C;
    border-radius: 10px;
}}
QFrame#floatingPill QCheckBox {{
    font-size: 9.1pt;
    spacing: 5px;
}}
QFrame#floatingPill QCheckBox::indicator {{
    width: 14px;
    height: 14px;
}}
QFrame#floatingPill QLabel#muted {{
    font-size: 9.0pt;
}}
QFrame#floatingPill QSpinBox, QFrame#floatingPill QDoubleSpinBox {{
    padding: 2px 16px 2px 5px;
    min-height: 18px;
    font-size: 9.1pt;
}}
QFrame#floatingPill QComboBox {{
    padding: 2px 20px 2px 7px;
    min-height: 18px;
    font-size: 9.0pt;
}}
QFrame#floatingPill QComboBox::drop-down {{
    width: 18px;
}}
QFrame#floatingPill QSpinBox::up-button, QFrame#floatingPill QSpinBox::down-button,
QFrame#floatingPill QDoubleSpinBox::up-button, QFrame#floatingPill QDoubleSpinBox::down-button {{
    width: 15px;
}}
QFrame#infoCard {{
    background-color: #222628;
    border: 1px solid #303537;
    border-radius: 8px;
}}
QFrame#hairline {{
    background-color: #2F3537;
    color: #2F3537;
    max-height: 1px;
    margin: 4px 0px;
}}
QFrame#pillSeparator {{
    background-color: #353C3E;
    color: #353C3E;
    max-width: 1px;
    margin: 4px 3px;
}}
QPushButton {{
    background-color: #262B2D;
    border: 1px solid #373E40;
    border-radius: 6px;
    padding: 6px 13px;
    color: #E6E9E8;
    font-weight: 400;
}}
QPushButton:hover {{
    background-color: #263938;
    border-color: #4D8F8A;
}}
QPushButton[accent="true"] {{
    background-color: #26706B;
    border: 1px solid #2E847E;
    color: #FFFFFF;
    font-weight: {em_weight};
}}
QPushButton[accent="true"]:hover {{
    background-color: #2E847E;
}}
QPushButton[pill="true"] {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 4px 7px;
    color: #9AA2A0;
    font-size: 9.1pt;
    font-weight: 400;
}}
QPushButton[pill="true"]:hover {{
    background-color: #2C3133;
    color: #FFFFFF;
}}
QPushButton[pill="true"]:pressed {{
    background-color: #233B3A;
    border-color: #396966;
    color: #7AD1CA;
}}
QPushButton[pill="true"]:checked {{
    background-color: #233B3A;
    border-color: #396966;
    color: #7AD1CA;
    font-weight: {em_weight};
}}
QPushButton:disabled, QPushButton[accent="true"]:disabled {{
    color: #676F6D;
    background-color: #222526;
    border-color: #2E3335;
}}
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{
    background-color: #24282A;
    border: 1px solid #383F41;
    border-radius: 6px;
    padding: 5px 10px;
    color: #E6E9E8;
    min-height: 20px;
}}
QComboBox {{
    padding-right: 24px;
}}
QComboBox:editable {{
    padding-left: 8px;
}}
QComboBox QLineEdit {{
    background: transparent;
    border: none;
    padding: 0px;
    margin: 0px;
    min-height: 0px;
    color: #E6E9E8;
}}
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus {{
    border-color: #5AAFA9;
}}
QComboBox::drop-down {{
    subcontrol-origin: border;
    subcontrol-position: center right;
    width: 22px;
    border-left: 1px solid #33393B;
}}
QComboBox::down-arrow {{
    image: url({down});
    width: 11px;
    height: 11px;
}}
QComboBox QAbstractItemView {{
    background-color: #24282A;
    color: #E6E9E8;
    border: 1px solid #383F41;
    selection-background-color: #243938;
    selection-color: #7AD1CA;
}}
QSpinBox, QDoubleSpinBox,
QComboBox[numeric="true"],
QComboBox[numeric="true"] QLineEdit,
QComboBox[numeric="true"] QAbstractItemView {{
    font-family: {MONO_FONT_CSS};
    font-weight: 400;
}}
QSpinBox, QDoubleSpinBox {{
    padding-right: 24px;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    width: 22px;
    border-left: 1px solid #33393B;
    background: transparent;
}}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
    image: url({up});
    width: 9px;
    height: 9px;
}}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
    image: url({down});
    width: 9px;
    height: 9px;
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1.2px solid #4E5658;
    background-color: #24282A;
}}
QCheckBox::indicator:checked {{
    background-color: #2E847E;
    border-color: #2E847E;
    image: url({chk});
}}
QTabWidget::pane {{
    border: none;
    border-top: 1px solid #2E3335;
    background-color: #1D2021;
}}
QTabBar {{
    qproperty-drawBase: 0;
    background: transparent;
}}
QTabBar::tab {{
    background-color: transparent;
    color: #939B99;
    padding: 8px 14px 10px 14px;
    border: none;
    font-weight: 400;
}}
QTabBar::tab:hover {{
    color: #E6E9E8;
}}
QTabBar::tab:selected {{
    color: #6FC2BC;
    font-weight: {em_weight};
}}
QTabWidget#bottomTabs::pane {{
    border: none;
    border-top: 1px solid #2E3335;
    background-color: #1F2224;
}}
QTreeWidget, QTableWidget, QListWidget {{
    background-color: #1F2224;
    alternate-background-color: #232729;
    border: 1px solid #303537;
    border-radius: 7px;
    gridline-color: #2B3032;
    selection-background-color: #243938;
    selection-color: #8BE0D9;
    show-decoration-selected: 1;
    outline: 0;
}}
QTreeWidget::item, QTableWidget::item {{
    padding: 4px 6px;
    border: none;
}}
QTableWidget#atomTable::item {{
    padding: 2px 0px;
}}
QTreeWidget::item:hover, QTableWidget::item:hover {{
    background-color: #262D2E;
    color: #E6E9E8;
}}
QTreeWidget::item:selected, QTableWidget::item:selected {{
    background-color: #243938;
    color: #8BE0D9;
}}
QTreeWidget::item:selected:!active, QTableWidget::item:selected:!active {{
    background-color: #223332;
    color: #8BE0D9;
}}
QTreeWidget::branch {{
    background: transparent;
}}
QTreeWidget::branch:hover {{
    background-color: #262D2E;
}}
QTreeWidget::branch:selected {{
    background-color: #243938;
}}
QTreeWidget::branch:selected:!active {{
    background-color: #223332;
}}
QTreeWidget::branch:has-children:!has-siblings:closed,
QTreeWidget::branch:closed:has-children:has-siblings {{
    image: url({tree_right});
}}
QTreeWidget::branch:open:has-children:!has-siblings,
QTreeWidget::branch:open:has-children:has-siblings {{
    image: url({tree_down});
}}
QTableWidget QComboBox, QTableWidget QSpinBox, QTableWidget QDoubleSpinBox,
QTreeWidget QComboBox, QTreeWidget QSpinBox, QTreeWidget QDoubleSpinBox {{
    padding: 1px 22px 1px 8px;
    min-height: 18px;
    border-radius: 5px;
    margin: 2px 3px;
}}
QTreeWidget QLineEdit {{
    padding: 1px 8px 1px 8px;
    min-height: 18px;
    border-radius: 5px;
    margin: 2px 3px;
}}
QTableWidget QComboBox:editable, QTreeWidget QComboBox:editable {{
    padding-left: 4px;
}}
QTableWidget QComboBox QLineEdit,
QTableWidget QSpinBox QLineEdit,
QTableWidget QDoubleSpinBox QLineEdit,
QTreeWidget QComboBox QLineEdit,
QTreeWidget QSpinBox QLineEdit,
QTreeWidget QDoubleSpinBox QLineEdit {{
    background: transparent;
    border: none;
    padding: 0px;
    margin: 0px;
    min-height: 0px;
}}
QTableWidget QComboBox::drop-down,
QTableWidget QSpinBox::up-button, QTableWidget QSpinBox::down-button,
QTableWidget QDoubleSpinBox::up-button, QTableWidget QDoubleSpinBox::down-button,
QTreeWidget QComboBox::drop-down,
QTreeWidget QSpinBox::up-button, QTreeWidget QSpinBox::down-button,
QTreeWidget QDoubleSpinBox::up-button, QTreeWidget QDoubleSpinBox::down-button {{
    width: 20px;
}}
QHeaderView::section {{
    background-color: #232729;
    color: #9AA2A0;
    padding: 6px 7px;
    border: none;
    border-bottom: 1px solid #303537;
    border-right: 1px solid #2B3032;
    font-weight: {em_weight};
    font-size: 9.3pt;
}}
QTableWidget#atomTable QHeaderView::section {{
    padding: 5px 0px;
    font-weight: 500;
    font-size: {atom_hdr_size};
}}
QPlainTextEdit#codeEditor, QPlainTextEdit#diffViewer {{
    font-family: {MONO_FONT_CSS};
    font-size: 10.5pt;
    font-weight: 400;
}}
QStatusBar {{
    background-color: #212527;
    color: #939B99;
    border-top: 1px solid #2E3335;
    padding: 3px 8px;
}}
QStatusBar QLabel {{
    color: #939B99;
    font-size: 9.2pt;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
}}
QScrollBar::handle:vertical {{
    background: #3F4648;
    min-height: 28px;
    border-radius: 4px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 8px;
}}
QScrollBar::handle:horizontal {{
    background: #3F4648;
    min-width: 28px;
    border-radius: 4px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}
"""


def get_palette(theme: ThemeName) -> EditorPalette:
    return DARK_PALETTE if theme == "dark" else LIGHT_PALETTE


def apply_theme(app: QApplication, theme: ThemeName, *, prefer_cjk: bool = False) -> EditorPalette:
    qss = (
        _build_dark_qss(prefer_cjk=prefer_cjk)
        if theme == "dark"
        else _build_light_qss(prefer_cjk=prefer_cjk)
    )
    if app.styleSheet() != qss:
        app.setStyleSheet(qss)
    return get_palette(theme)
