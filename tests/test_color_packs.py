"""Tests for the external atom color-pack extension system."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from cp2k_studio.app import build_arg_parser
from cp2k_studio.core import (
    BUILTIN_COLOR_PACK_ID,
    DEFAULT_BOND_HEX,
    DEFAULT_ELEMENT_HEX,
    ColorPackManager,
    CP2KEngine,
    DocumentController,
    get_element_visuals,
    load_color_pack_file,
    set_color_pack_manager,
)
from cp2k_studio.widgets.main_window import MainWindow


def test_builtin_ships_only_default_pack_without_bundled_extras(tmp_path: Path) -> None:
    repo_color_dir = Path(__file__).resolve().parents[1] / "color_packs"
    mgr = ColorPackManager(
        search_dirs=[repo_color_dir],
        user_packs_dir=tmp_path / "user_color_packs",
        enable_entry_points=False,
    )
    # Extra color packs must be downloaded separately; repo ships only built-in 'default'
    assert mgr.current_id == BUILTIN_COLOR_PACK_ID
    assert [p.pack_id for p in mgr.list_packs()] == [BUILTIN_COLOR_PACK_ID]
    assert mgr.list_external_packs() == []
    assert mgr.resolve_element_hex("O") == DEFAULT_ELEMENT_HEX["O"]
    assert mgr.resolve_bond_hex() == (
        DEFAULT_BOND_HEX["light"],
        DEFAULT_BOND_HEX["mid"],
        DEFAULT_BOND_HEX["dark"],
    )


def test_install_partial_color_pack_formats_validation_and_template(tmp_path: Path) -> None:
    src = tmp_path / "vesta_demo.json"
    src.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "id": "vesta_demo",
                "name": "VESTA Demo",
                "description": "Downloaded test color pack",
                "version": "1.2.0",
                "author": "Community",
                "colors": {
                    "c": "#202020",
                    "o": "#f00",
                    "n": [0.0, 0.2, 1.0],
                    "fe": [255, 128, 0],
                },
                "bond_colors": {"light": "#CCCCCC", "mid": "#999999", "dark": "#555555"},
            }
        ),
        encoding="utf-8",
    )

    user_dir = tmp_path / "user_colors"
    mgr = ColorPackManager(search_dirs=[], user_packs_dir=user_dir, enable_entry_points=False)
    installed = mgr.install_pack_file(src, activate=True)
    assert installed.pack_id == "vesta_demo"
    assert (user_dir / "vesta_demo.json").is_file()
    assert mgr.current_id == "vesta_demo"

    # Normalized overrides (#RRGGBB, #RGB, float RGB, 0-255 RGB)
    assert mgr.resolve_element_hex("C") == "#202020"
    assert mgr.resolve_element_hex("O") == "#FF0000"
    assert mgr.resolve_element_hex("N") == "#0033FF"
    assert mgr.resolve_element_hex("Fe") == "#FF8000"
    # Omitted element gracefully falls back to built-in Matte Ceramic
    assert mgr.resolve_element_hex("H") == DEFAULT_ELEMENT_HEX["H"]
    assert mgr.resolve_bond_hex() == ("#CCCCCC", "#999999", "#555555")

    # Exported template contains all built-in elements and bond stops
    tpl = mgr.export_template(tmp_path / "color_template.json")
    tpl_data = json.loads(tpl.read_text(encoding="utf-8"))
    assert set(tpl_data["colors"].keys()) == set(DEFAULT_ELEMENT_HEX.keys())
    assert set(tpl_data["bond_colors"].keys()) == {"light", "mid", "dark"}

    # External packs cannot overwrite built-in 'default' or use invalid hex colors
    bad_id = tmp_path / "default.json"
    bad_id.write_text(json.dumps({"id": "default", "colors": {"C": "#000000"}}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_color_pack_file(bad_id)

    bad_hex = tmp_path / "bad_hex.json"
    bad_hex.write_text(json.dumps({"id": "bad_hex", "colors": {"C": "not-a-color"}}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_color_pack_file(bad_hex)


def test_main_window_hot_switches_external_color_pack_and_cli_flags(qtbot, tmp_path: Path) -> None:
    pack_file = tmp_path / "neon_lab.json"
    pack_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "id": "neon_lab",
                "name": "Neon Lab",
                "colors": {
                    "O": "#00FF88",
                    "H": "#FF00AA",
                },
            }
        ),
        encoding="utf-8",
    )

    mgr = ColorPackManager(
        search_dirs=[tmp_path],
        user_packs_dir=tmp_path / "user_colors",
        enable_entry_points=False,
    )
    set_color_pack_manager(mgr)
    try:
        ctrl = DocumentController(CP2KEngine(no_default_discovery=True))
        win = MainWindow(
            controller=ctrl,
            initial_theme="light",
            color_manager=mgr,
            restore_settings=False,
            confirm_on_close=False,
        )
        qtbot.addWidget(win)
        win.show()

        assert win.menu_color_pack.title() == "Atom Colors"
        assert "neon_lab" in win._color_actions
        assert mgr.current_id == BUILTIN_COLOR_PACK_ID

        _, rgb_o_default = get_element_visuals("O")
        assert rgb_o_default[0] > 0.75 and rgb_o_default[1] < 0.4  # built-in warm red

        # Hot-switch to external downloaded pack
        win.action_switch_color_pack("neon_lab")
        assert mgr.current_id == "neon_lab"
        assert win._color_actions["neon_lab"].isChecked()
        _, rgb_o_neon = get_element_visuals("O")
        assert rgb_o_neon == pytest.approx((0.0, 1.0, 136 / 255.0), abs=1e-3)

        # Render frame cleanly with custom pack active
        img = win.viewport._matte_canvas.grab().toImage()
        assert not img.isNull()

        # Switch back to built-in default
        win.action_switch_color_pack(BUILTIN_COLOR_PACK_ID)
        assert mgr.current_id == BUILTIN_COLOR_PACK_ID
        _, rgb_o_restored = get_element_visuals("O")
        assert rgb_o_restored == pytest.approx(rgb_o_default, abs=1e-4)

        # CLI flags parse cleanly
        args = build_arg_parser().parse_args(["--color-pack", str(pack_file), "--color-scheme", "neon_lab"])
        assert args.color_pack == str(pack_file)
        assert args.color_scheme == "neon_lab"
    finally:
        set_color_pack_manager(ColorPackManager(search_dirs=[], enable_entry_points=False))
