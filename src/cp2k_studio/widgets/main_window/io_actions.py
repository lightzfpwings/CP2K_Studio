"""File open/save, structure/volumetric import, image export, and dialog actions."""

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


class _MainWindowIOActionsMixin:
    """File I/O, volumetric loading, image export, expand preview, and predefined dialog."""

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
