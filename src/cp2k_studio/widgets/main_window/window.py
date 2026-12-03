"""MainWindow core assembly, controller synchronization, theme/font scaling, and settings."""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QEasingCurve, QSettings, QTimer, QVariantAnimation
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent
from PySide6.QtWidgets import QApplication, QDockWidget, QLabel, QMainWindow, QPushButton

from cp2k_studio.core import (
    BUILTIN_COLOR_PACK_ID,
    BUILTIN_LOCALE,
    ChangeEvent,
    ColorPackManager,
    DocumentController,
    LanguageManager,
    SyncSource,
    get_color_pack_manager,
    get_language_manager,
    tr,
)
from cp2k_studio.widgets.export_image import ImageExportOptions
from cp2k_studio.widgets.motion import animations_enabled, install_no_wheel_change_filter
from cp2k_studio.widgets.themes import (
    DEFAULT_FONT_SCALE,
    EditorPalette,
    ThemeName,
    apply_theme,
    clamp_font_scale,
    get_palette,
    load_app_icon,
    parse_font_scale_arg,
)
from cp2k_studio.widgets.viewport import RenderMode

from .handlers import _MainWindowHandlersMixin
from .io_actions import _MainWindowIOActionsMixin, load_builtin_template
from .layout import _MainWindowLayoutMixin
from .menus import _MainWindowMenusMixin
from .pack_actions import _MainWindowPacksMixin


class MainWindow(
    _MainWindowLayoutMixin,
    _MainWindowMenusMixin,
    _MainWindowPacksMixin,
    _MainWindowHandlersMixin,
    _MainWindowIOActionsMixin,
    QMainWindow,
):
    """CP2K Studio Structure-First desktop workbench."""

    def __init__(
        self,
        controller: Optional[DocumentController] = None,
        *,
        initial_theme: ThemeName = "light",
        initial_language: Optional[str] = None,
        initial_render_mode: Optional[RenderMode] = None,
        initial_color_pack: Optional[str] = None,
        initial_font_scale: Optional[float] = None,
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
        self._initial_font_scale: Optional[float] = (
            clamp_font_scale(initial_font_scale) if initial_font_scale is not None else None
        )
        self._font_scale: float = (
            self._initial_font_scale if self._initial_font_scale is not None else DEFAULT_FONT_SCALE
        )
        self._render_mode: RenderMode = initial_render_mode or "auto"
        self._palette: EditorPalette = get_palette(initial_theme)
        self._restore_settings = restore_settings
        self._confirm_on_close = confirm_on_close
        self._dock_headers: Dict[str, Tuple[QLabel, QPushButton]] = {}
        self._font_scale_actions: Dict[int, QAction] = {}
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

    # ------------------------------------------------------------------
    # Theme, Font Scale & Settings Persistence
    # ------------------------------------------------------------------
    def set_font_scale(self, scale: float, *, show_feedback: bool = True) -> float:
        """Smoothly scale all UI chrome, editor, structure table, and 3D viewport fonts."""
        new_scale = clamp_font_scale(scale)
        changed = abs(new_scale - self._font_scale) >= 1e-4
        self._font_scale = new_scale
        self._apply_theme(self._theme)
        if show_feedback and changed:
            msg = tr("msg.font_scale_changed", pct=int(round(new_scale * 100)))
            self.statusBar().showMessage(msg, 2500)
            self.viewport.show_toast(msg, duration_ms=1400)
        return self._font_scale

    def _sync_font_scale_controls(self) -> None:
        pct = int(round(self._font_scale * 100))
        if hasattr(self, "font_scale_slider"):
            self.font_scale_slider.set_scale(self._font_scale)
        if hasattr(self, "status_scale_btn"):
            self.status_scale_btn.setText(f"Aa {pct}%")
        for preset_pct, act in self._font_scale_actions.items():
            act.setChecked(preset_pct == pct)

    def _apply_theme(self, theme: ThemeName) -> None:
        self._theme = theme
        app = QApplication.instance()
        if isinstance(app, QApplication):
            self._palette = apply_theme(
                app,
                theme,
                prefer_cjk=self._lang_mgr.is_cjk,
                font_scale=self._font_scale,
            )
        else:
            self._palette = get_palette(theme)
        self.editor.set_font_scale(self._font_scale)
        self.editor.apply_palette(self._palette)
        self.structure_panel.set_font_scale(self._font_scale)
        self.inspector.set_font_scale(self._font_scale)
        self.schema_browser.set_font_scale(self._font_scale)
        self.viewport.set_font_scale(self._font_scale, prefer_cjk=self._lang_mgr.is_cjk)
        self.viewport.set_theme(theme)
        self.options_panel.tabs.set_indicator_color(self._palette.accent_fg)
        self.bottom_tabs.set_indicator_color(self._palette.accent_fg)
        self.act_theme_light.setChecked(theme == "light")
        self.act_theme_dark.setChecked(theme == "dark")
        self._sync_font_scale_controls()

    def _load_ui_settings(self) -> None:
        if self._initial_language is None:
            saved_lang = str(self._settings.value("ui/language_v1", BUILTIN_LOCALE))
            if not self._lang_mgr.set_language(saved_lang):
                self._lang_mgr.set_language(BUILTIN_LOCALE)

        if self._initial_color_pack is None:
            saved_cp = str(self._settings.value("ui/color_pack_v1", BUILTIN_COLOR_PACK_ID))
            if not self._color_mgr.set_color_pack(saved_cp):
                self._color_mgr.set_color_pack(BUILTIN_COLOR_PACK_ID)

        if self._initial_font_scale is None:
            saved_scale = self._settings.value("ui/font_scale_v1", DEFAULT_FONT_SCALE)
            self._font_scale = parse_font_scale_arg(saved_scale)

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
            self._settings.setValue("ui/font_scale_v1", self._font_scale)
            self._settings.setValue("ui/render_mode_v1", self._render_mode)
            self._settings.setValue("ui/use_abbreviations_v1", self.controller.use_abbreviations)
            self._settings.setValue("ui/geometry_v5", self.saveGeometry())
            self._settings.setValue("ui/windowState_v5", self.saveState())
        super().closeEvent(event)
