"""Allow launching CP2K Studio GUI or headless CLI via `python -m cp2k_studio`."""

from __future__ import annotations

import sys

from cp2k_studio.cli import run_cli, should_dispatch_cli

if __name__ == "__main__":
    argv = sys.argv[1:]
    if should_dispatch_cli(argv):
        raise SystemExit(run_cli(argv, prog="cp2k-studio"))
    from cp2k_studio.app import main

    raise SystemExit(main(argv))
