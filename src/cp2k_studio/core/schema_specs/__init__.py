"""Aggregated CP2K 2026 official manual parameter specifications."""

from __future__ import annotations

from typing import Tuple

from .global_dft import GLOBAL_DFT_SPECS
from .motion import MOTION_SPECS
from .scf_kpoints import SCF_KPOINTS_SPECS
from .spec_model import BASIS_SET_FILE_OPTIONS, POTENTIAL_FILE_OPTIONS, ParamKind, ParamSpec
from .subsys_props import SUBSYS_PROPS_SPECS

CP2K_PARAM_SPECS: Tuple[ParamSpec, ...] = (
    GLOBAL_DFT_SPECS
    + SCF_KPOINTS_SPECS
    + MOTION_SPECS
    + SUBSYS_PROPS_SPECS
)

__all__ = [
    "BASIS_SET_FILE_OPTIONS",
    "CP2K_PARAM_SPECS",
    "POTENTIAL_FILE_OPTIONS",
    "ParamKind",
    "ParamSpec",
]
