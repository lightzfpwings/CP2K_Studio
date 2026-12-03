"""View -> controller event handlers, editing actions, render-mode switching, and About dialog."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from cp2k_studio import __version__
from cp2k_studio.core import (
    SyncSource,
    get_precision_preset,
    get_predefined_template,
    tr,
)
from cp2k_studio.widgets.viewport import GPUInfo, RenderMode


class _MainWindowHandlersMixin:
    """Editing commands, viewport callbacks, template application, and render-mode toggles."""

    def _goto_inp_line(self, line: int) -> None:
        self.bottom_dock.setVisible(True)
        self.bottom_tabs.setCurrentIndex(0)
        self.editor.goto_line(line)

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
        title_pt = 14.0 * self._font_scale
        QMessageBox.about(
            self,
            tr("dialog.about_title"),
            f'<div style="font-size: {title_pt:.2f}pt; font-weight: 600; margin-bottom: 6px;">'
            f"CP2K Studio v{__version__}</div>"
            + tr("dialog.about_body"),
        )
