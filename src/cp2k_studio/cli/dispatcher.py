"""Unified argparse dispatcher for CP2K Studio's headless CLI."""

from __future__ import annotations

import argparse
import sys
from typing import Optional, Sequence

from cp2k_studio import __version__

from .cmd_inp import register_inp_commands
from .cmd_structure import register_structure_and_pack_commands
from .cmd_templates import register_template_and_schema_commands
from .cmd_volumetric import register_volumetric_and_render_commands

CLI_SUBCOMMANDS = frozenset({
    "inspect",
    "validate",
    "format",
    "abbreviate",
    "expand",
    "param",
    "ast",
    "template",
    "schema",
    "structure",
    "packs",
    "volumetric",
    "render",
})


def build_cli_parser(prog: str = "cp2k-studio-cli") -> argparse.ArgumentParser:
    """Build the top-level CP2K Studio CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog=prog,
        description="CP2K Studio CLI — headless CP2K input, template, schema, structure, orbital, and 3D rendering suite.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"CP2K Studio {__version__}",
    )
    subparsers = parser.add_subparsers(dest="command", metavar="<command>", required=True)
    register_inp_commands(subparsers)
    register_template_and_schema_commands(subparsers)
    register_structure_and_pack_commands(subparsers)
    register_volumetric_and_render_commands(subparsers)
    return parser


def should_dispatch_cli(argv: Optional[Sequence[str]]) -> bool:
    """Return True if `argv` targets a headless CLI subcommand instead of launching the GUI."""
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        return False
    first = args[0]
    return first in CLI_SUBCOMMANDS


def run_cli(argv: Optional[Sequence[str]] = None, *, prog: str = "cp2k-studio-cli") -> int:
    """Parse arguments and execute the selected headless CLI command."""
    parser = build_cli_parser(prog=prog)
    try:
        ns = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2

    handler = getattr(ns, "handler", None)
    if handler is None:
        parser.print_help()
        return 2
    try:
        return int(handler(ns))
    except (FileNotFoundError, ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Console entry point for `cp2k-studio-cli`."""
    return run_cli(argv, prog="cp2k-studio-cli")
