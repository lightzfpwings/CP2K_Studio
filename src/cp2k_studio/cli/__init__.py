"""Headless CLI package exposing every CP2K Studio capability from the terminal."""

from __future__ import annotations

from .dispatcher import (
    CLI_SUBCOMMANDS,
    build_cli_parser,
    main,
    run_cli,
    should_dispatch_cli,
)

__all__ = [
    "CLI_SUBCOMMANDS",
    "build_cli_parser",
    "main",
    "run_cli",
    "should_dispatch_cli",
]
