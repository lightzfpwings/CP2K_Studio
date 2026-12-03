"""Dock layout construction, splitter interaction, and window/drop event handling."""

from __future__ import annotations

from pathlib import Path
from typing import Tuple

from PySide6.QtCore import QEvent, QPoint, Qt, QTimer
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QMouseEvent, QResizeEvent, QShowEvent
from PySide6.QtWidgets import (
    QDockWidget,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from cp2k_studio.core import tr
from cp2k_studio.widgets.editor import (
    AstTreeWidget,
    CP2KCodeEditor,
    DiagnosticsPanel,
    SectionInspectorPanel,
)
from cp2k_studio.widgets.motion import AnimatedTabWidget, animations_enabled
from cp2k_studio.widgets.options import CalculationOptionsPanel, SchemaBrowserPanel
from cp2k_studio.widgets.predefined import PresetsBar
from cp2k_studio.widgets.structure_panel import StructurePanel
from cp2k_studio.widgets.viewport import StructureViewportWidget

from .dock_anim import _MainWindowDockAnimMixin


def _install_clean_dock_header(dock: QDockWidget, title: str) -> Tuple[QLabel, QPushButton]:
    """Replace dated native Windows dock chrome with a minimalist editorial header bar."""
    bar = QFrame(dock)
    bar.setObjectName("dockHeader")
    row = QHBoxLayout(bar)
    row.setContentsMargins(12, 6, 8, 6)
    row.setSpacing(6)
    lbl = QLabel(title, bar)
    lbl.setObjectName("dockHeaderTitle")
    btn = QPushButton("×", bar)
    btn.setObjectName("dockCloseBtn")
    btn.setFixedSize(24, 24)
    btn.setToolTip(tr("dock.close_tooltip"))
    btn.clicked.connect(dock.close)
    row.addWidget(lbl, 1)
    row.addWidget(btn)
    dock.setTitleBarWidget(bar)
    return lbl, btn


class _MainWindowLayoutMixin(_MainWindowDockAnimMixin):
    """Dock assembly, splitter double-click reset, and window/drop event handlers."""

    def _init_widgets(self) -> None:
        self.viewport = StructureViewportWidget(self, render_mode=self._render_mode)
        self.setCentralWidget(self.viewport)

        self.structure_panel = StructurePanel(self)
        self.structure_dock = QDockWidget(tr("dock.structure.title"), self)
        self.structure_dock.setObjectName("dock_structure")
        self.structure_dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetClosable)
        self.structure_dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea)
        self.structure_dock.setWidget(self.structure_panel)
        self._dock_headers["structure"] = _install_clean_dock_header(
            self.structure_dock, tr("dock.structure.header")
        )
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.structure_dock)

        self.bottom_tabs = AnimatedTabWidget(self)
        self.bottom_tabs.setObjectName("bottomTabs")
        self.bottom_tabs.setMinimumWidth(240)
        self.bottom_tabs.tabBar().setExpanding(False)
        self.bottom_tabs.tabBar().setUsesScrollButtons(True)

        inp_container = QWidget(self)
        inp_layout = QVBoxLayout(inp_container)
        inp_layout.setContentsMargins(0, 0, 0, 0)
        inp_layout.setSpacing(0)
        self.presets_bar = PresetsBar(inp_container)
        self.editor = CP2KCodeEditor(inp_container)
        inp_layout.addWidget(self.presets_bar)
        inp_layout.addWidget(self.editor, 1)
        self.bottom_tabs.addTab(inp_container, tr("tab.input_preview"))

        self.diagnostics_panel = DiagnosticsPanel(self)
        self.bottom_tabs.addTab(self.diagnostics_panel, tr("tab.diagnostics"))

        self.bottom_dock = QDockWidget(tr("dock.input.title"), self)
        self.bottom_dock.setObjectName("dock_input_preview")
        self.bottom_dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetClosable)
        self.bottom_dock.setAllowedAreas(Qt.DockWidgetArea.RightDockWidgetArea)
        self.bottom_dock.setWidget(self.bottom_tabs)
        self._dock_headers["input"] = _install_clean_dock_header(
            self.bottom_dock, tr("dock.input.header")
        )
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.bottom_dock)

        self.options_panel = CalculationOptionsPanel(self.controller, self)

        adv_container = QWidget(self)
        adv_container.setObjectName("panelSurface")
        adv_container.setMinimumWidth(0)
        adv_layout = QVBoxLayout(adv_container)
        adv_layout.setContentsMargins(6, 2, 6, 2)
        adv_splitter = QSplitter(Qt.Orientation.Horizontal, adv_container)
        adv_splitter.setMinimumWidth(0)
        self.ast_tree = AstTreeWidget(adv_splitter)
        self.ast_tree.setMinimumWidth(140)
        self.inspector = SectionInspectorPanel(adv_splitter)
        self.inspector.setMinimumWidth(180)
        adv_splitter.setSizes([320, 400])
        adv_layout.addWidget(adv_splitter)
        self._advanced_ast_tab = adv_container
        self.options_panel.tabs.addTab(adv_container, tr("tab.advanced_ast"))

        self.schema_browser = SchemaBrowserPanel(self)
        self._schema_browser_tab = self.schema_browser
        self.options_panel.tabs.addTab(self.schema_browser, tr("tab.all_parameters"))

        self.options_dock = QDockWidget(tr("dock.options.title"), self)
        self.options_dock.setObjectName("dock_options")
        self.options_dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetClosable)
        self.options_dock.setAllowedAreas(Qt.DockWidgetArea.BottomDockWidgetArea)
        self.options_dock.setWidget(self.options_panel)
        self._dock_headers["options"] = _install_clean_dock_header(
            self.options_dock, tr("dock.options.header")
        )
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.options_dock)

        self.setCorner(Qt.Corner.BottomLeftCorner, Qt.DockWidgetArea.LeftDockWidgetArea)
        self.setCorner(Qt.Corner.BottomRightCorner, Qt.DockWidgetArea.RightDockWidgetArea)
        self._apply_default_dock_proportions(animate=False)

    def _sync_extended_splitters(self) -> None:
        h_tip = tr("dock.splitter_tooltip")
        v_tip = tr("dock.v_splitter_tooltip")
        for child in self.findChildren(QWidget, "qt_qmainwindow_extended_splitter"):
            if not child.property("_cp2k_splitter_hooked"):
                child.installEventFilter(self)
                child.setProperty("_cp2k_splitter_hooked", True)
            geom = child.geometry()
            if geom.height() > geom.width():
                child.setToolTip(h_tip)
            elif geom.width() > geom.height():
                child.setToolTip(v_tip)
            else:
                child.setToolTip("")

    def _is_horizontal_split_divider_pos(self, pos: QPoint) -> bool:
        tol = 5
        left_docked = (
            self.structure_dock.isVisible()
            and not self.structure_dock.isFloating()
            and self.dockWidgetArea(self.structure_dock) == Qt.DockWidgetArea.LeftDockWidgetArea
        )
        if left_docked:
            lg = self.structure_dock.geometry()
            if lg.top() - tol <= pos.y() <= lg.bottom() + tol and abs(pos.x() - (lg.right() + 1)) <= tol:
                return True

        right_docked = (
            self.bottom_dock.isVisible()
            and not self.bottom_dock.isFloating()
            and self.dockWidgetArea(self.bottom_dock) == Qt.DockWidgetArea.RightDockWidgetArea
        )
        if right_docked:
            rg = self.bottom_dock.geometry()
            if rg.top() - tol <= pos.y() <= rg.bottom() + tol and abs(pos.x() - (rg.left() - 1)) <= tol:
                return True

        return False

    def _is_vertical_split_divider_pos(self, pos: QPoint) -> bool:
        tol = 5
        bottom_docked = (
            self.options_dock.isVisible()
            and not self.options_dock.isFloating()
            and self.dockWidgetArea(self.options_dock) == Qt.DockWidgetArea.BottomDockWidgetArea
        )
        if bottom_docked:
            og = self.options_dock.geometry()
            if og.left() - tol <= pos.x() <= og.right() + tol and abs(pos.y() - (og.top() - 1)) <= tol:
                return True
        return False

    def eventFilter(self, watched, event: QEvent) -> bool:
        if (
            isinstance(watched, QWidget)
            and watched.objectName() == "qt_qmainwindow_extended_splitter"
        ):
            etype = event.type()
            if etype == QEvent.Type.MouseButtonPress and isinstance(event, QMouseEvent):
                if event.button() == Qt.MouseButton.LeftButton:
                    self._stop_dock_animation()
            elif etype == QEvent.Type.MouseButtonDblClick and isinstance(event, QMouseEvent):
                if event.button() == Qt.MouseButton.LeftButton:
                    geom = watched.geometry()
                    pos_in_win = watched.mapTo(self, event.position().toPoint())
                    if geom.height() > geom.width() and self._is_horizontal_split_divider_pos(pos_in_win):
                        self.reset_horizontal_proportions(show_feedback=True)
                        return True
                    if geom.width() > geom.height() and self._is_vertical_split_divider_pos(pos_in_win):
                        self.reset_vertical_proportions(show_feedback=True)
                        return True
            elif etype in (QEvent.Type.Resize, QEvent.Type.Move, QEvent.Type.Show):
                geom = watched.geometry()
                if geom.height() > geom.width():
                    watched.setToolTip(tr("dock.splitter_tooltip"))
                elif geom.width() > geom.height():
                    watched.setToolTip(tr("dock.v_splitter_tooltip"))
                else:
                    watched.setToolTip("")
        return super().eventFilter(watched, event)

    def event(self, event: QEvent) -> bool:
        etype = event.type()
        if etype == QEvent.Type.MouseButtonDblClick and isinstance(event, QMouseEvent):
            if event.button() == Qt.MouseButton.LeftButton:
                pos = event.position().toPoint()
                if self._is_horizontal_split_divider_pos(pos):
                    self.reset_horizontal_proportions(show_feedback=True)
                    return True
                if self._is_vertical_split_divider_pos(pos):
                    self.reset_vertical_proportions(show_feedback=True)
                    return True
        elif etype in (QEvent.Type.ChildAdded, QEvent.Type.ChildPolished, QEvent.Type.LayoutRequest):
            QTimer.singleShot(0, self._sync_extended_splitters)
        return super().event(event)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not self._applied_initial_layout:
            self._applied_initial_layout = True
            if not self._restored_window_state:
                self._apply_default_dock_proportions(animate=False)
                QTimer.singleShot(0, lambda: self._apply_default_dock_proportions(animate=False))
        QTimer.singleShot(0, self._sync_extended_splitters)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self.isVisible() and event.size() != event.oldSize():
            self._stop_dock_animation()
            self._resize_rebalance_timer.setInterval(90 if animations_enabled() else 0)
            self._resize_rebalance_timer.start()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and self.isVisible():
            self._stop_dock_animation()
            self._resize_rebalance_timer.setInterval(90 if animations_enabled() else 0)
            self._resize_rebalance_timer.start()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        mime = event.mimeData()
        if mime is not None and mime.hasUrls():
            for url in mime.urls():
                if url.isLocalFile() and Path(url.toLocalFile()).is_file():
                    event.acceptProposedAction()
                    return
        super().dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        mime = event.mimeData()
        if mime is not None and mime.hasUrls():
            for url in mime.urls():
                if url.isLocalFile():
                    candidate = Path(url.toLocalFile())
                    if candidate.is_file():
                        event.acceptProposedAction()
                        self.open_or_import_file(candidate)
                        return
        super().dropEvent(event)
