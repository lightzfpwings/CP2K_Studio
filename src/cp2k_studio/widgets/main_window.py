"""Structure-First editorial main window for CP2K Studio (OrcaView-inspired aesthetic)."""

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


def load_builtin_template() -> str:
    """Load the bundled minimal Quickstep template text (source & PyInstaller frozen-safe)."""
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            frozen_tpl = Path(meipass) / "cp2k_studio" / "resources" / "templates" / "minimal_energy.inp"
            if frozen_tpl.is_file():
                return frozen_tpl.read_text(encoding="utf-8")
    tpl = resources.files("cp2k_studio.resources.templates").joinpath("minimal_energy.inp")
    return tpl.read_text(encoding="utf-8")


class MainWindow(QMainWindow):
    """CP2K Studio Structure-First desktop workbench."""

    def __init__(
        self,
        controller: Optional[DocumentController] = None,
        *,
        initial_theme: ThemeName = "light",
        initial_language: Optional[str] = None,
        initial_render_mode: Optional[RenderMode] = None,
        initial_color_pack: Optional[str] = None,
        language_manager: Optional[LanguageManager] = None,
        color_manager: Optional[ColorPackManager] = None,
        restore_settings: bool = True,
        confirm_on_close: bool = True,
        parent=None,
    ) -> None:
        super().__init__(parent)
        app_inst = QApplication.instance()
        if isinstance(app_inst, QApplication):
            install_no_wheel_change_filter(app_inst)
        self.controller = controller or DocumentController(preserve_comments=False, use_abbreviations=True)
        self.controller.preserve_comments = False
        self.controller.use_abbreviations = True
        self._lang_mgr: LanguageManager = language_manager or get_language_manager()
        self._color_mgr: ColorPackManager = color_manager or get_color_pack_manager()
        self._settings = QSettings("CP2K_Studio", "CP2K_Studio")
        self._theme: ThemeName = initial_theme
        self._initial_language = initial_language
        self._initial_render_mode: Optional[RenderMode] = initial_render_mode
        self._initial_color_pack: Optional[str] = initial_color_pack
        self._render_mode: RenderMode = initial_render_mode or "auto"
        self._palette: EditorPalette = get_palette(initial_theme)
        self._restore_settings = restore_settings
        self._confirm_on_close = confirm_on_close
        self._dock_headers: Dict[str, Tuple[QLabel, QPushButton]] = {}
        self._lang_actions: Dict[str, QAction] = {}
        self._lang_action_group: Optional[QActionGroup] = None
        self._color_actions: Dict[str, QAction] = {}
        self._color_action_group: Optional[QActionGroup] = None
        self._restored_window_state = False
        self._applied_initial_layout = False
        self._last_image_export_options: Optional[ImageExportOptions] = None
        self._last_image_export_dir: str = ""
        self._rebalancing_docks = False
        self._was_advanced_ast_active = False
        self._dock_anim_h_specs: List[Tuple[QDockWidget, int, int]] = []
        self._dock_anim_v_spec: Optional[Tuple[QDockWidget, int, int]] = None
        self._dock_anim_last_vals: Optional[Tuple[Tuple[int, ...], Optional[int]]] = None
        self._dock_anim = QVariantAnimation(self)
        self._dock_anim.setDuration(240)
        self._dock_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._dock_anim.setStartValue(0.0)
        self._dock_anim.setEndValue(1.0)
        self._dock_anim.valueChanged.connect(self._on_dock_anim_tick)
        self._dock_anim.finished.connect(self._on_dock_anim_finished)
        self._resize_rebalance_timer = QTimer(self)
        self._resize_rebalance_timer.setSingleShot(True)
        self._resize_rebalance_timer.setInterval(90 if animations_enabled() else 0)
        self._resize_rebalance_timer.timeout.connect(self._on_resize_rebalance_timeout)

        if initial_language is not None:
            self._lang_mgr.set_language(initial_language)
        if initial_color_pack is not None:
            self._color_mgr.set_color_pack(initial_color_pack)

        self.setWindowTitle("CP2K Studio")
        self.setWindowIcon(load_app_icon())
        self.resize(1440, 920)
        self.setMinimumSize(1120, 740)
        self.setDockNestingEnabled(True)
        self.setAnimated(False)
        self.setAcceptDrops(True)

        self._init_widgets()
        self._init_actions_and_menus()
        self._init_toolbar()
        self._init_statusbar()
        self._connect_signals()

        self.controller.add_listener(self._on_controller_event)

        if restore_settings:
            self._load_ui_settings()
        else:
            self._apply_theme(self._theme)

        self.retranslate_ui()

        if not self.controller.state.text and self.controller.state.document is None:
            self.controller.new_document(load_builtin_template())
        else:
            self.controller.strip_comments_in_place()
            self._sync_all_views(SyncSource.LOAD)

    # ------------------------------------------------------------------
    # UI Construction (Structure -> Options -> Input Preview)
    # ------------------------------------------------------------------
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

    def _init_actions_and_menus(self) -> None:
        # File / Structure actions
        self.act_import_structure = QAction(self)
        self.act_import_structure.setShortcut("Ctrl+I")
        self.act_import_structure.triggered.connect(self.action_import_structure)

        self.act_export_structure = QAction(self)
        self.act_export_structure.triggered.connect(self.action_export_structure)

        self.act_export_image = QAction(self)
        self.act_export_image.setShortcut("Ctrl+Shift+E")
        self.act_export_image.triggered.connect(self.action_export_image)

        self.act_open = QAction(self)
        self.act_open.setShortcut(QKeySequence.StandardKey.Open)
        self.act_open.triggered.connect(self.action_open)

        self.act_save = QAction(self)
        self.act_save.setShortcut(QKeySequence.StandardKey.Save)
        self.act_save.triggered.connect(self.action_save)

        self.act_save_as = QAction(self)
        self.act_save_as.setShortcut(QKeySequence.StandardKey.SaveAs)
        self.act_save_as.triggered.connect(self.action_save_as)

        self.act_exit = QAction(self)
        self.act_exit.setShortcut(QKeySequence.StandardKey.Quit)
        self.act_exit.triggered.connect(self.close)

        # Edit actions
        self.act_undo = QAction(self)
        self.act_undo.setShortcut(QKeySequence.StandardKey.Undo)
        self.act_undo.triggered.connect(self.action_undo)

        self.act_redo = QAction(self)
        self.act_redo.setShortcut(QKeySequence.StandardKey.Redo)
        self.act_redo.triggered.connect(self.action_redo)

        self.act_format = QAction(self)
        self.act_format.setShortcut("Ctrl+Shift+F")
        self.act_format.triggered.connect(self.action_format_document)

        self.act_use_abbreviations = QAction(self)
        self.act_use_abbreviations.setCheckable(True)
        self.act_use_abbreviations.setChecked(self.controller.use_abbreviations)
        self.act_use_abbreviations.triggered.connect(self.action_toggle_abbreviations)

        self.act_preview_expand = QAction(self)
        self.act_preview_expand.triggered.connect(self.action_preview_expand)

        # View actions
        self.act_reset_view = QAction(self)
        self.act_reset_view.setShortcut("Ctrl+0")
        self.act_reset_view.triggered.connect(self.viewport.reset_camera)

        self.act_show_inp = QAction(self)
        self.act_show_inp.setShortcut("Ctrl+`")
        self.act_show_inp.triggered.connect(self.action_show_input_drawer)

        self._render_mode_group = QActionGroup(self)
        self._render_mode_group.setExclusive(True)

        self.act_render_auto = QAction(self)
        self.act_render_auto.setCheckable(True)
        self.act_render_auto.setChecked(self._render_mode == "auto")
        self.act_render_auto.triggered.connect(lambda: self._switch_render_mode("auto"))
        self._render_mode_group.addAction(self.act_render_auto)

        self.act_render_opengl = QAction(self)
        self.act_render_opengl.setCheckable(True)
        self.act_render_opengl.setChecked(self._render_mode == "opengl")
        self.act_render_opengl.triggered.connect(lambda: self._switch_render_mode("opengl"))
        self._render_mode_group.addAction(self.act_render_opengl)

        self.act_render_software = QAction(self)
        self.act_render_software.setCheckable(True)
        self.act_render_software.setChecked(self._render_mode == "software")
        self.act_render_software.triggered.connect(lambda: self._switch_render_mode("software"))
        self._render_mode_group.addAction(self.act_render_software)

        self.act_render_active = QAction(self)
        self.act_render_active.setEnabled(False)

        self.act_theme_light = QAction(self)
        self.act_theme_light.setCheckable(True)
        self.act_theme_light.triggered.connect(lambda: self._apply_theme("light"))

        self.act_theme_dark = QAction(self)
        self.act_theme_dark.setCheckable(True)
        self.act_theme_dark.triggered.connect(lambda: self._apply_theme("dark"))

        self.act_reset_layout = QAction(self)
        self.act_reset_layout.triggered.connect(self.action_reset_layout)

        # Help actions
        self.act_about = QAction(self)
        self.act_about.triggered.connect(self.action_about)

        # Menu Bar (Streamlined File menu: Import, Export Structure, Exit)
        self.menu_file = self.menuBar().addMenu("")
        self.menu_file.addAction(self.act_import_structure)
        self.menu_file.addAction(self.act_export_structure)
        self.menu_file.addSeparator()
        self.menu_file.addAction(self.act_exit)

        # Keep keyboard shortcuts active on MainWindow without cluttering the File menu
        for hidden_act in (self.act_open, self.act_save, self.act_save_as):
            self.addAction(hidden_act)

        self.menu_edit = self.menuBar().addMenu("")
        self.menu_edit.addAction(self.act_undo)
        self.menu_edit.addAction(self.act_redo)
        self.menu_edit.addSeparator()
        self.menu_edit.addAction(self.act_format)
        self.menu_edit.addAction(self.act_use_abbreviations)
        self.menu_edit.addAction(self.act_preview_expand)

        self.menu_view = self.menuBar().addMenu("")
        self.menu_view.addAction(self.act_reset_view)
        self.menu_view.addAction(self.act_export_image)
        self.menu_view.addAction(self.act_show_inp)
        self.menu_view.addSeparator()
        self.menu_view.addAction(self.structure_dock.toggleViewAction())
        self.menu_view.addAction(self.options_dock.toggleViewAction())
        self.menu_view.addAction(self.bottom_dock.toggleViewAction())
        self.menu_view.addSeparator()
        self.menu_render_mode = self.menu_view.addMenu("")
        self.menu_render_mode.addAction(self.act_render_auto)
        self.menu_render_mode.addAction(self.act_render_opengl)
        self.menu_render_mode.addAction(self.act_render_software)
        self.menu_render_mode.addSeparator()
        self.menu_render_mode.addAction(self.act_render_active)
        self.menu_view.addSeparator()
        self.menu_view.addAction(self.act_theme_light)
        self.menu_view.addAction(self.act_theme_dark)
        self.menu_view.addSeparator()
        self.menu_color_pack = self.menu_view.addMenu("")
        self.menu_language = self.menu_view.addMenu("")
        self.menu_view.addSeparator()
        self.menu_view.addAction(self.act_reset_layout)

        self.menu_help = self.menuBar().addMenu("")
        self.menu_help.addAction(self.act_about)

        self._rebuild_color_pack_menu()
        self._rebuild_language_menu()
        self._sync_extended_splitters()

    def _rebuild_color_pack_menu(self) -> None:
        self.menu_color_pack.clear()
        self._color_actions.clear()
        self._color_action_group = QActionGroup(self)
        self._color_action_group.setExclusive(True)

        current = self._color_mgr.current_id
        packs = self._color_mgr.list_packs()
        for pack in packs:
            label = tr("action.color_builtin_default") if pack.builtin else pack.display_label
            act = QAction(label, self)
            act.setCheckable(True)
            act.setChecked(pack.pack_id == current)
            if pack.description:
                act.setToolTip(pack.description)
            act.triggered.connect(
                lambda _chk=False, pid=pack.pack_id: self.action_switch_color_pack(pid)
            )
            self._color_action_group.addAction(act)
            self.menu_color_pack.addAction(act)
            self._color_actions[pack.pack_id] = act

        if len(packs) == 1:
            empty_act = QAction(tr("action.color_none_installed"), self)
            empty_act.setEnabled(False)
            self.menu_color_pack.addAction(empty_act)

        self.menu_color_pack.addSeparator()
        act_install = QAction(tr("action.color_install"), self)
        act_install.triggered.connect(self.action_install_color_pack)
        self.menu_color_pack.addAction(act_install)

        act_export = QAction(tr("action.color_export_template"), self)
        act_export.triggered.connect(self.action_export_color_template)
        self.menu_color_pack.addAction(act_export)

        act_open_dir = QAction(tr("action.color_open_folder"), self)
        act_open_dir.triggered.connect(self.action_open_color_packs_folder)
        self.menu_color_pack.addAction(act_open_dir)

        act_reload = QAction(tr("action.color_reload"), self)
        act_reload.triggered.connect(self.action_reload_color_packs)
        self.menu_color_pack.addAction(act_reload)

    def _rebuild_language_menu(self) -> None:
        self.menu_language.clear()
        self._lang_actions.clear()
        self._lang_action_group = QActionGroup(self)
        self._lang_action_group.setExclusive(True)

        current = self._lang_mgr.current_code
        packs = self._lang_mgr.list_packs()
        for pack in packs:
            label = tr("action.lang_builtin_en") if pack.builtin else pack.display_label
            act = QAction(label, self)
            act.setCheckable(True)
            act.setChecked(pack.code == current)
            act.triggered.connect(lambda _chk=False, code=pack.code: self.action_switch_language(code))
            self._lang_action_group.addAction(act)
            self.menu_language.addAction(act)
            self._lang_actions[pack.code] = act

        if len(packs) == 1:
            empty_act = QAction(tr("action.lang_none_installed"), self)
            empty_act.setEnabled(False)
            self.menu_language.addAction(empty_act)

        self.menu_language.addSeparator()
        act_install = QAction(tr("action.lang_install"), self)
        act_install.triggered.connect(self.action_install_language_pack)
        self.menu_language.addAction(act_install)

        act_export = QAction(tr("action.lang_export_template"), self)
        act_export.triggered.connect(self.action_export_language_template)
        self.menu_language.addAction(act_export)

        act_open_dir = QAction(tr("action.lang_open_folder"), self)
        act_open_dir.triggered.connect(self.action_open_language_packs_folder)
        self.menu_language.addAction(act_open_dir)

        act_reload = QAction(tr("action.lang_reload"), self)
        act_reload.triggered.connect(self.action_reload_language_packs)
        self.menu_language.addAction(act_reload)

    def _init_toolbar(self) -> None:
        self.main_toolbar = QToolBar(self)
        self.main_toolbar.setObjectName("toolbar_main")
        self.main_toolbar.setMovable(False)
        self.addToolBar(self.main_toolbar)

        logo_label = QLabel(self)
        logo_icon = QIcon(icon_path("cp2k-logo.svg"))
        logo_label.setPixmap(logo_icon.pixmap(QSize(26, 26)))
        logo_label.setContentsMargins(0, 0, 2, 0)
        self.main_toolbar.addWidget(logo_label)

        brand = QLabel("CP2K Studio", self)
        brand.setObjectName("brand")
        self.main_toolbar.addWidget(brand)

        self.btn_import = QPushButton(self)
        self.btn_import.clicked.connect(self.action_import_structure)
        self.main_toolbar.addWidget(self.btn_import)

        self.btn_export_inp = QPushButton(self)
        self.btn_export_inp.setProperty("accent", True)
        self.btn_export_inp.clicked.connect(self.action_save)
        self.main_toolbar.addWidget(self.btn_export_inp)

        self.btn_reset = QPushButton(self)
        self.btn_reset.clicked.connect(self.viewport.reset_camera)
        self.main_toolbar.addWidget(self.btn_reset)

        self.btn_undo = QPushButton(self)
        self.btn_undo.clicked.connect(self.action_undo)
        self.main_toolbar.addWidget(self.btn_undo)

        self.btn_redo = QPushButton(self)
        self.btn_redo.clicked.connect(self.action_redo)
        self.main_toolbar.addWidget(self.btn_redo)

        self.btn_drawer = QPushButton(self)
        self.btn_drawer.clicked.connect(self.action_show_input_drawer)
        self.main_toolbar.addWidget(self.btn_drawer)

        spacer = QWidget(self)
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.main_toolbar.addWidget(spacer)

        self.header_badge = QLabel("CP2K 2026", self)
        self.header_badge.setObjectName("platformBadge")
        self.main_toolbar.addWidget(self.header_badge)

    def _init_statusbar(self) -> None:
        self.status_diag_label = QLabel(tr("status.ready"), self)
        self.status_schema_label = QLabel(tr("status.schema_builtin"), self)
        self.status_version_label = QLabel(f"CP2K Studio v{__version__}", self)
        self.statusBar().addWidget(self.status_diag_label, 1)
        self.statusBar().addPermanentWidget(self.status_schema_label)
        self.statusBar().addPermanentWidget(self.status_version_label)
        self.statusBar().messageChanged.connect(
            lambda msg: self.status_diag_label.setVisible(not bool(msg))
        )

    def _connect_signals(self) -> None:
        self.viewport.atoms_selected.connect(
            lambda idx: self.controller.set_selected_atoms(idx, source=SyncSource.VIEWPORT)
        )
        self.viewport.fix_selected_requested.connect(self._on_fix_selected_from_viewport)
        self.viewport.unfix_selected_requested.connect(self._on_unfix_selected_from_viewport)
        self.viewport.molecule_transformed.connect(self._on_molecule_transformed_from_viewport)
        self.viewport.render_backend_changed.connect(self._on_render_backend_changed)
        self.viewport.export_image_requested.connect(self.action_export_image)
        self.structure_panel.atoms_selected.connect(
            lambda idx: self.controller.set_selected_atoms(idx, source=SyncSource.FORM)
        )
        self.structure_panel.import_requested.connect(self.action_import_structure)
        self.structure_panel.export_requested.connect(self.action_export_structure)

        self.editor.user_text_committed.connect(self._on_editor_text_committed)

        self.ast_tree.line_requested.connect(self._goto_inp_line)
        self.ast_tree.section_selected.connect(self.controller.select_section)

        self.inspector.param_changed.connect(self._on_inspector_param_changed)
        self.inspector.param_deleted.connect(self._on_inspector_param_deleted)
        self.inspector.line_requested.connect(self._goto_inp_line)

        self.schema_browser.param_changed.connect(self._on_schema_param_changed)
        self.schema_browser.param_reset_to_default.connect(self._on_schema_param_reset)

        self.diagnostics_panel.line_requested.connect(self._goto_inp_line)

        self.presets_bar.predefined_requested.connect(self.action_open_predefined_dialog)
        self.presets_bar.apply_requested.connect(self.action_apply_template)

        self.options_panel.tabs.currentChanged.connect(self._on_options_tab_changed)

    # ------------------------------------------------------------------
    # Live Retranslation (Built-in English + External Language Packs)
    # ------------------------------------------------------------------
    def retranslate_ui(self) -> None:
        # Menus
        self.menu_file.setTitle(tr("menu.file"))
        self.menu_edit.setTitle(tr("menu.edit"))
        self.menu_view.setTitle(tr("menu.view"))
        self.menu_render_mode.setTitle(tr("menu.render_mode"))
        self.menu_color_pack.setTitle(tr("menu.color_pack"))
        self.menu_language.setTitle(tr("menu.language"))
        self.menu_help.setTitle(tr("menu.help"))

        # Actions
        self.act_import_structure.setText(tr("action.import_structure"))
        self.act_export_structure.setText(tr("action.export_structure"))
        self.act_export_image.setText(tr("action.export_image"))
        self.act_open.setText(tr("action.open_inp"))
        self.act_save.setText(tr("action.save_inp"))
        self.act_save_as.setText(tr("action.save_inp_as"))
        self.act_exit.setText(tr("action.exit"))

        self.act_undo.setText(tr("action.undo"))
        self.act_redo.setText(tr("action.redo"))
        self.act_format.setText(tr("action.format_inp"))
        self.act_use_abbreviations.setText(tr("action.use_abbreviations"))
        self.act_preview_expand.setText(tr("action.preview_expand"))

        self.act_reset_view.setText(tr("action.reset_view"))
        self.act_show_inp.setText(tr("action.toggle_inp"))
        self.act_render_auto.setText(tr("action.render_auto"))
        self.act_render_opengl.setText(tr("action.render_opengl"))
        self.act_render_software.setText(tr("action.render_software"))
        self._refresh_render_active_label(self.viewport.gpu_info)
        self.act_theme_light.setText(tr("action.theme_light"))
        self.act_theme_dark.setText(tr("action.theme_dark"))
        self.act_reset_layout.setText(tr("action.reset_layout"))
        self.act_about.setText(tr("action.about"))

        # Toolbar
        self.main_toolbar.setWindowTitle(tr("toolbar.main"))
        self.btn_import.setText(tr("toolbar.import"))
        self.btn_import.setToolTip(tr("toolbar.import_tip"))
        self.btn_export_inp.setText(tr("toolbar.save"))
        self.btn_export_inp.setToolTip(tr("toolbar.save_tip"))
        self.btn_reset.setText(tr("toolbar.reset_view"))
        self.btn_reset.setToolTip(tr("toolbar.reset_view_tip"))
        self.btn_undo.setText(tr("toolbar.undo"))
        self.btn_undo.setToolTip(tr("toolbar.undo_tip"))
        self.btn_redo.setText(tr("toolbar.redo"))
        self.btn_redo.setToolTip(tr("toolbar.redo_tip"))
        self.btn_drawer.setText(tr("toolbar.input_preview"))
        self.btn_drawer.setToolTip(tr("toolbar.input_preview_tip"))

        # Docks & Tabs
        self.structure_dock.setWindowTitle(tr("dock.structure.title"))
        self.bottom_dock.setWindowTitle(tr("dock.input.title"))
        self.options_dock.setWindowTitle(tr("dock.options.title"))

        for key, header_key in (
            ("structure", "dock.structure.header"),
            ("input", "dock.input.header"),
            ("options", "dock.options.header"),
        ):
            lbl, btn = self._dock_headers[key]
            lbl.setText(tr(header_key))
            btn.setToolTip(tr("dock.close_tooltip"))

        st = self.controller.state
        self.bottom_tabs.setTabText(0, tr("tab.input_preview"))
        self.bottom_tabs.setTabText(
            1,
            tr("tab.diagnostics_count", errors=st.error_count, warnings=st.warning_count),
        )
        self.options_panel.tabs.setTabText(4, tr("tab.advanced_ast"))
        self.options_panel.tabs.setTabText(5, tr("tab.all_parameters"))

        self._rebuild_color_pack_menu()
        self._rebuild_language_menu()
        self._sync_extended_splitters()

        # Child panels
        self.viewport.retranslate_ui()
        self.structure_panel.retranslate_ui()
        self.options_panel.retranslate_ui()
        self.presets_bar.retranslate_ui()
        self.diagnostics_panel.retranslate_ui()
        self.ast_tree.retranslate_ui()
        self.inspector.retranslate_ui()
        self.schema_browser.retranslate_ui()
        self._update_window_chrome()

    # ------------------------------------------------------------------
    # Controller Synchronization (SSOT -> Views)
    # ------------------------------------------------------------------
    def _on_controller_event(self, event: ChangeEvent) -> None:
        self._sync_all_views(event.source, event=event)

    def _sync_all_views(self, source: SyncSource, *, event: Optional[ChangeEvent] = None) -> None:
        st = self.controller.state

        if event is None or event.structure_changed or event.ast_changed:
            proj_name = (
                (st.detection.project if st.detection and st.detection.project else None)
                or st.display_name.removesuffix(".inp")
            )
            self.viewport.set_title(proj_name)

        if event is None or event.structure_changed:
            self.viewport.set_structure(
                st.structure,
                reset_cam=True if source == SyncSource.LOAD else None,
            )
            self.structure_panel.set_structure(st.structure)

        if event is None or event.structure_changed or event.atom_selection_changed:
            self.viewport.set_selected_atoms(st.selected_atom_indices)
            self.structure_panel.set_selected_atoms(st.selected_atom_indices)

        if event is None or event.ast_changed or event.structure_changed:
            self.options_panel.sync_from_state()
            self.ast_tree.set_ast(st.ast_dict, selected_section_path=st.selected_section_path)
            self.schema_browser.sync_from_controller(self.controller)

        if (event is None or event.text_changed) and (
            source != SyncSource.EDITOR or self.editor.toPlainText() != st.text
        ):
            self.editor.set_text_programmatic(st.text)

        if event is None or event.diagnostics_changed:
            self.editor.set_diagnostics(st.diagnostics)
            self.diagnostics_panel.set_diagnostics(st.diagnostics)
            self.bottom_tabs.setTabText(
                1,
                tr("tab.diagnostics_count", errors=st.error_count, warnings=st.warning_count),
            )

        if event is None or event.ast_changed or event.selection_changed:
            sec = (
                self.controller.find_section(st.selected_section_path)
                if st.selected_section_path
                else None
            )
            self.inspector.set_section(st.selected_section_path, sec)

        self._update_window_chrome()

    def _update_window_chrome(self) -> None:
        st = self.controller.state
        dirty_mark = "*" if st.is_dirty else ""
        formula_part = f" · {st.structure.formula}" if st.structure.natoms > 0 else ""
        self.setWindowTitle(f"{st.display_name}{dirty_mark}{formula_part} — CP2K Studio")

        stack = self.controller.undo_stack
        self.act_undo.setEnabled(stack.can_undo)
        self.btn_undo.setEnabled(stack.can_undo)
        self.act_redo.setEnabled(stack.can_redo)
        self.btn_redo.setEnabled(stack.can_redo)

        self.status_diag_label.setText(
            tr(
                "status.summary",
                name=st.display_name,
                dirty=dirty_mark,
                natoms=st.structure.natoms,
                errors=st.error_count,
                warnings=st.warning_count,
            )
        )
        if st.detection is not None:
            self.header_badge.setText(f"{st.detection.run_type}  ·  {st.detection.solver.upper()}")
        else:
            self.header_badge.setText("CP2K 2026")

        if st.schema_path is not None:
            self.status_schema_label.setText(tr("status.schema_custom", filename=st.schema_path.name))
        else:
            self.status_schema_label.setText(tr("status.schema_builtin"))

    def _goto_inp_line(self, line: int) -> None:
        self.bottom_dock.setVisible(True)
        self.bottom_tabs.setCurrentIndex(0)
        self.editor.goto_line(line)

    # ------------------------------------------------------------------
    # View -> Controller Handlers
    # ------------------------------------------------------------------
    def _on_fix_selected_from_viewport(self, indices) -> None:
        if not indices:
            return
        self.controller.add_fixed_atoms(indices, source=SyncSource.VIEWPORT)
        self.viewport.show_toast(
            tr("toast.fixed_atoms", count=len(self.controller.state.structure.fixed_indices))
        )

    def _on_unfix_selected_from_viewport(self, indices) -> None:
        if not indices:
            return
        before = len(self.controller.state.structure.fixed_indices)
        if not self.controller.remove_fixed_atoms(indices, source=SyncSource.VIEWPORT):
            return
        remaining = len(self.controller.state.structure.fixed_indices)
        removed = max(0, before - remaining)
        if remaining == 0:
            self.viewport.show_toast(tr("toast.unfixed_all"))
        else:
            self.viewport.show_toast(
                tr("toast.unfixed_atoms", removed=removed, remaining=remaining)
            )

    def _on_molecule_transformed_from_viewport(self, new_positions, mode: str) -> None:
        self.editor.flush_pending_edits()
        desc = "Rotate Molecule" if mode == "rotate" else "Translate Molecule"
        self.controller.update_atom_positions(
            new_positions,
            description=desc,
            source=SyncSource.VIEWPORT,
        )

    def _on_editor_text_committed(self, text: str) -> None:
        self.controller.update_text(text, source=SyncSource.EDITOR)

    def _on_inspector_param_changed(self, path_expr: str, value: str) -> None:
        self.editor.flush_pending_edits()
        try:
            self.controller.set_parameter(path_expr, value, source=SyncSource.FORM)
        except Exception as exc:  # pragma: no cover
            QMessageBox.warning(self, tr("dialog.param_update_failed"), str(exc))

    def _on_inspector_param_deleted(self, path_expr: str) -> None:
        self.editor.flush_pending_edits()
        try:
            self.controller.delete_parameter(path_expr, source=SyncSource.FORM)
        except Exception as exc:  # pragma: no cover
            QMessageBox.warning(self, tr("dialog.param_delete_failed"), str(exc))

    def _on_schema_param_changed(self, path_expr: str, value: str) -> None:
        self.editor.flush_pending_edits()
        try:
            self.controller.set_parameter(path_expr, value, source=SyncSource.FORM, create_missing=True)
        except Exception as exc:  # pragma: no cover
            QMessageBox.warning(self, tr("dialog.param_update_failed"), str(exc))

    def _on_schema_param_reset(self, path_expr: str) -> None:
        self.editor.flush_pending_edits()
        try:
            self.controller.delete_parameter(path_expr, source=SyncSource.FORM, prune_empty_sections=True)
        except Exception as exc:  # pragma: no cover
            QMessageBox.warning(self, tr("dialog.param_delete_failed"), str(exc))

    def action_apply_template(
        self,
        template_id: str,
        precision_id: Optional[str] = None,
    ) -> None:
        self.editor.flush_pending_edits()
        tpl = get_predefined_template(template_id)
        if tpl is None:
            return
        pid = precision_id or self.presets_bar.selected_precision_id()
        self.presets_bar.set_selected_template(template_id)
        self.presets_bar.set_selected_precision(pid)
        self.controller.apply_predefined_template(
            template_id,
            precision_id=pid,
            preserve_structure=True,
        )
        prec = get_precision_preset(pid)
        label = (
            f"{tpl.short_name()} · {prec.display_name()}"
            if prec is not None
            else tpl.display_name()
        )
        msg = tr("msg.template_applied", name=label)
        self.statusBar().showMessage(msg, 4000)
        self.viewport.show_toast(msg, duration_ms=2200)

    # ------------------------------------------------------------------
    # Atom Color Pack Extension Actions
    # ------------------------------------------------------------------
    def action_switch_color_pack(self, pack_id: str) -> None:
        if not self._color_mgr.set_color_pack(pack_id):
            return
        self._rebuild_color_pack_menu()
        self.viewport.refresh_colors()
        pack = self._color_mgr.current_pack
        name = tr("action.color_builtin_default") if pack.builtin else pack.display_label
        msg = tr("msg.color_switched", name=name)
        self.statusBar().showMessage(msg, 3500)
        self.viewport.show_toast(msg)

    def action_install_color_pack(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            tr("dialog.install_color_title"),
            str(self._color_mgr.user_packs_dir),
            tr("dialog.filter_color_pack"),
        )
        if not file_path:
            return
        try:
            pack = self._color_mgr.install_pack_file(file_path, activate=True)
            self._rebuild_color_pack_menu()
            self.viewport.refresh_colors()
            msg = tr("msg.color_installed", name=pack.display_label, id=pack.pack_id)
            self.statusBar().showMessage(msg, 4000)
            self.viewport.show_toast(msg)
        except Exception as exc:
            QMessageBox.critical(self, tr("dialog.install_color_failed"), str(exc))

    def action_export_color_template(self) -> None:
        default_dest = str(self._color_mgr.user_packs_dir / "cp2k_studio_color_template.json")
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            tr("dialog.export_color_title"),
            default_dest,
            tr("dialog.filter_color_pack"),
        )
        if not file_path:
            return
        try:
            out = self._color_mgr.export_template(file_path)
            self.statusBar().showMessage(
                tr("msg.color_template_exported", filename=out.name), 4000
            )
        except OSError as exc:
            QMessageBox.critical(self, tr("dialog.save_failed"), str(exc))

    def action_open_color_packs_folder(self) -> None:
        folder = self._color_mgr.user_packs_dir
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def action_reload_color_packs(self) -> None:
        self._color_mgr.discover_packs()
        self._rebuild_color_pack_menu()
        self.viewport.refresh_colors()
        self.statusBar().showMessage(
            tr("msg.color_reloaded", count=len(self._color_mgr.list_external_packs())), 3500
        )

    # ------------------------------------------------------------------
    # Language Pack Extension Actions
    # ------------------------------------------------------------------
    def action_switch_language(self, code: str) -> None:
        if not self._lang_mgr.set_language(code):
            return
        self._apply_theme(self._theme)
        self.retranslate_ui()
        pack = self._lang_mgr.current_pack
        msg = tr("msg.lang_switched", name=pack.name, code=pack.code)
        self.statusBar().showMessage(msg, 3500)
        self.viewport.show_toast(msg)

    def action_install_language_pack(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            tr("dialog.install_lang_title"),
            str(self._lang_mgr.user_packs_dir),
            tr("dialog.filter_lang_pack"),
        )
        if not file_path:
            return
        try:
            pack = self._lang_mgr.install_pack_file(file_path, activate=True)
            self._apply_theme(self._theme)
            self.retranslate_ui()
            msg = tr("msg.lang_installed", name=pack.name, code=pack.code)
            self.statusBar().showMessage(msg, 4000)
            self.viewport.show_toast(msg)
        except Exception as exc:
            QMessageBox.critical(self, tr("dialog.install_lang_failed"), str(exc))

    def action_export_language_template(self) -> None:
        default_dest = str(self._lang_mgr.user_packs_dir / "cp2k_studio_lang_template.json")
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            tr("dialog.export_lang_title"),
            default_dest,
            tr("dialog.filter_lang_pack"),
        )
        if not file_path:
            return
        try:
            out = self._lang_mgr.export_template(file_path)
            self.statusBar().showMessage(
                tr("msg.lang_template_exported", filename=out.name), 4000
            )
        except OSError as exc:
            QMessageBox.critical(self, tr("dialog.save_failed"), str(exc))

    def action_open_language_packs_folder(self) -> None:
        folder = self._lang_mgr.user_packs_dir
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def action_reload_language_packs(self) -> None:
        self._lang_mgr.discover_packs()
        self._apply_theme(self._theme)
        self.retranslate_ui()
        self.statusBar().showMessage(
            tr("msg.lang_reloaded", count=len(self._lang_mgr.list_external_packs())), 3500
        )

    # ------------------------------------------------------------------
    # Document & Structure Actions
    # ------------------------------------------------------------------
    def _confirm_discard_if_dirty(self) -> bool:
        self.editor.flush_pending_edits()
        if not self.controller.state.is_dirty:
            return True
        ans = QMessageBox.question(
            self,
            tr("dialog.unsaved_title"),
            tr("dialog.unsaved_body", name=self.controller.state.display_name),
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        return ans == QMessageBox.StandardButton.Discard

    def _prompt_non_periodic_cubic_cell(self, struct: StructureData, filename: str) -> StructureData:
        """Ask whether to wrap a non-periodic structure in a centered cubic cell (max span + 5 Å, PBC NONE)."""
        if not is_structure_missing_periodicity(struct):
            return struct
        box_len = compute_non_periodic_cubic_cell_size(struct, padding=5.0)
        ans = QMessageBox.question(
            self,
            tr("dialog.non_periodic_title"),
            tr(
                "dialog.non_periodic_body",
                name=filename,
                formula=struct.formula_pretty,
                natoms=struct.natoms,
                box=box_len,
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if ans == QMessageBox.StandardButton.Yes:
            return apply_centered_cubic_cell(struct, padding=5.0)
        return struct

    def open_or_import_file(
        self,
        file_path: str | Path,
        *,
        prefer_structure_import: bool = False,
    ) -> bool:
        """Auto-detect MOLDEN/CUBE volumetric files, CP2K inputs, or structure files and load."""
        self.editor.flush_pending_edits()
        target = Path(file_path)
        kind = detect_input_file_kind(target)

        if kind in ("molden", "cube"):
            return self.open_volumetric_file(target, kind_hint=kind)

        if kind == "cp2k" and not prefer_structure_import:
            if not self._confirm_discard_if_dirty():
                return False
            try:
                self.viewport.clear_volumetric()
                self.controller.open_file(target)
                return True
            except OSError as exc:
                QMessageBox.critical(self, tr("dialog.open_failed"), str(exc))
                return False

        try:
            raw_struct = import_structure_file(target)
            prepared = self._prompt_non_periodic_cubic_cell(raw_struct, target.name)
            self.viewport.clear_volumetric()
            struct = self.controller.apply_structure(
                prepared,
                description=f"Import Structure ({target.name})",
            )
            msg = tr("toast.imported", formula=struct.formula_pretty, natoms=struct.natoms)
            self.statusBar().showMessage(msg, 4000)
            self.viewport.show_toast(msg)
            return True
        except Exception as exc:
            QMessageBox.critical(self, tr("dialog.import_failed"), str(exc))
            return False

    def open_volumetric_file(
        self,
        file_path: str | Path,
        *,
        kind_hint: Optional[str] = None,
    ) -> bool:
        """Load a MOLDEN orbital wavefunction or Gaussian/CP2K CUBE volumetric file and render isosurfaces."""
        self.editor.flush_pending_edits()
        target = Path(file_path)
        kind = kind_hint or detect_input_file_kind(target)
        try:
            if kind == "molden":
                ds = parse_molden_file(target)
                raw_struct = ds.structure
                raw_pos0 = raw_struct.positions[0].copy() if raw_struct.natoms > 0 else None
                prepared = self._prompt_non_periodic_cubic_cell(raw_struct, target.name)
                if raw_pos0 is not None and prepared.natoms > 0:
                    delta = prepared.positions[0] - raw_pos0
                    if float(np.linalg.norm(delta)) > 1e-9:
                        ds.translate(delta)
                self.controller.apply_structure(
                    prepared,
                    description=f"Open MOLDEN ({target.name})",
                )
                self.viewport.load_molden_dataset(ds)
                msg = tr("toast.loaded_molden", name=target.name, nmo=len(ds.mos))
                self.statusBar().showMessage(msg, 4500)
                self.viewport.show_toast(msg)
                return True

            if kind == "cube":
                ds = parse_cube_file(target)
                raw_struct = ds.structure
                raw_pos0 = raw_struct.positions[0].copy() if raw_struct.natoms > 0 else None
                prepared = self._prompt_non_periodic_cubic_cell(raw_struct, target.name)
                if raw_pos0 is not None and prepared.natoms > 0:
                    delta = prepared.positions[0] - raw_pos0
                    if float(np.linalg.norm(delta)) > 1e-9:
                        ds.translate(delta)
                if prepared.natoms > 0:
                    self.controller.apply_structure(
                        prepared,
                        description=f"Open CUBE ({target.name})",
                    )
                self.viewport.load_cube_dataset(ds)
                shape = ds.grids[0].shape if ds.grids else (0, 0, 0)
                msg = tr(
                    "toast.loaded_cube",
                    name=target.name,
                    nx=shape[0],
                    ny=shape[1],
                    nz=shape[2],
                )
                self.statusBar().showMessage(msg, 4500)
                self.viewport.show_toast(msg)
                return True

            raise ValueError(f"Unrecognized MOLDEN or CUBE file: {target.name}")
        except Exception as exc:
            QMessageBox.critical(self, tr("dialog.volumetric_failed"), str(exc))
            return False

    def action_import_structure(self) -> None:
        self.editor.flush_pending_edits()
        start_dir = str(self.controller.state.file_path.parent) if self.controller.state.file_path else ""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            tr("dialog.import_structure"),
            start_dir,
            tr("dialog.filter_structures"),
        )
        if not file_path:
            return
        self.open_or_import_file(file_path)

    def action_export_structure(self) -> None:
        if self.controller.state.structure.natoms == 0:
            return
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            tr("dialog.export_structure"),
            "structure.cif",
            tr("dialog.filter_export_structures"),
        )
        if not file_path:
            return
        try:
            out = self.controller.export_structure(file_path)
            self.statusBar().showMessage(tr("msg.exported_structure", filename=out.name), 4000)
        except Exception as exc:
            QMessageBox.critical(self, tr("dialog.export_failed"), str(exc))

    def action_export_image(self) -> None:
        dlg = ExportImageDialog(
            self.viewport,
            initial_options=self._last_image_export_options,
            parent=self,
        )
        if dlg.exec() != ExportImageDialog.DialogCode.Accepted:
            return

        opts = dlg.selected_options()
        self._last_image_export_options = opts

        fmt_filters = {
            "png": "PNG Image (*.png)",
            "jpg": "JPEG Image (*.jpg *.jpeg)",
            "bmp": "BMP Image (*.bmp)",
            "pdf": "PDF Document (*.pdf)",
        }
        ordered_fmts = [opts.fmt] + [k for k in ("png", "jpg", "bmp", "pdf") if k != opts.fmt]
        filter_str = ";;".join(fmt_filters[k] for k in ordered_fmts)

        st = self.controller.state
        stem = (
            (st.detection.project if st.detection and st.detection.project else None)
            or st.display_name.removesuffix(".inp")
            or "structure"
        )
        base_dir = self._last_image_export_dir or (
            str(st.file_path.parent) if st.file_path is not None else ""
        )
        default_dest = str(Path(base_dir) / f"{stem}.{opts.fmt}") if base_dir else f"{stem}.{opts.fmt}"

        file_path, _ = QFileDialog.getSaveFileName(
            self,
            tr("dialog.export_image_save_title"),
            default_dest,
            filter_str,
        )
        if not file_path:
            return

        dest = Path(file_path)
        ext = dest.suffix.lower().lstrip(".")
        if ext == "jpeg":
            ext = "jpg"
        fmt = ext if ext in ("png", "jpg", "bmp", "pdf") else opts.fmt
        if not dest.suffix:
            dest = dest.with_suffix(f".{fmt}")

        try:
            out = self.viewport.export_image_to_file(
                dest,
                fmt=fmt,
                output_width=opts.output_width,
                output_height=opts.output_height,
                scale=opts.scale,
                background=opts.background,
                include_cell=opts.include_cell,
                include_axes=opts.include_axes,
                include_overlay=opts.include_overlay,
                jpg_quality=opts.jpg_quality,
            )
            self._last_image_export_dir = str(out.parent)
            self.statusBar().showMessage(
                tr("msg.exported_image", filename=out.name, w=opts.output_width, h=opts.output_height),
                4000,
            )
            self.viewport.show_toast(
                tr("toast.exported_image", filename=out.name, w=opts.output_width, h=opts.output_height)
            )
        except Exception as exc:
            QMessageBox.critical(self, tr("dialog.export_image_failed"), str(exc))

    def action_open(self) -> None:
        self.editor.flush_pending_edits()
        start_dir = str(self.controller.state.file_path.parent) if self.controller.state.file_path else ""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            tr("dialog.open_inp"),
            start_dir,
            tr("dialog.filter_open_inp"),
        )
        if not file_path:
            return
        self.open_or_import_file(file_path, prefer_structure_import=False)

    def action_save(self) -> None:
        self.editor.flush_pending_edits()
        if self.controller.state.file_path is None:
            self.action_save_as()
            return
        try:
            self.controller.save_file()
            self.statusBar().showMessage(
                tr("msg.saved_to", path=self.controller.state.file_path), 3000
            )
            self.viewport.show_toast(tr("toast.saved", name=self.controller.state.display_name))
        except OSError as exc:
            QMessageBox.critical(self, tr("dialog.save_failed"), str(exc))

    def action_save_as(self) -> None:
        self.editor.flush_pending_edits()
        default_name = (
            str(self.controller.state.file_path)
            if self.controller.state.file_path
            else "input.inp"
        )
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            tr("dialog.save_inp"),
            default_name,
            tr("dialog.filter_save_inp"),
        )
        if not file_path:
            return
        try:
            self.controller.save_file(file_path)
            self.statusBar().showMessage(tr("msg.saved_to", path=file_path), 3000)
        except OSError as exc:
            QMessageBox.critical(self, tr("dialog.save_failed"), str(exc))

    def action_undo(self) -> None:
        self.editor.flush_pending_edits()
        self.controller.undo()

    def action_redo(self) -> None:
        self.editor.flush_pending_edits()
        self.controller.redo()

    def action_format_document(self) -> None:
        self.editor.flush_pending_edits()
        changed = self.controller.format_document(preserve_comments=False)
        msg = tr("msg.formatted") if changed else tr("msg.already_formatted")
        self.statusBar().showMessage(msg, 3000)

    def action_toggle_abbreviations(self, checked: bool) -> None:
        self.editor.flush_pending_edits()
        self.controller.set_use_abbreviations(bool(checked), apply_now=True)
        self.act_use_abbreviations.setChecked(self.controller.use_abbreviations)
        msg = tr("msg.abbreviations_enabled") if self.controller.use_abbreviations else tr("msg.abbreviations_disabled")
        self.statusBar().showMessage(msg, 3200)
        self.viewport.show_toast(msg, duration_ms=1900)

    def action_show_input_drawer(self) -> None:
        if self.bottom_dock.isVisible():
            self.bottom_dock.setVisible(False)
        else:
            self.bottom_dock.setVisible(True)
            self.bottom_tabs.setCurrentIndex(0)

    def _refresh_render_active_label(self, info: GPUInfo) -> None:
        self.act_render_active.setText(tr("action.render_active", adapter=info.short_label))

    def _on_render_backend_changed(self, info: GPUInfo) -> None:
        self._refresh_render_active_label(info)

    def _switch_render_mode(self, mode: RenderMode, *, show_feedback: bool = True) -> None:
        active_mode = self.viewport.set_render_mode(mode)
        self._render_mode = active_mode
        self.act_render_auto.setChecked(active_mode == "auto")
        self.act_render_opengl.setChecked(active_mode == "opengl")
        self.act_render_software.setChecked(active_mode == "software")
        self._refresh_render_active_label(self.viewport.gpu_info)
        if show_feedback:
            msg = tr("msg.render_mode_switched", adapter=self.viewport.gpu_info.short_label)
            self.statusBar().showMessage(msg, 3000)
            self.viewport.show_toast(msg, duration_ms=1900)

    def action_preview_expand(self) -> None:
        self.editor.flush_pending_edits()
        res = self.controller.expand_directives(raw=False)
        diff = self.controller.engine.unified_diff(
            self.controller.state.text,
            res.expanded_text,
            label=self.controller.state.display_name,
        )
        summary = tr(
            "dialog.expand_summary",
            vars=len(res.variables),
            includes=len(res.included_files),
            diags=len(res.diagnostics),
        )
        dlg = DiffPreviewDialog(
            title=tr("dialog.expand_title"),
            summary=summary,
            diff_text=diff,
            palette=self._palette,
            allow_apply=True,
            parent=self,
        )
        if dlg.exec() == DiffPreviewDialog.DialogCode.Accepted:
            self.controller.apply_expanded_directives()

    def action_open_predefined_dialog(
        self,
        template_id: Optional[str] = None,
        precision_id: Optional[str] = None,
    ) -> None:
        self.editor.flush_pending_edits()
        tid = template_id or self.presets_bar.selected_template_id()
        pid = precision_id or self.presets_bar.selected_precision_id()
        dlg = PredefinedParametersDialog(
            self.controller,
            initial_template_id=tid,
            initial_precision_id=pid,
            parent=self,
        )
        accepted = dlg.exec() == PredefinedParametersDialog.DialogCode.Accepted
        self.presets_bar.refresh_custom_markers()
        if accepted:
            chosen_tid = dlg.selected_template_id()
            chosen_pid = dlg.selected_precision_id()
            self.presets_bar.set_selected_template(chosen_tid)
            self.presets_bar.set_selected_precision(chosen_pid)
            tpl = get_predefined_template(chosen_tid)
            prec = get_precision_preset(chosen_pid)
            label = (
                f"{tpl.short_name()} · {prec.display_name()}"
                if (tpl is not None and prec is not None)
                else chosen_tid
            )
            self.controller.apply_predefined_document(
                dlg.build_composed_document(),
                description=f"Apply Predefined ({tpl.short_en if tpl is not None else chosen_tid})",
            )
            msg = tr("msg.predefined_applied", name=label)
            self.statusBar().showMessage(msg, 4000)
            self.viewport.show_toast(msg, duration_ms=2200)

    def action_reset_layout(self) -> None:
        for dock in (self.structure_dock, self.options_dock, self.bottom_dock):
            dock.setFloating(False)
            dock.setVisible(True)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.structure_dock)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.bottom_dock)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.options_dock)
        self.setCorner(Qt.Corner.BottomLeftCorner, Qt.DockWidgetArea.LeftDockWidgetArea)
        self.setCorner(Qt.Corner.BottomRightCorner, Qt.DockWidgetArea.RightDockWidgetArea)
        self._apply_default_dock_proportions(animate=True)

    def action_about(self) -> None:
        QMessageBox.about(
            self,
            tr("dialog.about_title"),
            f'<div style="font-size: 14pt; font-weight: 600; margin-bottom: 6px;">'
            f"CP2K Studio v{__version__}</div>"
            + tr("dialog.about_body"),
        )

    # ------------------------------------------------------------------
    # Theme & Settings Persistence
    # ------------------------------------------------------------------
    def _apply_theme(self, theme: ThemeName) -> None:
        self._theme = theme
        app = QApplication.instance()
        if isinstance(app, QApplication):
            self._palette = apply_theme(app, theme, prefer_cjk=self._lang_mgr.is_cjk)
        else:
            self._palette = get_palette(theme)
        self.editor.apply_palette(self._palette)
        self.viewport.set_theme(theme)
        self.options_panel.tabs.set_indicator_color(self._palette.accent_fg)
        self.bottom_tabs.set_indicator_color(self._palette.accent_fg)
        self.act_theme_light.setChecked(theme == "light")
        self.act_theme_dark.setChecked(theme == "dark")

    def _load_ui_settings(self) -> None:
        if self._initial_language is None:
            saved_lang = str(self._settings.value("ui/language_v1", BUILTIN_LOCALE))
            if not self._lang_mgr.set_language(saved_lang):
                self._lang_mgr.set_language(BUILTIN_LOCALE)

        if self._initial_color_pack is None:
            saved_cp = str(self._settings.value("ui/color_pack_v1", BUILTIN_COLOR_PACK_ID))
            if not self._color_mgr.set_color_pack(saved_cp):
                self._color_mgr.set_color_pack(BUILTIN_COLOR_PACK_ID)

        saved_theme = str(self._settings.value("ui/theme_v4", self._theme))
        theme: ThemeName = "dark" if saved_theme == "dark" else "light"
        self._apply_theme(theme)

        if self._initial_render_mode is None:
            saved_rm = str(self._settings.value("ui/render_mode_v1", "auto"))
            rm: RenderMode = saved_rm if saved_rm in ("auto", "opengl", "software") else "auto"
            self._switch_render_mode(rm, show_feedback=False)

        saved_abbrev = self._settings.value("ui/use_abbreviations_v1", True)
        use_abbrev = str(saved_abbrev).strip().lower() not in ("false", "0", "no")
        self.controller.use_abbreviations = use_abbrev
        self.act_use_abbreviations.setChecked(use_abbrev)

        geom = self._settings.value("ui/geometry_v5")
        if geom is not None:
            self.restoreGeometry(geom)
        state = self._settings.value("ui/windowState_v5")
        if state is not None:
            self._restored_window_state = bool(self.restoreState(state))
            for dock in (self.structure_dock, self.bottom_dock, self.options_dock):
                dock.setFloating(False)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._confirm_on_close and not self._confirm_discard_if_dirty():
            event.ignore()
            return
        if self._restore_settings:
            self._settings.setValue("ui/language_v1", self._lang_mgr.current_code)
            self._settings.setValue("ui/color_pack_v1", self._color_mgr.current_id)
            self._settings.setValue("ui/theme_v4", self._theme)
            self._settings.setValue("ui/render_mode_v1", self._render_mode)
            self._settings.setValue("ui/use_abbreviations_v1", self.controller.use_abbreviations)
            self._settings.setValue("ui/geometry_v5", self.saveGeometry())
            self._settings.setValue("ui/windowState_v5", self.saveState())
        super().closeEvent(event)
