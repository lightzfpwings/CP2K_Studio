"""Flagship Matte Ceramic 3D Molecular & Crystal Structure Viewport widget."""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Sequence, Tuple

import numpy as np
from PySide6.QtCore import Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QWidget

from cp2k_studio.core.structure import (
    StructureData,
    build_display_scene,
    compute_periodic_bonds,
    should_auto_complete_bonds,
)
from cp2k_studio.widgets.themes import ThemeName

from .canvas_widgets import _MatteOpenGLCanvas
from .gpu_backend import GPUInfo, RenderMode, is_headless_platform, software_gpu_info
from .image_export import export_canvas_to_file, render_canvas_to_qimage
from .matte_canvas import _Matte3DRendererMixin
from .viewport_ui import _ViewportUIMixin
from .volumetric_ctrl import _ViewportVolumetricMixin


class StructureViewportWidget(_ViewportUIMixin, _ViewportVolumetricMixin, QWidget):
    """Hero 3D Structure Workspace with universal GPU OpenGL / CPU Raster rendering."""

    atoms_selected = Signal(list)
    fix_selected_requested = Signal(list)
    unfix_selected_requested = Signal(list)
    molecule_transformed = Signal(object, str)
    render_backend_changed = Signal(object)
    export_image_requested = Signal()

    def set_display_model(self, model_key: str) -> None:
        """Set the 3D display representation ('ball_stick', 'space_filling', 'stick', 'wireframe')."""
        self._set_model(model_key)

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

    def set_font_scale(self, scale: float, *, prefer_cjk: bool = False) -> None:
        """Update 3D HUD & label typography smoothly with vector antialiasing."""
        self._raster_canvas.set_font_scale(scale, prefer_cjk=prefer_cjk)
        if self._gl_canvas is not None:
            self._gl_canvas.set_font_scale(scale, prefer_cjk=prefer_cjk)

    def refresh_colors(self) -> None:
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
        step = self.rotate_angle_spin.value() if angle_deg is None else float(angle_deg)
        self._matte_canvas.rotate_camera(direction, step, animate=animate)

    def set_axis_view(self, axis: str, *, animate: bool = True) -> None:
        self._matte_canvas.set_axis_view(axis, animate=animate)

    def _set_axis_view(self, axis: str) -> None:
        self.set_axis_view(axis, animate=True)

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

    def _primary_positions(self) -> np.ndarray:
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
        canvas = self._matte_canvas
        return (max(1, int(canvas.width())), max(1, int(canvas.height())))

    def has_unit_cell(self) -> bool:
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
        return render_canvas_to_qimage(
            self._matte_canvas,
            output_width,
            output_height,
            scale=scale,
            background=background,
            include_axes=include_axes,
            include_overlay=include_overlay,
            include_cell=include_cell,
        )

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
        return export_canvas_to_file(
            self._matte_canvas,
            file_path,
            title=self.lbl_title.text() or "CP2K Studio Structure",
            fmt=fmt,
            output_width=output_width,
            output_height=output_height,
            scale=scale,
            background=background,
            include_axes=include_axes,
            include_overlay=include_overlay,
            include_cell=include_cell,
            jpg_quality=jpg_quality,
        )

    def closeEvent(self, event) -> None:
        super().closeEvent(event)
