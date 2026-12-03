"""Flagship Matte Ceramic 3D Molecular & Crystal Structure Viewport widget."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Sequence, Tuple

import numpy as np
from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter
from PySide6.QtWidgets import QWidget

from cp2k_studio.core.i18n import tr
from cp2k_studio.core.structure_bridge import (
    StructureData,
    build_display_scene,
    compute_periodic_bonds,
    should_auto_complete_bonds,
)
from cp2k_studio.core.volumetric import (
    CubeDataset,
    IsosurfaceMesh,
    MoldenDataset,
    VolumeGridData,
    evaluate_molden_orbital,
    extract_isosurface_mesh,
)
from cp2k_studio.widgets.themes import ThemeName
from cp2k_studio.widgets.viewport.gpu_backend import (
    GPUInfo,
    RenderMode,
    is_headless_platform,
    software_gpu_info,
)
from .matte_canvas import _Matte3DCanvas, _Matte3DRendererMixin, _MatteOpenGLCanvas
from .viewport_ui import _ViewportUIMixin


class StructureViewportWidget(_ViewportUIMixin, QWidget):
    """Hero 3D Structure Workspace with universal GPU OpenGL / CPU Raster rendering."""

    atoms_selected = Signal(list)
    fix_selected_requested = Signal(list)
    unfix_selected_requested = Signal(list)
    molecule_transformed = Signal(object, str)
    render_backend_changed = Signal(object)
    export_image_requested = Signal()


    def _set_model(self, model_key: str) -> None:
        self._current_model_key = model_key
        self._rerender(reset_cam=False)

    def show_toast(self, message: str, *, duration_ms: int = 2300) -> None:
        self.toast.show_message(message, duration_ms=duration_ms)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "toast"):
            self.toast.reposition()

    @property
    def _matte_canvas(self) -> _Matte3DRendererMixin:
        """Return the active Matte 3D canvas (GPU OpenGL or Software CPU Raster)."""
        if self._use_gl and self._gl_canvas is not None:
            return self._gl_canvas
        return self._raster_canvas

    @property
    def render_mode(self) -> RenderMode:
        return self._render_mode

    @property
    def gpu_info(self) -> GPUInfo:
        return self._gpu_info

    @property
    def backend_name(self) -> str:
        return "opengl_gpu" if (self._use_gl and self._gl_canvas is not None) else "software_raster"

    @property
    def gpu_shader_active(self) -> bool:
        """Return True when native GPU GLSL molecular shaders are active."""
        return bool(self._use_gl and self._gl_canvas is not None and self._gl_canvas.gpu_shader_active)

    def set_render_mode(self, mode: RenderMode) -> RenderMode:
        """Switch between Auto GPU (Intel/AMD/NVIDIA), forced OpenGL GPU, and Software CPU Raster."""
        normalized: RenderMode = mode if mode in ("auto", "opengl", "software") else "auto"
        prev_canvas = self._matte_canvas
        self._render_mode = normalized

        want_gl = normalized in ("auto", "opengl") and not is_headless_platform()
        if want_gl:
            if self._gl_canvas is None:
                try:
                    gl_c = _MatteOpenGLCanvas(self, auto_fallback=(normalized == "auto"))
                    gl_c.atom_clicked.connect(self._on_atom_clicked)
                    gl_c.molecule_transformed.connect(self._on_molecule_transformed)
                    gl_c.gpu_info_ready.connect(self._on_gpu_info_ready)
                    gl_c.gl_fallback_requested.connect(self._on_gl_fallback_requested)
                    self._stack.addWidget(gl_c)
                    self._gl_canvas = gl_c
                except Exception:
                    self._gl_canvas = None
                    want_gl = False
            else:
                self._gl_canvas.set_auto_fallback(normalized == "auto")

        if want_gl and self._gl_canvas is not None:
            if prev_canvas is not self._gl_canvas:
                self._gl_canvas.copy_camera_from(prev_canvas)
            self._use_gl = True
            self._stack.setCurrentWidget(self._gl_canvas)
            self._gpu_info = self._gl_canvas._gpu_info
        else:
            if prev_canvas is not self._raster_canvas:
                self._raster_canvas.copy_camera_from(prev_canvas)
            self._use_gl = False
            self._stack.setCurrentWidget(self._raster_canvas)
            self._gpu_info = software_gpu_info()

        self._rerender(reset_cam=False)
        self.render_backend_changed.emit(self._gpu_info)
        return self._render_mode

    def _on_gpu_info_ready(self, info: GPUInfo) -> None:
        if self._use_gl:
            self._gpu_info = info
            self.render_backend_changed.emit(info)

    def _on_gl_fallback_requested(self, _reason: str) -> None:
        if self._render_mode == "auto" and self._use_gl:
            prev_canvas = self._matte_canvas
            self._raster_canvas.copy_camera_from(prev_canvas)
            self._use_gl = False
            self._stack.setCurrentWidget(self._raster_canvas)
            self._gpu_info = software_gpu_info()
            self._rerender(reset_cam=False)
            self.render_backend_changed.emit(self._gpu_info)

    def set_title(self, title: str) -> None:
        self.lbl_title.setText(title or "Untitled")

    # ------------------------------------------------------------------
    # Public ViewportBackend API
    # ------------------------------------------------------------------
    def set_structure(self, structure: StructureData, *, reset_cam: Optional[bool] = None) -> None:
        topology_sig = (
            structure.natoms,
            tuple(structure.symbols),
            structure.cell.tobytes() if structure.has_cell and structure.cell is not None else b"",
            structure.pbc,
        )
        sig = (
            topology_sig,
            structure.positions.tobytes() if structure.natoms else b"",
        )
        geometry_changed = sig != self._last_structure_sig
        topology_changed = topology_sig != self._last_topology_sig
        self._last_structure_sig = sig
        self._last_topology_sig = topology_sig
        self._structure = structure
        if geometry_changed:
            self._pbc_bonds = compute_periodic_bonds(structure)
            self._bonds = [(i, j) for i, j, sh in self._pbc_bonds if sh == (0, 0, 0)]
        should_reset = topology_changed if reset_cam is None else bool(reset_cam)
        if should_reset:
            self._whole_user_override = False
        if (geometry_changed or should_reset) and not self._whole_user_override:
            auto_complete = should_auto_complete_bonds(structure, self._pbc_bonds)
            if self.whole_check.isChecked() != auto_complete:
                self.whole_check.blockSignals(True)
                self.whole_check.setChecked(auto_complete)
                self.whole_check.blockSignals(False)
        self._rerender(reset_cam=should_reset)
        self._update_selection_buttons()
        self._update_hud()

    def _update_selection_buttons(self) -> None:
        has_sel = len(self._selected_atoms) > 0
        has_fixed_sel = any(i in self._structure.fixed_indices for i in self._selected_atoms)
        self.btn_fix_sel.setEnabled(has_sel)
        self.btn_unfix_sel.setEnabled(has_fixed_sel)
        self.btn_clear_sel.setEnabled(has_sel)

    def set_selected_atoms(self, indices: Sequence[int]) -> None:
        self._selected_atoms = [i for i in indices if 0 <= i < self._structure.natoms]
        self._update_selection_buttons()
        self._update_hud()
        self._rerender(reset_cam=False)

    def set_theme(self, theme: ThemeName) -> None:
        self._theme = theme
        self._rerender(reset_cam=False)

    def refresh_colors(self) -> None:
        """Repaint immediately after switching or reloading an external atom color pack."""
        self._raster_canvas.invalidate_visual_cache()
        if self._gl_canvas is not None:
            self._gl_canvas.invalidate_visual_cache()
        self._matte_canvas.update()

    def reset_camera(self) -> None:
        self._matte_canvas.reset_camera(animate=True)

    def rotate_view(
        self,
        direction: str,
        angle_deg: Optional[float] = None,
        *,
        animate: bool = True,
    ) -> None:
        """Rotate the 3D view by angle_deg (or the UI spinbox angle) in one of 6 directions."""
        step = self.rotate_angle_spin.value() if angle_deg is None else float(angle_deg)
        self._matte_canvas.rotate_camera(direction, step, animate=animate)

    def _set_axis_view(self, axis: str) -> None:
        self._matte_canvas.set_axis_view(axis)

    # ------------------------------------------------------------------
    # MOLDEN Orbital & CUBE Isosurface API
    # ------------------------------------------------------------------
    def has_volumetric(self) -> bool:
        return self._active_volume is not None or self._molden_dataset is not None or self._cube_dataset is not None

    def active_isosurface(self) -> Optional[IsosurfaceMesh]:
        return self._active_isosurface

    def _refresh_volumetric_badge(self) -> None:
        if self._molden_dataset is not None:
            name = self._molden_dataset.path.name if self._molden_dataset.path else self._molden_dataset.title
            self._lbl_vol_badge.setText(tr("viewport.iso.badge_molden", name=name))
        elif self._cube_dataset is not None:
            name = self._cube_dataset.path.name if self._cube_dataset.path else self._cube_dataset.title
            self._lbl_vol_badge.setText(tr("viewport.iso.badge_cube", name=name))
        else:
            self._lbl_vol_badge.setText("")

    def load_cube_dataset(self, dataset: CubeDataset) -> None:
        """Attach a parsed Gaussian/CP2K CUBE dataset and render its default isosurface."""
        self._vol_updating = True
        try:
            self._molden_dataset = None
            self._cube_dataset = dataset
            self.mo_combo.clear()
            for idx, grid in enumerate(dataset.grids):
                label = f"MO #{dataset.mo_ids[idx]}" if idx < len(dataset.mo_ids) else (grid.label or f"Field #{idx + 1}")
                self.mo_combo.addItem(label, idx)
            multi = len(dataset.grids) > 1
            self.mo_combo.setVisible(multi)
            self.btn_mo_prev.setVisible(multi)
            self.btn_mo_next.setVisible(multi)
            self._lbl_vol_grid.setVisible(False)
            self.vol_grid_combo.setVisible(False)

            vol = dataset.grids[0] if dataset.grids else None
            self._active_volume = vol
            if vol is not None:
                self.iso_value_spin.setValue(vol.suggested_isovalue())
                self.chk_iso_dual.setChecked(vol.is_signed)
            self.chk_iso_show.setChecked(True)
            self.iso_bar.setVisible(True)
            self._refresh_volumetric_badge()
        finally:
            self._vol_updating = False
        self._rebuild_active_isosurface()

    def load_molden_dataset(self, dataset: MoldenDataset) -> None:
        """Attach a parsed `[Molden Format]` wavefunction dataset and render its HOMO."""
        self._vol_updating = True
        try:
            self._cube_dataset = None
            self._molden_dataset = dataset
            self.mo_combo.clear()
            for idx, mo in enumerate(dataset.mos):
                self.mo_combo.addItem(mo.display_label(), idx)
            has_mos = len(dataset.mos) > 0
            self.mo_combo.setVisible(has_mos)
            self.btn_mo_prev.setVisible(has_mos)
            self.btn_mo_next.setVisible(has_mos)
            self._lbl_vol_grid.setVisible(has_mos)
            self.vol_grid_combo.setVisible(has_mos)
            if has_mos:
                self.mo_combo.setCurrentIndex(max(0, min(dataset.default_mo_index, len(dataset.mos) - 1)))
            self.iso_value_spin.setValue(0.05)
            self.chk_iso_dual.setChecked(True)
            self.chk_iso_show.setChecked(True)
            self.iso_bar.setVisible(True)
            self._refresh_volumetric_badge()
        finally:
            self._vol_updating = False
        self._evaluate_and_rebuild_molden()

    def clear_volumetric(self) -> None:
        """Unload active MOLDEN/CUBE dataset and hide the orbital/isosurface controls."""
        self._iso_rebuild_timer.stop()
        self._cube_dataset = None
        self._molden_dataset = None
        self._active_volume = None
        self._active_isosurface = None
        self.iso_bar.setVisible(False)
        self._raster_canvas.set_isosurface(None)
        if self._gl_canvas is not None:
            self._gl_canvas.set_isosurface(None)

    def _step_orbital(self, delta: int) -> None:
        cnt = self.mo_combo.count()
        if cnt <= 1:
            return
        nxt = max(0, min(cnt - 1, self.mo_combo.currentIndex() + delta))
        if nxt != self.mo_combo.currentIndex():
            self.mo_combo.setCurrentIndex(nxt)

    def _on_mo_selection_changed(self, _idx: int) -> None:
        if self._vol_updating:
            return
        if self._molden_dataset is not None:
            self._evaluate_and_rebuild_molden()
        elif self._cube_dataset is not None:
            idx = self.mo_combo.currentIndex()
            if 0 <= idx < len(self._cube_dataset.grids):
                self._active_volume = self._cube_dataset.grids[idx]
                self._rebuild_active_isosurface()

    def _evaluate_and_rebuild_molden(self) -> None:
        if self._molden_dataset is None or not self._molden_dataset.mos:
            self._active_volume = None
            self._apply_isosurface_to_canvases(None)
            return
        mo_idx = max(0, min(self.mo_combo.currentIndex(), len(self._molden_dataset.mos) - 1))
        grid_pts = int(self.vol_grid_combo.currentData() or 56)
        vol = evaluate_molden_orbital(self._molden_dataset, mo_idx, grid_points=grid_pts)
        self._active_volume = vol
        # Auto-adjust isovalue if current value exceeds orbital peak amplitude
        abs_max = max(abs(vol.value_min), abs(vol.value_max))
        if abs_max > 1e-8 and self.iso_value_spin.value() >= abs_max * 0.95:
            self._vol_updating = True
            try:
                self.iso_value_spin.setValue(vol.suggested_isovalue())
            finally:
                self._vol_updating = False
        self._rebuild_active_isosurface()

    def _schedule_iso_rebuild(self, *_args) -> None:
        if self._vol_updating:
            return
        self._iso_rebuild_timer.start()

    def _rebuild_active_isosurface(self) -> None:
        if self._active_volume is None:
            self._apply_isosurface_to_canvases(None)
            return
        style = str(self.iso_style_combo.currentData() or "translucent")
        opacity = self.iso_opacity_spin.value() / 100.0
        mesh = extract_isosurface_mesh(
            self._active_volume,
            self.iso_value_spin.value(),
            dual_sign=self.chk_iso_dual.isChecked(),
            opacity=opacity,
            style=style,
            visible=self.chk_iso_show.isChecked(),
        )
        self._active_isosurface = mesh
        self._apply_isosurface_to_canvases(mesh)

    def _on_iso_visual_changed(self, *_args) -> None:
        if self._vol_updating or self._active_isosurface is None:
            return
        self._active_isosurface.visible = self.chk_iso_show.isChecked()
        self._active_isosurface.style = str(self.iso_style_combo.currentData() or "translucent")
        self._active_isosurface.opacity = self.iso_opacity_spin.value() / 100.0
        self._apply_isosurface_to_canvases(self._active_isosurface)

    def _apply_isosurface_to_canvases(self, mesh: Optional[IsosurfaceMesh]) -> None:
        self._raster_canvas.set_isosurface(mesh)
        if self._gl_canvas is not None:
            self._gl_canvas.set_isosurface(mesh)

    # ------------------------------------------------------------------
    # Rendering Dispatch
    # ------------------------------------------------------------------
    def _rerender(self, *, reset_cam: bool) -> None:
        repeat = (self.rep_x.value(), self.rep_y.value(), self.rep_z.value())
        model = self._current_model_key
        show_cell = self.cell_check.isChecked()
        show_labels = self.labels_check.isChecked()
        complete_bonds = self.whole_check.isChecked()

        scene_key = (self._last_structure_sig, repeat, complete_bonds)
        if scene_key != self._display_scene_key:
            self._display_scene = build_display_scene(
                self._structure,
                repeat=repeat,
                complete_bonds=complete_bonds,
                pbc_bonds=self._pbc_bonds,
            )
            self._display_scene_key = scene_key

        self._matte_canvas.set_scene(
            self._structure,
            self._bonds,
            self._selected_atoms,
            model=model,
            show_cell=show_cell,
            show_labels=show_labels,
            repeat=repeat,
            theme=self._theme,
            reset_cam=reset_cam,
            complete_bonds=complete_bonds,
            display_scene=self._display_scene,
            pbc_bonds=self._pbc_bonds,
        )

    # ------------------------------------------------------------------
    # Picking & Readout
    # ------------------------------------------------------------------
    def _primary_positions(self) -> np.ndarray:
        """Return primary (0..N-1) display coordinates (unwrapped when `Complete` is enabled)."""
        st = self._structure
        if st.natoms == 0:
            return st.positions
        scene = self._display_scene
        if len(scene.orig_indices) < st.natoms or not self.whole_check.isChecked():
            return st.positions
        out = st.positions.copy()
        for disp_i, (orig_i, role) in enumerate(zip(scene.orig_indices, scene.roles)):
            if role == 0 and 0 <= orig_i < st.natoms:
                out[orig_i] = scene.positions[disp_i]
        return out

    def _on_atom_clicked(self, idx: int, toggle_multi: bool) -> None:
        sel = list(self._selected_atoms)
        if toggle_multi:
            if idx in sel:
                sel.remove(idx)
            else:
                sel.append(idx)
        else:
            sel = [] if sel == [idx] else [idx]
        self.atoms_selected.emit(sel)

    def _on_molecule_transformed(self, new_positions: np.ndarray, mode: str) -> None:
        self._structure.positions = np.array(new_positions, dtype=float)
        self._last_structure_sig = None
        self.set_structure(self._structure, reset_cam=False)
        self.molecule_transformed.emit(np.array(new_positions, dtype=float), mode)

    def canvas_size(self) -> Tuple[int, int]:
        """Return current logical (width, height) in pixels of the active 3D canvas."""
        canvas = self._matte_canvas
        return (max(1, int(canvas.width())), max(1, int(canvas.height())))

    def has_unit_cell(self) -> bool:
        """Return True if the currently loaded structure defines a periodic unit cell."""
        return bool(self._structure.has_cell and self._structure.cell is not None)

    def render_export_image(
        self,
        output_width: int,
        output_height: int,
        *,
        scale: float = 2.0,
        background: str = "white",
        include_axes: bool = False,
        include_overlay: bool = False,
        include_cell: Optional[bool] = None,
    ) -> QImage:
        """Render the current 3D view into a crisp offscreen QImage with white-margin expansion."""
        w = max(1, int(output_width))
        h = max(1, int(output_height))
        fmt = (
            QImage.Format.Format_ARGB32_Premultiplied
            if background == "transparent"
            else QImage.Format.Format_RGB32
        )
        img = QImage(w, h, fmt)
        if background == "transparent":
            img.fill(Qt.GlobalColor.transparent)
        else:
            img.fill(QColor("#FFFFFF"))
        painter = QPainter(img)
        try:
            self._matte_canvas.render_export_scene(
                painter,
                w,
                h,
                scale=scale,
                background=background,
                include_axes=include_axes,
                include_overlay=include_overlay,
                include_cell=include_cell,
            )
        finally:
            painter.end()
        return img

    def export_image_to_file(
        self,
        file_path: str | Path,
        *,
        fmt: str,
        output_width: int,
        output_height: int,
        scale: float = 2.0,
        background: str = "white",
        include_axes: bool = False,
        include_overlay: bool = False,
        include_cell: Optional[bool] = None,
        jpg_quality: int = 95,
    ) -> Path:
        """Export the current 3D structure display to PNG, JPG, BMP, or true vector PDF."""
        dest = Path(file_path)
        fmt_norm = fmt.strip().lower().lstrip(".")
        if fmt_norm == "jpeg":
            fmt_norm = "jpg"
        if fmt_norm not in ("png", "jpg", "bmp", "pdf"):
            raise ValueError(f"Unsupported export format: {fmt}")

        w = max(1, int(output_width))
        h = max(1, int(output_height))
        effective_bg = background if (background != "transparent" or fmt_norm in ("png", "pdf")) else "white"
        dest.parent.mkdir(parents=True, exist_ok=True)

        if fmt_norm == "pdf":
            # Keep QPdfWriter logical resolution at 96 DPI (matching QImage/screen DIPs) so
            # point-sized QFonts never double-scale when render_export_scene applies render_s.
            pdf_dpi = 96
            page_w_pt = (w / float(pdf_dpi)) * 72.0
            page_h_pt = (h / float(pdf_dpi)) * 72.0
            writer = QPdfWriter(str(dest))
            writer.setTitle(self.lbl_title.text() or "CP2K Studio Structure")
            writer.setCreator("CP2K Studio")
            writer.setResolution(pdf_dpi)
            writer.setPageLayout(
                QPageLayout(
                    QPageSize(QSizeF(page_w_pt, page_h_pt), QPageSize.Unit.Point),
                    QPageLayout.Orientation.Portrait,
                    QMarginsF(0.0, 0.0, 0.0, 0.0),
                    QPageLayout.Unit.Point,
                )
            )
            painter = QPainter(writer)
            try:
                dev_w = max(1, writer.width())
                dev_h = max(1, writer.height())
                if dev_w != w or dev_h != h:
                    painter.scale(dev_w / float(w), dev_h / float(h))
                self._matte_canvas.render_export_scene(
                    painter,
                    w,
                    h,
                    scale=scale,
                    background=effective_bg,
                    include_axes=include_axes,
                    include_overlay=include_overlay,
                    include_cell=include_cell,
                )
            finally:
                painter.end()
            if not dest.is_file() or dest.stat().st_size == 0:
                raise OSError(f"Failed to write PDF file: {dest}")
            return dest

        img = self.render_export_image(
            w,
            h,
            scale=scale,
            background=effective_bg,
            include_axes=include_axes,
            include_overlay=include_overlay,
            include_cell=include_cell,
        )
        qt_fmt = {"png": "PNG", "jpg": "JPEG", "bmp": "BMP"}[fmt_norm]
        quality = int(jpg_quality) if fmt_norm == "jpg" else -1
        if not img.save(str(dest), qt_fmt, quality):
            raise OSError(f"Failed to write {qt_fmt} image: {dest}")
        return dest

    def closeEvent(self, event) -> None:
        super().closeEvent(event)
