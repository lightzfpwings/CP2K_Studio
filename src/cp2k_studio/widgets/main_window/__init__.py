"""Structure-First editorial main window package for CP2K Studio."""

from __future__ import annotations

from .io_actions import load_builtin_template
from .layout import _install_clean_dock_header
from .window import MainWindow

__all__ = ["MainWindow", "load_builtin_template", "_install_clean_dock_header"]
