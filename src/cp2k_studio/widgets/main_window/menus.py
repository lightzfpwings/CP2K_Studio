"""Menus, toolbar, status bar, and dynamic language/color-pack/font-scale menu builders."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QSize
from PySide6.QtGui import QAction, QActionGroup, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolBar,
    QWidget,
    QWidgetAction,
)

from cp2k_studio import __version__
from cp2k_studio.core import tr
from cp2k_studio.widgets.themes import (
    DEFAULT_FONT_SCALE,
    FONT_SCALE_PRESETS,
    FONT_SCALE_STEP,
    FontScaleSliderWidget,
    icon_path,
)


class _MainWindowMenusMixin:
    """Menu bar, toolbar, status bar, and dynamic submenu construction."""

    def _init_actions_and_menus(self) -> None:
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

        self.act_font_increase = QAction(self)
        self.act_font_increase.setShortcuts([QKeySequence("Ctrl+="), QKeySequence("Ctrl++")])
        self.act_font_increase.triggered.connect(lambda: self.set_font_scale(self._font_scale + FONT_SCALE_STEP))

        self.act_font_decrease = QAction(self)
        self.act_font_decrease.setShortcut(QKeySequence("Ctrl+-"))
        self.act_font_decrease.triggered.connect(lambda: self.set_font_scale(self._font_scale - FONT_SCALE_STEP))

        self.act_font_reset = QAction(self)
        self.act_font_reset.setShortcut(QKeySequence("Ctrl+Shift+0"))
        self.act_font_reset.triggered.connect(lambda: self.set_font_scale(DEFAULT_FONT_SCALE))

        self.act_reset_layout = QAction(self)
        self.act_reset_layout.triggered.connect(self.action_reset_layout)

        self.act_about = QAction(self)
        self.act_about.triggered.connect(self.action_about)

        self.menu_file = self.menuBar().addMenu("")
        self.menu_file.addAction(self.act_import_structure)
        self.menu_file.addAction(self.act_export_structure)
        self.menu_file.addSeparator()
        self.menu_file.addAction(self.act_exit)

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
        self.menu_font_scale = self.menu_view.addMenu("")
        self._init_font_scale_menu()
        self.menu_color_pack = self.menu_view.addMenu("")
        self.menu_language = self.menu_view.addMenu("")
        self.menu_view.addSeparator()
        self.menu_view.addAction(self.act_reset_layout)

        self.menu_help = self.menuBar().addMenu("")
        self.menu_help.addAction(self.act_about)

        self._rebuild_color_pack_menu()
        self._rebuild_language_menu()
        self._sync_extended_splitters()

    def _init_font_scale_menu(self) -> None:
        self.font_scale_slider = FontScaleSliderWidget(self._font_scale, self.menu_font_scale)
        self.font_scale_slider.scale_changed.connect(lambda s: self.set_font_scale(s, show_feedback=False))
        slider_act = QWidgetAction(self.menu_font_scale)
        slider_act.setDefaultWidget(self.font_scale_slider)
        self.menu_font_scale.addAction(slider_act)
        self.menu_font_scale.addSeparator()
        self.menu_font_scale.addAction(self.act_font_increase)
        self.menu_font_scale.addAction(self.act_font_decrease)
        self.menu_font_scale.addAction(self.act_font_reset)
        self.menu_font_scale.addSeparator()

        self._font_scale_group = QActionGroup(self)
        self._font_scale_group.setExclusive(True)
        for preset in FONT_SCALE_PRESETS:
            pct = int(round(preset * 100))
            act = QAction(f"{pct}%", self)
            act.setCheckable(True)
            act.triggered.connect(lambda _chk=False, sc=preset: self.set_font_scale(sc))
            self._font_scale_group.addAction(act)
            self.menu_font_scale.addAction(act)
            self._font_scale_actions[pct] = act

    def _popup_font_scale_menu(self) -> None:
        pos = self.status_scale_btn.mapToGlobal(QPoint(0, -self.menu_font_scale.sizeHint().height()))
        self.menu_font_scale.popup(pos)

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
        for key, slot in (
            ("action.color_install", self.action_install_color_pack),
            ("action.color_export_template", self.action_export_color_template),
            ("action.color_open_folder", self.action_open_color_packs_folder),
            ("action.color_reload", self.action_reload_color_packs),
        ):
            act = QAction(tr(key), self)
            act.triggered.connect(slot)
            self.menu_color_pack.addAction(act)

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
        for key, slot in (
            ("action.lang_install", self.action_install_language_pack),
            ("action.lang_export_template", self.action_export_language_template),
            ("action.lang_open_folder", self.action_open_language_packs_folder),
            ("action.lang_reload", self.action_reload_language_packs),
        ):
            act = QAction(tr(key), self)
            act.triggered.connect(slot)
            self.menu_language.addAction(act)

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
        self.status_scale_btn = QPushButton(f"Aa {int(round(self._font_scale * 100))}%", self)
        self.status_scale_btn.setObjectName("statusScaleBtn")
        self.status_scale_btn.setFlat(True)
        self.status_scale_btn.clicked.connect(self._popup_font_scale_menu)
        self.status_gpu_label = QLabel(self)
        self.status_gpu_label.setContentsMargins(0, 0, 10, 0)
        self.status_schema_label = QLabel(tr("status.schema_builtin"), self)
        self.status_schema_label.setContentsMargins(0, 0, 10, 0)
        self.status_version_label = QLabel(f"CP2K Studio v{__version__}", self)
        self.statusBar().addWidget(self.status_diag_label, 1)
        self.statusBar().addPermanentWidget(self.status_scale_btn)
        self.statusBar().addPermanentWidget(self.status_gpu_label)
        self.statusBar().addPermanentWidget(self.status_schema_label)
        self.statusBar().addPermanentWidget(self.status_version_label)
        self.statusBar().messageChanged.connect(
            lambda msg: self.status_diag_label.setVisible(not bool(msg))
        )
