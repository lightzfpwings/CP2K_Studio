"""Toolbar, volumetric control strip, HUD, and i18n UI mixin for StructureViewportWidget."""

from __future__ import annotations

from typing import List, Optional, Set, Tuple

import numpy as np
from PySide6.QtCore import Qt, QTimer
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
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from cp2k_studio.core.i18n import tr
from cp2k_studio.core.structure_bridge import (
    DisplayScene,
    StructureData,
    measure_angle,
    measure_dihedral,
    measure_distance,
)
from cp2k_studio.core.volumetric import CubeDataset, IsosurfaceMesh, MoldenDataset, VolumeGridData
from cp2k_studio.widgets.motion import FloatingToast, apply_subtle_shadow
from cp2k_studio.widgets.themes import ThemeName
from cp2k_studio.widgets.viewport.gpu_backend import (
    GPUInfo,
    RenderMode,
    is_headless_platform,
    software_gpu_info,
)
from .matte_canvas import _Matte3DCanvas, _MatteOpenGLCanvas


class _ViewportUIMixin:
    """Builds the 3D viewport toolbar, volumetric controls, HUD, and button helpers."""

    def __init__(self, parent=None, *, render_mode: RenderMode = "auto") -> None:
        super().__init__(parent)
        self.setObjectName("structureWorkspace")
        self._structure = StructureData()
        self._bonds: List[Tuple[int, int]] = []
        self._pbc_bonds: List[Tuple[int, int, Tuple[int, int, int]]] = []
        self._display_scene = DisplayScene()
        self._display_scene_key: Optional[Tuple] = None
        self._selected_atoms: List[int] = []
        self._theme: ThemeName = "light"
        self._render_mode: RenderMode = "auto"
        self._use_gl = False
        self._gpu_info: GPUInfo = software_gpu_info()
        self._gl_canvas: Optional[_MatteOpenGLCanvas] = None
        self._last_structure_sig: Optional[Tuple] = None
        self._last_topology_sig: Optional[Tuple] = None
        self._whole_user_override = False
        self._current_model_key = "ball-and-stick"

        # Active MOLDEN / CUBE volumetric state
        self._cube_dataset: Optional[CubeDataset] = None
        self._molden_dataset: Optional[MoldenDataset] = None
        self._active_volume: Optional[VolumeGridData] = None
        self._active_isosurface: Optional[IsosurfaceMesh] = None
        self._vol_updating = False
        self._iso_rebuild_timer = QTimer(self)
        self._iso_rebuild_timer.setSingleShot(True)
        self._iso_rebuild_timer.setInterval(90)
        self._iso_rebuild_timer.timeout.connect(self._rebuild_active_isosurface)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 10)
        layout.setSpacing(8)

        # 1. Clean Swiss Editorial Header (Row 1: Title + Subtitle, Row 2: Floating Pill Controls)
        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(10)
        self.lbl_title = QLabel("H2O_demo", self)
        self.lbl_title.setObjectName("heading")
        self.lbl_subtitle = QLabel("", self)
        self.lbl_subtitle.setObjectName("muted")
        self.lbl_subtitle.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_subtitle.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.btn_export_image = QPushButton(self)
        self.btn_export_image.setStyleSheet("padding: 3px 10px; font-size: 9.2pt;")
        self.btn_export_image.clicked.connect(self.export_image_requested.emit)
        title_row.addWidget(self.lbl_title)
        title_row.addWidget(self.lbl_subtitle, 1)
        title_row.addWidget(self.btn_export_image)
        layout.addLayout(title_row)

        # Floating Glass-Paper Pill Toolbar (Segmented display pills + Cell/Labels/Supercell)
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
        layout.addLayout(pill_row)

        # 1b. Collapsible Orbital / Isosurface Control Bar (visible when MOLDEN or CUBE is loaded)
        self.iso_bar = QFrame(self)
        self.iso_bar.setObjectName("floatingPill")
        apply_subtle_shadow(self.iso_bar, blur=12.0, y_offset=2.0, alpha=14)
        iso_outer = QVBoxLayout(self.iso_bar)
        iso_outer.setContentsMargins(8, 4, 8, 4)
        iso_outer.setSpacing(4)

        # Row 1: Source badge + MO/Field selector + Prev/Next + Grid quality + Clear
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
        self.vol_grid_combo.addItem("", 44)
        self.vol_grid_combo.addItem("", 58)
        self.vol_grid_combo.addItem("", 76)
        self.vol_grid_combo.addItem("", 104)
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

        # Row 2: Show | Isovalue | ± Dual | Style | Opacity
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
        self.iso_style_combo.addItem("", "translucent")
        self.iso_style_combo.addItem("", "solid")
        self.iso_style_combo.addItem("", "wireframe")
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
        layout.addWidget(self.iso_bar)

        # 2. Stacked 3D Canvas (GPU OpenGL + Software CPU Raster fallback)
        self._stack = QStackedWidget(self)
        self._raster_canvas = _Matte3DCanvas(self)
        self._raster_canvas.atom_clicked.connect(self._on_atom_clicked)
        self._raster_canvas.molecule_transformed.connect(self._on_molecule_transformed)
        self._stack.addWidget(self._raster_canvas)
        layout.addWidget(self._stack, 1)

        # 3. Camera Orientation & 6-Direction Step Rotation Bar (both modules aligned on the left)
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

        # Match pill heights so both modules align identically along top and bottom edges
        pill_h = max(rotate_pill.sizeHint().height(), axis_pill.sizeHint().height())
        rotate_pill.setMinimumHeight(pill_h)
        axis_pill.setMinimumHeight(pill_h)

        camera_row.addWidget(rotate_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        camera_row.addWidget(axis_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        camera_row.addStretch(1)
        layout.addLayout(camera_row)

        # 4. Clean Minimal Measurement & Quick Action Footer
        footer = QHBoxLayout()
        footer.setContentsMargins(2, 0, 2, 0)
        footer.setSpacing(6)
        self.hud_measure_label = QLabel(self)
        self.hud_measure_label.setObjectName("muted")
        self.hud_measure_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

        self.btn_fix_sel = QPushButton(self)
        self.btn_fix_sel.setStyleSheet("padding: 3px 10px; font-size: 9.2pt;")
        self.btn_fix_sel.setEnabled(False)
        self.btn_fix_sel.clicked.connect(lambda: self.fix_selected_requested.emit(list(self._selected_atoms)))

        self.btn_unfix_sel = QPushButton(self)
        self.btn_unfix_sel.setStyleSheet("padding: 3px 10px; font-size: 9.2pt;")
        self.btn_unfix_sel.setEnabled(False)
        self.btn_unfix_sel.clicked.connect(lambda: self.unfix_selected_requested.emit(list(self._selected_atoms)))

        self.btn_clear_sel = self._make_mini_btn("", lambda: self.atoms_selected.emit([]))
        self.btn_clear_sel.setEnabled(False)

        footer.addWidget(self.hud_measure_label, 1)
        footer.addWidget(self.btn_fix_sel)
        footer.addWidget(self.btn_unfix_sel)
        footer.addWidget(self.btn_clear_sel)
        layout.addLayout(footer)

        # Floating non-intrusive toast
        self.toast = FloatingToast(self, bottom_margin=84)
        self.set_render_mode(render_mode)
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        for tr_key, btn in self._model_buttons:
            btn.setText(tr(tr_key).replace("&", "&&"))
        self.cell_check.setText(tr("viewport.check.cell"))
        self.labels_check.setText(tr("viewport.check.labels"))
        self.whole_check.setText(tr("viewport.check.whole_bonds"))
        self.whole_check.setToolTip(tr("viewport.tip.whole_bonds"))
        self._lbl_sc.setText(tr("viewport.label.supercell"))
        self.rep_x.setToolTip(tr("viewport.tip.repeat_a"))
        self.rep_y.setToolTip(tr("viewport.tip.repeat_b"))
        self.rep_z.setToolTip(tr("viewport.tip.repeat_c"))
        self.btn_fix_sel.setText(tr("viewport.btn.fix_selected"))
        self.btn_fix_sel.setToolTip(tr("viewport.tip.fix_selected"))
        self.btn_unfix_sel.setText(tr("viewport.btn.unfix_selected"))
        self.btn_unfix_sel.setToolTip(tr("viewport.tip.unfix_selected"))
        self.btn_clear_sel.setText(tr("viewport.btn.clear_sel"))
        self.btn_export_image.setText(tr("viewport.btn.export_image"))
        self.btn_export_image.setToolTip(tr("viewport.tip.export_image"))
        self._lbl_rotate.setText(tr("viewport.label.rotate"))
        self.rotate_angle_spin.setToolTip(tr("viewport.tip.rotate_angle"))
        for text_key, tip_key, rbtn in self._rotate_buttons:
            rbtn.setText(tr(text_key).replace("&", "&&"))
            rbtn.setToolTip(tr(tip_key))
        # Volumetric / Orbital control bar translations
        self.chk_iso_show.setText(tr("viewport.iso.show"))
        self._lbl_iso_val.setText(tr("viewport.iso.isovalue"))
        self.chk_iso_dual.setText(tr("viewport.iso.dual"))
        self.chk_iso_dual.setToolTip(tr("viewport.iso.dual_tip"))
        self._lbl_iso_style.setText(tr("viewport.iso.style"))
        self.iso_style_combo.setItemText(0, tr("viewport.iso.style_translucent"))
        self.iso_style_combo.setItemText(1, tr("viewport.iso.style_solid"))
        self.iso_style_combo.setItemText(2, tr("viewport.iso.style_wireframe"))
        self._lbl_iso_opacity.setText(tr("viewport.iso.opacity"))
        self._lbl_vol_grid.setText(tr("viewport.iso.grid"))
        self.vol_grid_combo.setItemText(0, tr("viewport.iso.grid_fast"))
        self.vol_grid_combo.setItemText(1, tr("viewport.iso.grid_medium"))
        self.vol_grid_combo.setItemText(2, tr("viewport.iso.grid_fine"))
        self.vol_grid_combo.setItemText(3, tr("viewport.iso.grid_ultra"))
        self.btn_mo_prev.setToolTip(tr("viewport.iso.prev_mo"))
        self.btn_mo_next.setToolTip(tr("viewport.iso.next_mo"))
        self.btn_vol_clear.setToolTip(tr("viewport.iso.clear"))
        self._refresh_volumetric_badge()
        self._update_hud()
        self._matte_canvas.update()

    def _on_whole_bonds_user_clicked(self, _checked: bool) -> None:
        self._whole_user_override = True

    def _on_whole_bonds_toggled(self, _checked: bool) -> None:
        self._rerender(reset_cam=False)
        self._update_hud()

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
        btn.setStyleSheet("padding: 3px 9px; font-size: 9.2pt;")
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

    def _update_hud(self) -> None:
        st = self._structure
        if st.natoms == 0:
            self.lbl_subtitle.setText(tr("viewport.empty_subtitle"))
            self.hud_measure_label.setText(tr("viewport.waiting_structure"))
            return

        fixed_note = (
            tr("viewport.subtitle_fixed", fixed=len(st.fixed_indices))
            if st.fixed_indices
            else ""
        )
        self.lbl_subtitle.setText(
            tr(
                "viewport.subtitle",
                formula=st.formula_pretty,
                natoms=st.natoms,
                fixed_note=fixed_note,
            )
        )

        sel = self._selected_atoms
        measure_pos = self._primary_positions()
        if not sel:
            self.hud_measure_label.setText(tr("viewport.hud.default"))
        elif len(sel) == 1:
            i = sel[0]
            p = st.positions[i]
            fix_tag = tr("viewport.hud.fixed_tag") if i in st.fixed_indices else ""
            self.hud_measure_label.setText(
                tr(
                    "viewport.hud.atom",
                    idx=i + 1,
                    symbol=st.symbols[i],
                    x=p[0],
                    y=p[1],
                    z=p[2],
                    fix_tag=fix_tag,
                )
            )
        elif len(sel) == 2:
            i, j = sel
            d = measure_distance(measure_pos, i, j)
            self.hud_measure_label.setText(
                tr(
                    "viewport.hud.bond",
                    i=i + 1,
                    si=st.symbols[i],
                    j=j + 1,
                    sj=st.symbols[j],
                    d=d,
                )
            )
        elif len(sel) == 3:
            i, j, k = sel
            ang = measure_angle(measure_pos, i, j, k)
            self.hud_measure_label.setText(
                tr(
                    "viewport.hud.angle",
                    i=i + 1,
                    si=st.symbols[i],
                    j=j + 1,
                    sj=st.symbols[j],
                    k=k + 1,
                    sk=st.symbols[k],
                    ang=ang,
                )
            )
        elif len(sel) == 4:
            i, j, k, l = sel
            dih = measure_dihedral(measure_pos, i, j, k, l)
            self.hud_measure_label.setText(
                tr(
                    "viewport.hud.dihedral",
                    i=i + 1,
                    j=j + 1,
                    k=k + 1,
                    l=l + 1,
                    dih=dih,
                )
            )
        else:
            self.hud_measure_label.setText(tr("viewport.hud.multi", count=len(sel)))
