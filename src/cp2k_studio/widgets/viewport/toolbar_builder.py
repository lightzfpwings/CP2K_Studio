"""Toolbar, orbital/isosurface control bar, and camera/footer builders for StructureViewportWidget."""

from __future__ import annotations

from typing import List, Tuple

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from cp2k_studio.widgets.motion import apply_subtle_shadow


class _ViewportToolbarsMixin:
    """Constructs the viewport display pill, volumetric strip, camera controls, and footer."""

    def _build_display_pill_row(self) -> QHBoxLayout:
        pill_row = QHBoxLayout()
        pill_row.setContentsMargins(0, 0, 0, 0)
        pill = QFrame(self)
        pill.setObjectName("floatingPill")
        apply_subtle_shadow(pill, blur=14.0, y_offset=3.0, alpha=16)
        pill_layout = QHBoxLayout(pill)
        pill_layout.setContentsMargins(6, 4, 8, 4)
        pill_layout.setSpacing(4)

        self._model_group = QButtonGroup(self)
        self._model_group.setExclusive(True)
        self._model_buttons: List[Tuple[str, QPushButton]] = []
        for tr_key, key in (
            ("viewport.pill.ball_stick", "ball-and-stick"),
            ("viewport.pill.space_fill", "space-filling"),
            ("viewport.pill.stick", "stick"),
            ("viewport.pill.wireframe", "wireframe"),
        ):
            btn = QPushButton(pill)
            btn.setCheckable(True)
            btn.setProperty("pill", True)
            if key == "ball-and-stick":
                btn.setChecked(True)
            btn.clicked.connect(lambda _chk, k=key: self._set_model(k))
            self._model_group.addButton(btn)
            self._model_buttons.append((tr_key, btn))
            pill_layout.addWidget(btn)

        sep1 = QFrame(pill)
        sep1.setObjectName("pillSeparator")
        sep1.setFrameShape(QFrame.Shape.VLine)
        pill_layout.addWidget(sep1)

        self.cell_check = QCheckBox(pill)
        self.cell_check.setChecked(True)
        self.cell_check.toggled.connect(lambda _: self._rerender(reset_cam=False))
        self.labels_check = QCheckBox(pill)
        self.labels_check.setChecked(False)
        self.labels_check.toggled.connect(lambda _: self._rerender(reset_cam=False))
        self.whole_check = QCheckBox(pill)
        self.whole_check.setChecked(False)
        self.whole_check.clicked.connect(self._on_whole_bonds_user_clicked)
        self.whole_check.toggled.connect(self._on_whole_bonds_toggled)
        pill_layout.addWidget(self.cell_check)
        pill_layout.addWidget(self.labels_check)
        pill_layout.addWidget(self.whole_check)

        sep2 = QFrame(pill)
        sep2.setObjectName("pillSeparator")
        sep2.setFrameShape(QFrame.Shape.VLine)
        pill_layout.addWidget(sep2)

        self._lbl_sc = QLabel(pill)
        self._lbl_sc.setObjectName("muted")
        self.rep_x = self._make_repeat_spin("", pill)
        self.rep_y = self._make_repeat_spin("", pill)
        self.rep_z = self._make_repeat_spin("", pill)
        pill_layout.addWidget(self._lbl_sc)
        pill_layout.addWidget(self.rep_x)
        pill_layout.addWidget(self.rep_y)
        pill_layout.addWidget(self.rep_z)

        pill_row.addWidget(pill)
        pill_row.addStretch(1)
        return pill_row

    def _build_iso_bar(self) -> QFrame:
        self.iso_bar = QFrame(self)
        self.iso_bar.setObjectName("floatingPill")
        apply_subtle_shadow(self.iso_bar, blur=12.0, y_offset=2.0, alpha=14)
        iso_outer = QVBoxLayout(self.iso_bar)
        iso_outer.setContentsMargins(8, 4, 8, 4)
        iso_outer.setSpacing(4)

        iso_row1 = QHBoxLayout()
        iso_row1.setContentsMargins(0, 0, 0, 0)
        iso_row1.setSpacing(5)

        self._lbl_vol_badge = QLabel(self.iso_bar)
        self._lbl_vol_badge.setObjectName("muted")

        self.btn_mo_prev = QPushButton("◀", self.iso_bar)
        self.btn_mo_prev.setProperty("pill", True)
        self.btn_mo_prev.setFixedWidth(24)
        self.btn_mo_prev.clicked.connect(lambda: self._step_orbital(-1))

        self.mo_combo = QComboBox(self.iso_bar)
        self.mo_combo.setMinimumWidth(190)
        self.mo_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.mo_combo.currentIndexChanged.connect(self._on_mo_selection_changed)

        self.btn_mo_next = QPushButton("▶", self.iso_bar)
        self.btn_mo_next.setProperty("pill", True)
        self.btn_mo_next.setFixedWidth(24)
        self.btn_mo_next.clicked.connect(lambda: self._step_orbital(+1))

        self._lbl_vol_grid = QLabel(self.iso_bar)
        self._lbl_vol_grid.setObjectName("muted")
        self.vol_grid_combo = QComboBox(self.iso_bar)
        self.vol_grid_combo.setMinimumWidth(92)
        self.vol_grid_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        for pts in (44, 58, 76, 104):
            self.vol_grid_combo.addItem("", pts)
        self.vol_grid_combo.setCurrentIndex(1)
        self.vol_grid_combo.currentIndexChanged.connect(self._on_mo_selection_changed)

        self.btn_vol_clear = QPushButton("×", self.iso_bar)
        self.btn_vol_clear.setProperty("pill", True)
        self.btn_vol_clear.setFixedWidth(24)
        self.btn_vol_clear.clicked.connect(self.clear_volumetric)

        iso_row1.addWidget(self._lbl_vol_badge)
        iso_row1.addWidget(self.btn_mo_prev)
        iso_row1.addWidget(self.mo_combo, 1)
        iso_row1.addWidget(self.btn_mo_next)
        iso_row1.addWidget(self._lbl_vol_grid)
        iso_row1.addWidget(self.vol_grid_combo)
        iso_row1.addWidget(self.btn_vol_clear)
        iso_outer.addLayout(iso_row1)

        iso_row2 = QHBoxLayout()
        iso_row2.setContentsMargins(0, 0, 0, 0)
        iso_row2.setSpacing(6)

        self.chk_iso_show = QCheckBox(self.iso_bar)
        self.chk_iso_show.setChecked(True)
        self.chk_iso_show.toggled.connect(self._on_iso_visual_changed)

        self._lbl_iso_val = QLabel(self.iso_bar)
        self._lbl_iso_val.setObjectName("muted")
        self.iso_value_spin = QDoubleSpinBox(self.iso_bar)
        self.iso_value_spin.setRange(0.0001, 5.0)
        self.iso_value_spin.setDecimals(4)
        self.iso_value_spin.setSingleStep(0.01)
        self.iso_value_spin.setValue(0.05)
        self.iso_value_spin.setFixedWidth(96)
        self.iso_value_spin.valueChanged.connect(self._schedule_iso_rebuild)

        self.chk_iso_dual = QCheckBox(self.iso_bar)
        self.chk_iso_dual.setChecked(True)
        self.chk_iso_dual.toggled.connect(self._schedule_iso_rebuild)

        self._lbl_iso_style = QLabel(self.iso_bar)
        self._lbl_iso_style.setObjectName("muted")
        self.iso_style_combo = QComboBox(self.iso_bar)
        self.iso_style_combo.setMinimumWidth(116)
        self.iso_style_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        for st_val in ("translucent", "solid", "wireframe"):
            self.iso_style_combo.addItem("", st_val)
        self.iso_style_combo.currentIndexChanged.connect(self._on_iso_visual_changed)

        self._lbl_iso_opacity = QLabel(self.iso_bar)
        self._lbl_iso_opacity.setObjectName("muted")
        self.iso_opacity_spin = QSpinBox(self.iso_bar)
        self.iso_opacity_spin.setRange(10, 100)
        self.iso_opacity_spin.setSingleStep(10)
        self.iso_opacity_spin.setValue(60)
        self.iso_opacity_spin.setSuffix("%")
        self.iso_opacity_spin.setFixedWidth(64)
        self.iso_opacity_spin.valueChanged.connect(self._on_iso_visual_changed)

        iso_row2.addWidget(self.chk_iso_show)
        iso_row2.addWidget(self._lbl_iso_val)
        iso_row2.addWidget(self.iso_value_spin)
        iso_row2.addWidget(self.chk_iso_dual)
        iso_row2.addWidget(self._lbl_iso_style)
        iso_row2.addWidget(self.iso_style_combo)
        iso_row2.addWidget(self._lbl_iso_opacity)
        iso_row2.addWidget(self.iso_opacity_spin)
        iso_row2.addStretch(1)
        iso_outer.addLayout(iso_row2)

        self.iso_bar.setVisible(False)
        return self.iso_bar

    def _build_camera_row(self) -> QHBoxLayout:
        camera_row = QHBoxLayout()
        camera_row.setContentsMargins(0, 0, 0, 0)
        camera_row.setSpacing(8)

        rotate_pill = QFrame(self)
        rotate_pill.setObjectName("floatingPill")
        apply_subtle_shadow(rotate_pill, blur=12.0, y_offset=2.0, alpha=14)
        rot_layout = QHBoxLayout(rotate_pill)
        rot_layout.setContentsMargins(8, 3, 6, 3)
        rot_layout.setSpacing(3)

        self._lbl_rotate = QLabel(rotate_pill)
        self._lbl_rotate.setObjectName("muted")
        self.rotate_angle_spin = QDoubleSpinBox(rotate_pill)
        self.rotate_angle_spin.setRange(0.1, 360.0)
        self.rotate_angle_spin.setDecimals(1)
        self.rotate_angle_spin.setSingleStep(5.0)
        self.rotate_angle_spin.setValue(15.0)
        self.rotate_angle_spin.setSuffix("°")
        self.rotate_angle_spin.setFixedWidth(82)
        rot_layout.addWidget(self._lbl_rotate)
        rot_layout.addWidget(self.rotate_angle_spin)

        rot_sep = QFrame(rotate_pill)
        rot_sep.setObjectName("pillSeparator")
        rot_sep.setFrameShape(QFrame.Shape.VLine)
        rot_layout.addWidget(rot_sep)

        self.btn_rot_left = self._make_rotate_btn("left", rotate_pill)
        self.btn_rot_right = self._make_rotate_btn("right", rotate_pill)
        self.btn_rot_up = self._make_rotate_btn("up", rotate_pill)
        self.btn_rot_down = self._make_rotate_btn("down", rotate_pill)
        self.btn_rot_front = self._make_rotate_btn("front", rotate_pill)
        self.btn_rot_back = self._make_rotate_btn("back", rotate_pill)
        self._rotate_buttons: List[Tuple[str, str, QPushButton]] = [
            ("viewport.btn.rot_left", "viewport.tip.rot_left", self.btn_rot_left),
            ("viewport.btn.rot_right", "viewport.tip.rot_right", self.btn_rot_right),
            ("viewport.btn.rot_up", "viewport.tip.rot_up", self.btn_rot_up),
            ("viewport.btn.rot_down", "viewport.tip.rot_down", self.btn_rot_down),
            ("viewport.btn.rot_front", "viewport.tip.rot_front", self.btn_rot_front),
            ("viewport.btn.rot_back", "viewport.tip.rot_back", self.btn_rot_back),
        ]
        for _, _, rbtn in self._rotate_buttons:
            rot_layout.addWidget(rbtn)

        axis_pill = QFrame(self)
        axis_pill.setObjectName("floatingPill")
        apply_subtle_shadow(axis_pill, blur=12.0, y_offset=2.0, alpha=14)
        axis_layout = QHBoxLayout(axis_pill)
        axis_layout.setContentsMargins(6, 3, 6, 3)
        axis_layout.setSpacing(3)

        self.btn_x = self._make_axis_pill_btn("+X", lambda: self._set_axis_view("x"), axis_pill)
        self.btn_y = self._make_axis_pill_btn("+Y", lambda: self._set_axis_view("y"), axis_pill)
        self.btn_z = self._make_axis_pill_btn("+Z", lambda: self._set_axis_view("z"), axis_pill)
        axis_layout.addWidget(self.btn_x)
        axis_layout.addWidget(self.btn_y)
        axis_layout.addWidget(self.btn_z)

        pill_h = max(rotate_pill.sizeHint().height(), axis_pill.sizeHint().height())
        rotate_pill.setMinimumHeight(pill_h)
        axis_pill.setMinimumHeight(pill_h)

        camera_row.addWidget(rotate_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        camera_row.addWidget(axis_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        camera_row.addStretch(1)
        return camera_row

    def _build_footer_row(self) -> QHBoxLayout:
        footer = QHBoxLayout()
        footer.setContentsMargins(2, 0, 2, 0)
        footer.setSpacing(6)
        self.hud_measure_label = QLabel(self)
        self.hud_measure_label.setObjectName("muted")
        self.hud_measure_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

        self.btn_fix_sel = QPushButton(self)
        self.btn_fix_sel.setProperty("compact", True)
        self.btn_fix_sel.setEnabled(False)
        self.btn_fix_sel.clicked.connect(lambda: self.fix_selected_requested.emit(list(self._selected_atoms)))

        self.btn_unfix_sel = QPushButton(self)
        self.btn_unfix_sel.setProperty("compact", True)
        self.btn_unfix_sel.setEnabled(False)
        self.btn_unfix_sel.clicked.connect(lambda: self.unfix_selected_requested.emit(list(self._selected_atoms)))

        self.btn_clear_sel = self._make_mini_btn("", lambda: self.atoms_selected.emit([]))
        self.btn_clear_sel.setEnabled(False)

        footer.addWidget(self.hud_measure_label, 1)
        footer.addWidget(self.btn_fix_sel)
        footer.addWidget(self.btn_unfix_sel)
        footer.addWidget(self.btn_clear_sel)
        return footer

    def _make_repeat_spin(self, tip: str, parent: QWidget) -> QSpinBox:
        sb = QSpinBox(parent)
        sb.setRange(1, 3)
        sb.setValue(1)
        sb.setFixedWidth(36)
        sb.setToolTip(tip)
        sb.valueChanged.connect(lambda _: self._rerender(reset_cam=False))
        return sb

    def _make_mini_btn(self, text: str, slot) -> QPushButton:
        btn = QPushButton(text, self)
        btn.setProperty("compact", True)
        btn.clicked.connect(slot)
        return btn

    def _make_axis_pill_btn(self, text: str, slot, parent: QWidget) -> QPushButton:
        btn = QPushButton(text, parent)
        btn.setProperty("pill", True)
        btn.clicked.connect(slot)
        return btn

    def _make_rotate_btn(self, direction: str, parent: QWidget) -> QPushButton:
        btn = QPushButton(parent)
        btn.setProperty("pill", True)
        btn.setAutoRepeat(True)
        btn.setAutoRepeatDelay(350)
        btn.setAutoRepeatInterval(160)
        btn.clicked.connect(lambda _chk=False, d=direction: self.rotate_view(d))
        return btn
