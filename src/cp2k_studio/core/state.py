"""Single-source-of-truth project state and synchronization event types."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from cp2k_tools.ast_nodes import Diagnostic, Document
from cp2k_tools.detector import DetectionResult

from cp2k_studio.core.structure_bridge import StructureData


class SyncSource(str, Enum):
    """Identifies which subsystem initiated a document state change.

    Views inspect `ChangeEvent.source` to avoid rewriting their own buffer or
    triggering Qt signal feedback loops.
    """

    LOAD = "load"
    EDITOR = "editor"
    FORM = "form"
    PRESET = "preset"
    FORMAT = "format"
    VIEWPORT = "viewport"
    UNDO = "undo"
    REDO = "redo"
    SYSTEM = "system"


@dataclass(frozen=True)
class ChangeEvent:
    """Broadcast payload emitted by DocumentController on every state mutation."""

    source: SyncSource
    description: str
    text_changed: bool = True
    ast_changed: bool = True
    structure_changed: bool = True
    diagnostics_changed: bool = True
    selection_changed: bool = False
    atom_selection_changed: bool = False
    modified_paths: Tuple[str, ...] = ()


@dataclass
class ProjectState:
    """In-memory snapshot of the currently open CP2K input workspace."""

    file_path: Optional[Path] = None
    text: str = ""
    saved_text: str = ""
    document: Optional[Document] = None
    ast_dict: Dict[str, Any] = field(default_factory=lambda: {"file_path": None, "diagnostics": [], "children": []})
    structure: StructureData = field(default_factory=StructureData)
    selected_atom_indices: List[int] = field(default_factory=list)
    detection: Optional[DetectionResult] = None
    diagnostics: List[Diagnostic] = field(default_factory=list)
    variables: Dict[str, str] = field(default_factory=dict)
    included_files: List[str] = field(default_factory=list)
    selected_section_path: Optional[str] = None
    schema_path: Optional[Path] = None

    @property
    def is_dirty(self) -> bool:
        return self.text != self.saved_text

    @property
    def display_name(self) -> str:
        return self.file_path.name if self.file_path is not None else "Untitled.inp"

    @property
    def error_count(self) -> int:
        return sum(1 for d in self.diagnostics if d.severity == "error")

    @property
    def warning_count(self) -> int:
        return sum(1 for d in self.diagnostics if d.severity == "warning")
