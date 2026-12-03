"""QSS rules for tabs, trees, tables, headers, code editors, status bar, and scrollbars."""

from __future__ import annotations

from typing import Mapping

_VIEWS_QSS_TEMPLATE = """
QTabWidget::pane {{
    border: none;
    border-top: 1px solid {tab_pane_border};
    background-color: {tab_pane_bg};
}}
QTabBar {{
    qproperty-drawBase: 0;
    background: transparent;
}}
QTabBar::tab {{
    background-color: transparent;
    color: {tab_fg};
    padding: 8px 14px 10px 14px;
    border: none;
    font-weight: 400;
}}
QTabBar::tab:hover {{
    color: {tab_hover_fg};
}}
QTabBar::tab:selected {{
    color: {tab_sel_fg};
    font-weight: {em_weight};
}}
QTabWidget#bottomTabs::pane {{
    border: none;
    border-top: 1px solid {tab_pane_border};
    background-color: {bottom_pane_bg};
}}
QTreeWidget, QTableWidget, QListWidget {{
    background-color: {view_bg};
    alternate-background-color: {view_alt_bg};
    border: 1px solid {view_border};
    border-radius: 7px;
    gridline-color: {view_grid};
    selection-background-color: {view_sel_bg};
    selection-color: {view_sel_fg};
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
    background-color: {view_hover_bg};
    color: {fg};
}}
QTreeWidget::item:selected, QTableWidget::item:selected {{
    background-color: {view_sel_bg};
    color: {view_sel_fg};
}}
QTreeWidget::item:selected:!active, QTableWidget::item:selected:!active {{
    background-color: {view_inactive_bg};
    color: {view_sel_fg};
}}
QTreeWidget::branch {{
    background: transparent;
}}
QTreeWidget::branch:hover {{
    background-color: {view_hover_bg};
}}
QTreeWidget::branch:selected {{
    background-color: {view_sel_bg};
}}
QTreeWidget::branch:selected:!active {{
    background-color: {view_inactive_bg};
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
    background-color: {header_bg};
    color: {header_fg};
    padding: 6px 7px;
    border: none;
    border-bottom: 1px solid {header_border_b};
    border-right: 1px solid {header_border_r};
    font-weight: {em_weight};
    font-size: 9.3pt;
}}
QTableWidget#atomTable QHeaderView::section {{
    padding: 5px 0px;
    font-weight: 500;
    font-size: {atom_hdr_size};
}}
QPlainTextEdit#codeEditor, QPlainTextEdit#diffViewer {{
    font-family: {mono_font};
    font-size: 10.5pt;
    font-weight: 400;
}}
QStatusBar {{
    background-color: {status_bg};
    color: {status_fg};
    border-top: 1px solid {status_border};
    padding: 3px 8px;
}}
QStatusBar QLabel {{
    color: {status_fg};
    font-size: 9.2pt;
}}
QPushButton[compact="true"] {{
    padding: 3px 10px;
    font-size: 9.2pt;
}}
QPushButton[compactIcon="true"] {{
    padding: 0px;
    font-size: 9.5pt;
}}
QPushButton#statusScaleBtn {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    color: {scale_btn_fg};
    padding: 1px 6px;
    font-size: 9.2pt;
    font-weight: 500;
}}
QPushButton#statusScaleBtn:hover {{
    background-color: {scale_btn_hover_bg};
    border-color: {scale_btn_hover_border};
    color: {scale_btn_hover_fg};
}}
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px 1px;
}}
QScrollBar::handle:vertical {{
    background: {scroll_handle};
    min-height: 28px;
    border-radius: 4px;
}}
QScrollBar::handle:vertical:hover {{
    background: {scroll_handle_hover};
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
    background: {scroll_handle};
    min-width: 28px;
    border-radius: 4px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {scroll_handle_hover};
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}
"""


def build_views_qss(tokens: Mapping[str, str]) -> str:
    return _VIEWS_QSS_TEMPLATE.format_map(tokens)
