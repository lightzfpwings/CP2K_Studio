"""Unit and GUI integration tests for MOLDEN & CUBE parsing, orbital evaluation, and 3D isosurface rendering."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PySide6.QtWidgets import QMessageBox

from cp2k_studio.core import (
    CP2KEngine,
    DocumentController,
    detect_input_file_kind,
    evaluate_molden_orbital,
    extract_isosurface_mesh,
    parse_cube_file,
    parse_molden_file,
)
from cp2k_studio.widgets.main_window import MainWindow

# Minimal physically accurate STO-3G H2O Molden file (Angs, [5D], s/p/d shells, 2 occupied + 1 virtual MO)
SAMPLE_H2O_MOLDEN = """[Molden Format]
[Atoms] Angs
O   1   8    0.000000    0.000000    0.000000
H   2   1    0.757000    0.586000    0.000000
H   3   1   -0.757000    0.586000    0.000000
[GTO]
  1 0
 s   3 1.00
    130.7093200    0.15432897
     23.8088610    0.53532814
      6.4436083    0.44463454
 s   3 1.00
      5.0331513   -0.09996723
      1.1695961    0.39951283
      0.3803890    0.70011547
 p   3 1.00
      5.0331513    0.15591627
      1.1695961    0.60768372
      0.3803890    0.39195739
 d   1 1.00
      0.8000000    1.00000000

  2 0
 s   3 1.00
      3.4252509    0.15432897
      0.6239137    0.53532814
      0.1688554    0.44463454

  3 0
 s   3 1.00
      3.4252509    0.15432897
      0.6239137    0.53532814
      0.1688554    0.44463454

[5D]
[MO]
 Sym= a1
 Ene= -0.5800
 Spin= Alpha
 Occup= 2.000000
    1   0.000000
    2   0.780000
    3   0.000000
    4   0.350000
    5   0.000000
    6   0.000000
    7   0.000000
    8   0.000000
    9   0.000000
   10   0.000000
   11   0.260000
   12   0.260000
 Sym= b1
 Ene= -0.2850
 Spin= Alpha
 Occup= 2.000000
    1   0.000000
    2   0.000000
    3   0.000000
    4   0.000000
    5   1.000000
    6   0.000000
    7   0.000000
    8   0.000000
    9   0.000000
   10   0.000000
   11   0.000000
   12   0.000000
 Sym= a1*
 Ene=  0.1420
 Spin= Alpha
 Occup= 0.000000
    1   0.000000
    2  -0.550000
    3   0.000000
    4   0.420000
    5   0.000000
    6   0.080000
    7   0.000000
    8   0.000000
    9   0.000000
   10   0.000000
   11   0.650000
   12   0.650000
"""


def _write_synthetic_cube(path: Path, *, signed: bool = True, multi_mo: bool = False) -> Path:
    """Write a clean Gaussian CUBE file (in Bohr) with an analytic 2p_z-like or 1s-like scalar field."""
    nx, ny, nz = 16, 16, 16
    step_bohr = 0.5
    origin_bohr = np.array([-3.75, -3.75, -3.75], dtype=float)
    xs = origin_bohr[0] + np.arange(nx) * step_bohr
    ys = origin_bohr[1] + np.arange(ny) * step_bohr
    zs = origin_bohr[2] + np.arange(nz) * step_bohr
    gx, gy, gz = np.meshgrid(xs, ys, zs, indexing="ij")
    r2 = gx * gx + gy * gy + gz * gz
    field_pz = gz * np.exp(-0.55 * r2)
    field_s = np.exp(-0.60 * r2)

    lines = [
        "CP2K Studio Synthetic CUBE",
        "Analytic orbital / density grid",
        f"{-3 if multi_mo else 3:5d} {origin_bohr[0]:12.6f} {origin_bohr[1]:12.6f} {origin_bohr[2]:12.6f}",
        f"{nx:5d} {step_bohr:12.6f} {0.0:12.6f} {0.0:12.6f}",
        f"{ny:5d} {0.0:12.6f} {step_bohr:12.6f} {0.0:12.6f}",
        f"{nz:5d} {0.0:12.6f} {0.0:12.6f} {step_bohr:12.6f}",
        "    8    8.000000     0.000000     0.000000     0.000000",
        "    1    1.000000     1.430500     1.107400     0.000000",
        "    1    1.000000    -1.430500     1.107400     0.000000",
    ]
    if multi_mo:
        lines.append("    2    4    5")
        stacked = np.stack([field_s, field_pz], axis=-1).ravel()
        vals = stacked
    else:
        vals = (field_pz if signed else field_s).ravel()

    chunks = [
        " ".join(f"{v:13.5E}" for v in vals[i : i + 6])
        for i in range(0, len(vals), 6)
    ]
    lines.extend(chunks)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_parse_molden_evaluate_orbital_and_extract_isosurface(tmp_path: Path) -> None:
    mld = tmp_path / "water_mo.molden"
    mld.write_text(SAMPLE_H2O_MOLDEN, encoding="utf-8")

    assert detect_input_file_kind(mld) == "molden"
    ds = parse_molden_file(mld)
    assert ds.structure.symbols == ["O", "H", "H"]
    assert ds.spherical_d is True
    assert ds.nbasis == 12
    assert len(ds.mos) == 3

    # HOMO is MO #2 (index 1, E=-0.2850, pure O 2p_z lone pair)
    assert ds.default_mo_index == 1
    assert ds.mos[0].tag == "HOMO-1"
    assert ds.mos[1].tag == "HOMO"
    assert ds.mos[2].tag == "LUMO"

    vol = evaluate_molden_orbital(ds, ds.default_mo_index, grid_points=32, padding_ang=2.5)
    assert vol.is_signed is True
    # Verify exact p_z nodal anti-symmetry across z=0 plane!
    mid_x = vol.shape[0] // 2
    mid_y = vol.shape[1] // 2
    assert vol.values[mid_x, mid_y, -5] > 0.0
    assert vol.values[mid_x, mid_y, 4] < 0.0
    assert pytest.approx(vol.values[mid_x, mid_y, -5], rel=1e-2) == -vol.values[mid_x, mid_y, 4]

    mesh = extract_isosurface_mesh(vol, isovalue=0.05, dual_sign=True)
    assert not mesh.is_empty
    assert len(mesh.pos_faces) > 20
    assert len(mesh.neg_faces) > 20
    # Positive lobe sits in +z half-space, negative lobe sits in -z half-space
    assert float(mesh.pos_verts[:, 2].mean()) > 0.1
    assert float(mesh.neg_verts[:, 2].mean()) < -0.1


def test_parse_cube_signed_density_and_multi_mo(tmp_path: Path) -> None:
    # 1. Signed orbital cube
    cube_signed = _write_synthetic_cube(tmp_path / "homo.cube", signed=True, multi_mo=False)
    assert detect_input_file_kind(cube_signed) == "cube"
    ds_s = parse_cube_file(cube_signed)
    assert ds_s.structure.symbols == ["O", "H", "H"]
    assert len(ds_s.grids) == 1
    assert ds_s.grids[0].shape == (16, 16, 16)
    assert ds_s.grids[0].is_signed is True
    mesh_s = extract_isosurface_mesh(ds_s.grids[0], isovalue=0.1, dual_sign=True)
    assert len(mesh_s.pos_faces) > 20
    assert len(mesh_s.neg_faces) > 20

    # 2. Unsigned positive electron density cube
    cube_dens = _write_synthetic_cube(tmp_path / "density.cube", signed=False, multi_mo=False)
    ds_d = parse_cube_file(cube_dens)
    assert ds_d.grids[0].is_signed is False
    mesh_d = extract_isosurface_mesh(ds_d.grids[0], isovalue=0.2, dual_sign=False)
    assert len(mesh_d.pos_faces) > 20
    assert len(mesh_d.neg_faces) == 0

    # 3. Multi-MO negative-natoms cube
    cube_multi = _write_synthetic_cube(tmp_path / "multi_mo.cube", signed=True, multi_mo=True)
    ds_m = parse_cube_file(cube_multi)
    assert ds_m.mo_ids == [4, 5]
    assert len(ds_m.grids) == 2
    assert ds_m.grids[0].is_signed is False
    assert ds_m.grids[1].is_signed is True


def test_gui_open_molden_and_cube_renders_isosurface_and_exports(qtbot, tmp_path: Path, monkeypatch) -> None:
    mld = tmp_path / "water_mo.molden"
    mld.write_text(SAMPLE_H2O_MOLDEN, encoding="utf-8")
    cube = _write_synthetic_cube(tmp_path / "homo.cube", signed=True, multi_mo=False)

    ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
    win = MainWindow(ctrl)
    qtbot.addWidget(win)
    win.resize(1280, 820)
    win.show()
    qtbot.wait(30)

    # Answer Yes to centered cubic cell prompt so we also verify orbital translates with atoms!
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **kw: QMessageBox.StandardButton.Yes)

    assert win.open_or_import_file(mld) is True
    qtbot.wait(30)
    vp = win.viewport
    assert vp.has_volumetric() is True
    assert vp.iso_bar.isVisible() is True
    assert vp.iso_opacity_spin.value() == 60
    assert vp.vol_grid_combo.count() == 4
    assert vp.mo_combo.count() == 3
    assert vp.mo_combo.currentIndex() == 1  # HOMO selected automatically
    mesh = vp.active_isosurface()
    assert mesh is not None and not mesh.is_empty
    assert pytest.approx(mesh.opacity, abs=1e-6) == 0.60
    assert len(mesh.pos_faces) > 200 and len(mesh.neg_faces) > 200

    # Switch to Fast grid (index 0) and confirm cubic interpolation still yields a smooth dense mesh
    vp.vol_grid_combo.setCurrentIndex(0)
    qtbot.wait(20)
    fast_mesh = vp.active_isosurface()
    assert fast_mesh is not None and len(fast_mesh.pos_faces) > 300
    # Switch to Ultra grid (index 3) and confirm even higher resolution
    vp.vol_grid_combo.setCurrentIndex(3)
    qtbot.wait(20)
    ultra_mesh = vp.active_isosurface()
    assert ultra_mesh is not None and ultra_mesh.total_triangles > fast_mesh.total_triangles
    vp.vol_grid_combo.setCurrentIndex(1)

    # Verify orbital centroid moved together with the centered O atom!
    o_pos = win.controller.state.structure.positions[0]
    lobe_mid = 0.5 * (mesh.pos_verts.mean(axis=0) + mesh.neg_verts.mean(axis=0))
    assert float(np.linalg.norm(lobe_mid - o_pos)) < 0.35

    # Switch MO to LUMO and change style to wireframe & solid
    vp.mo_combo.setCurrentIndex(2)
    qtbot.wait(20)
    assert vp.active_isosurface() is not None and not vp.active_isosurface().is_empty
    vp.iso_style_combo.setCurrentIndex(1)  # Solid
    assert vp.active_isosurface().style == "solid"
    vp.iso_style_combo.setCurrentIndex(2)  # Wireframe
    assert vp.active_isosurface().style == "wireframe"
    vp.iso_style_combo.setCurrentIndex(0)  # Translucent

    # Export PNG with orbital rendered
    out_png = tmp_path / "water_homo.png"
    vp.export_image_to_file(out_png, fmt="png", output_width=640, output_height=480, scale=1.0)
    assert out_png.is_file() and out_png.stat().st_size > 2000

    # Open CUBE file directly via open_or_import_file
    assert win.open_or_import_file(cube) is True
    qtbot.wait(30)
    assert vp.has_volumetric() is True
    assert vp.active_isosurface() is not None and not vp.active_isosurface().is_empty

    # Clear overlay hides bar and clears canvas
    vp.clear_volumetric()
    assert vp.has_volumetric() is False
    assert vp.iso_bar.isVisible() is False
