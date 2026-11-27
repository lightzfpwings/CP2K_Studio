"""Allow launching CP2K Studio via `python -m cp2k_studio`."""

from __future__ import annotations

import sys

from cp2k_studio.app import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
