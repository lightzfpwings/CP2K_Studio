"""UI form builder mixin for ExportImageDialog."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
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
from .export_image_preview import _ASPECT_PRESETS, _FORMAT_ITEMS, _ExportPreviewWidget


class _ExportImageUIMixin:
    """Constructs the framing preview + parameter form layout for ExportImageDialog."""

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
