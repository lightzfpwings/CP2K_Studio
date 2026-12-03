"""MOLDEN orbital & Gaussian/CP2K CUBE volumetric controller mixin for StructureViewportWidget."""

from __future__ import annotations

from typing import Optional

from cp2k_studio.core.i18n import tr
from cp2k_studio.core.volumetric import (
    CubeDataset,
    IsosurfaceMesh,
    MoldenDataset,
    evaluate_molden_orbital,
    extract_isosurface_mesh,
)


class _ViewportVolumetricMixin:
    """Manages loading, evaluating, and updating MOLDEN orbitals and CUBE isosurfaces."""

    def has_volumetric(self) -> bool:
        return (
            self._active_volume is not None
            or self._molden_dataset is not None
            or self._cube_dataset is not None
        )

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
                label = (
                    f"MO #{dataset.mo_ids[idx]}"
                    if idx < len(dataset.mo_ids)
                    else (grid.label or f"Field #{idx + 1}")
                )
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

    def set_isosurface_mesh(self, mesh: Optional[IsosurfaceMesh]) -> None:
        """Attach an already-extracted `IsosurfaceMesh` directly to the active 3D canvas."""
        self._active_isosurface = mesh
        self._apply_isosurface_to_canvases(mesh)

    def _apply_isosurface_to_canvases(self, mesh: Optional[IsosurfaceMesh]) -> None:
        self._raster_canvas.set_isosurface(mesh)
        if self._gl_canvas is not None:
            self._gl_canvas.set_isosurface(mesh)
