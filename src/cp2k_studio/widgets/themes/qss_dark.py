"""Dark Warm Obsidian Slate Qt stylesheet builder."""

from __future__ import annotations

from functools import lru_cache

from .palettes import DISPLAY_FONT_CSS, MONO_FONT_CSS, UI_FONT_CJK_CSS, UI_FONT_LATIN_CSS, icon_path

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
