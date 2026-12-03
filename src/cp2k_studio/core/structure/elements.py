"""Element radii, valence electron tables, and color-pack-aware visual resolution."""

from __future__ import annotations

from typing import Dict, Optional, Tuple

import numpy as np

from cp2k_studio.core.color_packs import DEFAULT_ELEMENT_HEX, get_color_pack_manager

_DEFAULT_RADIUS = 0.77
_DEFAULT_COLOR = (0.67, 0.53, 0.73)

MATTE_ELEMENT_HEX: Dict[str, str] = DEFAULT_ELEMENT_HEX

BALL_DISPLAY_RADII: Dict[str, float] = {
    "H": 0.21,
    "He": 0.24,
    "B": 0.34,
    "C": 0.35,
    "N": 0.36,
    "O": 0.37,
    "F": 0.34,
    "Si": 0.43,
    "P": 0.41,
    "S": 0.41,
    "Cl": 0.40,
    "Br": 0.43,
    "I": 0.46,
}

VDW_DISPLAY_RADII: Dict[str, float] = {
    "H": 1.10, "He": 1.40, "Li": 1.81, "Be": 1.53, "B": 1.92, "C": 1.70,
    "N": 1.55, "O": 1.52, "F": 1.47, "Ne": 1.54, "Na": 2.27, "Mg": 1.73,
    "Al": 1.84, "Si": 2.10, "P": 1.80, "S": 1.80, "Cl": 1.75, "Ar": 1.88,
    "K": 2.75, "Ca": 2.31, "Ti": 2.15, "Cr": 2.05, "Mn": 2.05, "Fe": 2.05,
    "Co": 2.00, "Ni": 2.00, "Cu": 2.00, "Zn": 2.10, "Br": 2.02, "Ag": 2.10,
    "I": 1.98, "Pt": 2.05, "Au": 2.10, "Pb": 2.02,
}

DEFAULT_GTH_Q: Dict[str, int] = {
    "H": 1, "He": 2, "Li": 3, "Be": 4, "B": 3, "C": 4, "N": 5, "O": 6, "F": 7, "Ne": 8,
    "Na": 9, "Mg": 10, "Al": 3, "Si": 4, "P": 5, "S": 6, "Cl": 7, "Ar": 8,
    "K": 9, "Ca": 10, "Ti": 12, "V": 13, "Cr": 14, "Mn": 15, "Fe": 16, "Co": 17,
    "Ni": 18, "Cu": 11, "Zn": 12, "Ga": 13, "Ge": 4, "As": 5, "Se": 6, "Br": 7,
    "Ag": 11, "Cd": 12, "In": 13, "Sn": 4, "I": 7, "Pt": 18, "Au": 11, "Pb": 4,
}

_ASE_DATA_CACHE: Optional[Tuple[Dict[str, int], np.ndarray, np.ndarray]] = None
_VISUALS_CACHE: Dict[Tuple[int, str], Tuple[float, Tuple[float, float, float]]] = {}


def get_ase_element_tables() -> Optional[Tuple[Dict[str, int], np.ndarray, np.ndarray]]:
    global _ASE_DATA_CACHE
    if _ASE_DATA_CACHE is not None:
        return _ASE_DATA_CACHE
    try:
        from ase.data import atomic_numbers, covalent_radii
        from ase.data.colors import jmol_colors

        _ASE_DATA_CACHE = (atomic_numbers, covalent_radii, jmol_colors)
        return _ASE_DATA_CACHE
    except Exception:
        return None


def get_element_visuals(symbol: str) -> Tuple[float, Tuple[float, float, float]]:
    """Return `(covalent_radius_angstrom, (r, g, b))` honoring the active ColorPack (O(1) cached)."""
    mgr = get_color_pack_manager()
    cache_key = (id(mgr.current_pack), symbol)
    cached = _VISUALS_CACHE.get(cache_key)
    if cached is not None:
        return cached

    cov_rad = _DEFAULT_RADIUS
    resolved_rgb = mgr.resolve_element_rgb(symbol)
    rgb = resolved_rgb if resolved_rgb is not None else _DEFAULT_COLOR

    tables = get_ase_element_tables()
    if tables is not None:
        atomic_numbers, covalent_radii, jmol_colors = tables
        z = atomic_numbers.get(symbol, 0)
        if z > 0:
            if z < len(covalent_radii) and covalent_radii[z] > 0.1:
                cov_rad = float(covalent_radii[z])
            if resolved_rgb is None:
                raw = tuple(float(c) for c in jmol_colors[z])
                luma = 0.2126 * raw[0] + 0.7152 * raw[1] + 0.0722 * raw[2]
                rgb = (
                    0.78 * raw[0] + 0.22 * luma,
                    0.78 * raw[1] + 0.22 * luma,
                    0.78 * raw[2] + 0.22 * luma,
                )

    if len(_VISUALS_CACHE) > 2048:
        _VISUALS_CACHE.clear()
    _VISUALS_CACHE[cache_key] = (cov_rad, rgb)
    return cov_rad, rgb


def get_display_radius(symbol: str, model: str) -> float:
    """Return schematic display radius (Å) for `ball-and-stick`, `space-filling`, or `stick`."""
    if model == "space-filling":
        if symbol in VDW_DISPLAY_RADII:
            return VDW_DISPLAY_RADII[symbol]
        cov_r, _ = get_element_visuals(symbol)
        return max(1.3, cov_r * 1.9)
    if model == "stick":
        return 0.13
    if model == "wireframe":
        return 0.0
    if symbol in BALL_DISPLAY_RADII:
        return BALL_DISPLAY_RADII[symbol]
    cov_r, _ = get_element_visuals(symbol)
    return min(0.46, max(0.28, cov_r * 0.34))
