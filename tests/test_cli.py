"""End-to-end tests for CP2K Studio's complete headless CLI (`cp2k_studio.cli`)."""

from __future__ import annotations

import json
from pathlib import Path

from cp2k_studio.app import main as app_main
from cp2k_studio.cli import CLI_SUBCOMMANDS, run_cli, should_dispatch_cli
from cp2k_studio.core.color_packs import ColorPackManager, get_color_pack_manager, set_color_pack_manager
from cp2k_studio.core.i18n import LanguageManager, get_language_manager, set_language_manager
from cp2k_studio.core.templates import set_user_templates_path

SAMPLE_INP = """@SET PROJ water_cli
! Legacy comment
&GLOBAL
  PROJECT_NAME ${PROJ}
  RUN_TYPE ENERGY_AND_FORCES
  PRINT_LEVEL MEDIUM
&END GLOBAL
&FORCE_EVAL
  METHOD QUICKSTEP
  &DFT
    BASIS_SET_FILE_NAME BASIS_MOLOPT
    POTENTIAL_FILE_NAME GTH_POTENTIALS
    &MGRID
      CUTOFF 400
      RELATIVE_CUTOFF 50
    &END MGRID
    &SCF
      EPS_SCF 1.0E-6
    &END SCF
    &XC
      &XC_FUNCTIONAL PBE
      &END XC_FUNCTIONAL
    &END XC
  &END DFT
  &SUBSYS
    &CELL
      ABC 10.0 10.0 10.0
    &END CELL
    &COORD
      O  5.000000  5.000000  5.000000
      H  5.757000  5.586000  5.000000
      H  4.243000  5.586000  5.000000
    &END COORD
    &KIND O
      BASIS_SET DZVP-MOLOPT-SR-GTH-q6
      POTENTIAL GTH-PBE-q6
    &END KIND
    &KIND H
      BASIS_SET DZVP-MOLOPT-SR-GTH-q1
      POTENTIAL GTH-PBE-q1
    &END KIND
  &END SUBSYS
&END FORCE_EVAL
"""

SAMPLE_MOLDEN = """[Molden Format]
[Title]
H2 Minimal STO-3G
[Atoms] Angs
H  1  1   0.000000   0.000000  -0.370000
H  2  1   0.000000   0.000000   0.370000
[GTO]
 1 0
 s 2 1.00
   3.42525091  0.15432897
   0.62391373  0.53532814

 2 0
 s 2 1.00
   3.42525091  0.15432897
   0.62391373  0.53532814

[MO]
 Sym= 1a
 Ene= -0.5780
 Spin= Alpha
 Occup= 2.0
 1  0.5489
 2  0.5489
 Sym= 2a
 Ene= 0.6700
 Spin= Alpha
 Occup= 0.0
 1  0.8000
 2 -0.8000
"""


def test_cli_dispatch_detection_and_app_routing(capsys) -> None:
    assert should_dispatch_cli(["inspect", "a.inp"])
    assert should_dispatch_cli(["render", "mol.xyz", "-o", "out.png"])
    assert not should_dispatch_cli([])
    assert not should_dispatch_cli(["water.inp"])
    assert not should_dispatch_cli(["--theme", "dark"])
    assert {"inspect", "validate", "template", "schema", "structure", "volumetric", "render"} <= CLI_SUBCOMMANDS

    rc = app_main(["template", "list", "--json"])
    assert rc == 0
    data = json.loads(capsys.readouterr().out)
    assert any(m["id"] == "energy" for m in data["modes"])
    assert any(p["id"] == "standard" for p in data["precisions"])


def test_cli_inp_commands_end_to_end(tmp_path: Path, capsys) -> None:
    inp = tmp_path / "water.inp"
    inp.write_text(SAMPLE_INP, encoding="utf-8")

    # inspect --json
    assert run_cli(["inspect", str(inp), "--json"]) == 0
    ins = json.loads(capsys.readouterr().out)
    assert ins["project"] == "water_cli"
    assert ins["structure"]["formula"] == "H2O"
    assert ins["structure"]["natoms"] == 3

    # validate valid file
    assert run_cli(["validate", str(inp), "--json"]) == 0
    val = json.loads(capsys.readouterr().out)
    assert val["ok"] is True
    assert val["error_count"] == 0

    # validate broken file -> exit code 1
    bad = tmp_path / "bad.inp"
    bad.write_text("&GLOBAL\n  PROJECT broken\n", encoding="utf-8")
    assert run_cli(["validate", str(bad)]) == 1
    capsys.readouterr()

    # format --strip-comments -o
    fmt_out = tmp_path / "formatted.inp"
    assert run_cli(["format", str(inp), "--strip-comments", "-o", str(fmt_out)]) == 0
    assert "! Legacy comment" not in fmt_out.read_text(encoding="utf-8")
    capsys.readouterr()

    # abbreviate -o
    abbr_out = tmp_path / "abbr.inp"
    assert run_cli(["abbreviate", str(inp), "-o", str(abbr_out)]) == 0
    abbr_text = abbr_out.read_text(encoding="utf-8")
    assert "METHOD QS  # QUICKSTEP" in abbr_text
    assert "REL_CUTOFF 50  # RELATIVE_CUTOFF" in abbr_text
    capsys.readouterr()

    # expand with --var override
    inc = tmp_path / "inc.inp"
    inc.write_text("@SET A 10\n&GLOBAL\n  PROJECT ${PNAME}\n&END GLOBAL\n", encoding="utf-8")
    assert run_cli(["expand", str(inc), "--var", "PNAME=cli_override", "--json"]) == 0
    exp = json.loads(capsys.readouterr().out)
    assert "PROJECT cli_override" in exp["expanded_text"]

    # param get / set / delete
    assert run_cli(["param", "get", str(inp), "FORCE_EVAL.DFT.MGRID.CUTOFF"]) == 0
    assert capsys.readouterr().out.strip() == "400"

    assert run_cli(["param", "set", str(inp), "FORCE_EVAL.DFT.MGRID.CUTOFF", "650", "-i"]) == 0
    assert run_cli(["param", "get", str(inp), "FORCE_EVAL.DFT.MGRID.CUTOFF"]) == 0
    assert capsys.readouterr().out.strip() == "650"

    assert run_cli(["param", "delete", str(inp), "FORCE_EVAL.DFT.MGRID.REL_CUTOFF", "-i"]) == 0
    assert run_cli(["param", "get", str(inp), "FORCE_EVAL.DFT.MGRID.RELATIVE_CUTOFF"]) == 1
    capsys.readouterr()

    # ast --json
    assert run_cli(["ast", str(inp), "--json"]) == 0
    ast_data = json.loads(capsys.readouterr().out)
    assert len(ast_data["children"]) >= 2


def test_cli_templates_and_schema_commands(tmp_path: Path, capsys) -> None:
    xyz = tmp_path / "h2.xyz"
    xyz.write_text("2\nH2\nH 0.0 0.0 0.0\nH 0.0 0.0 0.74\n", encoding="utf-8")
    out_inp = tmp_path / "gen_geo.inp"

    set_user_templates_path(tmp_path / "user_templates.json")
    try:
        assert (
            run_cli([
                "template",
                "generate",
                "geo_opt",
                "--precision",
                "accurate",
                "--structure",
                str(xyz),
                "--cubic-cell",
                "6.0",
                "--project",
                "h2_opt",
                "--abbreviate",
                "-o",
                str(out_inp),
            ])
            == 0
        )
        gen = out_inp.read_text(encoding="utf-8")
        assert "h2_opt" in gen
        assert "GEO_OPT" in gen
        assert "&COORD" in gen
        assert "&CELL" in gen
        assert run_cli(["template", "reset", "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["reset"] is True
    finally:
        set_user_templates_path(None)

    assert run_cli(["schema", "sections", "--json"]) == 0
    sec_data = json.loads(capsys.readouterr().out)
    assert "FORCE_EVAL.DFT.MGRID" in sec_data["sections"]

    assert run_cli(["schema", "search", "cutoff", "--json"]) == 0
    srch = json.loads(capsys.readouterr().out)
    assert srch["count"] >= 2

    assert run_cli(["schema", "info", "FORCE_EVAL.DFT.MGRID.CUTOFF", "--json"]) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["default"] == "280 Ry"

    assert run_cli(["schema", "basis", "O", "--json"]) == 0
    assert "DZVP-MOLOPT-SR-GTH-q6" in json.loads(capsys.readouterr().out)["basis_sets"]

    assert run_cli(["schema", "potential", "O", "--xc", "PBE", "--json"]) == 0
    assert "GTH-PBE-q6" in json.loads(capsys.readouterr().out)["potentials"]


def test_cli_structure_and_packs_commands(tmp_path: Path, capsys) -> None:
    inp = tmp_path / "water.inp"
    inp.write_text(SAMPLE_INP, encoding="utf-8")

    # structure info
    assert run_cli(["structure", "info", str(inp), "--json"]) == 0
    sinfo = json.loads(capsys.readouterr().out)
    assert sinfo["formula"] == "H2O"
    assert sinfo["bonds_count"] == 2

    # structure convert (.inp -> .xyz -> .inp with cubic cell)
    xyz_out = tmp_path / "water.xyz"
    assert run_cli(["structure", "convert", str(inp), str(xyz_out)]) == 0
    assert xyz_out.is_file()
    capsys.readouterr()

    inp2 = tmp_path / "water_rebuilt.inp"
    assert run_cli(["structure", "convert", str(xyz_out), str(inp2), "--cubic-cell", "5.0"]) == 0
    assert "&CELL" in inp2.read_text(encoding="utf-8")
    capsys.readouterr()

    # structure measure (distance & angle)
    assert run_cli(["structure", "measure", str(inp), "--atoms", "1,2", "--json"]) == 0
    dist = json.loads(capsys.readouterr().out)
    assert dist["kind"] == "distance"
    assert 0.90 < dist["value"] < 1.05

    assert run_cli(["structure", "measure", str(inp), "--atoms", "2,1,3", "--json"]) == 0
    ang = json.loads(capsys.readouterr().out)
    assert ang["kind"] == "angle"
    assert 100.0 < ang["value"] < 110.0

    # structure fix / unfix / clear
    assert run_cli(["structure", "fix", str(inp), "--atoms", "1,2", "--components", "XY", "-i"]) == 0
    assert "&FIXED_ATOMS" in inp.read_text(encoding="utf-8")
    assert run_cli(["structure", "fix", str(inp), "--unfix", "2", "-i"]) == 0
    assert run_cli(["structure", "info", str(inp), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["fixed_count"] == 1
    assert run_cli(["structure", "fix", str(inp), "--clear", "-i"]) == 0
    assert run_cli(["structure", "info", str(inp), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["fixed_count"] == 0

    # packs list / export-template / install (isolated managers)
    prev_lang = get_language_manager()
    prev_color = get_color_pack_manager()
    try:
        set_language_manager(LanguageManager(search_dirs=[], user_packs_dir=tmp_path / "lang", enable_entry_points=False))
        set_color_pack_manager(ColorPackManager(search_dirs=[], user_packs_dir=tmp_path / "color", enable_entry_points=False))

        assert run_cli(["packs", "list", "--json"]) == 0
        plist = json.loads(capsys.readouterr().out)
        assert any(p["code"] == "en" for p in plist["language_packs"])
        assert any(p["id"] == "default" for p in plist["color_packs"])

        tpl_color = tmp_path / "my_colors.json"
        assert run_cli(["packs", "export-template", str(tpl_color), "--kind", "color"]) == 0
        assert tpl_color.is_file()
        capsys.readouterr()

        assert run_cli(["packs", "install", str(tpl_color), "--kind", "color", "--json"]) == 0
        inst = json.loads(capsys.readouterr().out)
        assert inst["id"] == "my_custom_colors"
    finally:
        set_language_manager(prev_lang)
        set_color_pack_manager(prev_color)


def test_cli_volumetric_and_headless_render(tmp_path: Path, capsys) -> None:
    mld = tmp_path / "h2.molden"
    mld.write_text(SAMPLE_MOLDEN, encoding="utf-8")
    cube_out = tmp_path / "h2_homo.cube"

    # volumetric info on molden
    assert run_cli(["volumetric", "info", str(mld), "--json"]) == 0
    vinfo = json.loads(capsys.readouterr().out)
    assert vinfo["kind"] == "molden"
    assert len(vinfo["orbitals"]) == 2

    # volumetric eval + export cube
    assert run_cli(["volumetric", "eval", str(mld), "--mo", "homo", "--quality", "fast", "-o", str(cube_out), "--json"]) == 0
    ev = json.loads(capsys.readouterr().out)
    assert cube_out.is_file()
    assert ev["positive_triangles"] > 0

    # volumetric info on generated cube
    assert run_cli(["volumetric", "info", str(cube_out), "--json"]) == 0
    cinfo = json.loads(capsys.readouterr().out)
    assert cinfo["kind"] == "cube"
    assert cinfo["natoms"] == 2

    # headless render PNG + PDF with orbital overlay & camera transforms
    png_out = tmp_path / "h2_orbital.png"
    assert (
        run_cli([
            "render",
            str(mld),
            "-o",
            str(png_out),
            "--mo",
            "homo",
            "--iso-grid",
            "fast",
            "--width",
            "640",
            "--height",
            "480",
            "--scale",
            "1.0",
            "--labels",
            "--axes",
            "--overlay",
            "--view",
            "+z",
            "--rotate",
            "right:25",
            "--font-scale",
            "115%",
            "--json",
        ])
        == 0
    )
    rinfo = json.loads(capsys.readouterr().out)
    assert png_out.is_file() and png_out.stat().st_size > 1000
    assert rinfo["format"] == "png"

    pdf_out = tmp_path / "h2_vector.pdf"
    assert (
        run_cli([
            "render",
            str(mld),
            "-o",
            str(pdf_out),
            "--width",
            "640",
            "--height",
            "480",
            "--theme",
            "dark",
            "--background",
            "theme",
            "--style",
            "space-filling",
        ])
        == 0
    )
    assert pdf_out.is_file() and pdf_out.stat().st_size > 1000
    capsys.readouterr()
