"""Modular atomic structure bridge (models, parsers, CP2K AST sync, periodic topology)."""

from __future__ import annotations

from .cp2k_sync import (
    apply_fixed_atoms_to_document,
    apply_structure_to_document,
    extract_structure_from_document,
    update_coordinates_in_document,
)
from .models import (
    BALL_DISPLAY_RADII,
    BOHR_TO_ANGSTROM,
    MATTE_ELEMENT_HEX,
    VDW_DISPLAY_RADII,
    DisplayScene,
    PathLike,
    StructureData,
    _DEFAULT_GTH_Q,
    format_fixed_atoms_list,
    get_display_radius,
    get_element_visuals,
    measure_angle,
    measure_dihedral,
    measure_distance,
    parse_fixed_atoms_list,
)
from .parsers import (
    apply_centered_cubic_cell,
    compute_non_periodic_cubic_cell_size,
    detect_input_file_kind,
    export_structure_file,
    import_structure_file,
    is_cp2k_input_file,
    is_structure_missing_periodicity,
)
from .topology import (
    build_display_scene,
    compute_bonds,
    compute_component_unwrap_shifts,
    compute_periodic_bonds,
    find_molecule_component,
    should_auto_complete_bonds,
)

__all__ = [
    "BALL_DISPLAY_RADII",
    "BOHR_TO_ANGSTROM",
    "MATTE_ELEMENT_HEX",
    "VDW_DISPLAY_RADII",
    "DisplayScene",
    "PathLike",
    "StructureData",
    "_DEFAULT_GTH_Q",
    "apply_centered_cubic_cell",
    "apply_fixed_atoms_to_document",
    "apply_structure_to_document",
    "build_display_scene",
    "compute_bonds",
    "compute_component_unwrap_shifts",
    "compute_non_periodic_cubic_cell_size",
    "compute_periodic_bonds",
    "detect_input_file_kind",
    "export_structure_file",
    "extract_structure_from_document",
    "find_molecule_component",
    "format_fixed_atoms_list",
    "get_display_radius",
    "get_element_visuals",
    "import_structure_file",
    "is_cp2k_input_file",
    "is_structure_missing_periodicity",
    "measure_angle",
    "measure_dihedral",
    "measure_distance",
    "parse_fixed_atoms_list",
    "should_auto_complete_bonds",
    "update_coordinates_in_document",
]
