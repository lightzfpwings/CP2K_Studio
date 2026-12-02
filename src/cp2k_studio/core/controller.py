"""Single-source-of-truth DocumentController mediating editor, AST, forms, and presets."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple

from cp2k_studio.tools import Document, KeyValueNode, SectionNode, delete_param, format_document
from cp2k_studio.tools.patcher import _parse_path_segments, _resolve_sections

from cp2k_studio.core.commands import CommandStack, EditCommand
from cp2k_studio.core.controller_ops import _ControllerOperationsMixin
from cp2k_studio.core.cp2k_abbreviations import (
    apply_cp2k_abbreviations,
    canonical_schema_keyword,
    keyword_aliases_for,
)
from cp2k_studio.core.engine import CP2KEngine, PathLike
from cp2k_studio.core.state import ChangeEvent, ProjectState, SyncSource
from cp2k_studio.core.structure_bridge import StructureData, extract_structure_from_document


Listener = Callable[[ChangeEvent], None]


class DocumentController(_ControllerOperationsMixin):
    """Coordinates all edits to the active CP2K document with loop-free synchronization."""

    def __init__(
        self,
        engine: Optional[CP2KEngine] = None,
        *,
        max_undo: int = 200,
        preserve_comments: bool = True,
        use_abbreviations: bool = False,
    ) -> None:
        self.engine = engine or CP2KEngine()
        self.preserve_comments = preserve_comments
        self.use_abbreviations = use_abbreviations
        self.state = ProjectState()
        self.undo_stack = CommandStack(max_depth=max_undo)
        self._listeners: List[Listener] = []
        self._dispatching = False

    # ------------------------------------------------------------------
    # Subscription management
    # ------------------------------------------------------------------
    def add_listener(self, callback: Listener) -> None:
        if callback not in self._listeners:
            self._listeners.append(callback)

    def remove_listener(self, callback: Listener) -> None:
        if callback in self._listeners:
            self._listeners.remove(callback)

    def _emit(self, event: ChangeEvent) -> None:
        if self._dispatching:
            return
        self._dispatching = True
        try:
            for listener in list(self._listeners):
                listener(event)
        finally:
            self._dispatching = False

    # ------------------------------------------------------------------
    # Internal parse + validate pipeline
    # ------------------------------------------------------------------
    @staticmethod
    def _structure_sig(st: StructureData) -> Tuple:
        return (
            st.natoms,
            tuple(st.symbols),
            tuple(st.kinds),
            st.pbc,
            frozenset(st.fixed_indices),
            tuple(st.charges),
            st.source_note,
            st.positions.tobytes() if st.natoms else b"",
            st.cell.tobytes() if (st.has_cell and st.cell is not None) else b"",
        )

    def _rebuild_derived_state(self) -> bool:
        """Parse & validate active document, returning True iff the atomic structure changed."""
        prev_sig = self._structure_sig(self.state.structure)
        file_path = self.state.file_path
        text = self.state.text
        doc = self.engine.parse(text, file_path=file_path)
        val = self.engine.validate(text, file_path=file_path)
        base_dir = file_path.parent if file_path is not None else None
        struct = extract_structure_from_document(doc, base_dir=base_dir)
        self.state.document = doc
        self.state.ast_dict = self.engine.to_ast_dict(doc)
        self.state.structure = struct
        self.state.selected_atom_indices = [
            i for i in self.state.selected_atom_indices if 0 <= i < struct.natoms
        ]
        self.state.detection = val.detection
        self.state.diagnostics = list(val.diagnostics)
        self.state.variables = dict(val.variables)
        self.state.included_files = list(val.included_files)
        return self._structure_sig(struct) != prev_sig

    def _apply_text_policies(
        self,
        text: str,
        *,
        file_path: Optional[PathLike] = None,
        strip_comments: bool = False,
    ) -> str:
        out = text.replace("\r\n", "\n")
        if strip_comments and out.strip():
            out = self.engine.strip_comments(out, file_path=file_path)
        if self.use_abbreviations and out.strip():
            out = apply_cp2k_abbreviations(out, preserve_other_comments=self.preserve_comments)
        return out

    def _resolve_alias_path_in_doc(self, doc, path_expr: str) -> str:
        """If an official CP2K alias already exists in `doc`, target it to prevent duplicate lines."""
        if doc is None or "." not in path_expr:
            return path_expr
        sec_part, _, kw = path_expr.rpartition(".")
        if kw.strip().upper() == "@PARAM":
            return path_expr
        if self.engine.get_parameter(doc, path_expr) is not None:
            return path_expr
        for alias in keyword_aliases_for(sec_part, kw):
            cand = f"{sec_part}.{alias}"
            if self.engine.get_parameter(doc, cand) is not None:
                return cand
        return path_expr

    def set_use_abbreviations(self, enabled: bool, *, apply_now: bool = True) -> bool:
        """Enable or disable live CP2K official abbreviations with inline `# original` comments."""
        self.use_abbreviations = bool(enabled)
        if not apply_now or not self.state.text.strip():
            return False
        if self.use_abbreviations:
            updated = self._apply_text_policies(
                self.state.text,
                file_path=self.state.file_path,
                strip_comments=(not self.preserve_comments),
            )
            return self._apply_new_text(
                updated,
                source=SyncSource.FORMAT,
                description="Enable CP2K Abbreviations",
            )
        if not self.preserve_comments:
            cleaned = self.engine.strip_comments(self.state.text, file_path=self.state.file_path)
            return self._apply_new_text(
                cleaned,
                source=SyncSource.FORMAT,
                description="Disable CP2K Abbreviations",
            )
        return False

    # ------------------------------------------------------------------
    # Document lifecycle
    # ------------------------------------------------------------------
    def new_document(self, text: str = "", *, file_path: Optional[PathLike] = None) -> None:
        normalized = text.replace("\r\n", "\n").lstrip("\ufeff")
        resolved_path = Path(file_path).resolve() if file_path is not None else None
        normalized = self._apply_text_policies(
            normalized,
            file_path=resolved_path,
            strip_comments=(not self.preserve_comments),
        )
        self.state.file_path = resolved_path
        self.state.text = normalized
        self.state.saved_text = normalized
        self.state.selected_section_path = None
        self.undo_stack.clear()
        self.undo_stack.mark_clean()
        self._rebuild_derived_state()
        self._emit(
            ChangeEvent(
                source=SyncSource.LOAD,
                description="Load Document",
                text_changed=True,
                ast_changed=True,
                diagnostics_changed=True,
                selection_changed=True,
            )
        )

    def strip_comments_in_place(self) -> bool:
        """Clean unrelated comments while applying configured CP2K abbreviation policy."""
        if not self.state.text.strip():
            return False
        cleaned = self._apply_text_policies(
            self.state.text,
            file_path=self.state.file_path,
            strip_comments=True,
        )
        if cleaned == self.state.text:
            return False
        was_clean = not self.state.is_dirty
        self.state.text = cleaned
        if was_clean:
            self.state.saved_text = cleaned
        self._rebuild_derived_state()
        self._emit(
            ChangeEvent(
                source=SyncSource.LOAD,
                description="Strip Comments",
                text_changed=True,
                ast_changed=True,
                diagnostics_changed=True,
            )
        )
        return True

    def open_file(self, path: PathLike) -> Path:
        resolved = Path(path).resolve()
        raw = resolved.read_text(encoding="utf-8-sig", errors="replace")
        self.new_document(raw, file_path=resolved)
        return resolved

    def save_file(self, path: Optional[PathLike] = None) -> Path:
        target = Path(path).resolve() if path is not None else self.state.file_path
        if target is None:
            raise ValueError("No target path specified for saving an untitled document.")
        target.write_text(self.state.text, encoding="utf-8", newline="\n")
        self.state.file_path = target
        self.state.saved_text = self.state.text
        self.undo_stack.mark_clean()
        self._rebuild_derived_state()
        self._emit(
            ChangeEvent(
                source=SyncSource.SYSTEM,
                description=f"Save {target.name}",
                text_changed=False,
                ast_changed=False,
                diagnostics_changed=True,
            )
        )
        return target

    # ------------------------------------------------------------------
    # Editing commands (all reversible through CommandStack)
    # ------------------------------------------------------------------
    def _apply_new_text(
        self,
        new_text: str,
        *,
        source: SyncSource,
        description: str,
        merge_key: Optional[str] = None,
        modified_paths: Tuple[str, ...] = (),
    ) -> bool:
        normalized = new_text.replace("\r\n", "\n")
        if self.use_abbreviations and normalized.strip():
            normalized = apply_cp2k_abbreviations(
                normalized, preserve_other_comments=self.preserve_comments
            )
        if normalized == self.state.text:
            return False

        cmd = EditCommand(
            description=description,
            before_text=self.state.text,
            after_text=normalized,
            source=source,
            merge_key=merge_key,
            modified_paths=modified_paths,
        )
        self.undo_stack.push(cmd)
        self.state.text = normalized
        struct_changed = self._rebuild_derived_state()
        self._emit(
            ChangeEvent(
                source=source,
                description=description,
                text_changed=True,
                ast_changed=True,
                structure_changed=struct_changed,
                diagnostics_changed=True,
                modified_paths=modified_paths,
            )
        )
        return True

    def update_text(
        self,
        new_text: str,
        *,
        source: SyncSource = SyncSource.EDITOR,
        description: str = "Edit Input",
        merge_typing: bool = True,
    ) -> bool:
        merge_key = "editor_typing" if (merge_typing and source == SyncSource.EDITOR) else None
        return self._apply_new_text(
            new_text,
            source=source,
            description=description,
            merge_key=merge_key,
        )

    def set_parameter(
        self,
        path_expr: str,
        value: str,
        *,
        source: SyncSource = SyncSource.FORM,
        create_missing: bool = True,
    ) -> bool:
        target_path = self._resolve_alias_path_in_doc(self.state.document, path_expr)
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
        from cp2k_studio.tools import delete_param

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
            self._prune_empty_optional_sections(doc, sec_part)

        rendered = format_document(
            doc, self.engine.gui_format_options(preserve_comments=self.preserve_comments)
        )
        return self._apply_new_text(
            rendered,
            source=source,
            description=f"Delete {path_expr}",
            modified_paths=(path_expr,),
        )

    @staticmethod
    def _prune_empty_optional_sections(doc, section_path: str) -> None:
        """Remove empty non-structural CP2K subsections upward after resetting parameters to default."""
        keep_structural = {
            "GLOBAL",
            "FORCE_EVAL",
            "DFT",
            "SUBSYS",
            "COORD",
            "CELL",
            "KIND",
            "XC",
            "XC_FUNCTIONAL",
            "MGRID",
            "QS",
            "SCF",
        }
        parts = [p.strip() for p in section_path.split(".") if p.strip()]
        while parts:
            cur_name = parts[-1].split("[", 1)[0].strip().upper()
            if cur_name in keep_structural:
                break
            cur_path = ".".join(parts)
            try:
                segs = _parse_path_segments(cur_path)
                matches = _resolve_sections(doc, segs, create_missing=False)
            except ValueError:
                break
            if not matches:
                break
            sec = matches[-1]
            has_content = any(
                isinstance(ch, (SectionNode, KeyValueNode)) for ch in sec.children
            )
            if has_content or (sec.param and sec.param.strip()):
                break
            # Remove `sec` from its parent
            if len(parts) == 1:
                doc.children = [ch for ch in doc.children if ch is not sec]
            else:
                parent_path = ".".join(parts[:-1])
                try:
                    p_matches = _resolve_sections(doc, _parse_path_segments(parent_path), create_missing=False)
                except ValueError:
                    break
                if p_matches:
                    p_matches[-1].children = [ch for ch in p_matches[-1].children if ch is not sec]
            parts.pop()

    # ------------------------------------------------------------------
    # Undo / Redo
    # ------------------------------------------------------------------
    def undo(self) -> bool:
        cmd = self.undo_stack.undo()
        if cmd is None:
            return False
        self.state.text = cmd.before_text
        struct_changed = self._rebuild_derived_state()
        self._emit(
            ChangeEvent(
                source=SyncSource.UNDO,
                description=f"Undo {cmd.description}",
                text_changed=True,
                ast_changed=True,
                structure_changed=struct_changed,
                diagnostics_changed=True,
                modified_paths=cmd.modified_paths,
            )
        )
        return True

    def redo(self) -> bool:
        cmd = self.undo_stack.redo()
        if cmd is None:
            return False
        self.state.text = cmd.after_text
        struct_changed = self._rebuild_derived_state()
        self._emit(
            ChangeEvent(
                source=SyncSource.REDO,
                description=f"Redo {cmd.description}",
                text_changed=True,
                ast_changed=True,
                structure_changed=struct_changed,
                diagnostics_changed=True,
                modified_paths=cmd.modified_paths,
            )
        )
        return True

    # ------------------------------------------------------------------
    # Schema / Config / Selection helpers
    # ------------------------------------------------------------------
    def attach_schema(self, schema_path: Optional[PathLike]) -> bool:
        ok = self.engine.load_schema(schema_path)
        self.state.schema_path = Path(schema_path).resolve() if (schema_path and ok) else None
        self._rebuild_derived_state()
        self._emit(
            ChangeEvent(
                source=SyncSource.SYSTEM,
                description="Update XML Schema",
                text_changed=False,
                ast_changed=False,
                diagnostics_changed=True,
            )
        )
        return ok

    def select_section(self, section_path: Optional[str]) -> None:
        if self.state.selected_section_path == section_path:
            return
        self.state.selected_section_path = section_path
        self._emit(
            ChangeEvent(
                source=SyncSource.SYSTEM,
                description="Select Section",
                text_changed=False,
                ast_changed=False,
                diagnostics_changed=False,
                selection_changed=True,
            )
        )

    def find_section(self, section_path: str) -> Optional[SectionNode]:
        """Resolve a dot-separated CP2K section path such as `FORCE_EVAL.SUBSYS.KIND[O]`."""
        if self.state.document is None or not section_path.strip():
            return None
        try:
            segments = _parse_path_segments(section_path)
        except ValueError:
            return None
        matches = _resolve_sections(self.state.document, segments, create_missing=False)
        return matches[-1] if matches else None

    def collect_flat_parameter_map(self) -> dict[str, str]:
        """Single O(N) AST walk mapping canonical `SECTION.KEYWORD` -> value (25x faster than N queries)."""
        out: dict[str, str] = {}
        doc = self.state.document
        if doc is None:
            return out

        def _walk(node, prefix: str, *, is_coord: bool = False) -> None:
            for ch in node.children:
                if isinstance(ch, SectionNode):
                    sec_name = ch.canonical_name
                    sec_path = f"{prefix}.{sec_name}" if prefix else sec_name
                    if ch.param and ch.param.strip():
                        out[f"{sec_path}.@PARAM"] = ch.param.strip()
                    _walk(ch, sec_path, is_coord=(sec_name == "COORD"))
                elif isinstance(ch, KeyValueNode) and prefix:
                    kw_raw = ch.canonical_key
                    if is_coord and kw_raw not in ("SCALED", "UNIT"):
                        continue
                    canon_kw = canonical_schema_keyword(prefix, kw_raw)
                    out[f"{prefix}.{kw_raw}"] = ch.value
                    out[f"{prefix}.{canon_kw}"] = ch.value

        _walk(doc, "")
        return out

    def get_parameter(self, path_expr: str) -> Optional[str]:
        if self.state.document is None:
            return None
        val = self.engine.get_parameter(self.state.document, path_expr)
        if val is not None or "." not in path_expr:
            return val
        sec_part, _, kw = path_expr.rpartition(".")
        if kw.strip().upper() == "@PARAM":
            return None
        for alias in keyword_aliases_for(sec_part, kw):
            if alias == kw.strip().upper():
                continue
            val = self.engine.get_parameter(self.state.document, f"{sec_part}.{alias}")
            if val is not None:
                return val
        return None
