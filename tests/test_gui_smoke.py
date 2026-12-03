"""Headless PySide6 tests for CP2K Studio Structure-First workbench."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from cp2k_studio.core import CP2KEngine, DocumentController, SyncSource
from cp2k_studio.widgets.diff_dialog import DiffPreviewDialog
from cp2k_studio.widgets.main_window import MainWindow, load_builtin_template
from cp2k_studio.widgets.viewport import StructureViewportWidget


def test_main_window_structure_first_hierarchy_and_sync(qtbot) -> None:
    ctrl = DocumentController(CP2KEngine())
    win = MainWindow(
        controller=ctrl,
        initial_theme="light",
        restore_settings=False,
        confirm_on_close=False,
    )
    qtbot.addWidget(win)
    win.show()
    qtbot.wait(30)

    # 1. Hero central widget must be the 3D Structure Viewport; Input on right, Params at bottom
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QHeaderView

    assert isinstance(win.centralWidget(), StructureViewportWidget)
    assert win.dockWidgetArea(win.bottom_dock) == Qt.DockWidgetArea.RightDockWidgetArea
    assert win.dockWidgetArea(win.options_dock) == Qt.DockWidgetArea.BottomDockWidgetArea
    assert win.structure_panel.atom_table.rowCount() == 3  # H2O default template
    assert win.structure_panel.atom_table.columnCount() == 7  # No., Elem, X, Y, Z, Fix?, Charge
    assert win.structure_panel.atom_table.item(0, 2).text() == "6.00000000"
    assert [
        win.structure_panel.atom_table.horizontalHeaderItem(c).text() for c in range(7)
    ] == ["No.", "Elem", "X", "Y", "Z", "Fix?", "Charge"]
    for c in range(7):
        assert win.structure_panel.atom_table.horizontalHeaderItem(c).textAlignment() == int(
            Qt.AlignmentFlag.AlignCenter
        )
    # Import and Export buttons must have equal width
    assert abs(win.structure_panel.btn_import.width() - win.structure_panel.btn_export.width()) <= 1
    # Atom table column proportions 1:1:2:2:2:1:1 and manual resizing disabled
    hdr = win.structure_panel.atom_table.horizontalHeader()
    for c in range(7):
        assert hdr.sectionResizeMode(c) == QHeaderView.ResizeMode.Fixed
    col_ws = [win.structure_panel.atom_table.columnWidth(c) for c in range(7)]
    assert col_ws[5] == col_ws[6]  # Charge strictly equal width to Fix?
    assert abs(col_ws[0] - col_ws[1]) <= 1
    assert abs(col_ws[0] - col_ws[5]) <= 1
    assert abs(col_ws[2] - 2 * col_ws[0]) <= 3
    assert abs(col_ws[3] - 2 * col_ws[0]) <= 3
    assert abs(col_ws[4] - 2 * col_ws[0]) <= 3
    assert win.controller.state.structure.formula == "H2O"
    assert win.viewport.backend_name in ("opengl_gpu", "software_raster")
    # Top menu bar contains only File, Edit, View, Help (Calculation menu removed)
    assert not win.windowIcon().isNull()
    assert len(win.windowIcon().availableSizes()) >= 4
    assert [act.text() for act in win.menuBar().actions()] == ["File", "Edit", "View", "Help"]
    assert not hasattr(win, "menu_calc")
    # View menu must NOT contain PyVista/VTK option and must provide universal Render Mode submenu
    view_texts = [act.text() for act in win.menu_view.actions()]
    assert not any("pyvista" in t.lower() or "vtk" in t.lower() for t in view_texts)
    assert win.menu_render_mode.title() == "Render Mode"
    # Built-in preview has no `!` comments and automatically applies CP2K abbreviations with inline `#` annotations
    assert "!" not in win.editor.toPlainText()
    assert "METHOD QS  # QUICKSTEP" in win.editor.toPlainText()
    assert "IOLEVEL MEDIUM  # PRINT_LEVEL" in win.editor.toPlainText()
    assert "REL_CUTOFF 50  # RELATIVE_CUTOFF" in win.editor.toPlainText()
    # Default 1/4 : 1/2 : 1/4 horizontal split (verified at 1920px so offscreen fallback fonts don't clamp center)
    win.resize(1920, 960)
    win.action_reset_layout()
    qtbot.wait(30)
    total_w = win.width()
    left_ratio = win.structure_dock.width() / total_w
    right_ratio = win.bottom_dock.width() / total_w
    center_ratio = win.viewport.width() / total_w
    assert 0.22 <= left_ratio <= 0.28
    assert 0.22 <= right_ratio <= 0.28
    assert 0.45 <= center_ratio <= 0.55

    # 2. Selecting atoms syncs between Structure Panel & 3D Viewport, and can write &FIXED_ATOMS
    ctrl.set_selected_atoms([0, 1], source=SyncSource.VIEWPORT)
    assert "Bond" in win.viewport.hud_measure_label.text()
    assert win.viewport.btn_fix_sel.isEnabled()

    win.viewport.btn_fix_sel.click()
    assert ctrl.state.structure.fixed_indices == {0, 1}
    assert "&FIXED_ATOMS" in win.editor.toPlainText()

    # 3. Changing Calculation Options (Right Dock) updates underlying CP2K input losslessly
    win.options_panel.sp_cutoff.setValue(600)
    assert "CUTOFF 600" in win.editor.toPlainText()

    # Switching OT -> Diagonalization removes &OT and inserts &DIAGONALIZATION
    win.options_panel.cb_solver.setCurrentIndex(1)
    assert "&DIAGONALIZATION" in win.editor.toPlainText()
    assert "&OT" not in win.editor.toPlainText()

    # Undo reverses solver switch cleanly
    assert win.act_undo.isEnabled()
    win.action_undo()
    assert "&OT" in win.editor.toPlainText()

    # 4. Theme toggle updates editor, 3D viewport, and animated tab indicators
    win.viewport._set_axis_view("z")
    win.viewport.show_toast("Saved test.inp")
    win._apply_theme("dark")
    assert win.act_theme_dark.isChecked()
    win._apply_theme("light")
    assert win.act_theme_light.isChecked()


def test_diff_preview_dialog_renders(qtbot) -> None:
    diff_text = "--- a/test.inp\n+++ b/test.inp\n@@ -1,2 +1,2 @@\n-CUTOFF 400\n+CUTOFF 600\n"
    dlg = DiffPreviewDialog(
        title="Test Diff",
        summary="1 change",
        diff_text=diff_text,
    )
    qtbot.addWidget(dlg)
    assert dlg.apply_btn.isEnabled()
    assert "+CUTOFF 600" in dlg.viewer.toPlainText()


def test_preview_strips_multiwfn_and_all_comments(qtbot, tmp_path: Path) -> None:
    src = tmp_path / "multiwfn_demo.inp"
    src.write_text(
        "#Generated by Multiwfn\n"
        "! Header banner comment\n"
        "&GLOBAL\n"
        "  PROJECT water_mw ! inline comment\n"
        "  RUN_TYPE ENERGY # hash inline\n"
        "&END GLOBAL\n"
        "&FORCE_EVAL\n"
        "  METHOD Quickstep\n"
        "  &SUBSYS\n"
        "    &CELL\n"
        "      ABC 10.0 10.0 10.0\n"
        "    &END CELL\n"
        "    &COORD\n"
        "      ! coord comment\n"
        "      O  5.000000  5.000000  5.000000 # atom 1\n"
        "    &END COORD\n"
        "  &END SUBSYS\n"
        "&END FORCE_EVAL\n",
        encoding="utf-8",
    )
    ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
    ctrl.open_file(src)
    win = MainWindow(
        controller=ctrl,
        initial_theme="light",
        restore_settings=False,
        confirm_on_close=False,
    )
    qtbot.addWidget(win)
    win.show()

    preview = win.editor.toPlainText()
    assert "Multiwfn" not in preview
    assert "Header banner" not in preview
    assert "inline comment" not in preview
    assert "coord comment" not in preview
    assert "atom 1" not in preview
    assert "!" not in preview
    assert "PROJECT water_mw  # PROJECT_NAME" in preview
    assert "METHOD QS  # QUICKSTEP" in preview
    assert not win.controller.state.is_dirty


def test_double_click_dividers_reset_to_current_window_proportions(qtbot) -> None:
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
    win = MainWindow(
        controller=ctrl,
        initial_theme="light",
        restore_settings=False,
        confirm_on_close=False,
    )
    qtbot.addWidget(win)
    win.resize(1920, 960)
    win.show()
    qtbot.wait(40)

    # Distort both Left and Right docks away from 1/4 : 1/2 : 1/4
    win.resizeDocks([win.structure_dock], [280], Qt.Orientation.Horizontal)
    win.resizeDocks([win.bottom_dock], [620], Qt.Orientation.Horizontal)
    qtbot.wait(20)
    assert win.structure_dock.width() < 340
    assert win.bottom_dock.width() > 560

    def _dblclick_at(win_x: int, win_y: int) -> None:
        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import QApplication

        target = win.childAt(win_x, win_y) or win
        local_pt = QPointF(target.mapFrom(win, QPoint(win_x, win_y)))
        global_pt = QPointF(target.mapToGlobal(local_pt.toPoint()))
        for etype, buttons in (
            (QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton),
            (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton),
            (QEvent.Type.MouseButtonDblClick, Qt.MouseButton.LeftButton),
            (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton),
        ):
            ev = QMouseEvent(
                etype,
                local_pt,
                global_pt,
                Qt.MouseButton.LeftButton,
                buttons,
                Qt.KeyboardModifier.NoModifier,
            )
            QApplication.sendEvent(target, ev)
        qtbot.wait(25)

    # 1. Double-click Left–Center divider at current 1920px window width -> ~480 : 960 : 480
    left_sep_x = win.structure_dock.geometry().right() + 1
    mid_y = win.viewport.geometry().center().y()
    _dblclick_at(left_sep_x, mid_y)
    assert abs(win.structure_dock.width() - 480) <= 12
    assert abs(win.bottom_dock.width() - 480) <= 12
    assert abs(win.viewport.width() - 960) <= 24

    # 2. Resize window to a different width (2200px), distort again, double-click Center–Right divider
    win.resize(2200, 960)
    qtbot.wait(30)
    win.resizeDocks([win.structure_dock], [700], Qt.Orientation.Horizontal)
    win.resizeDocks([win.bottom_dock], [300], Qt.Orientation.Horizontal)
    qtbot.wait(20)
    assert win.structure_dock.width() > 640

    right_sep_x = win.bottom_dock.geometry().left() - 1
    _dblclick_at(right_sep_x, mid_y)
    # Must match 1/4 : 1/2 : 1/4 of the NEW current width (2200 -> ~550 : 1100 : 550)
    assert abs(win.structure_dock.width() - 550) <= 12
    assert abs(win.bottom_dock.width() - 550) <= 12
    assert abs(win.viewport.width() - 1100) <= 24

    # 3. Distort Bottom Calculation Parameters dock height and double-click its top border -> 1/4 height
    win.resize(1920, 1080)
    qtbot.wait(30)
    win.resizeDocks([win.options_dock], [420], Qt.Orientation.Vertical)
    qtbot.wait(25)
    assert win.options_dock.height() > 360

    top_sep_y = win.options_dock.geometry().top() - 1
    mid_x = win.options_dock.geometry().center().x()
    _dblclick_at(mid_x, top_sep_y)
    usable_h = win.viewport.height() + win.options_dock.height()
    expected_q = round(usable_h / 4)
    assert abs(win.options_dock.height() - expected_q) <= 12


def test_open_sibling_cp2k_tools_cof_structure(qtbot) -> None:
    sample = Path(__file__).resolve().parent / "fixtures" / "Test.inp"
    if not sample.is_file():
        pytest.skip("Test fixture tests/fixtures/Test.inp not available")

    ctrl = DocumentController(CP2KEngine())
    ctrl.open_file(sample)
    win = MainWindow(
        controller=ctrl,
        initial_theme="light",
        restore_settings=False,
        confirm_on_close=False,
    )
    qtbot.addWidget(win)
    win.show()

    assert win.controller.state.structure.natoms > 0
    assert win.structure_panel.atom_table.rowCount() == win.controller.state.structure.natoms
    expected_rt = (ctrl.get_parameter("GLOBAL.RUN_TYPE") or "ENERGY_FORCE").strip().upper()
    assert win.options_panel.cb_run_type.currentText() == expected_rt
    raw_cutoff = ctrl.get_parameter("FORCE_EVAL.DFT.MGRID.CUTOFF")
    if raw_cutoff:
        assert win.options_panel.sp_cutoff.value() == int(float(raw_cutoff.split()[0]))
    assert "Multiwfn" not in win.editor.toPlainText()
    assert "METHOD QS  # QUICKSTEP" in win.editor.toPlainText()
    assert load_builtin_template()


def test_matte_viewport_renders_all_models_and_3d_bond_angles(qtbot) -> None:
    import math
    import numpy as np
    from cp2k_studio.core.structure_bridge import StructureData, compute_bonds
    from cp2k_studio.widgets.viewport.pyvista_viewport import _Matte3DCanvas

    canvas = _Matte3DCanvas()
    qtbot.addWidget(canvas)
    canvas.resize(420, 420)

    # 3D tetrahedral CH4 exercises front-emerging, back-entering, and coplanar bonds
    st = StructureData(
        symbols=["C", "H", "H", "H", "H"],
        kinds=["C", "H", "H", "H", "H"],
        positions=np.array(
            [
                [0.0, 0.0, 0.0],
                [0.629, 0.629, 0.629],
                [-0.629, -0.629, 0.629],
                [-0.629, 0.629, -0.629],
                [0.629, -0.629, -0.629],
            ],
            dtype=float,
        ),
    )
    bonds = compute_bonds(st)
    assert len(bonds) == 4

    for model in ("ball-and-stick", "stick", "wireframe", "space-filling"):
        for theme in ("light", "dark"):
            canvas.set_scene(
                st,
                bonds,
                [0, 1],
                model=model,
                show_cell=False,
                show_labels=True,
                repeat=(1, 1, 1),
                theme=theme,
                reset_cam=False,
            )
            # Test both coplanar-aligned and steep 3D camera orientations
            for yaw, pitch in ((0.0, 0.0), (0.05, 0.11), (0.6, 0.5), (math.pi / 4, math.atan(1 / math.sqrt(2)))):
                cy, sy = math.cos(yaw), math.sin(yaw)
                cp, sp = math.cos(pitch), math.sin(pitch)
                ry = np.array([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]], dtype=float)
                rx = np.array([[1.0, 0.0, 0.0], [0.0, cp, -sp], [0.0, sp, cp]], dtype=float)
                canvas._camera = rx @ ry
                img = canvas.grab().toImage()
                assert not img.isNull()
                assert img.width() > 0 and img.height() > 0


def test_labels_avoid_atoms_and_bonds_and_preserve_scene(qtbot) -> None:
    import numpy as np
    from cp2k_studio.core.structure_bridge import StructureData, compute_bonds
    from cp2k_studio.widgets.viewport.pyvista_viewport import StructureViewportWidget

    vp = StructureViewportWidget()
    qtbot.addWidget(vp)
    vp.resize(700, 560)
    vp.show()

    # C atom at origin with neighbor O explicitly blocking top-right (+x, +y in 3D -> +x, -y on screen)
    # plus two other bonds (top-left and bottom), leaving straight-above completely open
    st = StructureData(
        symbols=["C", "O", "C", "C"],
        kinds=["C", "O", "C", "C"],
        positions=np.array(
            [
                [0.0, 0.0, 0.0],
                [1.15, 0.65, 0.0],
                [-1.15, 0.65, 0.0],
                [0.0, -1.35, 0.0],
            ],
            dtype=float,
        ),
    )
    vp.set_structure(st)
    scene_before = vp._display_scene
    bonds_before = list(scene_before.bonds)

    # Toggling Labels or selecting atoms must NOT mutate or rebuild structure/bonds
    vp.set_selected_atoms([0])
    vp.labels_check.setChecked(True)
    qtbot.wait(20)
    assert vp._display_scene is scene_before
    assert vp._display_scene.bonds == bonds_before

    # Verify the obstacle-avoiding placer finds a zero-overlap spot for C1 despite O blocking top-right
    canvas = vp._matte_canvas
    canvas._camera = np.eye(3, dtype=float)
    canvas.grab()
    c0 = next((sx, sy, sr) for idx, sx, sy, _, sr in canvas._projected_primary if idx == 0)
    rect, overlap = canvas._find_clear_label_rect(
        c0[0], c0[1], c0[2], 24.0, 14.0, ring_pad=4.8, placed_rects=[]
    )
    assert overlap == 0.0
    # Confirm label rect does NOT overlap the neighboring O atom sphere
    o1 = next((sx, sy, sr) for idx, sx, sy, _, sr in canvas._projected_primary if idx == 1)
    assert canvas._point_to_rect_dist(o1[0], o1[1], rect.x(), rect.y(), rect.width(), rect.height()) >= o1[2] + 2.5


def test_gpu_vendor_classification_and_render_mode_switching(qtbot) -> None:
    from cp2k_studio.widgets.viewport import classify_gl_adapter

    # 1. Intel integrated GPU (UHD / Iris Xe / Arc iGPU)
    intel_igpu = classify_gl_adapter("Intel", "Intel(R) Iris(R) Xe Graphics", "4.6.0 - Build 31.0.101")
    assert intel_igpu.vendor_family == "intel"
    assert intel_igpu.adapter_tier == "integrated"
    assert intel_igpu.hardware_accelerated

    # 2. Intel discrete GPU (Arc A770 / B580)
    intel_dgpu = classify_gl_adapter("Intel", "Intel(R) Arc(TM) A770 Graphics", "4.6.0")
    assert intel_dgpu.vendor_family == "intel"
    assert intel_dgpu.adapter_tier == "discrete"
    assert intel_dgpu.hardware_accelerated

    # 3. AMD integrated GPU (Radeon 780M / Vega)
    amd_igpu = classify_gl_adapter("ATI Technologies Inc.", "AMD Radeon 780M Graphics", "4.6.0 Compatibility Profile")
    assert amd_igpu.vendor_family == "amd"
    assert amd_igpu.adapter_tier == "integrated"
    assert amd_igpu.hardware_accelerated

    # 4. AMD discrete GPU (Radeon RX 7900 XTX)
    amd_dgpu = classify_gl_adapter("ATI Technologies Inc.", "AMD Radeon RX 7900 XTX", "4.6.0")
    assert amd_dgpu.vendor_family == "amd"
    assert amd_dgpu.adapter_tier == "discrete"
    assert amd_dgpu.hardware_accelerated

    # 5. NVIDIA discrete GPU (RTX 4080)
    nv_dgpu = classify_gl_adapter("NVIDIA Corporation", "NVIDIA GeForce RTX 4080/PCIe/SSE2", "4.6.0 NVIDIA 560.94")
    assert nv_dgpu.vendor_family == "nvidia"
    assert nv_dgpu.adapter_tier == "discrete"
    assert nv_dgpu.hardware_accelerated

    # 6. Microsoft GDI Generic 1.1 -> must flag as non-hardware so Auto falls back to CPU Raster
    gdi = classify_gl_adapter("Microsoft Corporation", "GDI Generic", "1.1.0")
    assert gdi.vendor_family == "software"
    assert not gdi.hardware_accelerated

    # 7. Runtime switching between auto / opengl / software in MainWindow preserves camera & state
    ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
    win = MainWindow(controller=ctrl, initial_theme="light", restore_settings=False, confirm_on_close=False)
    qtbot.addWidget(win)
    win.show()
    win._switch_render_mode("software", show_feedback=False)
    assert win.viewport.render_mode == "software"
    assert win.viewport.backend_name == "software_raster"
    assert win.act_render_software.isChecked()
    win._switch_render_mode("auto", show_feedback=False)
    assert win.viewport.render_mode == "auto"
    assert win.act_render_auto.isChecked()


def test_atom_table_single_click_toggle_and_fix_unfix_atoms(qtbot) -> None:
    from PySide6.QtCore import Qt

    ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
    win = MainWindow(controller=ctrl, initial_theme="light", restore_settings=False, confirm_on_close=False)
    qtbot.addWidget(win)
    win.show()
    qtbot.wait(30)

    table = win.structure_panel.atom_table
    assert table.rowCount() == 3  # H2O default template

    # 1. Single-click unselected row 0 -> selects atom 0 in both table and 3D viewport
    rect0 = table.visualItemRect(table.item(0, 1))
    qtbot.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, pos=rect0.center())
    qtbot.wait(20)
    assert ctrl.state.selected_atom_indices == [0]
    assert [idx.row() for idx in table.selectionModel().selectedRows()] == [0]
    assert win.viewport.btn_fix_sel.isEnabled()
    assert not win.viewport.btn_unfix_sel.isEnabled()

    # 2. Single-click already-selected row 0 again -> deselects atom 0 in both table and 3D viewport
    qtbot.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, pos=rect0.center())
    qtbot.wait(20)
    assert ctrl.state.selected_atom_indices == []
    assert table.selectionModel().selectedRows() == []

    # 3. Fix atom A (index 0), then select atom B (index 2) and fix B -> A must STAY fixed!
    ctrl.set_selected_atoms([0], source=SyncSource.VIEWPORT)
    win.viewport.btn_fix_sel.click()
    assert ctrl.state.structure.fixed_indices == {0}
    # Immediately after fixing selected atom 0, Unfix button must become enabled
    assert win.viewport.btn_unfix_sel.isEnabled()

    ctrl.set_selected_atoms([2], source=SyncSource.VIEWPORT)
    assert not win.viewport.btn_unfix_sel.isEnabled()
    win.viewport.btn_fix_sel.click()
    assert ctrl.state.structure.fixed_indices == {0, 2}
    assert "LIST 1 3" in win.editor.toPlainText()

    # 4. Unfix only atom A (index 0) via viewport Unfix button -> B (index 2) stays fixed!
    ctrl.set_selected_atoms([0], source=SyncSource.VIEWPORT)
    assert win.viewport.btn_unfix_sel.isEnabled()
    win.viewport.btn_unfix_sel.click()
    assert ctrl.state.structure.fixed_indices == {2}
    assert not win.viewport.btn_unfix_sel.isEnabled()
    assert "LIST 3" in win.editor.toPlainText()

    # 5. Options panel Fix & Unfix buttons accumulate and remove cleanly + Undo works
    ctrl.set_selected_atoms([1], source=SyncSource.FORM)
    win.options_panel.btn_fix_from_sel.click()
    assert ctrl.state.structure.fixed_indices == {1, 2}

    win.options_panel.btn_unfix_from_sel.click()
    assert ctrl.state.structure.fixed_indices == {2}

    win.action_undo()
    assert ctrl.state.structure.fixed_indices == {1, 2}


def test_viewport_six_direction_rotation_controls_and_angles(qtbot) -> None:
    import math
    import numpy as np

    vp = StructureViewportWidget()
    qtbot.addWidget(vp)
    vp.resize(720, 560)
    vp.show()
    qtbot.wait(20)

    canvas = vp._matte_canvas
    assert vp.rotate_angle_spin.value() == pytest.approx(15.0)
    assert vp.btn_rot_left.text() == "← Left"
    assert vp.btn_rot_right.text() == "→ Right"
    assert vp.btn_rot_up.text() == "↑ Up"
    assert vp.btn_rot_down.text() == "↓ Down"
    assert vp.btn_rot_front.text() == "↺ Front"
    assert vp.btn_rot_back.text() == "↻ Back"

    # Configure custom 30° step and verify each of the 6 button directions on basis vectors
    vp.rotate_angle_spin.setValue(30.0)
    rad = math.radians(30.0)
    s, c = math.sin(rad), math.cos(rad)
    z_vec = np.array([0.0, 0.0, 1.0])
    x_vec = np.array([1.0, 0.0, 0.0])

    expected_vectors = [
        (vp.btn_rot_left, z_vec, np.array([-s, 0.0, c])),
        (vp.btn_rot_right, z_vec, np.array([s, 0.0, c])),
        (vp.btn_rot_up, z_vec, np.array([0.0, s, c])),
        (vp.btn_rot_down, z_vec, np.array([0.0, -s, c])),
        (vp.btn_rot_front, x_vec, np.array([c, s, 0.0])),
        (vp.btn_rot_back, x_vec, np.array([c, -s, 0.0])),
    ]
    for btn, probe, expected in expected_vectors:
        canvas._camera = np.eye(3, dtype=float)
        btn.click()
        assert np.allclose(canvas._camera @ probe, expected, atol=1e-6)
        assert np.allclose(canvas._camera.T @ canvas._camera, np.eye(3), atol=1e-6)
        assert np.linalg.det(canvas._camera) == pytest.approx(1.0, abs=1e-6)

    # Opposite pairs cancel cleanly to identity
    vp.rotate_angle_spin.setValue(45.0)
    for b_pos, b_neg in (
        (vp.btn_rot_left, vp.btn_rot_right),
        (vp.btn_rot_up, vp.btn_rot_down),
        (vp.btn_rot_front, vp.btn_rot_back),
    ):
        canvas._camera = np.eye(3, dtype=float)
        b_pos.click()
        b_neg.click()
        assert np.allclose(canvas._camera, np.eye(3), atol=1e-6)

    # 180° × 2 and 90° × 4 return to exact identity across all 6 buttons (no SVD singularity)
    all_buttons = (
        vp.btn_rot_left,
        vp.btn_rot_right,
        vp.btn_rot_up,
        vp.btn_rot_down,
        vp.btn_rot_front,
        vp.btn_rot_back,
    )
    vp.rotate_angle_spin.setValue(180.0)
    for btn in all_buttons:
        canvas._camera = np.eye(3, dtype=float)
        btn.click()
        btn.click()
        assert np.allclose(canvas._camera, np.eye(3), atol=1e-6)

    vp.rotate_angle_spin.setValue(90.0)
    for btn in all_buttons:
        canvas._camera = np.eye(3, dtype=float)
        for _ in range(4):
            btn.click()
        assert np.allclose(canvas._camera, np.eye(3), atol=1e-6)


def test_middle_button_no_pan_and_alt_single_molecule_transform(qtbot) -> None:
    import numpy as np
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    two_waters_inp = (
        "&GLOBAL\n"
        "  PROJECT water_dimer\n"
        "  RUN_TYPE ENERGY\n"
        "&END GLOBAL\n"
        "&FORCE_EVAL\n"
        "  METHOD Quickstep\n"
        "  &SUBSYS\n"
        "    &CELL\n"
        "      ABC 14.0 14.0 14.0\n"
        "    &END CELL\n"
        "    &COORD\n"
        "      O   3.00000000   7.00000000   7.00000000\n"
        "      H   3.75700000   7.58600000   7.00000000\n"
        "      H   2.24300000   7.58600000   7.00000000\n"
        "      O  10.00000000   7.00000000   7.00000000\n"
        "      H  10.75700000   7.58600000   7.00000000\n"
        "      H   9.24300000   7.58600000   7.00000000\n"
        "    &END COORD\n"
        "  &END SUBSYS\n"
        "&END FORCE_EVAL\n"
    )

    ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
    ctrl.new_document(two_waters_inp)
    win = MainWindow(
        controller=ctrl,
        initial_theme="light",
        restore_settings=False,
        confirm_on_close=False,
    )
    qtbot.addWidget(win)
    win.resize(1440, 900)
    win.show()
    qtbot.wait(30)

    canvas = win.viewport._matte_canvas
    canvas._camera = np.eye(3, dtype=float)
    canvas._pan = QPointF(0.0, 0.0)
    canvas.grab()  # populate _projected_pickable and frame scale

    def _drag(start: QPointF, end: QPointF, button: Qt.MouseButton, mods: Qt.KeyboardModifier) -> None:
        mid = QPointF((start.x() + end.x()) * 0.5, (start.y() + end.y()) * 0.5)
        for etype, pt, btns in (
            (QEvent.Type.MouseButtonPress, start, button),
            (QEvent.Type.MouseMove, mid, button),
            (QEvent.Type.MouseMove, end, button),
            (QEvent.Type.MouseButtonRelease, end, Qt.MouseButton.NoButton),
        ):
            ev = QMouseEvent(
                etype,
                pt,
                QPointF(canvas.mapToGlobal(pt.toPoint())),
                button,
                btns,
                mods,
            )
            QApplication.sendEvent(canvas, ev)
        qtbot.wait(15)

    # 1. Middle-button press + drag must NOT pan or rotate camera
    orig_pos = ctrl.state.structure.positions.copy()
    orig_cam = canvas._camera.copy()
    _drag(QPointF(120.0, 120.0), QPointF(210.0, 185.0), Qt.MouseButton.MiddleButton, Qt.KeyboardModifier.NoModifier)
    assert canvas._pan == QPointF(0.0, 0.0)
    assert np.allclose(canvas._camera, orig_cam, atol=1e-7)
    assert np.allclose(ctrl.state.structure.positions, orig_pos, atol=1e-7)

    # Normal right-drag still pans the whole view
    _drag(QPointF(120.0, 120.0), QPointF(150.0, 140.0), Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier)
    assert abs(canvas._pan.x() - 30.0) < 1e-3
    assert abs(canvas._pan.y() - 20.0) < 1e-3
    canvas._pan = QPointF(0.0, 0.0)
    canvas.grab()

    # Locate atom 0 (O of Molecule 1) on screen
    o0_xy = next(QPointF(sx, sy) for idx, sx, sy, _, _ in canvas._projected_primary if idx == 0)
    cam_before = canvas._camera.copy()
    pan_before = QPointF(canvas._pan)
    mol1_centroid_before = orig_pos[:3].mean(axis=0)
    oh1_dist_before = float(np.linalg.norm(orig_pos[1] - orig_pos[0]))

    # 2. Alt + Left-drag on Molecule 1 -> rotates ONLY Molecule 1 rigidly in place
    _drag(o0_xy, o0_xy + QPointF(60.0, 35.0), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.AltModifier)
    pos_after_rot = ctrl.state.structure.positions.copy()
    assert not np.allclose(pos_after_rot[:3], orig_pos[:3], atol=1e-3)
    # Molecule 1 rotated rigidly around its centroid (bond length & centroid preserved)
    assert np.allclose(pos_after_rot[:3].mean(axis=0), mol1_centroid_before, atol=1e-5)
    assert float(np.linalg.norm(pos_after_rot[1] - pos_after_rot[0])) == pytest.approx(oh1_dist_before, abs=1e-5)
    # Molecule 2 untouched, camera & pan untouched
    assert np.allclose(pos_after_rot[3:], orig_pos[3:], atol=1e-7)
    assert np.allclose(canvas._camera, cam_before, atol=1e-7)
    assert canvas._pan == pan_before

    # Undo reverts Molecule 1 cleanly without resetting camera
    win.action_undo()
    assert np.allclose(ctrl.state.structure.positions, orig_pos, atol=1e-6)
    assert np.allclose(canvas._camera, cam_before, atol=1e-7)

    # 3. Alt + Right-drag on Molecule 1 -> translates ONLY Molecule 1 cleanly
    canvas.grab()
    o0_xy = next(QPointF(sx, sy) for idx, sx, sy, _, _ in canvas._projected_primary if idx == 0)
    _drag(o0_xy, o0_xy + QPointF(50.0, -30.0), Qt.MouseButton.RightButton, Qt.KeyboardModifier.AltModifier)
    pos_after_trans = ctrl.state.structure.positions.copy()
    shifts = pos_after_trans[:3] - orig_pos[:3]
    # All 3 atoms of Molecule 1 shift by the exact same positive X, positive Y vector (since dy=-30 -> +Y)
    assert shifts[0, 0] > 0.2
    assert shifts[0, 1] > 0.1
    assert abs(shifts[0, 2]) < 1e-6
    assert np.allclose(shifts[0], shifts[1], atol=1e-6)
    assert np.allclose(shifts[0], shifts[2], atol=1e-6)
    # Molecule 2 untouched, camera & pan untouched, .inp editor synced
    assert np.allclose(pos_after_trans[3:], orig_pos[3:], atol=1e-7)
    assert np.allclose(canvas._camera, cam_before, atol=1e-7)
    assert canvas._pan == pan_before
    assert f"{pos_after_trans[0, 0]:14.8f}" in win.editor.toPlainText()

    # 4. Single-molecule system: Alt + Right-drag must NOT move atoms (falls back to camera pan)
    ctrl.new_document(load_builtin_template())
    qtbot.wait(20)
    canvas._camera = np.eye(3, dtype=float)
    canvas._pan = QPointF(0.0, 0.0)
    canvas.grab()
    single_orig = ctrl.state.structure.positions.copy()
    single_o0 = next(QPointF(sx, sy) for idx, sx, sy, _, _ in canvas._projected_primary if idx == 0)
    _drag(single_o0, single_o0 + QPointF(40.0, 20.0), Qt.MouseButton.RightButton, Qt.KeyboardModifier.AltModifier)
    assert np.allclose(ctrl.state.structure.positions, single_orig, atol=1e-7)
    assert abs(canvas._pan.x() - 40.0) < 1e-3


def test_viewport_auto_complete_checkbox_rules(qtbot) -> None:
    import numpy as np
    from cp2k_studio.core import StructureData

    vp = StructureViewportWidget()
    qtbot.addWidget(vp)
    cell = np.diag([10.0, 10.0, 10.0])

    # 1. Split H2O (isolated H across PBC) -> auto-enables Complete
    st_split = StructureData(
        symbols=["O", "H", "H"],
        kinds=["O", "H", "H"],
        positions=np.array([[0.200, 5.0, 5.0], [9.443, 5.586, 5.0], [0.957, 5.586, 5.0]]),
        cell=cell,
        pbc=(True, True, True),
    )
    vp.set_structure(st_split)
    assert vp.whole_check.isChecked() is True

    # 2. Out-of-cell bonded atom -> auto-disables Complete
    st_out = StructureData(
        symbols=["O", "H", "H"],
        kinds=["O", "H", "H"],
        positions=np.array([[9.8, 5.0, 5.0], [10.557, 5.586, 5.0], [9.043, 5.586, 5.0]]),
        cell=cell,
        pbc=(True, True, True),
    )
    vp.set_structure(st_out)
    assert vp.whole_check.isChecked() is False

    # 3. Manual user click overrides until a new structure topology/reset is loaded
    vp.whole_check.click()
    assert vp.whole_check.isChecked() is True
    vp.set_selected_atoms([0])
    assert vp.whole_check.isChecked() is True

    # Loading a different structure resets manual override and re-evaluates automatically
    st_inside = StructureData(
        symbols=["O", "H", "H", "Ar"],
        kinds=["O", "H", "H", "Ar"],
        positions=np.array([[5.0, 5.0, 5.0], [5.757, 5.586, 5.0], [4.243, 5.586, 5.0], [1.0, 1.0, 1.0]]),
        cell=cell,
        pbc=(True, True, True),
    )
    vp.set_structure(st_inside)
    assert vp.whole_check.isChecked() is False


def test_dock_header_double_click_cannot_float_or_overflow(qtbot) -> None:
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication, QDockWidget

    ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
    win = MainWindow(
        controller=ctrl,
        initial_theme="light",
        restore_settings=False,
        confirm_on_close=False,
    )
    qtbot.addWidget(win)
    win.resize(1440, 920)
    win.show()
    qtbot.wait(30)

    for dock in (win.options_dock, win.structure_dock, win.bottom_dock):
        assert not (dock.features() & QDockWidget.DockWidgetFeature.DockWidgetFloatable)
        assert not (dock.features() & QDockWidget.DockWidgetFeature.DockWidgetMovable)
        header = dock.titleBarWidget()
        assert header is not None
        local_pt = QPointF(header.rect().center())
        global_pt = QPointF(header.mapToGlobal(local_pt.toPoint()))
        for etype, buttons in (
            (QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton),
            (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton),
            (QEvent.Type.MouseButtonDblClick, Qt.MouseButton.LeftButton),
            (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton),
        ):
            ev = QMouseEvent(
                etype,
                local_pt,
                global_pt,
                Qt.MouseButton.LeftButton,
                buttons,
                Qt.KeyboardModifier.NoModifier,
            )
            QApplication.sendEvent(header, ev)
        qtbot.wait(20)
        assert not dock.isFloating()
        assert dock.isVisible()
        assert dock.geometry().right() <= win.rect().right() + 1

    # Rotation bar remains visible and unobstructed
    assert win.viewport.btn_rot_left.isVisible()
    assert win.viewport.rotate_angle_spin.isVisible()


def test_cp2k_manual_aligned_options_and_schema_inspector(qtbot) -> None:
    from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QSpinBox
    from cp2k_studio.core import (
        list_section_param_specs,
        lookup_param_spec,
        suggest_basis_sets,
        suggest_potentials,
    )

    # 1. Verify CP2K manual schema accuracy for key defaults & enums
    assert lookup_param_spec("FORCE_EVAL.DFT.MGRID", "CUTOFF").default == "280 Ry"
    assert lookup_param_spec("FORCE_EVAL.DFT.MGRID", "REL_CUTOFF").default == "40 Ry"
    assert lookup_param_spec("FORCE_EVAL.DFT.SCF", "EPS_SCF").default == "1.0E-5"
    assert lookup_param_spec("FORCE_EVAL.DFT.SCF.OT", "MINIMIZER").default == "CG"
    assert lookup_param_spec("FORCE_EVAL.DFT.SCF.OT", "PRECONDITIONER").default == "FULL_KINETIC"
    assert lookup_param_spec("FORCE_EVAL.DFT.SCF.MIXING", "METHOD").default == "DIRECT_P_MIXING"
    assert lookup_param_spec("FORCE_EVAL.DFT.POISSON", "POISSON_SOLVER").default == "PERIODIC"
    assert lookup_param_spec("MOTION.MD.THERMOSTAT", "TYPE").default == "NOSE"
    assert len(list_section_param_specs("FORCE_EVAL.DFT.SCF.OT")) >= 4
    assert "DZVP-MOLOPT-SR-GTH-q6" in suggest_basis_sets("O")
    assert "GTH-PBE-q6" in suggest_potentials("O", "PBE")

    # 2. Verify curated tabs use dropdowns (not free text) & show CP2K default tooltips
    ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
    win = MainWindow(
        controller=ctrl,
        initial_theme="light",
        restore_settings=False,
        confirm_on_close=False,
    )
    qtbot.addWidget(win)
    win.show()
    qtbot.wait(30)

    op = win.options_panel
    assert isinstance(op.cb_basis_file, QComboBox) and not op.cb_basis_file.isEditable()
    assert isinstance(op.cb_pot_file, QComboBox) and not op.cb_pot_file.isEditable()
    assert isinstance(op.cb_poisson_solver, QComboBox) and not op.cb_poisson_solver.isEditable()
    assert isinstance(op.cb_qs_method, QComboBox) and not op.cb_qs_method.isEditable()
    assert isinstance(op.cb_ot_linesearch, QComboBox) and not op.cb_ot_linesearch.isEditable()
    assert isinstance(op.cb_eps_scf, QComboBox) and op.cb_eps_scf.lineEdit().validator() is not None
    assert "280 Ry" in op.sp_cutoff.toolTip()
    assert "1.0E-5" in op.cb_eps_scf.toolTip()

    # Kinds table uses selectable ComboBoxes for Basis & Potential and DoubleSpinBox for Mag
    assert op.kinds_table.rowCount() == 2  # O and H
    cb_o_basis = op.kinds_table.cellWidget(0, 1)
    cb_o_pot = op.kinds_table.cellWidget(0, 2)
    sp_o_mag = op.kinds_table.cellWidget(0, 3)
    assert isinstance(cb_o_basis, QComboBox) and not cb_o_basis.isEditable()
    assert isinstance(cb_o_pot, QComboBox) and not cb_o_pot.isEditable()
    assert isinstance(sp_o_mag, QDoubleSpinBox)

    # Selecting a new basis set from the dropdown updates .inp cleanly
    cb_o_basis.setCurrentText("TZVP-MOLOPT-GTH-q6")
    assert "TZVP-MOLOPT-GTH-q6" in win.editor.toPlainText()

    # Selecting OT line search and Poisson solver updates .inp cleanly
    op.cb_ot_linesearch.setCurrentText("3PNT")
    assert "LINESEARCH 3PNT" in win.editor.toPlainText()
    op.cb_poisson_solver.setCurrentText("MT")
    assert "PSOLVER MT  # POISSON_SOLVER MARTYNA_TUCKERMAN" in win.editor.toPlainText()

    # 3. Verify Advanced AST Inspector (Tab 5) is schema-driven with defaults & typed editors
    ot_sec = ctrl.find_section("FORCE_EVAL.DFT.SCF.OT")
    assert ot_sec is not None
    win.inspector.set_section("FORCE_EVAL.DFT.SCF.OT", ot_sec)
    assert win.inspector.table.columnCount() == 4
    # Existing OT rows use inline non-editable QComboBox + show official CP2K Default column
    row_min_widget = win.inspector.table.cellWidget(0, 1)
    assert isinstance(row_min_widget, QComboBox) and not row_min_widget.isEditable()
    assert win.inspector.table.item(0, 2).text() == "CG"
    # Add bar keyword selector is non-editable for known section and switches editor by type
    assert not win.inspector.cb_add_key.isEditable()
    win.inspector.cb_add_key.setCurrentText("ALGORITHM")
    assert win.inspector.val_stack.currentWidget() is win.inspector.cb_add_enum
    assert not win.inspector.cb_add_enum.isEditable()
    assert "STRICT" in win.inspector.lbl_default_hint.text()

    win.inspector.cb_add_key.setCurrentText("ENERGY_GAP")
    assert win.inspector.val_stack.currentWidget() is win.inspector.sp_add_float
    assert "0.2 Ha" in win.inspector.lbl_default_hint.text()
    win.inspector.sp_add_float.setValue(0.01)
    win.inspector.add_btn.click()
    assert "ENERGY_GAP 0.010" in win.editor.toPlainText()

    # Numeric integer section parameter uses QSpinBox
    mgrid_sec = ctrl.find_section("FORCE_EVAL.DFT.MGRID")
    win.inspector.set_section("FORCE_EVAL.DFT.MGRID", mgrid_sec)
    assert isinstance(win.inspector.table.cellWidget(0, 1), QSpinBox)
    assert win.inspector.table.item(0, 2).text() == "280 Ry"


def test_wheel_does_not_mutate_combobox_or_spinbox_values(qtbot) -> None:
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QApplication

    ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
    win = MainWindow(
        controller=ctrl,
        initial_theme="light",
        restore_settings=False,
        confirm_on_close=False,
    )
    qtbot.addWidget(win)
    win.show()
    qtbot.wait(20)

    def _send_wheel(widget) -> None:
        pt = QPointF(widget.rect().center())
        ev = QWheelEvent(
            pt,
            QPointF(widget.mapToGlobal(pt.toPoint())),
            QPoint(0, 0),
            QPoint(0, 120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        QApplication.sendEvent(widget, ev)
        qtbot.wait(10)

    # 1. Wheel over QComboBox (RUN_TYPE) must NOT change selection
    rt_before = win.options_panel.cb_run_type.currentText()
    _send_wheel(win.options_panel.cb_run_type)
    assert win.options_panel.cb_run_type.currentText() == rt_before

    # 2. Wheel over QSpinBox (CUTOFF) must NOT change numeric value
    cutoff_before = win.options_panel.sp_cutoff.value()
    _send_wheel(win.options_panel.sp_cutoff)
    assert win.options_panel.sp_cutoff.value() == cutoff_before

    # 3. Wheel over QDoubleSpinBox (rotate_angle_spin) must NOT change value
    rot_before = win.viewport.rotate_angle_spin.value()
    _send_wheel(win.viewport.rotate_angle_spin)
    assert win.viewport.rotate_angle_spin.value() == pytest.approx(rot_before)

    # 4. Wheel over 3D canvas STILL zooms cleanly
    canvas = win.viewport._matte_canvas
    zoom_before = canvas._zoom
    _send_wheel(canvas)
    assert canvas._zoom > zoom_before


def test_window_resize_auto_resets_quarter_ratios_and_advanced_ast_half_height(qtbot) -> None:
    from PySide6.QtCore import Qt

    ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
    win = MainWindow(
        controller=ctrl,
        initial_theme="light",
        restore_settings=False,
        confirm_on_close=False,
    )
    qtbot.addWidget(win)
    win.resize(1920, 960)
    win.show()
    qtbot.wait(40)

    # 1. Manually distort Left, Right, and Bottom away from 1/4
    win.resizeDocks([win.structure_dock], [290], Qt.Orientation.Horizontal)
    win.resizeDocks([win.bottom_dock], [640], Qt.Orientation.Horizontal)
    win.resizeDocks([win.options_dock], [420], Qt.Orientation.Vertical)
    qtbot.wait(25)
    assert win.structure_dock.width() < 340
    assert win.bottom_dock.width() > 580
    assert win.options_dock.height() > 360

    # 2. Resizing the main window automatically resets Left, Right, and Bottom back to 1/4
    win.resize(2200, 1080)
    qtbot.wait(40)
    assert abs(win.structure_dock.width() - round(2200 / 4)) <= 12
    assert abs(win.bottom_dock.width() - round(2200 / 4)) <= 12
    usable_h = win.viewport.height() + win.options_dock.height()
    assert abs(win.options_dock.height() - round(usable_h / 4)) <= 12

    # 3. Selecting the Advanced AST tab automatically expands Bottom dock to 1/2 height
    adv_idx = win.options_panel.tabs.indexOf(win._advanced_ast_tab)
    assert adv_idx == 4
    win.options_panel.tabs.setCurrentIndex(adv_idx)
    qtbot.wait(30)
    usable_h = win.viewport.height() + win.options_dock.height()
    assert abs(win.options_dock.height() - round(usable_h / 2)) <= 12

    # 4. Distort docks while on Advanced AST, then resize window -> Left/Right=1/4, Bottom=1/2
    win.resizeDocks([win.structure_dock], [700], Qt.Orientation.Horizontal)
    win.resizeDocks([win.bottom_dock], [300], Qt.Orientation.Horizontal)
    win.resizeDocks([win.options_dock], [200], Qt.Orientation.Vertical)
    qtbot.wait(25)
    win.resize(1960, 920)
    qtbot.wait(40)
    assert abs(win.structure_dock.width() - round(1960 / 4)) <= 12
    assert abs(win.bottom_dock.width() - round(1960 / 4)) <= 12
    usable_h = win.viewport.height() + win.options_dock.height()
    assert abs(win.options_dock.height() - round(usable_h / 2)) <= 12

    # 5. Switching away from Advanced AST back to a normal tab restores Bottom dock to 1/4 height
    win.options_panel.tabs.setCurrentIndex(0)
    qtbot.wait(30)
    usable_h = win.viewport.height() + win.options_dock.height()
    assert abs(win.options_dock.height() - round(usable_h / 4)) <= 12


def test_dock_proportion_smooth_transition_animation(qtbot) -> None:
    from PySide6.QtCore import Qt, QVariantAnimation

    ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
    win = MainWindow(
        controller=ctrl,
        initial_theme="light",
        restore_settings=False,
        confirm_on_close=False,
    )
    qtbot.addWidget(win)
    win.resize(1960, 960)
    win.show()
    qtbot.wait(40)

    # Distort Left, Right, and Bottom significantly away from targets
    win.resizeDocks([win.structure_dock], [280], Qt.Orientation.Horizontal)
    win.resizeDocks([win.bottom_dock], [650], Qt.Orientation.Horizontal)
    win.resizeDocks([win.options_dock], [420], Qt.Orientation.Vertical)
    qtbot.wait(25)

    start_l = win.structure_dock.width()
    start_r = win.bottom_dock.width()
    start_b = win.options_dock.height()
    usable_h = win.viewport.height() + start_b
    target_l = round(1960 / 4)
    target_b = round(usable_h / 4)

    # Force-enable smooth animation even under offscreen QPA platform
    win._apply_default_dock_proportions(animate=True, force_animate=True)
    assert win._dock_anim.state() == QVariantAnimation.State.Running

    # Mid-flight (~100ms of 240ms OutCubic): sizes must be strictly between start and target
    qtbot.wait(100)
    mid_l = win.structure_dock.width()
    mid_r = win.bottom_dock.width()
    mid_b = win.options_dock.height()
    assert start_l < mid_l <= target_l + 6
    assert target_l - 6 <= mid_r < start_r
    assert target_b - 6 <= mid_b < start_b

    # After animation completes (>260ms): docks land cleanly on exact targets
    qtbot.wait(240)
    assert win._dock_anim.state() == QVariantAnimation.State.Stopped
    assert abs(win.structure_dock.width() - target_l) <= 12
    assert abs(win.bottom_dock.width() - target_l) <= 12
    assert abs(win.options_dock.height() - target_b) <= 12


def test_export_structure_image_formats_scale_and_white_margin_expansion(qtbot, tmp_path: Path) -> None:
    from PySide6.QtGui import QImage
    from cp2k_studio.widgets.export_image_dialog import ExportImageDialog, compute_export_geometry

    # 1. Pure geometry checks: white-margin expansion never alters molecular render_scale
    g_base = compute_export_geometry(600, 400, scale=2.0, size_mode="viewport")
    assert (g_base.output_width, g_base.output_height) == (1200, 800)
    assert g_base.render_scale == pytest.approx(2.0)
    assert g_base.margin_x == pytest.approx(0.0)
    assert g_base.margin_y == pytest.approx(0.0)

    # Wider custom aspect ratio (2:1 vs 3:2 viewport) -> expands width only as white margin
    g_wide = compute_export_geometry(600, 400, scale=2.0, size_mode="aspect", aspect_w=2.0, aspect_h=1.0)
    assert (g_wide.output_width, g_wide.output_height) == (1600, 800)
    assert g_wide.render_scale == pytest.approx(2.0)
    assert g_wide.margin_x == pytest.approx(200.0)
    assert g_wide.margin_y == pytest.approx(0.0)

    # Taller custom aspect ratio (1:1 vs 3:2 viewport) -> expands height only as white margin
    g_sq = compute_export_geometry(600, 400, scale=2.0, size_mode="aspect", aspect_w=1.0, aspect_h=1.0)
    assert (g_sq.output_width, g_sq.output_height) == (1200, 1200)
    assert g_sq.render_scale == pytest.approx(2.0)
    assert g_sq.margin_x == pytest.approx(0.0)
    assert g_sq.margin_y == pytest.approx(200.0)

    # Custom resolution larger than base*scale -> render_scale unchanged, extra pixels are white margins
    g_res = compute_export_geometry(
        600, 400, scale=2.0, size_mode="resolution", custom_width=1600, custom_height=1100
    )
    assert (g_res.output_width, g_res.output_height) == (1600, 1100)
    assert g_res.render_scale == pytest.approx(2.0)
    assert g_res.margin_x == pytest.approx(200.0)
    assert g_res.margin_y == pytest.approx(150.0)

    # 2. End-to-end MainWindow + Viewport export across PNG, JPG, BMP, PDF
    ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
    win = MainWindow(
        controller=ctrl,
        initial_theme="light",
        restore_settings=False,
        confirm_on_close=False,
    )
    qtbot.addWidget(win)
    win.resize(1440, 920)
    win.show()
    qtbot.wait(30)

    assert win.viewport.btn_export_image.isVisible()
    assert win.act_export_image in win.menu_view.actions()
    assert win.act_export_image not in win.menu_file.actions()

    bw, bh = win.viewport.canvas_size()
    assert bw > 100 and bh > 100

    # Higher scale -> proportionally higher output pixel resolution
    p_1x = win.viewport.export_image_to_file(
        tmp_path / "mol_1x.png", fmt="png", output_width=bw, output_height=bh, scale=1.0
    )
    p_3x = win.viewport.export_image_to_file(
        tmp_path / "mol_3x.png", fmt="png", output_width=bw * 3, output_height=bh * 3, scale=3.0
    )
    img_1x = QImage(str(p_1x))
    img_3x = QImage(str(p_3x))
    assert (img_1x.width(), img_1x.height()) == (bw, bh)
    assert (img_3x.width(), img_3x.height()) == (bw * 3, bh * 3)

    # Expanding resolution by +200px width & +160px height keeps molecule core pixel-identical & white margins pure white
    pad_x, pad_y = 100, 80
    p_pad = win.viewport.export_image_to_file(
        tmp_path / "mol_padded.png",
        fmt="png",
        output_width=bw + 2 * pad_x,
        output_height=bh + 2 * pad_y,
        scale=1.0,
        background="white",
    )
    img_pad = QImage(str(p_pad))
    assert (img_pad.width(), img_pad.height()) == (bw + 2 * pad_x, bh + 2 * pad_y)
    # Outer expanded white margins are pure white (#FFFFFF)
    for cx, cy in ((5, 5), (img_pad.width() - 6, 5), (5, img_pad.height() - 6), (img_pad.width() - 6, img_pad.height() - 6)):
        c = img_pad.pixelColor(cx, cy)
        assert (c.red(), c.green(), c.blue()) == (255, 255, 255)
    # Center cropped core matches unpadded 1x render pixel-for-pixel (molecule completely unaffected!)
    cropped_core = img_pad.copy(pad_x, pad_y, bw, bh)
    assert cropped_core == img_1x

    # JPG, BMP, and vector PDF all export cleanly
    p_jpg = win.viewport.export_image_to_file(
        tmp_path / "mol.jpg", fmt="jpg", output_width=bw * 2, output_height=bh * 2, scale=2.0
    )
    p_bmp = win.viewport.export_image_to_file(
        tmp_path / "mol.bmp", fmt="bmp", output_width=bw * 2, output_height=bh * 2, scale=2.0
    )
    p_pdf = win.viewport.export_image_to_file(
        tmp_path / "mol.pdf",
        fmt="pdf",
        output_width=bw * 3,
        output_height=bh * 3,
        scale=3.0,
        include_axes=True,
        include_overlay=True,
    )
    assert QImage(str(p_jpg)).size() == img_1x.size() * 2
    assert QImage(str(p_bmp)).size() == img_1x.size() * 2
    pdf_bytes = p_pdf.read_bytes()
    assert pdf_bytes.startswith(b"%PDF-") and len(pdf_bytes) > 1000

    # Verify 3x PDF matches 3x PNG page aspect ratio & keeps overlay text compact (no DPI double-scaling)
    try:
        from PySide6.QtCore import QSize
        from PySide6.QtPdf import QPdfDocument

        pdf_doc = QPdfDocument(None)
        pdf_doc.load(str(p_pdf))
        assert pdf_doc.pageCount() == 1
        pt_sz = pdf_doc.pagePointSize(0)
        assert abs((pt_sz.width() / pt_sz.height()) - (bw / bh)) < 0.02
        rendered_pdf = pdf_doc.render(0, QSize(bw, bh))
        # At y=70 (well below the two compact overlay lines at y=24 and y=46), pixels must be pure white
        for probe_x in (24, 120, 240):
            c = rendered_pdf.pixelColor(probe_x, 70)
            assert (c.red(), c.green(), c.blue()) == (255, 255, 255)
    except ImportError:
        pass

    # Transparent PNG preserves alpha=0 in background corners
    p_trans = win.viewport.export_image_to_file(
        tmp_path / "mol_trans.png",
        fmt="png",
        output_width=bw,
        output_height=bh,
        scale=1.0,
        background="transparent",
    )
    assert QImage(str(p_trans)).pixelColor(2, 2).alpha() == 0

    # 3. ExportImageDialog controls stay consistent
    dlg = ExportImageDialog(win.viewport, parent=win)
    qtbot.addWidget(dlg)
    dlg.sp_scale.setValue(3.0)
    opts = dlg.selected_options()
    assert opts.output_width == round(bw * 3.0)
    assert opts.output_height == round(bh * 3.0)

    # Switch to Custom Aspect Ratio (16:9) -> resolution is editable & linked by aspect ratio
    dlg.cb_size_mode.setCurrentIndex(dlg.cb_size_mode.findData("aspect"))
    dlg.sp_aspect_w.setValue(16.0)
    dlg.sp_aspect_h.setValue(9.0)
    assert dlg.sp_width.isEnabled() and dlg.sp_height.isEnabled()
    g_dlg = dlg.current_geometry()
    assert g_dlg.render_scale == pytest.approx(3.0)
    assert abs((g_dlg.output_width / g_dlg.output_height) - (16.0 / 9.0)) < 0.02

    # Editing Width in Custom Aspect Ratio auto-computes Height by 16:9 without changing scale
    custom_w = max(3200, g_dlg.output_width + 400)
    dlg.sp_width.setValue(custom_w)
    assert dlg.sp_height.value() == round(custom_w * 9.0 / 16.0)
    assert dlg.selected_options().output_width == custom_w
    assert dlg.selected_options().output_height == round(custom_w * 9.0 / 16.0)
    assert dlg.current_geometry().render_scale == pytest.approx(3.0)

    # Editing Height in Custom Aspect Ratio auto-computes Width by 16:9
    dlg.sp_height.setValue(2160)
    assert dlg.sp_width.value() == 3840

    # Changing aspect ratio to 4:3 keeps anchored Height=2160 and auto-updates Width -> 2880
    dlg.sp_aspect_w.setValue(4.0)
    dlg.sp_aspect_h.setValue(3.0)
    assert dlg.sp_height.value() == 2160
    assert dlg.sp_width.value() == 2880

    # Switch to Custom Resolution -> editable width/height independently
    dlg.cb_size_mode.setCurrentIndex(dlg.cb_size_mode.findData("resolution"))
    dlg.sp_width.setValue(g_dlg.output_width + 300)
    assert dlg.selected_options().output_width == g_dlg.output_width + 300
    assert dlg.current_geometry().render_scale == pytest.approx(3.0)

    # Dedicated Transparent Background checkbox works for PNG and PDF, disabled for JPG/BMP
    dlg.cb_format.setCurrentIndex(dlg.cb_format.findData("png"))
    assert dlg.chk_transparent.isEnabled()
    dlg.chk_transparent.setChecked(True)
    assert dlg.selected_options().background == "transparent"
    assert dlg.cb_background.currentData() == "transparent"

    dlg.cb_format.setCurrentIndex(dlg.cb_format.findData("pdf"))
    assert dlg.chk_transparent.isEnabled()
    assert dlg.chk_transparent.isChecked()
    assert dlg.selected_options().background == "transparent"

    p_pdf_trans = win.viewport.export_image_to_file(
        tmp_path / "mol_trans.pdf",
        fmt="pdf",
        output_width=bw * 2,
        output_height=bh * 2,
        scale=2.0,
        background="transparent",
    )
    assert p_pdf_trans.read_bytes().startswith(b"%PDF-")

    # Selecting JPG disables Transparent checkbox and resets to white
    dlg.cb_format.setCurrentIndex(dlg.cb_format.findData("jpg"))
    assert not dlg.chk_transparent.isEnabled()
    assert not dlg.chk_transparent.isChecked()
    assert dlg.selected_options().background == "white"

    # Unchecking Include Unit Cell hides cell ONLY in exported image without altering live 3D view
    assert win.viewport.cell_check.isChecked() is True
    assert dlg.chk_cell.isEnabled() and dlg.chk_cell.isChecked() is True
    dlg.chk_cell.setChecked(False)
    assert dlg.selected_options().include_cell is False
    assert win.viewport.cell_check.isChecked() is True
    assert win.viewport._matte_canvas._show_cell is True

    img_with_cell = win.viewport.render_export_image(bw, bh, scale=1.0, include_cell=True)
    img_no_cell = win.viewport.render_export_image(bw, bh, scale=1.0, include_cell=False)
    assert img_with_cell != img_no_cell
    assert win.viewport.cell_check.isChecked() is True
    assert win.viewport._matte_canvas._show_cell is True


def test_open_or_import_any_file_and_non_periodic_cubic_cell_prompt(qtbot, monkeypatch, tmp_path: Path) -> None:
    import numpy as np
    from ase import Atoms
    from ase.io import write as ase_write
    from PySide6.QtWidgets import QMessageBox

    ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
    win = MainWindow(
        controller=ctrl,
        initial_theme="light",
        restore_settings=False,
        confirm_on_close=False,
    )
    qtbot.addWidget(win)
    win.show()
    qtbot.wait(20)

    # 1. Non-periodic GJF -> prompts user; answering Yes adds MAX(dx,dy,dz)+5A centered cubic cell with PERIODIC NONE
    gjf = tmp_path / "linear_co2.gjf"
    gjf.write_text(
        "#p B3LYP/6-31G*\n\nCO2\n\n0 1\n"
        "C   2.000   1.000  -3.000\n"
        "O   2.000   1.000  -4.160\n"
        "O   2.000   1.000  -1.840\n\n",
        encoding="utf-8",
    )
    prompt_calls = []

    def _answer_yes(*args, **kwargs):
        prompt_calls.append(args)
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", _answer_yes)
    assert win.open_or_import_file(gjf) is True
    assert len(prompt_calls) == 1
    st = ctrl.state.structure
    # Z span = 2.320 Å -> L = 2.320 + 5.0 = 7.320 Å
    expected_l = 7.32
    assert st.has_cell
    assert st.pbc == (False, False, False)
    assert np.allclose(st.cell, np.diag([expected_l, expected_l, expected_l]), atol=1e-4)
    bbox_center = 0.5 * (st.positions.min(axis=0) + st.positions.max(axis=0))
    assert np.allclose(bbox_center, [expected_l * 0.5] * 3, atol=1e-4)
    assert "PERIODIC NONE" in win.editor.toPlainText()

    # 2. Non-periodic XYZ -> answering No imports molecule WITHOUT &CELL
    xyz = tmp_path / "h2.xyz"
    xyz.write_text("2\nH2\nH 0.0 0.0 0.0\nH 0.74 0.0 0.0\n", encoding="utf-8")
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **kw: QMessageBox.StandardButton.No)
    assert win.open_or_import_file(xyz) is True
    assert ctrl.state.structure.symbols == ["H", "H"]
    assert not ctrl.state.structure.has_cell
    assert "&CELL" not in win.editor.toPlainText()

    # 3. Periodic CIF -> imports directly WITHOUT prompting and preserves lattice + PBC
    cif = tmp_path / "si.cif"
    ase_write(str(cif), Atoms("Si", positions=[[0, 0, 0]], cell=[5.43, 5.43, 5.43], pbc=True))
    prompt_calls.clear()
    monkeypatch.setattr(QMessageBox, "question", _answer_yes)
    assert win.open_or_import_file(cif) is True
    assert len(prompt_calls) == 0
    assert ctrl.state.structure.has_cell
    assert ctrl.state.structure.pbc == (True, True, True)
    assert "PERIODIC XYZ" in win.editor.toPlainText()

    # 4. CP2K .inp -> recognized as CP2K input and opened cleanly without add-cell prompt
    inp = tmp_path / "custom.inp"
    inp.write_text(
        "&GLOBAL\n  PROJECT opened_inp\n  RUN_TYPE ENERGY\n&END GLOBAL\n"
        "&FORCE_EVAL\n  METHOD Quickstep\n  &SUBSYS\n"
        "    &CELL\n      ABC 9.0 9.0 9.0\n      PERIODIC XYZ\n    &END CELL\n"
        "    &COORD\n      Ar 4.5 4.5 4.5\n    &END COORD\n"
        "  &END SUBSYS\n&END FORCE_EVAL\n",
        encoding="utf-8",
    )
    prompt_calls.clear()
    # Mark clean so discard confirmation isn't needed
    ctrl.state.saved_text = ctrl.state.text
    assert win.open_or_import_file(inp) is True
    assert len(prompt_calls) == 0
    assert "PROJECT opened_inp" in win.editor.toPlainText()
    assert ctrl.state.structure.symbols == ["Ar"]


def test_cp2k_abbreviations_live_conversion_and_toggle(qtbot) -> None:
    from cp2k_studio.core import apply_cp2k_abbreviations

    raw = (
        "&GLOBAL\n"
        "  PROJECT_NAME hf_test\n"
        "  RUN_TYPE GEOMETRY_OPTIMIZATION\n"
        "  PRINT_LEVEL LOW\n"
        "&END GLOBAL\n"
        "&FORCE_EVAL\n"
        "  METHOD Quickstep\n"
        "  &DFT\n"
        "    UNRESTRICTED_KOHN_SHAM TRUE\n"
        "    MULTIPLICITY 2\n"
        "    &MGRID\n"
        "      CUTOFF 400\n"
        "      RELATIVE_CUTOFF 60\n"
        "    &END MGRID\n"
        "    &POISSON\n"
        "      PERIODIC NONE\n"
        "      POISSON_SOLVER MARTYNA_TUCKERMAN\n"
        "    &END POISSON\n"
        "    &SCF\n"
        "      &OT\n"
        "        MINIMIZER CONJUGATE_GRADIENT\n"
        "      &END OT\n"
        "    &END SCF\n"
        "  &END DFT\n"
        "  &SUBSYS\n"
        "    &COORD\n"
        "      SCALED FALSE\n"
        "      F   5.00000000   5.00000000   5.00000000\n"
        "      H   5.92000000   5.00000000   5.00000000\n"
        "    &END COORD\n"
        "  &END SUBSYS\n"
        "&END FORCE_EVAL\n"
        "&MOTION\n"
        "  &GEO_OPT\n"
        "    OPTIMIZER CONJUGATE_GRADIENT\n"
        "  &END GEO_OPT\n"
        "  &CELL_OPT\n"
        "    KEEP_ANGLES FALSE\n"
        "  &END CELL_OPT\n"
        "&END MOTION\n"
    )

    abbr = apply_cp2k_abbreviations(raw)
    assert "PROJECT hf_test  # PROJECT_NAME" in abbr
    assert "RUN_TYPE GEO_OPT  # GEOMETRY_OPTIMIZATION" in abbr
    assert "IOLEVEL LOW  # PRINT_LEVEL" in abbr
    assert "METHOD QS  # QUICKSTEP" in abbr
    assert "UKS T  # UNRESTRICTED_KOHN_SHAM TRUE" in abbr
    assert "MULTIP 2  # MULTIPLICITY" in abbr
    assert "REL_CUTOFF 60  # RELATIVE_CUTOFF" in abbr
    assert "PSOLVER MT  # POISSON_SOLVER MARTYNA_TUCKERMAN" in abbr
    assert "MINIMIZER CG  # CONJUGATE_GRADIENT" in abbr
    assert "SCALED F  # FALSE" in abbr
    assert "OPTIMIZER CG  # CONJUGATE_GRADIENT" in abbr
    assert "KEEP_ANGLES F  # FALSE" in abbr
    # Fluorine atom line in &COORD must stay untouched (no false boolean match)
    assert "F   5.00000000   5.00000000   5.00000000\n" in abbr
    # 100% idempotent on repeated application
    assert apply_cp2k_abbreviations(abbr) == abbr

    # Live integration in MainWindow + CalculationOptionsPanel without duplicate alias keys
    ctrl = DocumentController(CP2KEngine(no_default_discovery=True), preserve_comments=False)
    ctrl.new_document(raw)
    win = MainWindow(
        controller=ctrl,
        initial_theme="light",
        restore_settings=False,
        confirm_on_close=False,
    )
    qtbot.addWidget(win)
    win.show()
    qtbot.wait(20)

    assert win.act_use_abbreviations.isChecked() is True
    assert win.options_panel.cb_print_level.currentText() == "LOW"
    assert win.options_panel.sp_mult.value() == 2
    assert win.options_panel.chk_uks.isChecked() is True
    assert win.options_panel.cb_poisson_solver.currentText() == "MT"

    # Changing print level / multiplicity / poisson solver updates existing abbreviated lines in-place (no duplicates)
    win.options_panel.cb_print_level.setCurrentText("HIGH")
    win.options_panel.sp_mult.setValue(4)
    win.options_panel.cb_poisson_solver.setCurrentText("WAVELET")
    txt = win.editor.toPlainText()
    assert "IOLEVEL HIGH  # PRINT_LEVEL" in txt
    assert txt.count("IOLEVEL") == 1
    assert "PRINT_LEVEL " not in txt  # only appears in `# PRINT_LEVEL` comment
    assert "MULTIP 4  # MULTIPLICITY" in txt
    assert txt.count("MULTIP ") == 1
    assert "PSOLVER WAVELET  # POISSON_SOLVER" in txt
    assert txt.count("PSOLVER ") == 1

    # Toggling Auto-Abbreviate OFF strips `#` inline annotations cleanly
    win.action_toggle_abbreviations(False)
    assert win.act_use_abbreviations.isChecked() is False
    assert "#" not in win.editor.toPlainText()

    # Toggling back ON restores `#` inline annotations
    win.action_toggle_abbreviations(True)
    assert win.act_use_abbreviations.isChecked() is True
    assert "METHOD QS  # QUICKSTEP" in win.editor.toPlainText()


def test_predefined_multiwfn_templates_and_all_parameters_schema_browser(qtbot) -> None:
    from PySide6.QtWidgets import QComboBox, QDoubleSpinBox
    from cp2k_studio.tools import CP2KPlugin
    from cp2k_studio.core import (
        build_template_document_text,
        list_predefined_templates,
    )

    # 1. Every Multiwfn-inspired pre-defined template validates with 0 errors in CP2K
    plugin = CP2KPlugin(no_default_discovery=True)
    templates = list_predefined_templates()
    ids = {t.template_id for t in templates}
    for required in ("energy", "geo_opt", "cell_opt", "ci_neb", "bsse", "md_nvt", "freq_vib", "pdos_multiwfn"):
        assert required in ids

    for tpl in templates:
        text = build_template_document_text(tpl.template_id, preserve_structure=False)
        res = plugin.validate(text=text)
        assert res.error_count == 0, f"Template {tpl.template_id} failed validation: {res.diagnostics}"

    # 2. Applying templates inside MainWindow preserves active multi-molecule structure & auto-splits BSSE fragments
    two_waters = (
        "&GLOBAL\n  PROJECT dimer_demo\n  RUN_TYPE ENERGY\n&END GLOBAL\n"
        "&FORCE_EVAL\n  METHOD Quickstep\n  &SUBSYS\n"
        "    &CELL\n      ABC 14.0 14.0 14.0\n      PERIODIC NONE\n    &END CELL\n"
        "    &COORD\n"
        "      O   3.000  7.000  7.000\n"
        "      H   3.757  7.586  7.000\n"
        "      H   2.243  7.586  7.000\n"
        "      O  10.000  7.000  7.000\n"
        "      H  10.757  7.586  7.000\n"
        "      H   9.243  7.586  7.000\n"
        "    &END COORD\n"
        "  &END SUBSYS\n&END FORCE_EVAL\n"
    )
    ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
    ctrl.new_document(two_waters)
    win = MainWindow(
        controller=ctrl,
        initial_theme="light",
        restore_settings=False,
        confirm_on_close=False,
    )
    qtbot.addWidget(win)
    win.resize(1920, 960)
    win.show()
    qtbot.wait(30)

    # Verify streamlined File menu (only Import, Export Structure, Exit), Export Image in View menu, and Templates in right panel
    file_non_sep = [a for a in win.menu_file.actions() if not a.isSeparator()]
    assert file_non_sep == [win.act_import_structure, win.act_export_structure, win.act_exit]
    assert win.act_export_image in win.menu_view.actions()
    assert win.presets_bar.template_combo.count() == len(templates)
    assert not hasattr(win, "btn_templates")
    assert not hasattr(win, "btn_open")

    # Apply BSSE template via right-hand 2-row PresetsBar -> preserves all 6 atoms and auto-generates 2 fragments (1..3, 4..6)
    bsse_idx = win.presets_bar.template_combo.findData("bsse")
    assert bsse_idx >= 0
    win.presets_bar.template_combo.setCurrentIndex(bsse_idx)
    win.presets_bar.apply_btn.click()
    txt_bsse = win.editor.toPlainText()
    assert ctrl.state.structure.natoms == 6
    assert "&BSSE" in txt_bsse
    assert "LIST 1..3" in txt_bsse
    assert "LIST 4..6" in txt_bsse

    # Apply CI-NEB template -> preserves all 6 atoms and writes &MOTION / &BAND / CI-NEB
    win.action_apply_template("ci_neb")
    txt_neb = win.editor.toPlainText()
    assert ctrl.state.structure.natoms == 6
    assert "RUN_TYPE BAND" in txt_neb
    assert "BAND_TYPE CI-NEB" in txt_neb

    # Apply Cell Optimization template -> writes CELL_OPT + STRESS_TENSOR ANALYTICAL
    win.action_apply_template("cell_opt")
    txt_cell = win.editor.toPlainText()
    assert "RUN_TYPE CELL_OPT" in txt_cell
    assert "STRESS_TENSOR ANALYTICAL" in txt_cell

    # Apply Single-Point Energy template cleanly
    win.action_apply_template("energy")
    assert "RUN_TYPE ENERGY" in win.editor.toPlainText()
    assert "&VIBRATIONAL_ANALYSIS" not in win.editor.toPlainText()
    assert "&BAND" not in win.editor.toPlainText()

    # 3. All Parameters (CP2K) Schema Browser sits right beside Advanced AST (Tab 6, index 5)
    sb = win.schema_browser
    sb_idx = win.options_panel.tabs.indexOf(sb)
    assert sb_idx == 5
    # All sections start strictly collapsed
    for sec_item in sb._section_items.values():
        assert not sec_item.isExpanded()

    # Switching to All Parameters expands bottom dock to 1/2 height
    win.options_panel.tabs.setCurrentIndex(sb_idx)
    qtbot.wait(30)
    usable_h = win.viewport.height() + win.options_dock.height()
    assert abs(win.options_dock.height() - round(usable_h / 2)) <= 12

    # Expand VIBRATIONAL_ANALYSIS step-by-step and adjust INTENSITIES away from default (FALSE -> TRUE)
    vib_sec = sb._section_items["VIBRATIONAL_ANALYSIS"]
    vib_sec.setExpanded(True)
    qtbot.wait(15)
    cb_int = sb.ensure_row_widget("VIBRATIONAL_ANALYSIS.INTENSITIES")
    assert isinstance(cb_int, QComboBox)
    assert cb_int.currentText() == "FALSE"
    assert "&VIBRATIONAL_ANALYSIS" not in win.editor.toPlainText()

    # Modifying away from CP2K default writes it into .inp
    cb_int.setCurrentText("TRUE")
    assert "&VIBRATIONAL_ANALYSIS" in win.editor.toPlainText()
    assert "INTENSITIES T  # TRUE" in win.editor.toPlainText()
    assert "VIBRATIONAL_ANALYSIS.INTENSITIES" in sb._modified_paths

    # Resetting back equal to CP2K default (FALSE) removes it AND prunes the empty section from .inp!
    cb_int.setCurrentText("FALSE")
    assert "INTENSITIES" not in win.editor.toPlainText()
    assert "&VIBRATIONAL_ANALYSIS" not in win.editor.toPlainText()
    assert "VIBRATIONAL_ANALYSIS.INTENSITIES" not in sb._modified_paths

    # Numeric parameter test: MOTION.BAND.K_SPRING (default 0.02 -> set 0.08 -> writes to .inp; back to 0.02 -> removed!)
    sb._section_items["MOTION"].setExpanded(True)
    sb._section_items["MOTION.BAND"].setExpanded(True)
    sp_k = sb.ensure_row_widget("MOTION.BAND.K_SPRING")
    assert isinstance(sp_k, QDoubleSpinBox)
    sp_k.setValue(0.08)
    assert "&BAND" in win.editor.toPlainText()
    assert "K_SPRING 0.080" in win.editor.toPlainText()

    sp_k.setValue(0.02)
    assert "K_SPRING" not in win.editor.toPlainText()
    assert "&BAND" not in win.editor.toPlainText()


def test_presets_bar_predefined_dialog_excludes_and_preserves_structure_basis_cell(
    qtbot, tmp_path: Path
) -> None:
    from PySide6.QtWidgets import QSpinBox
    from cp2k_studio.core import (
        list_precision_presets,
        list_predefined_templates,
        set_user_templates_path,
    )
    from cp2k_studio.widgets.predefined_dialog import PredefinedParametersDialog

    # Isolate persistent template overrides inside pytest tmp_path
    store_file = tmp_path / "predefined_templates.json"
    set_user_templates_path(store_file)
    try:
        ctrl = DocumentController(CP2KEngine(no_default_discovery=True), use_abbreviations=True)
        custom_inp = (
            "&GLOBAL\n"
            "  PROJECT custom_sys\n"
            "  RUN_TYPE ENERGY\n"
            "&END GLOBAL\n"
            "&FORCE_EVAL\n"
            "  METHOD Quickstep\n"
            "  &DFT\n"
            "    BASIS_SET_FILE_NAME BASIS_MOLOPT_UCL\n"
            "    POTENTIAL_FILE_NAME GTH_POTENTIALS\n"
            "    &MGRID\n"
            "      CUTOFF 350\n"
            "    &END MGRID\n"
            "  &END DFT\n"
            "  &SUBSYS\n"
            "    &CELL\n"
            "      ABC 18.500 19.250 20.750\n"
            "      PERIODIC XYZ\n"
            "    &END CELL\n"
            "    &COORD\n"
            "      Si   1.00000000   2.00000000   3.00000000\n"
            "      O    2.60000000   2.00000000   3.00000000\n"
            "    &END COORD\n"
            "    &KIND Si\n"
            "      BASIS_SET TZV2P-MOLOPT-GTH-q4\n"
            "      POTENTIAL GTH-PBE-q4\n"
            "    &END KIND\n"
            "    &KIND O\n"
            "      BASIS_SET TZV2P-MOLOPT-GTH-q6\n"
            "      POTENTIAL GTH-PBE-q6\n"
            "    &END KIND\n"
            "  &END SUBSYS\n"
            "&END FORCE_EVAL\n"
        )
        ctrl.new_document(custom_inp)
        ctrl.add_fixed_atoms([0])

        win = MainWindow(
            controller=ctrl,
            initial_theme="light",
            restore_settings=False,
            confirm_on_close=False,
        )
        qtbot.addWidget(win)
        win.show()

        # 1. Verify strictly 2x2 aligned equal-width PresetsBar: Mode / Precision / Predefined / Apply
        qtbot.wait(20)
        assert not hasattr(win.presets_bar, "format_btn")
        assert not hasattr(win.presets_bar, "profile_combo")
        assert not hasattr(win.presets_bar, "detect_badge")
        assert win.presets_bar.layout().rowCount() == 2
        assert win.presets_bar.layout().columnCount() == 2
        assert win.presets_bar.template_combo.count() == len(list_predefined_templates())
        assert win.presets_bar.precision_combo.count() == len(list_precision_presets())
        assert win.presets_bar.predefined_btn.text() == "Predefined"
        assert win.presets_bar.apply_btn.text() == "Apply"
        g_mode = win.presets_bar.template_combo.geometry()
        g_prec = win.presets_bar.precision_combo.geometry()
        g_pred = win.presets_bar.predefined_btn.geometry()
        g_apply = win.presets_bar.apply_btn.geometry()
        assert g_mode.x() == g_pred.x()
        assert g_prec.x() == g_apply.x()
        assert abs(g_mode.width() - g_prec.width()) <= 1
        assert g_mode.width() == g_pred.width()
        assert g_prec.width() == g_apply.width()

        # 2. Every calculation mode in PredefinedParametersDialog excludes Structure, Basis, and Cell
        dlg = PredefinedParametersDialog(
            ctrl,
            initial_template_id="energy",
            initial_precision_id="standard",
            parent=win,
        )
        qtbot.addWidget(dlg)

        def _collect_labels(tree) -> list[str]:
            out: list[str] = []

            def _walk(item) -> None:
                out.append(item.text(0))
                for idx in range(item.childCount()):
                    _walk(item.child(idx))

            for i in range(tree.topLevelItemCount()):
                _walk(tree.topLevelItem(i))
            return out

        forbidden = {
            "PROJECT",
            "PROJECT_NAME",
            "FILENAME",
            "PARAMETER_FILE_NAME",
            "COORD_FILE_NAME",
            "WFN_RESTART_FILE_NAME",
            "&SUBSYS",
            "&CELL",
            "&COORD",
            "&TOPOLOGY",
            "&KIND",
            "&REPLICA",
            "&FRAGMENT",
            "BASIS_SET",
            "POTENTIAL",
            "BASIS_SET_FILE_NAME",
            "POTENTIAL_FILE_NAME",
            "ABC",
        }
        from PySide6.QtWidgets import QLineEdit

        for idx in range(len(list_predefined_templates())):
            dlg.template_combo.setCurrentIndex(idx)
            labels = set(_collect_labels(dlg.mode_tree))
            assert labels.isdisjoint(forbidden), f"Leaked excluded labels: {labels & forbidden}"
            assert "&GLOBAL" in labels
            assert "&FORCE_EVAL" in labels
            # Zero free-text filename/name QLineEdit rows in Calculation Mode parameters
            for t_i in range(dlg.mode_tree.topLevelItemCount()):
                stack = [dlg.mode_tree.topLevelItem(t_i)]
                while stack:
                    it = stack.pop()
                    w = dlg.mode_tree.itemWidget(it, 1)
                    if w is not None:
                        # Only direct QLineEdit fallback widgets (not spinbox/combo internal lineEdits)
                        direct_children = [ch for ch in w.children() if isinstance(ch, QLineEdit)]
                        assert not direct_children, f"Unexpected free-text input for {it.text(0)}"
                    for c_i in range(it.childCount()):
                        stack.append(it.child(c_i))

        # Precision tab exposes detailed Inner SCF, History SCF, DIIS, and Outer SCF loop counts
        prec_labels = _collect_labels(dlg.precision_tree)
        assert "NGRIDS" in prec_labels
        assert "MAX_SCF" in prec_labels
        assert "MAX_SCF_HISTORY" in prec_labels
        assert "MAX_DIIS" in prec_labels
        assert prec_labels.count("MAX_SCF") == 2  # Inner SCF + Outer SCF loop counts

        # 3. Edit Geo Opt (Mode Tab: MAX_ITER -> 320) & Accurate (Precision Tab: CUTOFF -> 680), Save Overwrite!
        dlg.template_combo.setCurrentIndex(dlg.template_combo.findData("geo_opt"))
        dlg.precision_combo.setCurrentIndex(dlg.precision_combo.findData("accurate"))

        def _find_spinbox(tree, keyword: str):
            found = None

            def _walk(item) -> None:
                nonlocal found
                if found is not None:
                    return
                if item.text(0) == keyword:
                    w_box = tree.itemWidget(item, 1)
                    if w_box is not None:
                        sp = w_box.findChild(QSpinBox)
                        if sp is not None:
                            found = sp
                            return
                for c_idx in range(item.childCount()):
                    _walk(item.child(c_idx))

            for t_idx in range(tree.topLevelItemCount()):
                _walk(tree.topLevelItem(t_idx))
            return found

        max_iter_sp = _find_spinbox(dlg.mode_tree, "MAX_ITER")
        cutoff_sp = _find_spinbox(dlg.precision_tree, "CUTOFF")
        assert max_iter_sp is not None and cutoff_sp is not None

        max_iter_sp.setValue(320)
        cutoff_sp.setValue(680)
        dlg.save_current_overrides()
        assert store_file.is_file()
        assert not dlg.mode_custom_badge.isHidden()
        assert not dlg.precision_custom_badge.isHidden()

        # Applying from the right-hand bar now uses the saved overwritten Geo Opt + Accurate templates!
        win.presets_bar.refresh_custom_markers()
        win.presets_bar.set_selected_template("geo_opt")
        win.presets_bar.set_selected_precision("accurate")
        win.presets_bar.apply_btn.click()
        rendered = win.editor.toPlainText()

        assert "RUN_TYPE GEO_OPT" in rendered
        assert "MAX_ITER 320" in rendered
        assert "CUTOFF 680" in rendered
        assert "EPS_SCF 1.0E-7" in rendered

        # Project Name, Structure, Basis Sets, Library File, 3x3 Cell Matrix (above &DFT), and Fixed Atoms preserved!
        assert "PROJECT custom_sys" in rendered
        assert rendered.index("&SUBSYS") < rendered.index("&DFT")
        norm_lines = {" ".join(line.split()) for line in rendered.splitlines()}
        assert "A 18.50000000 0.00000000 0.00000000" in norm_lines
        assert "B 0.00000000 19.25000000 0.00000000" in norm_lines
        assert "C 0.00000000 0.00000000 20.75000000" in norm_lines
        assert "BASIS_SET_FILE_NAME BASIS_MOLOPT_UCL" in rendered
        assert "TZV2P-MOLOPT-GTH-q4" in rendered
        assert "TZV2P-MOLOPT-GTH-q6" in rendered
        assert ctrl.state.structure.symbols == ["Si", "O"]
        assert ctrl.state.structure.fixed_indices == {0}
        # OT mode must not emit diagonalization-only MAX_DIIS or DIIS-incompatible LINESEARCH
        assert "MAX_DIIS" not in rendered
        assert "LINESEARCH" not in rendered

        # 4. Corner "Restore Factory Defaults" button resets everything back to original built-in values
        assert dlg.restore_factory_defaults(confirm=False)
        assert not store_file.exists()
        assert dlg.mode_custom_badge.isHidden()
        assert dlg.precision_custom_badge.isHidden()

        # Re-applying Geo Opt + Accurate now yields factory defaults (MAX_ITER 200, CUTOFF 600)
        win.presets_bar.refresh_custom_markers()
        win.presets_bar.apply_btn.click()
        restored_txt = win.editor.toPlainText()
        assert "MAX_ITER 200" in restored_txt
        assert "CUTOFF 600" in restored_txt
        assert "A     18.50000000" in restored_txt

        # 5. Verify CP2K conflict-prevention rules across specialized modes
        # a) Vibrational analysis with INTENSITIES TRUE auto-includes &DFT/&PRINT/&MOMENTS
        win.action_apply_template("freq_vib", "accurate")
        vib_txt = win.editor.toPlainText()
        assert "&MOMENTS" in vib_txt
        assert vib_txt.index("&SUBSYS") < vib_txt.index("&DFT")

        # b) Periodic CI-NEB disables ROTATE_FRAMES and ALIGN_FRAMES to prevent PBC corruption
        win.action_apply_template("ci_neb", "standard")
        neb_txt = win.editor.toPlainText()
        assert "ROTATE_FRAMES F" in neb_txt
        assert "ALIGN_FRAMES F" in neb_txt

        # c) PDOS/Multiwfn uses official &MO_MOLDEN, Diagonalization + Multiwfn Broyden (BETA 1.5, NBUFFER 8) + MAX_DIIS 8 without &OT/&OUTER_SCF
        win.action_apply_template("pdos_multiwfn", "standard")
        pdos_txt = win.editor.toPlainText()
        assert "&MO_MOLDEN" in pdos_txt
        assert "&DIAGONALIZATION" in pdos_txt
        assert "MAX_DIIS 8" in pdos_txt
        assert "MAX_SCF 125" in pdos_txt
        assert "NBUFFER 8" in pdos_txt
        assert "EXTENDED_FFT_LENGTHS T" in pdos_txt
        assert "REL_CUTOFF 55" in pdos_txt
        assert "&OT" not in pdos_txt
        assert "&OUTER_SCF" not in pdos_txt

        # d) TDDFPT excited states uses &PROPERTIES/&TDDFPT + &MO_MOLDEN without conflicting &SMEAR
        win.action_apply_template("tddft", "standard")
        td_txt = win.editor.toPlainText()
        assert "&TDDFPT" in td_txt
        assert "NSTATES 10" in td_txt
        assert "&MO_MOLDEN" in td_txt
        assert "&SMEAR" not in td_txt

        # e) Cell Opt with STRESS_TENSOR ANALYTICAL shields against CALCULATE_C9_TERM TRUE
        win.action_apply_template("cell_opt", "accurate")
        cell_txt = win.editor.toPlainText()
        assert "STRESS_TENSOR ANALYTICAL" in cell_txt
        assert "CALCULATE_C9_TERM T" not in cell_txt
        assert "R_CUTOFF 16.00" in cell_txt

        # Undo reverts cleanly
        win.action_undo()
        assert "&TDDFPT" in win.editor.toPlainText()
    finally:
        set_user_templates_path(None)


def test_gpu_vbo_packers_and_status_readout(qtbot) -> None:
    import numpy as np
    from cp2k_studio.widgets.viewport.gl_shaders import (
        aabb_corners,
        pack_bond_quads,
        pack_sphere_quads,
        pack_wire_lines,
    )

    pos = np.array([[0.0, 0.0, 0.0], [1.2, 0.0, 0.0], [0.0, 1.5, 0.0]], dtype=np.float32)
    cols = np.array([[0.2, 0.3, 0.4], [0.8, 0.2, 0.2], [0.9, 0.9, 0.9]], dtype=np.float32)
    rads = np.array([0.45, 0.42, 0.31], dtype=np.float32)
    i0 = np.array([0, 0], dtype=np.int32)
    i1 = np.array([1, 2], dtype=np.int32)
    hw = np.array([0.088, 0.068], dtype=np.float32)

    sp = pack_sphere_quads(pos, cols, rads, 1.0)
    assert sp.shape == (18, 10) and sp.dtype == np.float32
    bd = pack_bond_quads(pos, cols, rads, i0, i1, hw, 1.0)
    assert bd.shape == (12, 18) and bd.dtype == np.float32
    wr = pack_wire_lines(pos, cols, i0, i1, 0.6)
    assert wr.shape == (8, 7) and wr.dtype == np.float32
    assert aabb_corners(pos).shape == (8, 3)

    # Empty inputs remain well-formed
    assert pack_sphere_quads(pos[:0], cols[:0], rads[:0], 1.0).shape == (0, 10)
    assert pack_bond_quads(pos, cols, rads, i0[:0], i1[:0], hw[:0], 1.0).shape == (0, 18)
    assert pack_wire_lines(pos, cols, i0[:0], i1[:0], 1.0).shape == (0, 7)

    # Status bar GPU label updates when toggling render mode
    ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
    win = MainWindow(controller=ctrl, initial_theme="light", restore_settings=False, confirm_on_close=False)
    qtbot.addWidget(win)
    win.show()
    win._switch_render_mode("software", show_feedback=False)
    assert "CPU" in win.status_gpu_label.text()
    assert not win.viewport.gpu_shader_active


def test_cp2k2026_templates_2d_slab_poisson_and_revpbe_normalization() -> None:
    import numpy as np
    from cp2k_studio.core.structure_bridge import StructureData
    from cp2k_studio.core.templates import build_template_document_text
    from cp2k_studio.core.templates.conflicts import sanitize_cp2k_template_conflicts
    from cp2k_studio.tools import CP2KPlugin

    plugin = CP2KPlugin(no_default_discovery=True)

    # 1. Factory cell_opt & freq_vib templates must pass CP2K 2026 validation with 0 errors & 0 warnings
    cell_opt_txt = build_template_document_text("cell_opt", precision_id="standard", use_factory=True)
    assert "TYPE DIRECT_CELL_OPT" not in cell_opt_txt
    assert "OPTIMIZER NONE" not in cell_opt_txt
    vr_cell = plugin.validate(text=cell_opt_txt)
    assert vr_cell.error_count == 0 and vr_cell.warning_count == 0, [d.format() for d in vr_cell.diagnostics]

    freq_txt = build_template_document_text("freq_vib", precision_id="standard", use_factory=True)
    assert "NPROC_REP 4" in freq_txt
    assert "PROC_DIST_TYPE BLOCKED" in freq_txt
    vr_freq = plugin.validate(text=freq_txt)
    assert vr_freq.error_count == 0 and vr_freq.warning_count == 0, [d.format() for d in vr_freq.diagnostics]

    # 2. 2D slab (PERIODIC XY) preserves &POISSON PERIODIC XY / POISSON_SOLVER MT through conflict shield
    slab = StructureData(
        symbols=["C", "N"],
        positions=np.array([[1.0, 1.0, 18.0], [2.4, 1.0, 18.0]], dtype=float),
        cell=np.diag([16.0, 16.0, 36.0]),
        pbc=(True, True, False),
    )
    slab_geo = build_template_document_text(
        "geo_opt", precision_id="standard", current_structure=slab, use_factory=True
    )
    assert "PERIODIC XY" in slab_geo
    assert "POISSON_SOLVER MT" in slab_geo
    vr_slab = plugin.validate(text=slab_geo)
    assert vr_slab.error_count == 0 and vr_slab.warning_count == 0, [d.format() for d in vr_slab.diagnostics]

    # 3. Conflict shield auto-normalizes invalid '&XC_FUNCTIONAL revPBE' into nested &PBE/PARAMETRIZATION REVPBE
    legacy_revpbe = (
        "&GLOBAL\n  PROJECT legacy\n  RUN_TYPE ENERGY\n&END GLOBAL\n"
        "&FORCE_EVAL\n  METHOD QS\n  &DFT\n"
        "    &XC\n      &XC_FUNCTIONAL revPBE\n      &END XC_FUNCTIONAL\n"
        "      &VDW_POTENTIAL\n        POTENTIAL_TYPE PAIR_POTENTIAL\n"
        "        &PAIR_POTENTIAL\n          TYPE DFTD3(BJ)\n"
        "          REFERENCE_FUNCTIONAL PBE\n        &END PAIR_POTENTIAL\n"
        "      &END VDW_POTENTIAL\n    &END XC\n"
        "    &PRINT\n    &END PRINT\n  &END DFT\n&END FORCE_EVAL\n"
    )
    doc = plugin.parse(text=legacy_revpbe)
    sanitize_cp2k_template_conflicts(doc)
    from cp2k_studio.tools import format_document

    fixed_txt = format_document(doc)
    assert "&XC_FUNCTIONAL revPBE" not in fixed_txt
    assert "PARAMETRIZATION REVPBE" in fixed_txt
    assert "REFERENCE_FUNCTIONAL revPBE" in fixed_txt
    assert "&PRINT" not in fixed_txt
    vr_fixed = plugin.validate(text=fixed_txt)
    assert vr_fixed.error_count == 0 and vr_fixed.warning_count == 0, [d.format() for d in vr_fixed.diagnostics]




