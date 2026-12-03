"""Atomic structure domain package (models, elements, format I/O, CP2K AST sync, periodic topology)."""

from __future__ import annotations

from .bonds import (
    compute_bonds,
    compute_component_unwrap_shifts,
    compute_periodic_bonds,
    find_molecule_component,
)
from .cp2k_sync import extract_structure_from_document
from .cp2k_writer import (
    apply_fixed_atoms_to_document,
    apply_structure_to_document,
    update_coordinates_in_document,
)
from .elements import (
    BALL_DISPLAY_RADII,
    DEFAULT_GTH_Q,
    MATTE_ELEMENT_HEX,
    VDW_DISPLAY_RADII,
    get_display_radius,
    get_element_visuals,
)
from .formats import (
    apply_centered_cubic_cell,
    compute_non_periodic_cubic_cell_size,
    export_structure_file,
    is_cp2k_input_file,
    is_structure_missing_periodicity,
    read_atomic_structure_file,
)
from .models import (
    BOHR_TO_ANGSTROM,
    DisplayScene,
    PathLike,
    StructureData,
    format_fixed_atoms_list,
    measure_angle,
    measure_dihedral,
    measure_distance,
    parse_fixed_atoms_list,
)
from .topology import build_display_scene, should_auto_complete_bonds

__all__ = [
    "BALL_DISPLAY_RADII",
    "BOHR_TO_ANGSTROM",
    "DEFAULT_GTH_Q",
    "MATTE_ELEMENT_HEX",
    "VDW_DISPLAY_RADII",
    "DisplayScene",
    "PathLike",
    "StructureData",
    "apply_centered_cubic_cell",
    "apply_fixed_atoms_to_document",
    "apply_structure_to_document",
    "build_display_scene",
    "compute_bonds",
    "compute_component_unwrap_shifts",
    "compute_non_periodic_cubic_cell_size",
    "compute_periodic_bonds",
    "export_structure_file",
    "extract_structure_from_document",
    "find_molecule_component",
    "format_fixed_atoms_list",
    "get_display_radius",
    "get_element_visuals",
    "is_cp2k_input_file",
    "is_structure_missing_periodicity",
    "measure_angle",
    "measure_dihedral",
    "measure_distance",
    "parse_fixed_atoms_list",
    "read_atomic_structure_file",
    "should_auto_complete_bonds",
    "update_coordinates_in_document",
]
