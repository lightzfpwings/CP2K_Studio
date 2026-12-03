"""PyInstaller frozen entry point for CP2K Studio."""

from __future__ import annotations

import multiprocessing
import os
import sys
from pathlib import Path


def _ensure_stdio() -> None:
    """Attach parent console for Windows CLI invocations, or redirect None stdio safely."""
    if sys.platform == "win32" and (sys.stdout is None or sys.stderr is None):
        try:
            from cp2k_studio.cli import should_dispatch_cli

            if should_dispatch_cli(sys.argv[1:]):
                import ctypes

                if ctypes.windll.kernel32.AttachConsole(-1):
                    if sys.stdout is None:
                        sys.stdout = open("CONOUT$", "w", encoding="utf-8", buffering=1)
                    if sys.stderr is None:
                        sys.stderr = open("CONOUT$", "w", encoding="utf-8", buffering=1)
                    if sys.stdin is None:
                        sys.stdin = open("CONIN$", "r", encoding="utf-8")
        except Exception:
            pass
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def _run_smoke_test() -> int:
    """Verify frozen bundle imports, bundled assets, CLI, VTK volumetric stack, and offscreen MainWindow."""
    from PySide6.QtWidgets import QApplication
    import ase.io  # noqa: F401
    import cp2k_studio.core.inp  # noqa: F401
    from cp2k_studio.cli import CLI_SUBCOMMANDS
    from vtkmodules.vtkFiltersCore import vtkFlyingEdges3D, vtkWindowedSincPolyDataFilter  # noqa: F401
    from vtkmodules.vtkImagingCore import vtkImageResize  # noqa: F401

    if "inspect" not in CLI_SUBCOMMANDS or "render" not in CLI_SUBCOMMANDS:
        raise RuntimeError("Headless CLI subcommands missing in frozen binary.")

    from cp2k_studio import __version__
    from cp2k_studio.core import CP2KEngine, DocumentController, get_color_pack_manager, get_language_manager
    from cp2k_studio.widgets.main_window import MainWindow, load_builtin_template
    from cp2k_studio.widgets.themes import load_app_icon

    app = QApplication.instance() or QApplication(["CP2K_Studio"])
    icon = load_app_icon()
    if icon.isNull():
        raise RuntimeError("Bundled app icon failed to load in frozen binary.")

    lang_mgr = get_language_manager()
    lang_codes = [p.code for p in lang_mgr.list_packs()]
    if "zh_CN" not in lang_codes:
        raise RuntimeError(f"Bundled zh_CN language pack missing; found: {lang_codes}")

    get_color_pack_manager()
    engine = CP2KEngine()
    controller = DocumentController(engine)
    win = MainWindow(controller)
    text = controller.state.text or load_builtin_template()
    if "&SUBSYS" not in text or "&DFT" not in text:
        raise RuntimeError("Built-in template failed to load in frozen binary.")
    win.close()
    app.processEvents()

    summary = f"SMOKE_OK CP2K Studio {__version__} langs={','.join(lang_codes)}"
    out_file = os.environ.get("CP2K_STUDIO_SMOKE_OUT", "").strip()
    if out_file:
        Path(out_file).write_text(summary + "\n", encoding="utf-8")
    print(summary, flush=True)
    return 0


def _main() -> int:
    multiprocessing.freeze_support()
    _ensure_stdio()

    if os.environ.get("CP2K_STUDIO_SMOKE_TEST") == "1":
        return _run_smoke_test()

    from cp2k_studio.app import main

    return main(sys.argv[1:])


if __name__ == "__main__":
    raise SystemExit(_main())
