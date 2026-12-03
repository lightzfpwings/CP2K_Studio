"""Unified top-level file detection and structure/CP2K/volumetric I/O dispatcher.

Sits cleanly above `core.inp`, `core.structure`, and `core.volumetric` so none of those
domain packages depend cyclically on each other.
"""

from __future__ import annotations

from pathlib import Path

from cp2k_studio.core.inp import parse_text
from cp2k_studio.core.structure import (
    PathLike,
    StructureData,
    export_structure_file,
    extract_structure_from_document,
    is_cp2k_input_file,
    read_atomic_structure_file,
)
from cp2k_studio.core.volumetric import (
    is_cube_file,
    is_molden_file,
    parse_cube_file,
    parse_molden_file,
)


def detect_input_file_kind(path: PathLike) -> str:
    """Classify an input file as `'molden'`, `'cube'`, `'cp2k'`, or `'structure'`."""
    if is_molden_file(path):
        return "molden"
    if is_cube_file(path):
        return "cube"
    return "cp2k" if is_cp2k_input_file(path) else "structure"


def import_structure_file(path: PathLike) -> StructureData:
    """Import any supported structure, CP2K `.inp`, MOLDEN, or CUBE file into `StructureData`."""
    p = Path(path).resolve()

    if is_cp2k_input_file(p):
        raw = p.read_text(encoding="utf-8-sig", errors="replace")
        doc = parse_text(raw, file_path=str(p))
        struct = extract_structure_from_document(doc, base_dir=p.parent)
        if struct.natoms == 0 and not struct.has_cell:
            raise ValueError(f"No atomic structure found in CP2K input file: {p.name}")
        struct.source_note = f"Imported: {p.name}"
        return struct

    if is_molden_file(p):
        ds = parse_molden_file(p)
        ds.structure.source_note = f"Imported: {p.name}"
        return ds.structure

    if is_cube_file(p):
        ds = parse_cube_file(p)
        ds.structure.source_note = f"Imported: {p.name}"
        return ds.structure

    return read_atomic_structure_file(p)


__all__ = [
    "detect_input_file_kind",
    "export_structure_file",
    "import_structure_file",
]
