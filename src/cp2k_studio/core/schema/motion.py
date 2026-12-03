"""Combined CP2K MOTION schema specs (optimization + molecular dynamics)."""

from __future__ import annotations

from typing import Tuple

from .motion_md import MOTION_MD_SPECS
from .motion_opt import MOTION_OPT_SPECS
from .spec_model import ParamSpec

MOTION_SPECS: Tuple[ParamSpec, ...] = MOTION_OPT_SPECS + MOTION_MD_SPECS
