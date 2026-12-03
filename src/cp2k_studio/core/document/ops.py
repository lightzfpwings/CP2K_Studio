"""Preset, template, structure, and batch-parameter operations mixin for DocumentController."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from cp2k_studio.core.inp import Document, ExpandResult, delete_param, format_document, set_param
from cp2k_studio.core.io import export_structure_file, import_structure_file
from cp2k_studio.core.schema import keyword_aliases_for
from cp2k_studio.core.structure import (
    StructureData,
    apply_centered_cubic_cell,
    apply_fixed_atoms_to_document,
    apply_structure_to_document,
    is_structure_missing_periodicity,
    update_coordinates_in_document,
)

from .engine import PathLike
from .queries import prune_empty_optional_sections, resolve_alias_path_in_doc
from .state import ChangeEvent, SyncSource


class _ControllerOperationsMixin:
    """Template, preset, format/expand, structure bridge, and batch editing methods."""

    def apply_predefined_template(
        self,
        template_id: str,
        *,
        precision_id: Optional[str] = None,
        preserve_structure: bool = True,
        source: SyncSource = SyncSource.PRESET,
    ) -> str:
        """Apply a Calculation Mode + Precision template as a single undoable edit."""
        from cp2k_studio.core.templates import (
            build_template_document_text,
            get_precision_preset,
            get_predefined_template,
        )

        spec = get_predefined_template(template_id)
        if spec is None:
            raise ValueError(f"Unknown template id: {template_id}")
        proj = (
            self.state.detection.project
            if (self.state.detection and self.state.detection.project)
            else None
        )
        rendered = build_template_document_text(
            template_id,
            precision_id=precision_id,
            current_structure=self.state.structure if preserve_structure else None,
            current_doc=self.state.document if preserve_structure else None,
            project_name=proj,
            preserve_structure=preserve_structure,
        )
        prec_spec = get_precision_preset(precision_id) if precision_id else None
        desc = (
            f"Apply Template ({spec.short_en} · {prec_spec.name_en})"
            if prec_spec is not None
            else f"Apply Template ({spec.name_en})"
        )
        self._apply_new_text(
            rendered,
            source=source,
            description=desc,
        )
        return self.state.text

    def apply_predefined_document(
        self,
        predefined_doc: Document,
        *,
        description: str = "Apply Predefined Parameters",
        source: SyncSource = SyncSource.PRESET,
    ) -> bool:
        """Apply a customized predefined Document while preserving current Structure, Basis Sets & Cell."""
        from cp2k_studio.core.templates import merge_predefined_document_preserving_system

        merged = merge_predefined_document_preserving_system(
            predefined_doc,
            self.state.document,
            self.state.structure,
        )
        rendered = format_document(
            merged,
            self.engine.gui_format_options(preserve_comments=self.preserve_comments),
        )
        return self._apply_new_text(
            rendered,
            source=source,
            description=description,
        )

    def preview_format(self, *, preserve_comments: Optional[bool] = None) -> Tuple[str, str]:
        keep_comments = self.preserve_comments if preserve_comments is None else preserve_comments
        formatted = self.engine.format_text(
            self.state.text,
            file_path=self.state.file_path,
            preserve_comments=keep_comments,
        )
        diff = self.engine.unified_diff(
            self.state.text,
            formatted,
            label=self.state.display_name,
        )
        return formatted, diff

    def format_document(self, *, preserve_comments: Optional[bool] = None) -> bool:
        formatted, _ = self.preview_format(preserve_comments=preserve_comments)
        return self._apply_new_text(
            formatted,
            source=SyncSource.FORMAT,
            description="Format Document",
        )

    def expand_directives(self, *, raw: bool = False) -> ExpandResult:
        return self.engine.expand_text(
            self.state.text,
            file_path=self.state.file_path,
            raw=raw,
            preserve_comments=self.preserve_comments,
        )

    def apply_expanded_directives(self) -> ExpandResult:
        res = self.expand_directives(raw=False)
        self._apply_new_text(
            res.expanded_text,
            source=SyncSource.FORMAT,
            description="Expand Directives",
        )
        return res


    # ------------------------------------------------------------------
    # Structure-first operations (3D Viewport <-> CP2K AST)
    # ------------------------------------------------------------------
    def set_selected_atoms(self, indices: Sequence[int], *, source: SyncSource = SyncSource.VIEWPORT) -> None:
        n = self.state.structure.natoms
        cleaned: List[int] = []
        for idx in indices:
            if 0 <= idx < n and idx not in cleaned:
                cleaned.append(idx)
        if cleaned == self.state.selected_atom_indices:
            return
        self.state.selected_atom_indices = cleaned
        self._emit(
            ChangeEvent(
                source=source,
                description="Select Atoms",
                text_changed=False,
                ast_changed=False,
                structure_changed=False,
                diagnostics_changed=False,
                atom_selection_changed=True,
            )
        )

    def apply_structure(
        self,
        struct: StructureData,
        *,
        description: str = "Import Structure",
        source: SyncSource = SyncSource.VIEWPORT,
    ) -> StructureData:
        """Write a prepared StructureData losslessly into `&CELL`/`&COORD`/`&KIND`."""
        doc = self.engine.parse(self.state.text, file_path=self.state.file_path)
        apply_structure_to_document(doc, struct)
        rendered = format_document(
            doc, self.engine.gui_format_options(preserve_comments=self.preserve_comments)
        )
        self.state.selected_atom_indices = []
        self._apply_new_text(
            rendered,
            source=source,
            description=description,
            modified_paths=("FORCE_EVAL.SUBSYS.CELL", "FORCE_EVAL.SUBSYS.COORD"),
        )
        return self.state.structure

    def import_structure(
        self,
        path: PathLike,
        *,
        add_cubic_cell: bool = False,
        cell_padding: float = 5.0,
        source: SyncSource = SyncSource.VIEWPORT,
    ) -> StructureData:
        """Import any supported structure file and write lossless `&CELL`/`&COORD`/`&KIND` into document."""
        struct = import_structure_file(path)
        if add_cubic_cell and is_structure_missing_periodicity(struct):
            struct = apply_centered_cubic_cell(struct, padding=cell_padding)
        return self.apply_structure(
            struct,
            description=f"Import Structure ({Path(path).name})",
            source=source,
        )

    def export_structure(self, path: PathLike) -> Path:
        return export_structure_file(self.state.structure, path)

    def update_atom_positions(
        self,
        new_positions,
        *,
        description: str = "Transform Molecule",
        source: SyncSource = SyncSource.VIEWPORT,
    ) -> bool:
        """Update atomic coordinates losslessly in `&COORD` as a single undoable command."""
        doc = self.engine.parse(self.state.text, file_path=self.state.file_path)
        if not update_coordinates_in_document(doc, self.state.structure, new_positions):
            return False
        rendered = format_document(
            doc, self.engine.gui_format_options(preserve_comments=self.preserve_comments)
        )
        return self._apply_new_text(
            rendered,
            source=source,
            description=description,
            modified_paths=("FORCE_EVAL.SUBSYS.COORD",),
        )

    def set_fixed_atoms(
        self,
        indices_0based: Sequence[int],
        *,
        components: str = "XYZ",
        source: SyncSource = SyncSource.VIEWPORT,
    ) -> bool:
        doc = self.engine.parse(self.state.text, file_path=self.state.file_path)
        apply_fixed_atoms_to_document(doc, indices_0based, components=components)
        rendered = format_document(
            doc, self.engine.gui_format_options(preserve_comments=self.preserve_comments)
        )
        return self._apply_new_text(
            rendered,
            source=source,
            description="Update Fixed Atoms",
            modified_paths=("MOTION.CONSTRAINT.FIXED_ATOMS",),
        )

    def add_fixed_atoms(
        self,
        indices_0based: Sequence[int],
        *,
        components: Optional[str] = None,
        source: SyncSource = SyncSource.VIEWPORT,
    ) -> bool:
        """Cumulatively add atoms to `&FIXED_ATOMS` while preserving already fixed atoms."""
        natoms = self.state.structure.natoms
        new_indices = {i for i in indices_0based if 0 <= i < natoms}
        if not new_indices:
            return False
        merged = sorted(set(self.state.structure.fixed_indices) | new_indices)
        eff_components = components
        if not eff_components:
            existing_comp = self.get_parameter("MOTION.CONSTRAINT.FIXED_ATOMS.COMPONENTS_TO_FIX")
            eff_components = existing_comp.strip().upper() if existing_comp else "XYZ"
        return self.set_fixed_atoms(merged, components=eff_components, source=source)

    def remove_fixed_atoms(
        self,
        indices_0based: Sequence[int],
        *,
        components: Optional[str] = None,
        source: SyncSource = SyncSource.VIEWPORT,
    ) -> bool:
        """Remove specific atoms from `&FIXED_ATOMS` while keeping all other fixed atoms intact."""
        current = set(self.state.structure.fixed_indices)
        to_remove = set(indices_0based)
        remaining = sorted(current - to_remove)
        if len(remaining) == len(current):
            return False
        eff_components = components
        if not eff_components:
            existing_comp = self.get_parameter("MOTION.CONSTRAINT.FIXED_ATOMS.COMPONENTS_TO_FIX")
            eff_components = existing_comp.strip().upper() if existing_comp else "XYZ"
        return self.set_fixed_atoms(remaining, components=eff_components, source=source)

    def apply_batch_parameters(
        self,
        set_items: Sequence[Tuple[str, str]] = (),
        delete_paths: Sequence[str] = (),
        *,
        description: str = "Update Calculation Options",
        source: SyncSource = SyncSource.FORM,
    ) -> bool:
        """Atomically set/delete multiple parameters in a single undoable transaction."""
        doc = self.engine.parse(self.state.text, file_path=self.state.file_path)
        modified: List[str] = []
        for path_expr in delete_paths:
            deleted_any = False
            if "." in path_expr and not path_expr.upper().endswith(".@PARAM"):
                sec_part, _, kw = path_expr.rpartition(".")
                for alias in keyword_aliases_for(sec_part, kw):
                    if delete_param(doc, f"{sec_part}.{alias}", source="studio"):
                        deleted_any = True
            else:
                deleted_any = bool(delete_param(doc, path_expr, source="studio"))
            if deleted_any:
                modified.append(path_expr)
        for path_expr, value in set_items:
            target_path = resolve_alias_path_in_doc(self.engine, doc, path_expr)
            if set_param(doc, target_path, value, create_missing=True, source="studio"):
                modified.append(path_expr)
        rendered = format_document(
            doc, self.engine.gui_format_options(preserve_comments=self.preserve_comments)
        )
        return self._apply_new_text(
            rendered,
            source=source,
            description=description,
            modified_paths=tuple(modified),
        )

    def set_parameter(
        self,
        path_expr: str,
        value: str,
        *,
        source: SyncSource = SyncSource.FORM,
        create_missing: bool = True,
    ) -> bool:
        target_path = resolve_alias_path_in_doc(self.engine, self.state.document, path_expr)
        rendered, changes = self.engine.set_parameter(
            self.state.text,
            target_path,
            value,
            file_path=self.state.file_path,
            create_missing=create_missing,
            preserve_comments=self.preserve_comments,
        )
        if not changes and rendered == self.state.text:
            return False
        return self._apply_new_text(
            rendered,
            source=source,
            description=f"Set {path_expr}",
            modified_paths=(path_expr,),
        )

    def delete_parameter(
        self,
        path_expr: str,
        *,
        source: SyncSource = SyncSource.FORM,
        prune_empty_sections: bool = False,
    ) -> bool:
        doc = self.engine.parse(self.state.text, file_path=self.state.file_path)
        deleted_any = False
        if "." in path_expr and not path_expr.upper().endswith(".@PARAM"):
            sec_part, _, kw = path_expr.rpartition(".")
            for alias in keyword_aliases_for(sec_part, kw):
                if delete_param(doc, f"{sec_part}.{alias}", source="studio"):
                    deleted_any = True
        else:
            deleted_any = bool(delete_param(doc, path_expr, source="studio"))

        if not deleted_any:
            return False

        if prune_empty_sections and "." in path_expr:
            sec_part, _, _ = path_expr.rpartition(".")
            prune_empty_optional_sections(doc, sec_part)

        rendered = format_document(
            doc, self.engine.gui_format_options(preserve_comments=self.preserve_comments)
        )
        return self._apply_new_text(
            rendered,
            source=source,
            description=f"Delete {path_expr}",
            modified_paths=(path_expr,),
        )
