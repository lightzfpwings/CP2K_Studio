"""Pure-Python undo/redo command stack with typing-coalescing support."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from cp2k_studio.core.state import SyncSource


@dataclass
class EditCommand:
    """Reversible snapshot command representing a logical edit to the CP2K document."""

    description: str
    before_text: str
    after_text: str
    source: SyncSource
    merge_key: Optional[str] = None
    modified_paths: Tuple[str, ...] = ()
    timestamp: float = field(default_factory=time.monotonic)


class CommandStack:
    """Bounded undo/redo command stack independent of Qt Widgets."""

    def __init__(self, *, max_depth: int = 200, merge_window_sec: float = 1.2) -> None:
        self._undo: List[EditCommand] = []
        self._redo: List[EditCommand] = []
        self._max_depth = max(1, max_depth)
        self._merge_window_sec = max(0.0, merge_window_sec)
        self._clean_index: int = 0

    @property
    def can_undo(self) -> bool:
        return len(self._undo) > 0

    @property
    def can_redo(self) -> bool:
        return len(self._redo) > 0

    @property
    def depth(self) -> int:
        return len(self._undo)

    def mark_clean(self) -> None:
        self._clean_index = len(self._undo)

    def clear(self) -> None:
        self._undo.clear()
        self._redo.clear()
        self._clean_index = 0

    def push(self, command: EditCommand) -> bool:
        """Push a command, coalescing consecutive editor typing bursts when eligible."""
        if command.before_text == command.after_text:
            return False

        self._redo.clear()
        if self._clean_index > len(self._undo):
            self._clean_index = -1

        if (
            self._undo
            and command.merge_key is not None
            and self._undo[-1].merge_key == command.merge_key
            and self._undo[-1].source == command.source
            and (command.timestamp - self._undo[-1].timestamp) <= self._merge_window_sec
            and len(self._undo) != self._clean_index
        ):
            prev = self._undo[-1]
            prev.after_text = command.after_text
            prev.timestamp = command.timestamp
            prev.description = command.description
            if prev.before_text == prev.after_text:
                self._undo.pop()
            return True

        self._undo.append(command)
        if len(self._undo) > self._max_depth:
            overflow = len(self._undo) - self._max_depth
            del self._undo[:overflow]
            if self._clean_index >= 0:
                self._clean_index -= overflow
        return True

    def undo(self) -> Optional[EditCommand]:
        if not self._undo:
            return None
        cmd = self._undo.pop()
        self._redo.append(cmd)
        return cmd

    def redo(self) -> Optional[EditCommand]:
        if not self._redo:
            return None
        cmd = self._redo.pop()
        self._undo.append(cmd)
        return cmd
