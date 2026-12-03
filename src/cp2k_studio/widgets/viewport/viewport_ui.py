"""Viewport widget initialization, live i18n retranslation, and measurement HUD mixin."""

from __future__ import annotations

from typing import List, Optional, Tuple

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout

from cp2k_studio.core.i18n import tr
from cp2k_studio.core.structure import (
    DisplayScene,
    StructureData,
    measure_angle,
    measure_dihedral,
    measure_distance,
)
from cp2k_studio.core.volumetric import CubeDataset, IsosurfaceMesh, MoldenDataset, VolumeGridData
from cp2k_studio.widgets.motion import FloatingToast
from cp2k_studio.widgets.themes import ThemeName

from .canvas_widgets import _Matte3DCanvas, _MatteOpenGLCanvas
from .gpu_backend import GPUInfo, RenderMode, software_gpu_info
from .toolbar_builder import _ViewportToolbarsMixin


class _ViewportUIMixin(_ViewportToolbarsMixin):
    """Initializes StructureViewportWidget UI, handles i18n retranslation, and updates HUD."""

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
        self.btn_export_image.setProperty("compact", True)
        self.btn_export_image.clicked.connect(self.export_image_requested.emit)
        title_row.addWidget(self.lbl_title)
        title_row.addWidget(self.lbl_subtitle, 1)
        title_row.addWidget(self.btn_export_image)
        layout.addLayout(title_row)

        layout.addLayout(self._build_display_pill_row())
        layout.addWidget(self._build_iso_bar())

        self._stack = QStackedWidget(self)
        self._raster_canvas = _Matte3DCanvas(self)
        self._raster_canvas.atom_clicked.connect(self._on_atom_clicked)
        self._raster_canvas.molecule_transformed.connect(self._on_molecule_transformed)
        self._stack.addWidget(self._raster_canvas)
        layout.addWidget(self._stack, 1)

        layout.addLayout(self._build_camera_row())
        layout.addLayout(self._build_footer_row())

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
            tr("viewport.subtitle", formula=st.formula_pretty, natoms=st.natoms, fixed_note=fixed_note)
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
                tr("viewport.hud.atom", idx=i + 1, symbol=st.symbols[i], x=p[0], y=p[1], z=p[2], fix_tag=fix_tag)
            )
        elif len(sel) == 2:
            i, j = sel
            d = measure_distance(measure_pos, i, j)
            self.hud_measure_label.setText(
                tr("viewport.hud.bond", i=i + 1, si=st.symbols[i], j=j + 1, sj=st.symbols[j], d=d)
            )
        elif len(sel) == 3:
            i, j, k = sel
            ang = measure_angle(measure_pos, i, j, k)
            self.hud_measure_label.setText(
                tr(
                    "viewport.hud.angle",
                    i=i + 1, si=st.symbols[i], j=j + 1, sj=st.symbols[j], k=k + 1, sk=st.symbols[k], ang=ang,
                )
            )
        elif len(sel) == 4:
            i, j, k, l = sel
            dih = measure_dihedral(measure_pos, i, j, k, l)
            self.hud_measure_label.setText(
                tr("viewport.hud.dihedral", i=i + 1, j=j + 1, k=k + 1, l=l + 1, dih=dih)
            )
        else:
            self.hud_measure_label.setText(tr("viewport.hud.multi", count=len(sel)))
