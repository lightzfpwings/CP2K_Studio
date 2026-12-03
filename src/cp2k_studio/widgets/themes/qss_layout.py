"""QSS rules for window chrome, menus, toolbars, frames, buttons, inputs, and checkboxes."""

from __future__ import annotations

from typing import Mapping

_LAYOUT_QSS_TEMPLATE = """
QMainWindow, QDialog, QScrollArea, QWidget#panelSurface {{
    background-color: {surface_bg};
    color: {fg};
}}
QMainWindow::separator {{
    background-color: {sep_bg};
    width: 1px;
    height: 1px;
}}
QMainWindow::separator:hover {{
    background-color: {sep_hover};
}}
QWidget {{
    color: {fg};
    font-family: {ui_font};
    font-size: 10.2pt;
    font-weight: 400;
    selection-background-color: {sel_bg};
    selection-color: {sel_fg};
}}
QWidget#structureWorkspace {{
    background-color: {workspace_bg};
}}
QMenuBar, QMenu, QToolBar {{
    background-color: {chrome_bg};
}}
QMenuBar {{
    padding: 4px 10px;
    border-bottom: 1px solid {menubar_border};
}}
QMenuBar::item {{
    padding: 5px 11px;
    border-radius: 5px;
    color: {menubar_fg};
}}
QMenuBar::item:selected, QMenu::item:selected {{
    background-color: {menu_sel_bg};
    color: {menu_sel_fg};
}}
QMenu {{
    border: 1px solid {menu_border};
    border-radius: 7px;
    padding: 5px;
}}
QMenu::item {{
    padding: 6px 24px 6px 14px;
    border-radius: 5px;
}}
QMenu::separator {{
    height: 1px;
    background: {menu_sep};
    margin: 4px 8px;
}}
QToolBar {{
    padding: 8px 14px;
    spacing: 8px;
    border-bottom: 1px solid {toolbar_border};
}}
QLabel#brand {{
    font-family: {display_font};
    font-size: 15.5pt;
    font-weight: 600;
    color: {brand_fg};
    letter-spacing: -0.1px;
    padding-right: 14px;
}}
QLabel#platformBadge {{
    color: {badge_fg};
    font-family: {mono_font};
    font-size: 9.2pt;
    font-weight: 500;
    padding: 5px 12px;
    background-color: {badge_bg};
    border: 1px solid {badge_border};
    border-radius: 12px;
}}
QLabel#heading {{
    font-family: {display_font};
    font-size: 15.5pt;
    font-weight: 600;
    color: {heading_fg};
    letter-spacing: -0.1px;
}}
QLabel#formulaTitle {{
    font-family: {display_font};
    font-size: 13.5pt;
    font-weight: 600;
    color: {heading_fg};
    letter-spacing: 0.1px;
}}
QLabel#sectionHeading {{
    font-size: 10.8pt;
    font-weight: {em_weight};
    color: {sec_heading_fg};
    padding: 2px 0px 2px 8px;
    border-left: 3px solid {sec_heading_accent};
}}
QLabel#panelSummary {{
    font-size: 10.2pt;
    font-weight: {em_weight};
    color: {sec_heading_fg};
}}
QLabel#muted {{
    color: {muted_fg};
    font-size: 9.5pt;
    font-weight: 400;
}}
QLabel#monoValue {{
    font-family: {mono_font};
    font-size: 9.6pt;
    font-weight: 400;
    color: {fg};
}}
QLabel#floatingToast {{
    background-color: {toast_bg};
    color: #FFFFFF;
    border-radius: 16px;
    padding: 7px 18px;
    font-weight: {em_weight};
    font-size: 10pt;
}}
QFrame#dockHeader {{
    background-color: {dock_hdr_bg};
    border-bottom: 1px solid {dock_hdr_border};
}}
QLabel#dockHeaderTitle {{
    color: {dock_hdr_fg};
    font-size: 9.2pt;
    font-weight: {em_weight};
    letter-spacing: 0.4px;
}}
QPushButton#dockCloseBtn {{
    background: transparent;
    border: none;
    color: {dock_close_fg};
    border-radius: 4px;
    padding: 2px 6px;
    font-weight: 400;
}}
QPushButton#dockCloseBtn:hover {{
    background: {dock_close_hover_bg};
    color: {dock_close_hover_fg};
}}
QFrame#floatingPill {{
    background-color: {pill_bg};
    border: 1px solid {pill_border};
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
    background-color: {card_bg};
    border: 1px solid {card_border};
    border-radius: 8px;
}}
QFrame#hairline {{
    background-color: {hairline};
    color: {hairline};
    max-height: 1px;
    margin: 4px 0px;
}}
QFrame#pillSeparator {{
    background-color: {pill_sep};
    color: {pill_sep};
    max-width: 1px;
    margin: 4px 3px;
}}
QPushButton {{
    background-color: {btn_bg};
    border: 1px solid {btn_border};
    border-radius: 6px;
    padding: 6px 13px;
    color: {btn_fg};
    font-weight: 400;
}}
QPushButton:hover {{
    background-color: {btn_hover_bg};
    border-color: {btn_hover_border};
    color: {btn_hover_fg};
}}
QPushButton:pressed {{
    background-color: {btn_press_bg};
}}
QPushButton[accent="true"] {{
    background-color: {accent_bg};
    border: 1px solid {accent_border};
    color: #FFFFFF;
    font-weight: {em_weight};
}}
QPushButton[accent="true"]:hover {{
    background-color: {accent_hover_bg};
    border-color: {accent_hover_border};
    color: #FFFFFF;
}}
QPushButton[accent="true"]:pressed {{
    background-color: {accent_press_bg};
}}
QPushButton[pill="true"] {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 4px 7px;
    color: {pill_btn_fg};
    font-size: 9.1pt;
    font-weight: 400;
}}
QPushButton[pill="true"]:hover {{
    background-color: {pill_btn_hover_bg};
    color: {pill_btn_hover_fg};
}}
QPushButton[pill="true"]:pressed {{
    background-color: {pill_btn_press_bg};
    border-color: {pill_btn_press_border};
    color: {pill_btn_press_fg};
}}
QPushButton[pill="true"]:checked {{
    background-color: {pill_btn_chk_bg};
    border-color: {pill_btn_chk_border};
    color: {pill_btn_chk_fg};
    font-weight: {em_weight};
}}
QPushButton:disabled, QPushButton[accent="true"]:disabled {{
    color: {disabled_fg};
    background-color: {disabled_bg};
    border-color: {disabled_border};
}}
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{
    background-color: {input_bg};
    border: 1px solid {input_border};
    border-radius: 6px;
    padding: 5px 10px;
    color: {fg};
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
    color: {fg};
}}
QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover, QLineEdit:hover {{
    border-color: {input_hover_border};
}}
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus {{
    border-color: {input_focus_border};
}}
QComboBox::drop-down {{
    subcontrol-origin: border;
    subcontrol-position: center right;
    width: 22px;
    border-left: 1px solid {dropdown_border};
    border-top-right-radius: 6px;
    border-bottom-right-radius: 6px;
}}
QComboBox::down-arrow {{
    image: url({down});
    width: 11px;
    height: 11px;
}}
QComboBox QAbstractItemView {{
    background-color: {input_bg};
    color: {fg};
    border: 1px solid {input_border};
    border-radius: 6px;
    padding: 3px;
    outline: 0;
    selection-background-color: {menu_sel_bg};
    selection-color: {menu_sel_fg};
}}
QSpinBox, QDoubleSpinBox,
QComboBox[numeric="true"],
QComboBox[numeric="true"] QLineEdit,
QComboBox[numeric="true"] QAbstractItemView {{
    font-family: {mono_font};
    font-weight: 400;
}}
QSpinBox, QDoubleSpinBox {{
    padding-right: 24px;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button {{
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 22px;
    border-left: 1px solid {dropdown_border};
    border-top-right-radius: 6px;
    background: transparent;
}}
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 22px;
    border-left: 1px solid {dropdown_border};
    border-bottom-right-radius: 6px;
    background: transparent;
}}
QSpinBox::up-button:hover, QSpinBox::down-button:hover,
QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover {{
    background: {spin_hover_bg};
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
    color: {chk_fg};
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1.2px solid {chk_border};
    background-color: {chk_bg};
}}
QCheckBox::indicator:hover {{
    border-color: {chk_hover_border};
}}
QCheckBox::indicator:checked {{
    background-color: {chk_checked_bg};
    border-color: {chk_checked_border};
    image: url({chk});
}}
"""


def build_layout_qss(tokens: Mapping[str, str]) -> str:
    return _LAYOUT_QSS_TEMPLATE.format_map(tokens)
