"""Dock layout construction, animated proportions, and window/drop event handling."""

from __future__ import annotations

from importlib import resources
from pathlib import Path
import sys
from typing import Dict, List, Optional, Tuple

import numpy as np
from PySide6.QtCore import QEasingCurve, QEvent, QPoint, QSettings, QSize, Qt, QTimer, QUrl, QVariantAnimation
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QCloseEvent,
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QIcon,
    QKeySequence,
    QMouseEvent,
    QResizeEvent,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QDockWidget,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStyle,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from cp2k_studio import __version__
from cp2k_studio.core import (
    BUILTIN_COLOR_PACK_ID,
    BUILTIN_LOCALE,
    ChangeEvent,
    ColorPackManager,
    DocumentController,
    LanguageManager,
    StructureData,
    SyncSource,
    apply_centered_cubic_cell,
    compute_non_periodic_cubic_cell_size,
    detect_input_file_kind,
    get_color_pack_manager,
    get_language_manager,
    get_precision_preset,
    get_predefined_template,
    import_structure_file,
    is_structure_missing_periodicity,
    parse_cube_file,
    parse_molden_file,
    tr,
)
from cp2k_studio.widgets.ast_tree import AstTreeWidget
from cp2k_studio.widgets.code_editor import CP2KCodeEditor
from cp2k_studio.widgets.diagnostics_panel import DiagnosticsPanel
from cp2k_studio.widgets.diff_dialog import DiffPreviewDialog
from cp2k_studio.widgets.export_image_dialog import ExportImageDialog, ImageExportOptions
from cp2k_studio.widgets.inspector_panel import SectionInspectorPanel
from cp2k_studio.widgets.motion import AnimatedTabWidget, animations_enabled, install_no_wheel_change_filter
from cp2k_studio.widgets.options_panel import CalculationOptionsPanel
from cp2k_studio.widgets.predefined_dialog import PredefinedParametersDialog
from cp2k_studio.widgets.presets_bar import PresetsBar
from cp2k_studio.widgets.schema_browser_panel import SchemaBrowserPanel
from cp2k_studio.widgets.structure_panel import StructurePanel
from cp2k_studio.widgets.themes import (
    EditorPalette,
    ThemeName,
    apply_theme,
    get_palette,
    icon_path,
    load_app_icon,
)
from cp2k_studio.widgets.viewport import GPUInfo, RenderMode, StructureViewportWidget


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


class _MainWindowLayoutMixin:
    """Dock assembly, animated proportions, splitters, and drag-drop handlers."""

    def _init_widgets(self) -> None:
        # 1. HERO CENTER: Matte 3D Structure Viewport (Universal GPU OpenGL / CPU Raster)
        self.viewport = StructureViewportWidget(self, render_mode=self._render_mode)
        self.setCentralWidget(self.viewport)

        # 2. LEFT DOCK: Structure & System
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

        # 3. RIGHT DOCK (Collapsible): CP2K Input Preview (.inp) + Live Diagnostics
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

        # 4. BOTTOM DOCK: Wide Multi-Column Calculation Setup (+ Horizontal AST Explorer)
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

        # Let left & right docks occupy 1/4 each while center viewport + bottom options take 1/2
        self.setCorner(Qt.Corner.BottomLeftCorner, Qt.DockWidgetArea.LeftDockWidgetArea)
        self.setCorner(Qt.Corner.BottomRightCorner, Qt.DockWidgetArea.RightDockWidgetArea)
        self._apply_default_dock_proportions(animate=False)

    def _stop_dock_animation(self) -> None:
        if self._dock_anim.state() == QVariantAnimation.State.Running:
            self._dock_anim.stop()
        self._dock_anim_h_specs = []
        self._dock_anim_v_spec = None
        self._dock_anim_last_vals = None

    def _apply_dock_sizes_immediate(
        self,
        h_sizes: List[Tuple[QDockWidget, int]],
        v_size: Optional[Tuple[QDockWidget, int]],
    ) -> None:
        self._rebalancing_docks = True
        try:
            for dock, width in h_sizes:
                self.resizeDocks([dock], [width], Qt.Orientation.Horizontal)
            if v_size is not None:
                dock, height = v_size
                self.resizeDocks([dock], [height], Qt.Orientation.Vertical)
        finally:
            self._rebalancing_docks = False

    def _on_dock_anim_tick(self, value) -> None:
        t = max(0.0, min(1.0, float(value)))
        h_pairs = [
            (dock, round(start + (target - start) * t))
            for dock, start, target in self._dock_anim_h_specs
        ]
        v_pair = (
            (
                self._dock_anim_v_spec[0],
                round(
                    self._dock_anim_v_spec[1]
                    + (self._dock_anim_v_spec[2] - self._dock_anim_v_spec[1]) * t
                ),
            )
            if self._dock_anim_v_spec is not None
            else None
        )
        key = (tuple(w for _, w in h_pairs), v_pair[1] if v_pair is not None else None)
        if key == self._dock_anim_last_vals:
            return
        self._dock_anim_last_vals = key
        self._apply_dock_sizes_immediate(h_pairs, v_pair)

    def _on_dock_anim_finished(self) -> None:
        h_final = [(dock, target) for dock, _, target in self._dock_anim_h_specs]
        v_final = (
            (self._dock_anim_v_spec[0], self._dock_anim_v_spec[2])
            if self._dock_anim_v_spec is not None
            else None
        )
        self._dock_anim_h_specs = []
        self._dock_anim_v_spec = None
        self._dock_anim_last_vals = None
        if h_final or v_final is not None:
            self._apply_dock_sizes_immediate(h_final, v_final)

    def _transition_dock_proportions(
        self,
        *,
        h_targets: Optional[List[Tuple[QDockWidget, int]]] = None,
        v_target: Optional[Tuple[QDockWidget, int]] = None,
        animate: bool = True,
        force_animate: bool = False,
    ) -> None:
        """Apply or smoothly glide dock sizes with synchronized OutCubic easing."""
        running = self._dock_anim.state() == QVariantAnimation.State.Running
        if running:
            # Preserve any in-flight animation on the orthogonal axis so neither cancels the other
            if h_targets is None and self._dock_anim_h_specs:
                h_targets = [(dock, target) for dock, _, target in self._dock_anim_h_specs]
            if v_target is None and self._dock_anim_v_spec is not None:
                v_target = (self._dock_anim_v_spec[0], self._dock_anim_v_spec[2])
            self._stop_dock_animation()

        h_list = list(h_targets or [])
        should_anim = (
            animate
            and self.isVisible()
            and (force_animate or animations_enabled())
        )
        if not should_anim:
            self._apply_dock_sizes_immediate(h_list, v_target)
            return

        h_specs: List[Tuple[QDockWidget, int, int]] = []
        max_delta = 0
        for dock, target_w in h_list:
            cur_w = max(1, dock.width())
            max_delta = max(max_delta, abs(target_w - cur_w))
            h_specs.append((dock, cur_w, target_w))

        v_spec: Optional[Tuple[QDockWidget, int, int]] = None
        if v_target is not None:
            dock, target_h = v_target
            cur_h = max(1, dock.height())
            max_delta = max(max_delta, abs(target_h - cur_h))
            v_spec = (dock, cur_h, target_h)

        if max_delta <= 1:
            self._apply_dock_sizes_immediate(h_list, v_target)
            return

        self._dock_anim_h_specs = h_specs
        self._dock_anim_v_spec = v_spec
        self._dock_anim_last_vals = None
        self._dock_anim.start()

    def _compute_horizontal_targets(self) -> List[Tuple[QDockWidget, int]]:
        left_docked = (
            self.structure_dock.isVisible()
            and not self.structure_dock.isFloating()
            and self.dockWidgetArea(self.structure_dock) == Qt.DockWidgetArea.LeftDockWidgetArea
        )
        right_docked = (
            self.bottom_dock.isVisible()
            and not self.bottom_dock.isFloating()
            and self.dockWidgetArea(self.bottom_dock) == Qt.DockWidgetArea.RightDockWidgetArea
        )
        if not left_docked and not right_docked:
            return []

        sep_count = int(left_docked) + int(right_docked)
        sep_w = max(
            1,
            self.style().pixelMetric(QStyle.PixelMetric.PM_DockWidgetSeparatorExtent, None, self),
        )
        total_w = max(self.contentsRect().width(), self.width(), 1)
        usable_w = max(0, total_w - sep_count * sep_w)
        quarter_w = max(220, round(usable_w / 4))

        targets: List[Tuple[QDockWidget, int]] = []
        if left_docked:
            targets.append((self.structure_dock, quarter_w))
        if right_docked:
            targets.append((self.bottom_dock, quarter_w))
        return targets

    def _compute_vertical_target(self, *, ratio: Optional[float] = None) -> Optional[Tuple[QDockWidget, int]]:
        bottom_docked = (
            self.options_dock.isVisible()
            and not self.options_dock.isFloating()
            and self.dockWidgetArea(self.options_dock) == Qt.DockWidgetArea.BottomDockWidgetArea
        )
        if not bottom_docked:
            return None

        target_ratio = self._target_bottom_height_ratio() if ratio is None else ratio
        vp_h = self.viewport.height()
        opt_h = self.options_dock.height()
        if vp_h > 0 and opt_h > 0:
            usable_h = vp_h + opt_h
        else:
            sep_h = max(
                1,
                self.style().pixelMetric(QStyle.PixelMetric.PM_DockWidgetSeparatorExtent, None, self),
            )
            usable_h = max(0, max(self.contentsRect().height(), self.height(), 1) - sep_h)
        target_h = max(140, round(usable_h * target_ratio))
        return (self.options_dock, target_h)

    def reset_horizontal_proportions(
        self,
        *,
        show_feedback: bool = False,
        animate: bool = True,
    ) -> None:
        """Reset Left : Center : Right docks to 1/4 : 1/2 : 1/4 of the CURRENT window width."""
        targets = self._compute_horizontal_targets()
        if not targets:
            return
        self._transition_dock_proportions(h_targets=targets, animate=animate)

        if show_feedback:
            msg = tr("msg.layout_proportions_reset")
            self.statusBar().showMessage(msg, 2400)
            self.viewport.show_toast(msg, duration_ms=1700)

    def _is_advanced_ast_tab_active(self) -> bool:
        """Return True when Advanced AST or All Parameters (CP2K) tab is selected."""
        cur = self.options_panel.tabs.currentWidget()
        return (
            (hasattr(self, "_advanced_ast_tab") and cur is self._advanced_ast_tab)
            or (hasattr(self, "_schema_browser_tab") and cur is self._schema_browser_tab)
        )

    def _target_bottom_height_ratio(self) -> float:
        """Return 1/2 when Advanced AST is active for easier inspection, otherwise 1/4."""
        return 0.5 if self._is_advanced_ast_tab_active() else 0.25

    def _on_options_tab_changed(self, _index: int) -> None:
        """Auto-expand bottom dock to 1/2 on Advanced AST and restore to 1/4 when leaving it."""
        is_adv = self._is_advanced_ast_tab_active()
        if is_adv:
            self.reset_vertical_proportions(ratio=0.5, show_feedback=False, animate=True)
        elif self._was_advanced_ast_active:
            self.reset_vertical_proportions(ratio=0.25, show_feedback=False, animate=True)
        self._was_advanced_ast_active = is_adv

    def reset_vertical_proportions(
        self,
        *,
        ratio: Optional[float] = None,
        show_feedback: bool = False,
        animate: bool = True,
    ) -> None:
        """Reset Bottom Calculation Parameters dock height to the target workspace ratio.

        Defaults to 1/2 when the Advanced AST tab is active, and 1/4 for standard tabs.
        """
        target = self._compute_vertical_target(ratio=ratio)
        if target is None:
            return
        self._transition_dock_proportions(v_target=target, animate=animate)

        if show_feedback:
            msg = tr("msg.layout_height_reset")
            self.statusBar().showMessage(msg, 2400)
            self.viewport.show_toast(msg, duration_ms=1700)

    def _on_resize_rebalance_timeout(self) -> None:
        self._apply_default_dock_proportions(animate=True)

    def _apply_default_dock_proportions(
        self,
        *,
        animate: bool = False,
        force_animate: bool = False,
    ) -> None:
        """Apply fixed 1/4 : 1/2 : 1/4 horizontal split and 1/4 (or 1/2 for Advanced AST) bottom height."""
        if self._rebalancing_docks:
            return
        h_targets = self._compute_horizontal_targets()
        v_target = self._compute_vertical_target()
        if not h_targets and v_target is None:
            return
        self._transition_dock_proportions(
            h_targets=h_targets,
            v_target=v_target,
            animate=animate,
            force_animate=force_animate,
        )

    def _sync_extended_splitters(self) -> None:
        """Attach event filters & tooltips to Qt's invisible dock separator hit-target widgets."""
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
        """Return True if a MainWindow-local point sits on the Left–Center or Center–Right divider."""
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
        """Return True if a MainWindow-local point sits on the top border of Calculation Parameters."""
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
