"""Left-dock Structure & System panel with warm editorial card and aligned 8-decimal coordinate table."""

from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QMouseEvent, QShowEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cp2k_studio.core.i18n import tr
from cp2k_studio.core.structure_bridge import StructureData
from cp2k_studio.widgets.themes import make_monospace_font

_FIXED_DOT_COLOR = QColor("#C67D38")
_ATOM_COL_WEIGHTS: Tuple[int, ...] = (1, 1, 2, 2, 2, 1, 1)


class StructurePanel(QWidget):
    """Structure-first overview panel synchronized bidirectionally with the 3D viewport."""

    import_requested = Signal()
    export_requested = Signal()
    atoms_selected = Signal(list)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("panelSurface")
        self.setMinimumWidth(240)
        self._syncing_selection = False
        self._toggle_deselect_row: Optional[int] = None
        self._structure = StructureData()
        self._last_structure_sig: Optional[Tuple] = None
        self._coord_font_width_cache: dict[int, float] = {}
        self._charge_font_width_cache: dict[int, float] = {}
        self._row_labels: List[Tuple[str, QLabel]] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        # Quick Structure I/O buttons (strictly equal size 1:1)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        self.btn_import = QPushButton(self)
        self.btn_import.setProperty("accent", True)
        self.btn_import.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.btn_import.clicked.connect(self.import_requested.emit)

        self.btn_export = QPushButton(self)
        self.btn_export.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.btn_export.clicked.connect(self.export_requested.emit)

        btn_row.addWidget(self.btn_import, 1)
        btn_row.addWidget(self.btn_export, 1)
        layout.addLayout(btn_row)

        # Clean flat editorial summary card
        card = QFrame(self)
        card.setObjectName("infoCard")
        grid = QGridLayout(card)
        grid.setContentsMargins(10, 10, 10, 10)
        grid.setVerticalSpacing(5)
        grid.setHorizontalSpacing(10)

        self.lbl_formula = QLabel("—", card)
        self.lbl_formula.setObjectName("formulaTitle")
        self.lbl_counts = QLabel("", card)
        self.lbl_source = QLabel("", card)
        self.lbl_source.setObjectName("muted")
        self.lbl_pbc = QLabel("NONE", card)
        self.lbl_pbc.setObjectName("monoValue")
        self.lbl_abc = QLabel("—", card)
        self.lbl_abc.setObjectName("monoValue")
        self.lbl_angles = QLabel("—", card)
        self.lbl_angles.setObjectName("monoValue")
        self.lbl_volume = QLabel("—", card)
        self.lbl_volume.setObjectName("monoValue")
        self.lbl_species = QLabel("—", card)
        self.lbl_species.setObjectName("monoValue")
        self.lbl_species.setWordWrap(True)

        right_align = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        for val_lbl in (
            self.lbl_formula,
            self.lbl_counts,
            self.lbl_pbc,
            self.lbl_abc,
            self.lbl_angles,
            self.lbl_volume,
            self.lbl_species,
            self.lbl_source,
        ):
            val_lbl.setAlignment(right_align)

        self._idx_font = make_monospace_font(8.8)
        self._coord_font = self._make_coord_font(7.6)
        self._charge_font = self._make_coord_font(6.2)

        rows = [
            ("structure.row.formula", self.lbl_formula),
            ("structure.row.atoms", self.lbl_counts),
            ("structure.row.pbc", self.lbl_pbc),
            ("structure.row.abc", self.lbl_abc),
            ("structure.row.angles", self.lbl_angles),
            ("structure.row.volume", self.lbl_volume),
            ("structure.row.species", self.lbl_species),
            ("structure.row.source", self.lbl_source),
        ]
        for r_idx, (key, widget) in enumerate(rows):
            lbl = QLabel(card)
            lbl.setObjectName("muted")
            self._row_labels.append((key, lbl))
            grid.addWidget(lbl, r_idx, 0)
            grid.addWidget(widget, r_idx, 1)
        grid.setColumnStretch(1, 1)
        layout.addWidget(card)

        self.lbl_list_header = QLabel(self)
        self.lbl_list_header.setObjectName("muted")
        layout.addWidget(self.lbl_list_header)

        # 7-column coordinate table with locked 1:1:2:2:2:1:1 width proportions:
        # No. | Elem | X | Y | Z | Fix? | Charge
        self.atom_table = QTableWidget(0, 7, self)
        self.atom_table.setObjectName("atomTable")
        self.atom_table.setAlternatingRowColors(True)
        self.atom_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.atom_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.atom_table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.atom_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.atom_table.verticalHeader().setVisible(False)
        self.atom_table.verticalHeader().setDefaultSectionSize(28)

        hdr = self.atom_table.horizontalHeader()
        hdr.setMinimumSectionSize(18)
        hdr.setStretchLastSection(False)
        hdr.setSectionsMovable(False)
        for col in range(7):
            hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)

        self.atom_table.viewport().installEventFilter(self)
        self.atom_table.itemSelectionChanged.connect(self._on_table_selection_changed)
        layout.addWidget(self.atom_table, 1)

        self.retranslate_ui()

    @staticmethod
    def _make_coord_font(point_size: float) -> QFont:
        font = QFont()
        font.setFamilies(["Consolas", "Cascadia Mono", "JetBrains Mono", "Courier New"])
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPointSizeF(point_size)
        font.setWeight(QFont.Weight.Normal)
        return font

    def _fit_coord_font_to_width(self, col_width: int) -> None:
        """Choose the largest crisp monospace size that fits 8-decimal signed coords without ellipsis."""
        target_px = max(40, col_width - 6)
        chosen_pt = self._coord_font_width_cache.get(target_px)
        if chosen_pt is None:
            chosen_pt = 6.0
            for pt in (9.2, 8.8, 8.4, 8.0, 7.6, 7.2, 6.8, 6.5, 6.2, 6.0):
                fm = QFontMetrics(self._make_coord_font(pt))
                if fm.horizontalAdvance("-12.34567890") <= target_px:
                    chosen_pt = pt
                    break
            self._coord_font_width_cache[target_px] = chosen_pt
        if abs(self._coord_font.pointSizeF() - chosen_pt) < 0.05:
            return
        self._coord_font = self._make_coord_font(chosen_pt)
        for row in range(self.atom_table.rowCount()):
            for col in (2, 3, 4):
                item = self.atom_table.item(row, col)
                if item is not None:
                    item.setFont(self._coord_font)

    def _fit_charge_font_to_width(self, col_width: int) -> None:
        """Choose the largest crisp monospace size that fits signed partial charges without ellipsis."""
        target_px = max(20, col_width - 7)
        chosen_pt = self._charge_font_width_cache.get(target_px)
        if chosen_pt is None:
            chosen_pt = 5.4
            for pt in (8.4, 8.0, 7.6, 7.2, 6.8, 6.4, 6.0, 5.8, 5.6, 5.4):
                fm = QFontMetrics(self._make_coord_font(pt))
                if fm.horizontalAdvance("-0.00") <= target_px:
                    chosen_pt = pt
                    break
            self._charge_font_width_cache[target_px] = chosen_pt
        if abs(self._charge_font.pointSizeF() - chosen_pt) < 0.05:
            return
        self._charge_font = self._make_coord_font(chosen_pt)
        for row in range(self.atom_table.rowCount()):
            item = self.atom_table.item(row, 6)
            if item is not None and item.text() != "—":
                item.setFont(self._charge_font)

    def apply_atom_table_column_widths(self) -> None:
        """Apply locked 1:1:2:2:2:1:1 column width ratio against current table viewport width."""
        avail = self.atom_table.viewport().width()
        if avail <= 0:
            return
        total_w = sum(_ATOM_COL_WEIGHTS)
        widths = [avail * w // total_w for w in _ATOM_COL_WEIGHTS]
        rem = avail - sum(widths)
        for k in range(rem):
            widths[2 + (k % 3)] += 1
        for col, width in enumerate(widths):
            self.atom_table.setColumnWidth(col, width)
        self._fit_coord_font_to_width(min(widths[2], widths[3], widths[4]))
        self._fit_charge_font_to_width(widths[6])

    def eventFilter(self, watched, event: QEvent) -> bool:
        if watched is self.atom_table.viewport():
            etype = event.type()
            if etype == QEvent.Type.Resize:
                self.apply_atom_table_column_widths()
            elif etype == QEvent.Type.MouseButtonPress and isinstance(event, QMouseEvent):
                if (
                    event.button() == Qt.MouseButton.LeftButton
                    and event.modifiers() == Qt.KeyboardModifier.NoModifier
                ):
                    idx = self.atom_table.indexAt(event.position().toPoint())
                    sel_model = self.atom_table.selectionModel()
                    sel_rows = [r.row() for r in sel_model.selectedRows()] if sel_model else []
                    if idx.isValid() and sel_rows == [idx.row()]:
                        self._toggle_deselect_row = idx.row()
                    else:
                        self._toggle_deselect_row = None
                else:
                    self._toggle_deselect_row = None
            elif etype == QEvent.Type.MouseButtonRelease and isinstance(event, QMouseEvent):
                target_row = self._toggle_deselect_row
                self._toggle_deselect_row = None
                if target_row is not None and event.button() == Qt.MouseButton.LeftButton:
                    idx = self.atom_table.indexAt(event.position().toPoint())
                    sel_model = self.atom_table.selectionModel()
                    sel_rows = [r.row() for r in sel_model.selectedRows()] if sel_model else []
                    if idx.isValid() and idx.row() == target_row and sel_rows == [target_row]:
                        self.atom_table.clearSelection()
                        self.atom_table.setCurrentItem(None)
                        return True
        return super().eventFilter(watched, event)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.apply_atom_table_column_widths()
        QTimer.singleShot(0, self.apply_atom_table_column_widths)

    def retranslate_ui(self) -> None:
        self.btn_import.setText(tr("structure.import_btn"))
        self.btn_import.setToolTip(tr("structure.import_tip"))
        self.btn_export.setText(tr("structure.export_btn"))
        self.btn_export.setToolTip(tr("structure.export_tip"))
        for key, lbl in self._row_labels:
            lbl.setText(tr(key))
        self.lbl_list_header.setText(tr("structure.list_header"))

        headers = [
            (tr("structure.col.index"), Qt.AlignmentFlag.AlignCenter),
            (tr("structure.col.element"), Qt.AlignmentFlag.AlignCenter),
            (tr("structure.col.x"), Qt.AlignmentFlag.AlignCenter),
            (tr("structure.col.y"), Qt.AlignmentFlag.AlignCenter),
            (tr("structure.col.z"), Qt.AlignmentFlag.AlignCenter),
            (tr("structure.col.fixed"), Qt.AlignmentFlag.AlignCenter),
            (tr("structure.col.charge"), Qt.AlignmentFlag.AlignCenter),
        ]
        for col, (text, align) in enumerate(headers):
            hdr_item = QTableWidgetItem(text)
            hdr_item.setTextAlignment(align)
            self.atom_table.setHorizontalHeaderItem(col, hdr_item)

        self._last_structure_sig = None
        self.set_structure(self._structure)
        self.apply_atom_table_column_widths()

    def set_structure(self, structure: StructureData) -> None:
        sig = (
            structure.natoms,
            tuple(structure.symbols),
            structure.pbc,
            frozenset(structure.fixed_indices),
            tuple(structure.charges),
            structure.source_note,
            structure.positions.tobytes() if structure.natoms else b"",
            structure.cell.tobytes() if (structure.has_cell and structure.cell is not None) else b"",
        )
        self._structure = structure
        self.btn_export.setEnabled(structure.natoms > 0)
        if sig == self._last_structure_sig:
            return
        self._last_structure_sig = sig

        self.lbl_formula.setText(structure.formula_pretty)
        fixed_n = len(structure.fixed_indices)
        if fixed_n:
            self.lbl_counts.setText(
                tr("structure.atoms_count_fixed", count=structure.natoms, fixed=fixed_n)
            )
        else:
            self.lbl_counts.setText(tr("structure.atoms_count", count=structure.natoms))
        self.lbl_source.setText(structure.source_note or tr("structure.empty_source"))

        pbc_str = "".join(ax for ax, flag in zip(("X", "Y", "Z"), structure.pbc) if flag) or "NONE"
        self.lbl_pbc.setText(pbc_str)

        cell_info = structure.cell_lengths_angles()
        if cell_info is not None:
            a, b, c, al, be, ga, vol = cell_info
            self.lbl_abc.setText(f"{a:.3f}  {b:.3f}  {c:.3f}")
            self.lbl_angles.setText(f"{al:.2f}  {be:.2f}  {ga:.2f}")
            self.lbl_volume.setText(f"{vol:.2f} Å³")
        else:
            self.lbl_abc.setText("—")
            self.lbl_angles.setText("—")
            self.lbl_volume.setText("—")

        counts = structure.species_counts()
        self.lbl_species.setText(
            "  ".join(f"{el}×{cnt}" for el, cnt in sorted(counts.items())) if counts else "—"
        )

        fixed_mark = tr("structure.fixed_mark")
        fixed_tip = tr("structure.fixed_tooltip")
        right_align = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        center_align = Qt.AlignmentFlag.AlignCenter

        self._syncing_selection = True
        self.atom_table.setUpdatesEnabled(False)
        try:
            self.atom_table.setRowCount(structure.natoms)
            for idx in range(structure.natoms):
                sym = structure.symbols[idx]
                pos = structure.positions[idx]
                is_fix = idx in structure.fixed_indices
                q_val = structure.charges[idx] if idx < len(structure.charges) else None
                q_text = f"{q_val:+.2f}" if q_val is not None else "—"
                vals = [
                    str(idx + 1),
                    sym,
                    f"{pos[0]:.8f}",
                    f"{pos[1]:.8f}",
                    f"{pos[2]:.8f}",
                    fixed_mark if is_fix else "",
                    q_text,
                ]
                for col, text in enumerate(vals):
                    item = QTableWidgetItem(text)
                    if col == 0:
                        item.setFont(self._idx_font)
                        item.setTextAlignment(center_align)
                    elif col in (2, 3, 4):
                        item.setFont(self._coord_font)
                        item.setTextAlignment(right_align)
                        item.setToolTip(f"{text} Å")
                    elif col == 6:
                        item.setFont(self._charge_font if q_val is not None else self._idx_font)
                        item.setTextAlignment(center_align)
                        if q_val is not None:
                            item.setToolTip(f"{q_val:+.4f} e")
                    else:
                        item.setTextAlignment(center_align)
                    if col == 5 and is_fix:
                        item.setFont(self._idx_font)
                        item.setForeground(_FIXED_DOT_COLOR)
                        item.setToolTip(fixed_tip)
                    self.atom_table.setItem(idx, col, item)
        finally:
            self.atom_table.setUpdatesEnabled(True)
            self._syncing_selection = False
        self.apply_atom_table_column_widths()

    def set_selected_atoms(self, indices: Sequence[int]) -> None:
        self._syncing_selection = True
        try:
            self.atom_table.clearSelection()
            for idx in indices:
                if 0 <= idx < self.atom_table.rowCount():
                    self.atom_table.selectRow(idx)
            if indices and 0 <= indices[-1] < self.atom_table.rowCount():
                self.atom_table.scrollToItem(self.atom_table.item(indices[-1], 0))
        finally:
            self._syncing_selection = False

    def _on_table_selection_changed(self) -> None:
        if self._syncing_selection:
            return
        rows: List[int] = sorted({idx.row() for idx in self.atom_table.selectionModel().selectedRows()})
        self.atoms_selected.emit(rows)
