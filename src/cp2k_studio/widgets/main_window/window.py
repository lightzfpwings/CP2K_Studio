"""MainWindow core assembly, controller synchronization, editing actions, and settings."""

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

from .io_actions import _MainWindowIOActionsMixin, load_builtin_template
from .layout import _MainWindowLayoutMixin, _install_clean_dock_header
from .menus import _MainWindowMenusMixin


class MainWindow(_MainWindowLayoutMixin, _MainWindowMenusMixin, _MainWindowIOActionsMixin, QMainWindow):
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
        if hasattr(self, "status_gpu_label"):
            if info.backend == "opengl" and info.hardware_accelerated:
                self.status_gpu_label.setText(tr("status.render_gpu", adapter=info.short_label))
            else:
                self.status_gpu_label.setText(tr("status.render_cpu"))
            self.status_gpu_label.setToolTip(tr("status.render_tip"))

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
