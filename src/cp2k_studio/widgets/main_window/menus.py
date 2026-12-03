"""Menus, toolbar, status bar, dynamic language/color-pack menus, and UI retranslation."""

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



class _MainWindowMenusMixin:
    """Menu bar, toolbar, status bar, pack management actions, and live i18n."""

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
        self.status_gpu_label = QLabel(self)
        self.status_gpu_label.setContentsMargins(0, 0, 10, 0)
        self.status_schema_label = QLabel(tr("status.schema_builtin"), self)
        self.status_schema_label.setContentsMargins(0, 0, 10, 0)
        self.status_version_label = QLabel(f"CP2K Studio v{__version__}", self)
        self.statusBar().addWidget(self.status_diag_label, 1)
        self.statusBar().addPermanentWidget(self.status_gpu_label)
        self.statusBar().addPermanentWidget(self.status_schema_label)
        self.statusBar().addPermanentWidget(self.status_version_label)
        self.statusBar().messageChanged.connect(
            lambda msg: self.status_diag_label.setVisible(not bool(msg))
        )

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
