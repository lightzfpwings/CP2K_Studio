"""Publication-grade 3D Structure Image Export dialog (PNG / JPG / BMP / PDF).

Supports:
- Export formats: PNG, JPG, BMP, and true vector PDF.
- Resolution multiplier (`Scale`): higher scale directly increases output pixel resolution.
- Custom aspect ratio & custom resolution modes: extra width/height expands strictly as
  symmetric white margins around the structure without altering or distorting molecular scale.
- Live framing & white-margin preview before saving.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from cp2k_studio.core.i18n import tr


@dataclass(frozen=True)
class ExportGeometry:
    """Computed output dimensions and symmetric white-margin layout."""

    base_width: int
    base_height: int
    output_width: int
    output_height: int
    render_scale: float
    content_width: float
    content_height: float
    margin_x: float
    margin_y: float


@dataclass
class ImageExportOptions:
    """User-selected export parameters for structure image rendering."""

    fmt: str = "png"  # "png" | "jpg" | "bmp" | "pdf"
    scale: float = 2.0
    size_mode: str = "viewport"  # "viewport" | "aspect" | "resolution"
    aspect_w: float = 4.0
    aspect_h: float = 3.0
    output_width: int = 1440
    output_height: int = 1080
    background: str = "white"  # "white" | "theme" | "transparent"
    include_cell: Optional[bool] = None
    include_axes: bool = False
    include_overlay: bool = False
    jpg_quality: int = 95


_ASPECT_PRESETS: List[Tuple[str, Optional[Tuple[float, float]]]] = [
    ("1 : 1", (1.0, 1.0)),
    ("4 : 3", (4.0, 3.0)),
    ("3 : 2", (3.0, 2.0)),
    ("16 : 9", (16.0, 9.0)),
    ("16 : 10", (16.0, 10.0)),
    ("2 : 1", (2.0, 1.0)),
    ("3 : 4", (3.0, 4.0)),
    ("9 : 16", (9.0, 16.0)),
    ("custom", None),
]

_FORMAT_ITEMS: List[Tuple[str, str]] = [
    ("PNG (.png)", "png"),
    ("JPEG (.jpg)", "jpg"),
    ("BMP (.bmp)", "bmp"),
    ("PDF (.pdf)", "pdf"),
]


def compute_export_geometry(
    base_width: int,
    base_height: int,
    *,
    scale: float = 2.0,
    size_mode: str = "viewport",
    aspect_w: float = 4.0,
    aspect_h: float = 3.0,
    custom_width: Optional[int] = None,
    custom_height: Optional[int] = None,
) -> ExportGeometry:
    """Compute final export pixel dimensions and white-margin padding.

    Guarantee:
    - In ``viewport`` mode: ``out = round(base * scale)``, ``render_scale = scale``.
    - In ``aspect`` mode: keeps the entire base viewport intact (``render_scale = scale``)
      and expands whichever axis is needed to match ``aspect_w : aspect_h`` as white margins.
    - In ``resolution`` mode: ``render_scale = min(scale, out_w / base_w, out_h / base_h)``,
      so any extra width/height beyond ``base * scale`` becomes pure symmetric white margins
      without resizing or distorting the molecular structure.
    """
    bw = max(1, int(base_width))
    bh = max(1, int(base_height))
    sc = max(0.25, float(scale))

    if size_mode == "aspect":
        if custom_width is not None and custom_height is not None:
            out_w = max(1, int(custom_width))
            out_h = max(1, int(custom_height))
            render_s = min(sc, out_w / bw, out_h / bh)
        else:
            target_ratio = max(0.05, float(aspect_w)) / max(0.05, float(aspect_h))
            base_ratio = bw / bh
            if target_ratio >= base_ratio:
                logical_h = float(bh)
                logical_w = logical_h * target_ratio
            else:
                logical_w = float(bw)
                logical_h = logical_w / target_ratio
            out_w = max(1, round(logical_w * sc))
            out_h = max(1, round(logical_h * sc))
            render_s = sc
    elif size_mode == "resolution":
        out_w = max(1, int(custom_width if custom_width is not None else round(bw * sc)))
        out_h = max(1, int(custom_height if custom_height is not None else round(bh * sc)))
        render_s = min(sc, out_w / bw, out_h / bh)
    else:
        out_w = max(1, round(bw * sc))
        out_h = max(1, round(bh * sc))
        render_s = sc

    content_w = bw * render_s
    content_h = bh * render_s
    margin_x = max(0.0, (out_w - content_w) * 0.5)
    margin_y = max(0.0, (out_h - content_h) * 0.5)
    return ExportGeometry(
        base_width=bw,
        base_height=bh,
        output_width=out_w,
        output_height=out_h,
        render_scale=render_s,
        content_width=content_w,
        content_height=content_h,
        margin_x=margin_x,
        margin_y=margin_y,
    )


class _ExportPreviewWidget(QFrame):
    """Live thumbnail preview displaying the structure sheet and white-margin expansion."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumSize(320, 270)
        self._pixmap: Optional[QPixmap] = None
        self._geom: Optional[ExportGeometry] = None
        self._transparent = False

    def set_preview(
        self,
        image: QImage,
        geom: ExportGeometry,
        *,
        transparent: bool = False,
    ) -> None:
        self._pixmap = QPixmap.fromImage(image)
        self._geom = geom
        self._transparent = transparent
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        painter.fillRect(rect, QColor("#E9E5DD"))
        painter.setPen(QPen(QColor("#D6D0C6"), 1.0))
        painter.drawRoundedRect(rect, 6.0, 6.0)

        if self._pixmap is None or self._pixmap.isNull() or self._geom is None:
            return

        pad = 16.0
        avail_w = max(16.0, rect.width() - 2.0 * pad)
        avail_h = max(16.0, rect.height() - 2.0 * pad)
        pw = float(self._pixmap.width())
        ph = float(self._pixmap.height())
        fit = min(avail_w / max(1.0, pw), avail_h / max(1.0, ph))
        dw = pw * fit
        dh = ph * fit
        dx = rect.center().x() - dw * 0.5
        dy = rect.center().y() - dh * 0.5
        sheet = QRectF(dx, dy, dw, dh)

        # Subtle checkerboard behind transparent PNG previews
        if self._transparent:
            tile = 8
            painter.save()
            painter.setClipRect(sheet)
            c1, c2 = QColor("#FFFFFF"), QColor("#E2E4E6")
            x0, y0 = int(sheet.left()), int(sheet.top())
            x1, y1 = int(sheet.right()) + tile, int(sheet.bottom()) + tile
            for row, yy in enumerate(range(y0, y1, tile)):
                for col, xx in enumerate(range(x0, x1, tile)):
                    painter.fillRect(xx, yy, tile, tile, c1 if (row + col) % 2 == 0 else c2)
            painter.restore()

        painter.drawPixmap(sheet, self._pixmap, QRectF(0.0, 0.0, pw, ph))

        # Faint inner dashed guide showing where extra white margin was added (preview only)
        if self._geom.margin_x >= 1.0 or self._geom.margin_y >= 1.0:
            sx = dw / max(1.0, float(self._geom.output_width))
            sy = dh / max(1.0, float(self._geom.output_height))
            inner = QRectF(
                dx + self._geom.margin_x * sx,
                dy + self._geom.margin_y * sy,
                self._geom.content_width * sx,
                self._geom.content_height * sy,
            )
            guide_pen = QPen(QColor(30, 91, 88, 90), 1.0, Qt.PenStyle.DashLine)
            painter.setPen(guide_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(inner)

        # Crisp outer frame of the exported image
        painter.setPen(QPen(QColor("#BDB6AA"), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(sheet)


class ExportImageDialog(QDialog):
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

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

        body = QHBoxLayout()
        body.setSpacing(16)

        # Left column: Live framing & white-margin preview
        left_col = QVBoxLayout()
        left_col.setSpacing(6)
        self.lbl_preview_title = QLabel(tr("export_img.preview_title"), self)
        self.lbl_preview_title.setObjectName("sectionTitle")
        self.preview_widget = _ExportPreviewWidget(self)
        self.lbl_summary = QLabel("", self)
        self.lbl_summary.setObjectName("muted")
        self.lbl_summary.setWordWrap(True)
        left_col.addWidget(self.lbl_preview_title)
        left_col.addWidget(self.preview_widget, 1)
        left_col.addWidget(self.lbl_summary)
        body.addLayout(left_col, 5)

        # Right column: Structured export settings form
        right_col = QVBoxLayout()
        right_col.setSpacing(10)

        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(9)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)

        # 1. Format
        self.cb_format = QComboBox(self)
        for label, code in _FORMAT_ITEMS:
            self.cb_format.addItem(label, code)
        self.cb_format.currentIndexChanged.connect(self._on_format_changed)
        form.addRow(tr("export_img.lbl.format"), self.cb_format)

        # 2. Scale (spinbox + quick preset pills)
        scale_row = QHBoxLayout()
        scale_row.setContentsMargins(0, 0, 0, 0)
        scale_row.setSpacing(6)
        self.sp_scale = QDoubleSpinBox(self)
        self.sp_scale.setProperty("numeric", True)
        self.sp_scale.setRange(0.5, 8.0)
        self.sp_scale.setDecimals(2)
        self.sp_scale.setSingleStep(0.5)
        self.sp_scale.setSuffix("×")
        self.sp_scale.setToolTip(tr("export_img.tip.scale"))
        self.sp_scale.lineEdit().setTextMargins(9, 0, 0, 0)
        self.sp_scale.valueChanged.connect(self._on_scale_changed)
        scale_row.addWidget(self.sp_scale, 1)

        self._scale_buttons: List[Tuple[float, QPushButton]] = []
        for sv in (1.0, 2.0, 3.0, 4.0):
            btn = QPushButton(f"{int(sv)}×", self)
            btn.setFixedWidth(40)
            btn.setStyleSheet("padding: 4px 4px;")
            btn.setToolTip(tr("export_img.tip.scale"))
            btn.clicked.connect(lambda _chk=False, v=sv: self.sp_scale.setValue(v))
            scale_row.addWidget(btn)
            self._scale_buttons.append((sv, btn))
        form.addRow(tr("export_img.lbl.scale"), scale_row)

        # 3. Size Mode
        self.cb_size_mode = QComboBox(self)
        self.cb_size_mode.addItem(tr("export_img.mode.viewport"), "viewport")
        self.cb_size_mode.addItem(tr("export_img.mode.aspect"), "aspect")
        self.cb_size_mode.addItem(tr("export_img.mode.resolution"), "resolution")
        self.cb_size_mode.currentIndexChanged.connect(self._on_size_mode_changed)
        form.addRow(tr("export_img.lbl.size_mode"), self.cb_size_mode)

        # 4. Aspect Ratio row
        aspect_widget = QWidget(self)
        aspect_row = QHBoxLayout(aspect_widget)
        aspect_row.setContentsMargins(0, 0, 0, 0)
        aspect_row.setSpacing(6)
        self.cb_aspect = QComboBox(aspect_widget)
        self.cb_aspect.setMinimumWidth(96)
        for label, pair in _ASPECT_PRESETS:
            display = tr("export_img.aspect.custom") if pair is None else label
            self.cb_aspect.addItem(display, pair)
        self.cb_aspect.currentIndexChanged.connect(self._on_aspect_preset_changed)

        self.sp_aspect_w = QDoubleSpinBox(aspect_widget)
        self.sp_aspect_w.setProperty("numeric", True)
        self.sp_aspect_w.setRange(0.1, 100.0)
        self.sp_aspect_w.setDecimals(1)
        self.sp_aspect_w.setValue(4.0)
        self.sp_aspect_w.lineEdit().setTextMargins(9, 0, 0, 0)
        self.sp_aspect_w.valueChanged.connect(self._on_aspect_spin_changed)

        lbl_colon = QLabel(":", aspect_widget)
        lbl_colon.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.sp_aspect_h = QDoubleSpinBox(aspect_widget)
        self.sp_aspect_h.setProperty("numeric", True)
        self.sp_aspect_h.setRange(0.1, 100.0)
        self.sp_aspect_h.setDecimals(1)
        self.sp_aspect_h.setValue(3.0)
        self.sp_aspect_h.lineEdit().setTextMargins(9, 0, 0, 0)
        self.sp_aspect_h.valueChanged.connect(self._on_aspect_spin_changed)

        aspect_row.addWidget(self.cb_aspect, 2)
        aspect_row.addWidget(self.sp_aspect_w, 1)
        aspect_row.addWidget(lbl_colon)
        aspect_row.addWidget(self.sp_aspect_h, 1)
        self._aspect_row_widget = aspect_widget
        form.addRow(tr("export_img.lbl.aspect"), aspect_widget)

        # 5. Resolution (px) row
        res_widget = QWidget(self)
        res_row = QHBoxLayout(res_widget)
        res_row.setContentsMargins(0, 0, 0, 0)
        res_row.setSpacing(6)
        self.sp_width = QSpinBox(res_widget)
        self.sp_width.setProperty("numeric", True)
        self.sp_width.setRange(64, 12000)
        self.sp_width.setSingleStep(50)
        self.sp_width.lineEdit().setTextMargins(9, 0, 0, 0)
        self.sp_width.valueChanged.connect(self._on_width_changed)

        lbl_times = QLabel("×", res_widget)
        lbl_times.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.sp_height = QSpinBox(res_widget)
        self.sp_height.setProperty("numeric", True)
        self.sp_height.setRange(64, 12000)
        self.sp_height.setSingleStep(50)
        self.sp_height.lineEdit().setTextMargins(9, 0, 0, 0)
        self.sp_height.valueChanged.connect(self._on_height_changed)

        self.btn_reset_res = QPushButton(tr("export_img.btn.reset_res"), res_widget)
        self.btn_reset_res.clicked.connect(self._reset_resolution_to_base)

        res_row.addWidget(self.sp_width, 1)
        res_row.addWidget(lbl_times)
        res_row.addWidget(self.sp_height, 1)
        res_row.addWidget(self.btn_reset_res)
        form.addRow(tr("export_img.lbl.resolution"), res_widget)

        # 6. Background
        self.cb_background = QComboBox(self)
        self.cb_background.addItem(tr("export_img.bg.white"), "white")
        self.cb_background.addItem(tr("export_img.bg.theme"), "theme")
        self.cb_background.addItem(tr("export_img.bg.transparent"), "transparent")
        self.cb_background.currentIndexChanged.connect(self._on_background_combo_changed)
        form.addRow(tr("export_img.lbl.background"), self.cb_background)

        # 7. Export options (clean aligned 2×2 grid; export-only toggles without changing live 3D view)
        options_grid_host = QWidget(self)
        options_grid = QGridLayout(options_grid_host)
        options_grid.setContentsMargins(0, 3, 0, 2)
        options_grid.setHorizontalSpacing(18)
        options_grid.setVerticalSpacing(8)
        options_grid.setColumnStretch(0, 1)
        options_grid.setColumnStretch(1, 1)

        self.chk_transparent = QCheckBox(tr("export_img.chk.transparent"), options_grid_host)
        self.chk_transparent.setToolTip(tr("export_img.tip.transparent"))
        self.chk_transparent.toggled.connect(self._on_transparent_toggled)

        self.chk_cell = QCheckBox(tr("export_img.chk.cell"), options_grid_host)
        self.chk_cell.setToolTip(tr("export_img.tip.cell"))
        self.chk_cell.toggled.connect(lambda _: self._refresh_all())

        self.chk_overlay = QCheckBox(tr("export_img.chk.overlay"), options_grid_host)
        self.chk_overlay.toggled.connect(lambda _: self._refresh_all())

        self.chk_axes = QCheckBox(tr("export_img.chk.axes"), options_grid_host)
        self.chk_axes.toggled.connect(lambda _: self._refresh_all())

        options_grid.addWidget(self.chk_transparent, 0, 0)
        options_grid.addWidget(self.chk_cell, 0, 1)
        options_grid.addWidget(self.chk_overlay, 1, 0)
        options_grid.addWidget(self.chk_axes, 1, 1)
        form.addRow(tr("export_img.lbl.overlays"), options_grid_host)

        right_col.addLayout(form)

        self.lbl_margin_note = QLabel(tr("export_img.margin_note"), self)
        self.lbl_margin_note.setObjectName("muted")
        self.lbl_margin_note.setWordWrap(True)
        right_col.addWidget(self.lbl_margin_note)
        right_col.addStretch(1)
        body.addLayout(right_col, 6)

        root.addLayout(body, 1)

        # Footer action bar
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.btn_cancel = QPushButton(tr("export_img.btn.cancel"), self)
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_export = QPushButton(tr("export_img.btn.export"), self)
        self.btn_export.setProperty("accent", True)
        self.btn_export.setDefault(True)
        self.btn_export.clicked.connect(self.accept)
        btn_row.addWidget(self.btn_cancel)
        btn_row.addWidget(self.btn_export)
        root.addLayout(btn_row)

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
