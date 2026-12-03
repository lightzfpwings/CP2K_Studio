"""Live UI retranslation and external language/color-pack management actions."""

from __future__ import annotations

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QMessageBox

from cp2k_studio.core import tr


class _MainWindowPacksMixin:
    """Retranslation and external atom color-pack / language-pack menu handlers."""

    def retranslate_ui(self) -> None:
        self.menu_file.setTitle(tr("menu.file"))
        self.menu_edit.setTitle(tr("menu.edit"))
        self.menu_view.setTitle(tr("menu.view"))
        self.menu_render_mode.setTitle(tr("menu.render_mode"))
        self.menu_font_scale.setTitle(tr("menu.font_scale"))
        self.menu_color_pack.setTitle(tr("menu.color_pack"))
        self.menu_language.setTitle(tr("menu.language"))
        self.menu_help.setTitle(tr("menu.help"))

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
        self.act_font_increase.setText(tr("action.font_increase"))
        self.act_font_decrease.setText(tr("action.font_decrease"))
        self.act_font_reset.setText(tr("action.font_reset"))
        self.font_scale_slider.set_tooltips(
            decrease=tr("action.font_decrease"),
            increase=tr("action.font_increase"),
            reset=tr("action.font_reset"),
        )
        for pct, act in self._font_scale_actions.items():
            act.setText(tr("action.font_preset_default", pct=pct) if pct == 100 else f"{pct}%")
        self.status_scale_btn.setToolTip(tr("status.font_scale_tip"))
        self.act_reset_layout.setText(tr("action.reset_layout"))
        self.act_about.setText(tr("action.about"))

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
    # Atom Color Pack Actions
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
