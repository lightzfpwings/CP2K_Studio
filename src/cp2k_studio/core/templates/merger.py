"""Lossless Multiwfn-style template merging preserving system geometry, cell, basis, and constraints."""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING, Optional

from cp2k_studio.core.inp import Document, KeyValueNode, SectionNode
from cp2k_studio.core.structure import apply_fixed_atoms_to_document, apply_structure_to_document

from .conflicts import sanitize_cp2k_template_conflicts

if TYPE_CHECKING:
    from cp2k_studio.core.structure import StructureData


def merge_predefined_document_preserving_system(
    predefined_doc: Document,
    current_doc: Optional[Document],
    current_structure: Optional[StructureData],
) -> Document:
    """Merge a predefined calculation `Document` while keeping Project Name, Structure, Basis Sets, and Cell."""
    merged = copy.deepcopy(predefined_doc)

    # 0. Preserve current GLOBAL.PROJECT / PROJECT_NAME (never managed or overwritten by templates)
    cur_global = current_doc.find_section("GLOBAL") if current_doc is not None else None
    new_global = merged.find_section("GLOBAL")
    if cur_global is not None and new_global is not None:
        cur_proj_kvs = [
            copy.deepcopy(ch)
            for ch in cur_global.children
            if isinstance(ch, KeyValueNode) and ch.canonical_key in ("PROJECT", "PROJECT_NAME")
        ]
        new_global.children = [
            ch
            for ch in new_global.children
            if not (
                isinstance(ch, KeyValueNode) and ch.canonical_key in ("PROJECT", "PROJECT_NAME")
            )
        ]
        if cur_proj_kvs:
            new_global.children = cur_proj_kvs + new_global.children

    cur_fe = current_doc.find_section("FORCE_EVAL") if current_doc is not None else None
    new_fe = merged.find_section("FORCE_EVAL")

    # 1. Preserve current BASIS_SET_FILE_NAME and POTENTIAL_FILE_NAME in &DFT if present
    cur_dft = cur_fe.find_section("DFT") if cur_fe is not None else None
    new_dft = new_fe.find_section("DFT") if new_fe is not None else None
    if cur_dft is not None and new_dft is not None:
        for file_kw in ("BASIS_SET_FILE_NAME", "POTENTIAL_FILE_NAME"):
            cur_kvs = [copy.deepcopy(kv) for kv in cur_dft.iter_keywords(file_kw)]
            if cur_kvs:
                new_dft.children = [
                    ch
                    for ch in new_dft.children
                    if not (isinstance(ch, KeyValueNode) and ch.canonical_key == file_kw)
                ]
                new_dft.children = cur_kvs + new_dft.children

    # 2. Preserve current &SUBSYS (&CELL 3x3 matrix, &COORD, &TOPOLOGY, &KIND basis/potentials) above &DFT
    cur_subsys = cur_fe.find_section("SUBSYS") if cur_fe is not None else None
    if new_fe is not None:
        if cur_subsys is not None:
            subsys_copy = copy.deepcopy(cur_subsys)
            replaced = False
            updated_children = []
            for ch in new_fe.children:
                if isinstance(ch, SectionNode) and ch.canonical_name == "SUBSYS":
                    if not replaced:
                        updated_children.append(subsys_copy)
                        replaced = True
                else:
                    updated_children.append(ch)
            if not replaced:
                updated_children.append(subsys_copy)
            new_fe.children = updated_children
        elif current_structure is not None and current_structure.natoms > 0:
            subsys = new_fe.find_section("SUBSYS")
            if subsys is not None:
                subsys.children = [
                    ch
                    for ch in subsys.children
                    if not (isinstance(ch, SectionNode) and ch.canonical_name == "KIND")
                ]
            apply_structure_to_document(merged, current_structure)

    # 3. Preserve active fixed-atom constraints (&MOTION/&CONSTRAINT/&FIXED_ATOMS)
    if current_structure is not None and current_structure.fixed_indices:
        comp = "XYZ"
        if current_doc is not None:
            cur_motion = current_doc.find_section("MOTION")
            cur_const = cur_motion.find_section("CONSTRAINT") if cur_motion is not None else None
            cur_fa = cur_const.find_section("FIXED_ATOMS") if cur_const is not None else None
            if cur_fa is not None:
                raw_comp = cur_fa.get_value("COMPONENTS_TO_FIX")
                if raw_comp and raw_comp.strip():
                    comp = raw_comp.strip().upper()
        apply_fixed_atoms_to_document(merged, sorted(current_structure.fixed_indices), components=comp)

    return sanitize_cp2k_template_conflicts(merged, structure=current_structure)
