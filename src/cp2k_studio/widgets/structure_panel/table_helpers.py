"""Font fitting, structure signature, and coordinate table population helpers."""

from __future__ import annotations

from typing import Sequence, Tuple

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics
from PySide6.QtWidgets import QTableWidget, QTableWidgetItem

from cp2k_studio.core.i18n import tr
from cp2k_studio.core.structure import StructureData
from cp2k_studio.widgets.themes import configure_smooth_font

FIXED_DOT_COLOR = QColor("#C67D38")
ATOM_COL_WEIGHTS: Tuple[int, ...] = (1, 1, 2, 2, 2, 1, 1)


def make_coord_font(point_size: float) -> QFont:
    font = QFont()
    font.setFamilies(["Consolas", "Cascadia Mono", "JetBrains Mono", "Courier New"])
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setPointSizeF(max(5.0, float(point_size)))
    font.setWeight(QFont.Weight.Normal)
    return configure_smooth_font(font)


def choose_fitted_font_pt(
    target_px: int,
    cache: dict[int, float],
    font_scale: float,
    sample: str,
    candidates: Sequence[float],
    floor_base: float,
    abs_min: float,
) -> float:
    chosen_pt = cache.get(target_px)
    if chosen_pt is None:
        chosen_pt = max(abs_min, floor_base * min(font_scale, 1.0))
        for base_pt in candidates:
            pt = round(base_pt * font_scale, 2)
            if QFontMetrics(make_coord_font(pt)).horizontalAdvance(sample) <= target_px:
                chosen_pt = pt
                break
        cache[target_px] = chosen_pt
    return chosen_pt


def compute_structure_sig(structure: StructureData) -> Tuple:
    return (
        structure.natoms,
        tuple(structure.symbols),
        structure.pbc,
        frozenset(structure.fixed_indices),
        tuple(structure.charges),
        structure.source_note,
        structure.positions.tobytes() if structure.natoms else b"",
        structure.cell.tobytes() if (structure.has_cell and structure.cell is not None) else b"",
    )


def populate_atom_table(
    table: QTableWidget,
    structure: StructureData,
    *,
    idx_font: QFont,
    coord_font: QFont,
    charge_font: QFont,
) -> None:
    """Fill the 7-column atom coordinate table with aligned 8-decimal values and charges."""
    fixed_mark = tr("structure.fixed_mark")
    fixed_tip = tr("structure.fixed_tooltip")
    right_align = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
    center_align = Qt.AlignmentFlag.AlignCenter

    table.setRowCount(structure.natoms)
    for idx in range(structure.natoms):
        sym = structure.symbols[idx]
        pos = structure.positions[idx]
        is_fix = idx in structure.fixed_indices
        q_val = structure.charges[idx] if idx < len(structure.charges) else None
        q_text = f"{q_val:+.2f}" if q_val is not None else "—"
        vals = (
            str(idx + 1),
            sym,
            f"{pos[0]:.8f}",
            f"{pos[1]:.8f}",
            f"{pos[2]:.8f}",
            fixed_mark if is_fix else "",
            q_text,
        )
        for col, text in enumerate(vals):
            item = QTableWidgetItem(text)
            if col == 0:
                item.setFont(idx_font)
                item.setTextAlignment(center_align)
            elif col in (2, 3, 4):
                item.setFont(coord_font)
                item.setTextAlignment(right_align)
                item.setToolTip(f"{text} Å")
            elif col == 6:
                item.setFont(charge_font if q_val is not None else idx_font)
                item.setTextAlignment(center_align)
                if q_val is not None:
                    item.setToolTip(f"{q_val:+.4f} e")
            else:
                item.setTextAlignment(center_align)
            if col == 5 and is_fix:
                item.setFont(idx_font)
                item.setForeground(FIXED_DOT_COLOR)
                item.setToolTip(fixed_tip)
            table.setItem(idx, col, item)
