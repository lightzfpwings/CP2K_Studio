"""Allow invoking the CP2K input CLI via `python -m cp2k_studio.tools`."""

from __future__ import annotations

import sys

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
