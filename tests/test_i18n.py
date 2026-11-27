"""Tests for built-in English default UI and external language-pack extension system."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from cp2k_studio.core import (
    BUILTIN_LOCALE,
    DEFAULT_STRINGS,
    CP2KEngine,
    DocumentController,
    LanguageManager,
    load_language_pack_file,
    set_language_manager,
)
from cp2k_studio.widgets.main_window import MainWindow


def test_builtin_default_is_english_even_without_external_packs(tmp_path: Path) -> None:
    mgr = LanguageManager(
        search_dirs=[tmp_path / "empty_packs"],
        user_packs_dir=tmp_path / "user_packs",
        enable_entry_points=False,
    )
    assert mgr.current_code == BUILTIN_LOCALE
    assert mgr.is_cjk is False
    assert [p.code for p in mgr.list_packs()] == ["en"]
    assert mgr.translate("menu.file") == "File"
    assert mgr.translate("viewport.hud.bond", i=1, si="O", j=2, sj="H", d=0.96).startswith("Bond")


def test_external_zh_cn_pack_covers_all_default_keys() -> None:
    pack_path = Path(__file__).resolve().parents[1] / "language_packs" / "zh_CN.json"
    assert pack_path.is_file()
    pack = load_language_pack_file(pack_path)
    assert pack.code == "zh_CN"
    assert pack.is_cjk is True
    missing = set(DEFAULT_STRINGS.keys()) - set(pack.strings.keys())
    assert not missing, f"zh_CN external language pack missing keys: {sorted(missing)}"


def test_external_pack_install_fallback_and_template_export(tmp_path: Path) -> None:
    src_pack = tmp_path / "fr_FR.json"
    src_pack.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "code": "fr_FR",
                "name": "Français",
                "english_name": "French",
                "strings": {
                    "menu.file": "Fichier",
                    "toast.saved": "Enregistré {broken_placeholder}",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    user_dir = tmp_path / "user_lang_packs"
    mgr = LanguageManager(
        search_dirs=[],
        user_packs_dir=user_dir,
        enable_entry_points=False,
    )
    installed = mgr.install_pack_file(src_pack, activate=True)
    assert installed.code == "fr_FR"
    assert (user_dir / "fr_FR.json").is_file()
    assert mgr.current_code == "fr_FR"
    # Translated key works
    assert mgr.translate("menu.file") == "Fichier"
    # Missing key gracefully falls back to English
    assert mgr.translate("menu.edit") == "Edit"
    # Broken format placeholder safely falls back to English formatting
    assert mgr.translate("toast.saved", name="test.inp") == "Saved test.inp"

    # Exporting template writes all keys cleanly
    tpl = mgr.export_template(tmp_path / "template.json")
    data = json.loads(tpl.read_text(encoding="utf-8"))
    assert set(data["strings"].keys()) == set(DEFAULT_STRINGS.keys())

    # External packs cannot overwrite built-in 'en'
    bad_pack = tmp_path / "en.json"
    bad_pack.write_text(json.dumps({"code": "en", "strings": {}}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_language_pack_file(bad_pack)


def test_main_window_defaults_english_and_hot_switches_external_pack(qtbot, tmp_path: Path) -> None:
    repo_packs = Path(__file__).resolve().parents[1] / "language_packs"
    mgr = LanguageManager(
        search_dirs=[repo_packs],
        user_packs_dir=tmp_path / "user_packs",
        enable_entry_points=False,
    )
    set_language_manager(mgr)
    try:
        ctrl = DocumentController(CP2KEngine())
        win = MainWindow(
            controller=ctrl,
            initial_theme="light",
            language_manager=mgr,
            restore_settings=False,
            confirm_on_close=False,
        )
        qtbot.addWidget(win)
        win.show()

        # Default UI must be English
        assert mgr.current_code == "en"
        assert win.menu_file.title() == "File"
        assert win.btn_import.text() == "Import Structure"
        assert win.options_panel.tabs.tabText(0).replace("&&", "&") == "Task & DFT"
        assert win.structure_panel.btn_import.text() == "Import..."

        # Hot-switch to external zh_CN language pack
        win.action_switch_language("zh_CN")
        assert mgr.current_code == "zh_CN"
        assert win.menu_file.title() == "文件"
        assert win.btn_import.text() == "导入结构"
        assert win.options_panel.tabs.tabText(0) == "计算与泛函"
        assert win.structure_panel.btn_import.text() == "导入结构..."
        assert win.viewport.btn_rot_left.text() == "← 左"
        assert win.viewport.btn_rot_front.text() == "↺ 前"
        assert win.viewport.btn_rot_back.text() == "↻ 后"

        # Switch back to built-in English cleanly
        win.action_switch_language("en")
        assert mgr.current_code == "en"
        assert win.menu_file.title() == "File"
        assert win.options_panel.tabs.tabText(0).replace("&&", "&") == "Task & DFT"
        assert win.viewport.btn_rot_left.text() == "← Left"
    finally:
        mgr.set_language("en")
