"""Publication-grade 3D Structure Image Export dialog (PNG / JPG / BMP / PDF)."""

from __future__ import annotations

from typing import Optional

from PySide6.QtGui import QImage
from PySide6.QtWidgets import QDialog

from cp2k_studio.core.i18n import tr
from .export_image_preview import (
    _ASPECT_PRESETS,
    _FORMAT_ITEMS,
    ExportGeometry,
    ImageExportOptions,
    _ExportPreviewWidget,
    compute_export_geometry,
)
from .export_image_ui import _ExportImageUIMixin


class ExportImageDialog(_ExportImageUIMixin, QDialog):
    """Modal dialog configuring format, scale, aspect ratio / resolution, and overlays."""

    def __init__(
        self,
        viewport,
        *,
        initial_options: Optional[ImageExportOptions] = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._viewport = viewport
        self._base_w, self._base_h = viewport.canvas_size()
        self._opts = ImageExportOptions() if initial_options is None else ImageExportOptions(**vars(initial_options))
        self._syncing = False
        self._last_scale = max(0.5, float(self._opts.scale))
        self._aspect_custom_res_active = False
        self._aspect_anchor = "width"  # "width" | "height"
        self._last_opaque_bg = (
            self._opts.background if self._opts.background in ("white", "theme") else "white"
        )

        self.setWindowTitle(tr("export_img.title"))
        self.setMinimumSize(840, 460)
        self._build_ui()
        self._apply_initial_options()
        self._refresh_all()

    def _apply_initial_options(self) -> None:
        self._syncing = True
        try:
            idx_fmt = self.cb_format.findData(self._opts.fmt)
            self.cb_format.setCurrentIndex(max(0, idx_fmt))
            self.sp_scale.setValue(max(0.5, min(8.0, float(self._opts.scale))))
            self._last_scale = self.sp_scale.value()

            idx_mode = self.cb_size_mode.findData(self._opts.size_mode)
            self.cb_size_mode.setCurrentIndex(max(0, idx_mode))

            self.sp_aspect_w.setValue(max(0.1, float(self._opts.aspect_w)))
            self.sp_aspect_h.setValue(max(0.1, float(self._opts.aspect_h)))
            self._sync_aspect_preset_from_spins()

            base_w = max(64, round(self._base_w * self.sp_scale.value()))
            base_h = max(64, round(self._base_h * self.sp_scale.value()))
            if self._opts.size_mode in ("resolution", "aspect") and self._opts.output_width >= 64 and self._opts.output_height >= 64:
                self.sp_width.setValue(int(self._opts.output_width))
                self.sp_height.setValue(int(self._opts.output_height))
                if self._opts.size_mode == "aspect":
                    default_g = compute_export_geometry(
                        self._base_w,
                        self._base_h,
                        scale=self.sp_scale.value(),
                        size_mode="aspect",
                        aspect_w=self.sp_aspect_w.value(),
                        aspect_h=self.sp_aspect_h.value(),
                    )
                    self._aspect_custom_res_active = (
                        abs(self._opts.output_width - default_g.output_width) > 1
                        or abs(self._opts.output_height - default_g.output_height) > 1
                    )
            else:
                self.sp_width.setValue(base_w)
                self.sp_height.setValue(base_h)

            idx_bg = self.cb_background.findData(self._opts.background)
            self.cb_background.setCurrentIndex(max(0, idx_bg))
            self.chk_transparent.setChecked(self._opts.background == "transparent")
            has_cell = bool(self._viewport.has_unit_cell())
            self.chk_cell.setEnabled(has_cell)
            if not has_cell:
                self.chk_cell.setChecked(False)
            elif self._opts.include_cell is not None:
                self.chk_cell.setChecked(bool(self._opts.include_cell))
            else:
                self.chk_cell.setChecked(bool(self._viewport.cell_check.isChecked()))
            self.chk_axes.setChecked(bool(self._opts.include_axes))
            self.chk_overlay.setChecked(bool(self._opts.include_overlay))
            self._sync_transparent_availability()
        finally:
            self._syncing = False

    def _supports_transparent(self) -> bool:
        return str(self.cb_format.currentData() or "png") in ("png", "pdf")

    def _sync_transparent_availability(self) -> None:
        allow = self._supports_transparent()
        trans_idx = self.cb_background.findData("transparent")
        if trans_idx >= 0:
            model = self.cb_background.model()
            item = model.item(trans_idx) if hasattr(model, "item") else None
            if item is not None:
                item.setEnabled(allow)
        self.chk_transparent.setEnabled(allow)
        if not allow:
            self.chk_transparent.setChecked(False)
            if self.cb_background.currentData() == "transparent":
                idx_back = self.cb_background.findData(self._last_opaque_bg)
                self.cb_background.setCurrentIndex(max(0, idx_back))
        else:
            self.chk_transparent.setChecked(self.cb_background.currentData() == "transparent")

    def _on_background_combo_changed(self, _idx: int) -> None:
        if self._syncing:
            return
        bg = str(self.cb_background.currentData() or "white")
        if bg in ("white", "theme"):
            self._last_opaque_bg = bg
        self._syncing = True
        try:
            self.chk_transparent.setChecked(bg == "transparent" and self._supports_transparent())
        finally:
            self._syncing = False
        self._refresh_all()

    def _on_transparent_toggled(self, checked: bool) -> None:
        if self._syncing:
            return
        self._syncing = True
        try:
            if checked and self._supports_transparent():
                idx = self.cb_background.findData("transparent")
                if idx >= 0:
                    self.cb_background.setCurrentIndex(idx)
            else:
                idx = self.cb_background.findData(self._last_opaque_bg)
                self.cb_background.setCurrentIndex(max(0, idx))
        finally:
            self._syncing = False
        self._refresh_all()

    def _sync_aspect_preset_from_spins(self) -> None:
        aw = round(self.sp_aspect_w.value(), 2)
        ah = round(self.sp_aspect_h.value(), 2)
        matched = self.cb_aspect.count() - 1
        for i in range(self.cb_aspect.count()):
            pair = self.cb_aspect.itemData(i)
            if pair is not None and abs(pair[0] - aw) < 1e-3 and abs(pair[1] - ah) < 1e-3:
                matched = i
                break
        self.cb_aspect.setCurrentIndex(matched)

    def _apply_aspect_ratio_to_resolution(self) -> None:
        """Keep the anchored dimension and recompute the companion dimension by aspect ratio."""
        aw = max(0.05, float(self.sp_aspect_w.value()))
        ah = max(0.05, float(self.sp_aspect_h.value()))
        self._syncing = True
        try:
            if self._aspect_anchor == "height":
                h = self.sp_height.value()
                w = max(64, min(12000, round(h * aw / ah)))
                self.sp_width.setValue(w)
            else:
                w = self.sp_width.value()
                h = max(64, min(12000, round(w * ah / aw)))
                self.sp_height.setValue(h)
        finally:
            self._syncing = False

    def _on_format_changed(self, _idx: int) -> None:
        if self._syncing:
            return
        self._syncing = True
        try:
            self._sync_transparent_availability()
        finally:
            self._syncing = False
        self._refresh_all()

    def _on_scale_changed(self, new_val: float) -> None:
        if self._syncing:
            return
        ratio = new_val / max(0.25, self._last_scale)
        self._last_scale = new_val
        mode = str(self.cb_size_mode.currentData() or "viewport")
        if mode == "resolution":
            self._syncing = True
            try:
                self.sp_width.setValue(max(64, min(12000, round(self.sp_width.value() * ratio))))
                self.sp_height.setValue(max(64, min(12000, round(self.sp_height.value() * ratio))))
            finally:
                self._syncing = False
        elif mode == "aspect" and self._aspect_custom_res_active:
            self._syncing = True
            try:
                if self._aspect_anchor == "height":
                    self.sp_height.setValue(max(64, min(12000, round(self.sp_height.value() * ratio))))
                else:
                    self.sp_width.setValue(max(64, min(12000, round(self.sp_width.value() * ratio))))
            finally:
                self._syncing = False
            self._apply_aspect_ratio_to_resolution()
        self._refresh_all()

    def _on_size_mode_changed(self, _idx: int) -> None:
        if self._syncing:
            return
        if self.cb_size_mode.currentData() == "aspect":
            self._aspect_custom_res_active = False
        self._refresh_all()

    def _on_aspect_preset_changed(self, _idx: int) -> None:
        if self._syncing:
            return
        pair = self.cb_aspect.currentData()
        if pair is not None:
            self._syncing = True
            try:
                self.sp_aspect_w.setValue(float(pair[0]))
                self.sp_aspect_h.setValue(float(pair[1]))
            finally:
                self._syncing = False
        if self.cb_size_mode.currentData() == "aspect" and self._aspect_custom_res_active:
            self._apply_aspect_ratio_to_resolution()
        self._refresh_all()

    def _on_aspect_spin_changed(self, _val: float) -> None:
        if self._syncing:
            return
        self._syncing = True
        try:
            self._sync_aspect_preset_from_spins()
        finally:
            self._syncing = False
        if self.cb_size_mode.currentData() == "aspect" and self._aspect_custom_res_active:
            self._apply_aspect_ratio_to_resolution()
        self._refresh_all()

    def _on_width_changed(self, new_w: int) -> None:
        if self._syncing:
            return
        if self.cb_size_mode.currentData() == "aspect":
            self._aspect_custom_res_active = True
            self._aspect_anchor = "width"
            aw = max(0.05, float(self.sp_aspect_w.value()))
            ah = max(0.05, float(self.sp_aspect_h.value()))
            self._syncing = True
            try:
                self.sp_height.setValue(max(64, min(12000, round(new_w * ah / aw))))
            finally:
                self._syncing = False
        self._refresh_all()

    def _on_height_changed(self, new_h: int) -> None:
        if self._syncing:
            return
        if self.cb_size_mode.currentData() == "aspect":
            self._aspect_custom_res_active = True
            self._aspect_anchor = "height"
            aw = max(0.05, float(self.sp_aspect_w.value()))
            ah = max(0.05, float(self.sp_aspect_h.value()))
            self._syncing = True
            try:
                self.sp_width.setValue(max(64, min(12000, round(new_h * aw / ah))))
            finally:
                self._syncing = False
        self._refresh_all()

    def _reset_resolution_to_base(self) -> None:
        sc = self.sp_scale.value()
        mode = str(self.cb_size_mode.currentData() or "viewport")
        self._aspect_custom_res_active = False
        if mode == "aspect":
            geom = compute_export_geometry(
                self._base_w,
                self._base_h,
                scale=sc,
                size_mode="aspect",
                aspect_w=self.sp_aspect_w.value(),
                aspect_h=self.sp_aspect_h.value(),
            )
            w, h = geom.output_width, geom.output_height
        else:
            w, h = round(self._base_w * sc), round(self._base_h * sc)
        self._syncing = True
        try:
            self.sp_width.setValue(max(64, min(12000, w)))
            self.sp_height.setValue(max(64, min(12000, h)))
        finally:
            self._syncing = False
        self._refresh_all()

    def current_geometry(self) -> ExportGeometry:
        mode = str(self.cb_size_mode.currentData() or "viewport")
        use_custom_res = (mode == "resolution") or (mode == "aspect" and self._aspect_custom_res_active)
        return compute_export_geometry(
            self._base_w,
            self._base_h,
            scale=self.sp_scale.value(),
            size_mode=mode,
            aspect_w=self.sp_aspect_w.value(),
            aspect_h=self.sp_aspect_h.value(),
            custom_width=self.sp_width.value() if use_custom_res else None,
            custom_height=self.sp_height.value() if use_custom_res else None,
        )

    def selected_options(self) -> ImageExportOptions:
        geom = self.current_geometry()
        fmt = str(self.cb_format.currentData() or "png")
        bg = str(self.cb_background.currentData() or "white")
        if fmt not in ("png", "pdf") and bg == "transparent":
            bg = "white"
        return ImageExportOptions(
            fmt=fmt,
            scale=float(self.sp_scale.value()),
            size_mode=str(self.cb_size_mode.currentData() or "viewport"),
            aspect_w=float(self.sp_aspect_w.value()),
            aspect_h=float(self.sp_aspect_h.value()),
            output_width=geom.output_width,
            output_height=geom.output_height,
            background=bg,
            include_cell=self.chk_cell.isChecked(),
            include_axes=self.chk_axes.isChecked(),
            include_overlay=self.chk_overlay.isChecked(),
            jpg_quality=95,
        )

    def _refresh_all(self) -> None:
        mode = str(self.cb_size_mode.currentData() or "viewport")
        is_aspect = mode == "aspect"
        is_res = mode == "resolution"

        self.cb_aspect.setEnabled(is_aspect)
        self.sp_aspect_w.setEnabled(is_aspect)
        self.sp_aspect_h.setEnabled(is_aspect)
        self.sp_width.setEnabled(is_res or is_aspect)
        self.sp_height.setEnabled(is_res or is_aspect)
        self.btn_reset_res.setVisible(is_res or is_aspect)

        geom = self.current_geometry()
        if not is_res and not (is_aspect and self._aspect_custom_res_active):
            self._syncing = True
            try:
                self.sp_width.setValue(max(64, min(12000, geom.output_width)))
                self.sp_height.setValue(max(64, min(12000, geom.output_height)))
            finally:
                self._syncing = False

        # Render fast, crisp thumbnail preview proportional to target geometry
        max_side = 360.0
        thumb_ratio = min(max_side / max(1.0, float(geom.output_width)), max_side / max(1.0, float(geom.output_height)))
        pw = max(24, round(geom.output_width * thumb_ratio))
        ph = max(24, round(geom.output_height * thumb_ratio))
        thumb_scale = geom.render_scale * thumb_ratio
        bg = str(self.cb_background.currentData() or "white")
        if not self._supports_transparent() and bg == "transparent":
            bg = "white"

        preview_img = self._viewport.render_export_image(
            pw,
            ph,
            scale=thumb_scale,
            background=bg,
            include_cell=self.chk_cell.isChecked(),
            include_axes=self.chk_axes.isChecked(),
            include_overlay=self.chk_overlay.isChecked(),
        )
        self.preview_widget.set_preview(preview_img, geom, transparent=(bg == "transparent"))
        self.lbl_summary.setText(
            tr(
                "export_img.summary_fmt",
                w=geom.output_width,
                h=geom.output_height,
                scale=geom.render_scale,
                mx=round(geom.margin_x),
                my=round(geom.margin_y),
            )
        )
