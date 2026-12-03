"""Volumetric (MOLDEN / CUBE) analysis and headless high-DPI 3D rendering CLI commands."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Optional

from cp2k_studio.core.color_packs import get_color_pack_manager
from cp2k_studio.core.io import detect_input_file_kind
from cp2k_studio.core.volumetric import (
    evaluate_molden_orbital,
    extract_isosurface_mesh,
    is_cube_file,
    is_molden_file,
    parse_cube_file,
    parse_molden_file,
    write_cube_file,
)

from .common import (
    GRID_QUALITY_POINTS,
    load_structure_any,
    parse_supercell_spec,
    print_json,
    resolve_molden_mo_index,
)

_STYLE_ALIASES = {
    "ball-and-stick": "ball-and-stick",
    "ball_stick": "ball-and-stick",
    "space-filling": "space-filling",
    "space_filling": "space-filling",
    "stick": "stick",
    "wireframe": "wireframe",
}


def register_volumetric_and_render_commands(subparsers: argparse._SubParsersAction) -> None:
    """Register `volumetric` and headless `render` command groups."""
    p_vol = subparsers.add_parser("volumetric", help="Inspect MOLDEN/CUBE files and evaluate molecular orbitals.")
    vol_sub = p_vol.add_subparsers(dest="volumetric_action", required=True)

    vi = vol_sub.add_parser("info", help="Inspect MOLDEN orbitals or Gaussian CUBE scalar grids.")
    vi.add_argument("file", help="Path to .molden or .cube file.")
    vi.add_argument("--json", action="store_true", help="Emit JSON output.")
    vi.set_defaults(handler=_cmd_volumetric_info)

    ve = vol_sub.add_parser("eval", help="Evaluate a MOLDEN orbital onto a 3D grid / optional .cube export.")
    ve.add_argument("file", help="Path to .molden wavefunction file.")
    ve.add_argument("--mo", default="homo", help="Orbital selector: homo, homo-1, lumo, lumo+1, or 1-based index.")
    ve.add_argument("--quality", choices=tuple(GRID_QUALITY_POINTS), default="medium", help="Grid resolution tier.")
    ve.add_argument("--isovalue", type=float, default=None, help="Isovalue for mesh statistics (default: auto).")
    ve.add_argument("--single-lobe", action="store_true", help="Extract positive lobe only.")
    ve.add_argument("-o", "--output", default=None, help="Optional output .cube file path.")
    ve.add_argument("--json", action="store_true", help="Emit JSON output.")
    ve.set_defaults(handler=_cmd_volumetric_eval)

    p_ren = subparsers.add_parser("render", help="Render 3D structures and orbitals headlessly to PNG/JPG/BMP/PDF.")
    p_ren.add_argument("file", help="Structure, CP2K .inp, .molden, or .cube file.")
    p_ren.add_argument("-o", "--output", required=True, help="Output path (.png, .jpg, .bmp, or .pdf).")
    p_ren.add_argument(
        "--style",
        choices=tuple(_STYLE_ALIASES),
        default="ball-and-stick",
        help="3D molecular representation style.",
    )
    p_ren.add_argument("--theme", choices=("light", "dark"), default="light", help="Viewport color theme.")
    p_ren.add_argument("--width", type=int, default=1600, help="Output image width in pixels.")
    p_ren.add_argument("--height", type=int, default=1200, help="Output image height in pixels.")
    p_ren.add_argument("--scale", type=float, default=2.0, help="Oversampling scale factor.")
    p_ren.add_argument("--background", choices=("white", "theme", "transparent"), default="white")
    p_ren.add_argument("--cell", dest="show_cell", action="store_true", default=None, help="Show unit cell box.")
    p_ren.add_argument("--no-cell", dest="show_cell", action="store_false", help="Hide unit cell box.")
    p_ren.add_argument("--labels", action="store_true", help="Draw obstacle-avoiding element labels.")
    p_ren.add_argument("--axes", action="store_true", help="Include 3D orientation axes triad.")
    p_ren.add_argument("--overlay", action="store_true", help="Include formula/metadata HUD badge.")
    p_ren.add_argument(
        "--complete-bonds",
        dest="complete_bonds",
        action="store_true",
        default=None,
        help="Complete dangling periodic bonds across unit-cell faces.",
    )
    p_ren.add_argument("--no-complete-bonds", dest="complete_bonds", action="store_false")
    p_ren.add_argument("--supercell", default=None, help="Supercell repeat counts, e.g. 2x2x1.")
    p_ren.add_argument(
        "--view",
        choices=("default", "x", "+x", "-x", "y", "+y", "-y", "z", "+z", "-z"),
        default="default",
        help="Camera orientation preset.",
    )
    p_ren.add_argument(
        "--rotate",
        action="append",
        default=[],
        metavar="DIR:DEG",
        help="Apply incremental camera rotation (DIR in up/down/left/right/cw/ccw, e.g. right:30).",
    )
    p_ren.add_argument("--color-pack", default=None, help="Installed color pack id or external .json path.")
    p_ren.add_argument("--font-scale", default=None, help="UI/label font scale (e.g. 1.2 or 120%%).")
    p_ren.add_argument("--volumetric", default=None, help="Optional separate .molden or .cube overlay file.")
    p_ren.add_argument("--mo", default=None, help="Orbital selector for MOLDEN files (homo/lumo/1-based index).")
    p_ren.add_argument("--isovalue", type=float, default=None, help="Isosurface cutoff value.")
    p_ren.add_argument("--iso-style", choices=("translucent", "solid", "wireframe"), default="translucent")
    p_ren.add_argument("--iso-opacity", type=int, default=60, help="Isosurface opacity percentage (10..100).")
    p_ren.add_argument("--iso-grid", choices=tuple(GRID_QUALITY_POINTS), default="medium")
    p_ren.add_argument("--single-lobe", action="store_true", help="Render positive isosurface lobe only.")
    p_ren.add_argument("--jpg-quality", type=int, default=95, help="JPEG quality (1..100).")
    p_ren.add_argument("--json", action="store_true", help="Emit JSON summary.")
    p_ren.set_defaults(handler=_cmd_render)


def _cmd_volumetric_info(args: argparse.Namespace) -> int:
    path = Path(args.file).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Volumetric file not found: {args.file}")

    if is_molden_file(path):
        ds = parse_molden_file(path)
        payload = {
            "kind": "molden",
            "file": str(path),
            "title": ds.title,
            "formula": ds.structure.formula,
            "natoms": ds.structure.natoms,
            "shells": len(ds.shells),
            "nbasis": ds.nbasis,
            "default_mo_1based": ds.default_mo_index + 1,
            "orbitals": [
                {
                    "index": mo.index,
                    "spin": mo.spin,
                    "energy_ha": round(mo.energy, 6),
                    "occup": round(mo.occup, 4),
                    "tag": mo.tag,
                }
                for mo in ds.mos
            ],
        }
        if args.json:
            print_json(payload)
            return 0
        print(f"Molden:   {path.name} ({ds.structure.formula}, {ds.structure.natoms} atoms, {ds.nbasis} AOs)")
        print(f"Orbitals: {len(ds.mos)} (default #{ds.default_mo_index + 1})")
        for mo in ds.mos:
            print(f"  {mo.display_label()}")
        return 0

    if is_cube_file(path):
        ds = parse_cube_file(path)
        payload = {
            "kind": "cube",
            "file": str(path),
            "title": ds.title,
            "formula": ds.structure.formula,
            "natoms": ds.structure.natoms,
            "grids": [
                {
                    "index": idx + 1,
                    "label": g.label,
                    "shape": list(g.shape),
                    "min": round(g.value_min, 6),
                    "max": round(g.value_max, 6),
                    "is_signed": g.is_signed,
                    "suggested_isovalue": g.suggested_isovalue(),
                }
                for idx, g in enumerate(ds.grids)
            ],
        }
        if args.json:
            print_json(payload)
            return 0
        print(f"Cube:  {path.name} ({ds.structure.formula}, {ds.structure.natoms} atoms)")
        for g in payload["grids"]:
            print(
                f"  Grid #{g['index']}: shape={tuple(g['shape'])} "
                f"range=[{g['min']}, {g['max']}] suggested_iso={g['suggested_isovalue']}"
            )
        return 0

    raise ValueError(f"Unrecognized volumetric file format: {path.name}")


def _cmd_volumetric_eval(args: argparse.Namespace) -> int:
    path = Path(args.file).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Molden file not found: {args.file}")
    ds = parse_molden_file(path)
    mo_idx = resolve_molden_mo_index(ds, args.mo)
    mo = ds.mos[mo_idx]
    grid = evaluate_molden_orbital(ds, mo_idx, grid_points=GRID_QUALITY_POINTS[args.quality])
    iso = float(args.isovalue) if args.isovalue is not None else grid.suggested_isovalue()
    mesh = extract_isosurface_mesh(grid, iso, dual_sign=not args.single_lobe)

    written: Optional[Path] = None
    if args.output:
        written = write_cube_file(args.output, ds.structure, grid, title=f"{ds.title} MO #{mo.index}", comment=mo.display_label())

    payload = {
        "file": str(path),
        "mo_index": mo.index,
        "mo_label": mo.display_label(),
        "grid_shape": list(grid.shape),
        "value_min": round(grid.value_min, 6),
        "value_max": round(grid.value_max, 6),
        "isovalue": iso,
        "positive_triangles": int(len(mesh.pos_faces)),
        "negative_triangles": int(len(mesh.neg_faces)),
        "output_cube": str(written) if written else None,
    }
    if args.json:
        print_json(payload)
    else:
        print(f"Evaluated {mo.display_label()} on {tuple(grid.shape)} grid")
        print(
            f"Isosurface (iso={iso:g}): +{payload['positive_triangles']} / -{payload['negative_triangles']} triangles"
        )
        if written:
            print(f"Wrote CUBE -> {written}")
    return 0


def _ensure_offscreen_qt():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is not None:
        return app
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication(["cp2k-studio-cli"])


def _apply_color_pack_arg(color_pack: Optional[str]) -> None:
    if not color_pack:
        return
    mgr = get_color_pack_manager()
    candidate = Path(color_pack)
    if candidate.is_file():
        mgr.load_external_file(candidate, activate=True)
    elif not mgr.set_color_pack(color_pack):
        raise ValueError(f"Unknown color pack {color_pack!r}.")


def _cmd_render(args: argparse.Namespace) -> int:
    struct, src_kind = load_structure_any(args.file)
    _apply_color_pack_arg(args.color_pack)

    _ensure_offscreen_qt()
    from cp2k_studio.widgets.themes import clamp_font_scale, parse_font_scale_arg
    from cp2k_studio.widgets.viewport import StructureViewportWidget

    vp = StructureViewportWidget(render_mode="software")
    vp.resize(max(320, int(args.width)), max(240, int(args.height)))
    vp.set_theme(args.theme)
    if args.font_scale is not None:
        vp.set_font_scale(clamp_font_scale(parse_font_scale_arg(args.font_scale)))
    vp.set_title(Path(args.file).stem)
    vp.set_structure(struct, reset_cam=True)
    vp.set_display_model(_STYLE_ALIASES[args.style])

    if args.show_cell is not None:
        vp.cell_check.setChecked(bool(args.show_cell))
    if args.labels:
        vp.labels_check.setChecked(True)
    if args.complete_bonds is not None:
        vp.whole_check.setChecked(bool(args.complete_bonds))
    if args.supercell:
        rx, ry, rz = parse_supercell_spec(args.supercell)
        vp.rep_x.setValue(rx)
        vp.rep_y.setValue(ry)
        vp.rep_z.setValue(rz)

    vol_path_str = args.volumetric or (args.file if src_kind in ("molden", "cube") else None)
    if vol_path_str:
        vol_path = Path(vol_path_str).resolve()
        vol_kind = detect_input_file_kind(vol_path)
        if vol_kind == "molden":
            mds = parse_molden_file(vol_path)
            mo_idx = resolve_molden_mo_index(mds, args.mo)
            grid = evaluate_molden_orbital(mds, mo_idx, grid_points=GRID_QUALITY_POINTS[args.iso_grid])
        elif vol_kind == "cube":
            cds = parse_cube_file(vol_path)
            grid = cds.grids[0]
        else:
            raise ValueError(f"Unsupported volumetric overlay file: {vol_path.name}")
        iso_val = float(args.isovalue) if args.isovalue is not None else grid.suggested_isovalue()
        mesh = extract_isosurface_mesh(
            grid,
            iso_val,
            dual_sign=not args.single_lobe and grid.is_signed,
            opacity=max(10, min(100, int(args.iso_opacity))) / 100.0,
            style=args.iso_style,
            visible=True,
        )
        vp.set_isosurface_mesh(mesh)

    if args.view != "default":
        axis = args.view.lstrip("+-")
        vp.set_axis_view(axis, animate=False)
        if args.view.startswith("-"):
            vp.rotate_view("right", 180.0, animate=False)
    for rot_spec in args.rotate:
        if ":" not in rot_spec:
            raise ValueError(f"Invalid --rotate {rot_spec!r}; expected DIR:DEG (e.g. right:30).")
        direction, _, deg_s = rot_spec.partition(":")
        vp.rotate_view(direction.strip().lower(), float(deg_s), animate=False)

    out_path = Path(args.output)
    fmt = out_path.suffix.lstrip(".").lower() or "png"
    written = vp.export_image_to_file(
        out_path,
        fmt=fmt,
        output_width=int(args.width),
        output_height=int(args.height),
        scale=float(args.scale),
        background=args.background,
        include_axes=bool(args.axes),
        include_overlay=bool(args.overlay),
        include_cell=args.show_cell,
        jpg_quality=int(args.jpg_quality),
    )
    vp.close()

    payload = {
        "input": str(Path(args.file).resolve()),
        "output": str(written.resolve()),
        "format": fmt,
        "width": int(args.width),
        "height": int(args.height),
        "formula": struct.formula,
        "natoms": struct.natoms,
    }
    if args.json:
        print_json(payload)
    else:
        print(f"Rendered {struct.formula} ({args.width}x{args.height} {fmt.upper()}) -> {written}")
    return 0
