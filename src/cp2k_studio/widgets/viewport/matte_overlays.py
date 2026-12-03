"""Selection halos, obstacle-avoiding labels, overlay HUD text, and XYZ axes triad."""

from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF, QRadialGradient

from cp2k_studio.core.i18n import tr

from .geometry import _FIXED_RING
from .label_placer import find_clear_label_rect


class _MatteOverlaysMixin:
    """Renders collision-avoiding bond/angle labels, status overlays, and XYZ axes triad."""

    def _find_clear_label_rect(
        self,
        sx: float,
        sy: float,
        sr: float,
        lw: float,
        lh: float,
        *,
        ring_pad: float,
        placed_rects: Sequence[QRectF],
    ) -> Tuple[QRectF, float]:
        return find_clear_label_rect(
            canvas_w=float(self.width()),
            canvas_h=float(self.height()),
            sx=sx,
            sy=sy,
            sr=sr,
            lw=lw,
            lh=lh,
            ring_pad=ring_pad,
            font_scale=float(getattr(self, "_font_scale", 1.0)),
            atoms_all=self._projected_atoms_all,
            bond_segs=self._projected_bond_segs,
            placed_rects=placed_rects,
        )

    @staticmethod
    def _draw_transparent_label(
        painter: QPainter,
        rect: QRectF,
        text: str,
        ink: QColor,
        canvas_bg: QColor,
        *,
        needs_contour: bool,
    ) -> None:
        if needs_contour:
            halo = QColor(canvas_bg)
            halo.setAlpha(175)
            painter.setPen(halo)
            for ox, oy in ((-1.0, 0.0), (1.0, 0.0), (0.0, -1.0), (0.0, 1.0)):
                painter.drawText(rect.translated(ox, oy), Qt.AlignmentFlag.AlignCenter, text)
        painter.setPen(ink)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _draw_selection_and_labels(
        self,
        painter: QPainter,
        canvas_bg: QColor,
        muted_ink: QColor,
        accent: QColor,
        *,
        canvas_size: Optional[Tuple[float, float]] = None,
        include_selection: bool = True,
        draw_hover_halo: bool = False,
    ) -> None:
        st = self._structure
        active_mol = (self._mol_drag_set or self._alt_hover_mol) if include_selection else set()
        active_selected = self._selected if include_selection else []
        show_hover = draw_hover_halo and include_selection and self._hover_idx is not None
        if (
            not st.fixed_indices
            and not active_mol
            and not active_selected
            and not self._show_labels
            and not show_hover
        ):
            return

        by_idx = {idx: (sx, sy, sr) for idx, sx, sy, _, sr in self._projected_primary}

        if show_hover and self._hover_idx in by_idx:
            sx, sy, sr = by_idx[self._hover_idx]
            outer = sr + 8.0
            halo = QRadialGradient(QPointF(sx, sy), outer)
            halo.setColorAt(max(0.0, (sr - 0.5) / outer), QColor(30, 91, 88, 0))
            halo.setColorAt(min(1.0, (sr + 0.6) / outer), QColor(30, 91, 88, 175))
            halo.setColorAt(min(1.0, (sr + 3.4) / outer), QColor(90, 175, 169, 125))
            halo.setColorAt(1.0, QColor(90, 175, 169, 0))
            painter.setBrush(halo)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(sx, sy), outer, outer)

        if st.fixed_indices:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(_FIXED_RING, 1.9, Qt.PenStyle.DashLine))
            for idx in st.fixed_indices:
                if idx in by_idx:
                    sx, sy, sr = by_idx[idx]
                    painter.drawEllipse(QPointF(sx, sy), sr + 3.4, sr + 3.4)

        if active_mol:
            mol_pen_color = QColor(accent)
            mol_pen_color.setAlpha(220 if self._mol_drag_set else 155)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(
                QPen(
                    mol_pen_color,
                    2.0 if self._mol_drag_set else 1.5,
                    Qt.PenStyle.SolidLine if self._mol_drag_set else Qt.PenStyle.DotLine,
                )
            )
            for idx in active_mol:
                if idx in by_idx:
                    sx, sy, sr = by_idx[idx]
                    painter.drawEllipse(QPointF(sx, sy), sr + 5.6, sr + 5.6)

        if not active_selected and not self._show_labels:
            return

        placed_rects: List[QRectF] = []
        painter.setFont(self._mono_font)
        fm = painter.fontMetrics()
        lh = float(fm.height())
        cw, ch = (
            (float(canvas_size[0]), float(canvas_size[1]))
            if canvas_size is not None
            else (float(self.width()), float(self.height()))
        )

        def _is_on_screen(x: float, y: float, r: float) -> bool:
            return (-r <= x <= cw + r) and (-r <= y <= ch + r)

        if active_selected:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(accent, 2.2))
            for idx in active_selected:
                if idx in by_idx:
                    sx, sy, sr = by_idx[idx]
                    if _is_on_screen(sx, sy, sr + 8.0):
                        painter.drawEllipse(QPointF(sx, sy), sr + 4.4, sr + 4.4)
            if len(active_selected) <= 4:
                for idx in active_selected:
                    if idx not in by_idx:
                        continue
                    sx, sy, sr = by_idx[idx]
                    if not _is_on_screen(sx, sy, sr):
                        continue
                    lbl = f"{st.symbols[idx]}{idx + 1}"
                    lw = float(fm.horizontalAdvance(lbl)) + 2.0
                    rect, overlap = self._find_clear_label_rect(
                        sx, sy, sr, lw, lh, ring_pad=4.8, placed_rects=placed_rects
                    )
                    placed_rects.append(rect)
                    self._draw_transparent_label(
                        painter, rect, lbl, accent, canvas_bg, needs_contour=(overlap > 0.0)
                    )

        if self._show_labels:
            selected_set = set(active_selected)
            for idx, (sx, sy, sr) in by_idx.items():
                if idx in selected_set or not _is_on_screen(sx, sy, sr):
                    continue
                lbl = f"{st.symbols[idx]}{idx + 1}"
                lw = float(fm.horizontalAdvance(lbl)) + 2.0
                ring_pad = 3.8 if idx in st.fixed_indices else 0.0
                rect, overlap = self._find_clear_label_rect(
                    sx, sy, sr, lw, lh, ring_pad=ring_pad, placed_rects=placed_rects
                )
                placed_rects.append(rect)
                self._draw_transparent_label(
                    painter, rect, lbl, muted_ink, canvas_bg, needs_contour=(overlap > 0.0)
                )

    def _draw_overlay_text(
        self,
        painter: QPainter,
        muted_ink: QColor,
        accent: QColor,
        *,
        canvas_size: Optional[Tuple[float, float]] = None,
    ) -> None:
        st = self._structure
        cw = float(canvas_size[0]) if canvas_size is not None else float(self.width())
        model_label = {
            "ball-and-stick": tr("viewport.model.ball_stick"),
            "space-filling": tr("viewport.model.space_fill"),
            "stick": tr("viewport.model.stick"),
            "wireframe": tr("viewport.model.wireframe"),
        }.get(self._model, self._model)

        ui_font = getattr(self, "_ui_font", self.font())
        painter.setFont(ui_font)
        fm_ui = painter.fontMetrics()
        y1 = max(18, fm_ui.ascent() + 10)
        painter.setPen(muted_ink)
        painter.drawText(16, y1, tr("viewport.overlay.geometry", model=model_label))

        cell_info = st.cell_lengths_angles()
        if cell_info is not None:
            a, b, c, al, be, ga, _ = cell_info
            pbc_str = "".join(ax for ax, fl in zip(("X", "Y", "Z"), st.pbc) if fl) or "NONE"
            cell_line = f"PBC {pbc_str}  ·  a={a:.2f}  b={b:.2f}  c={c:.2f} Å  ({al:.1f}°, {be:.1f}°, {ga:.1f}°)"
        else:
            cell_line = tr("viewport.overlay.non_periodic")
        painter.setFont(self._mono_font)
        y2 = y1 + max(18, painter.fontMetrics().height() + 4)
        painter.drawText(16, y2, cell_line)

        if self._selected:
            if len(self._selected) <= 4:
                names = ", ".join(f"{st.symbols[i]}{i + 1}" for i in self._selected)
                sel_text = tr("viewport.overlay.selected_names", names=names)
            else:
                sel_text = tr("viewport.overlay.selected_count", count=len(self._selected))
            painter.setFont(ui_font)
            painter.setPen(accent)
            tw = painter.fontMetrics().horizontalAdvance(sel_text)
            painter.drawText(int(cw) - 18 - tw, y1, sel_text)

    def _draw_axes_triad(
        self,
        painter: QPainter,
        canvas_bg: QColor,
        *,
        canvas_size: Optional[Tuple[float, float]] = None,
    ) -> None:
        cw, ch = (
            (float(canvas_size[0]), float(canvas_size[1]))
            if canvas_size is not None
            else (float(self.width()), float(self.height()))
        )
        origin = QPointF(cw - 48.0, ch - 50.0)
        axes = (
            (np.array([1.0, 0.0, 0.0]), "x", QColor("#B85A50")),
            (np.array([0.0, 1.0, 0.0]), "y", QColor("#3D8265")),
            (np.array([0.0, 0.0, 1.0]), "z", QColor("#3E74AB")),
        )
        dirs = [(self._camera @ vec, lbl, col) for vec, lbl, col in axes]
        end_on = None
        painter.setFont(self._mono_font)
        for vec, lbl, col in sorted(dirs, key=lambda item: float(item[0][2])):
            vx, vy, vz = float(vec[0]), float(vec[1]), float(vec[2])
            offset = QPointF(30.0 * vx, -30.0 * vy)
            end = origin + offset
            length = math.hypot(offset.x(), offset.y())
            if length < 5.0:
                end_on = (vz, lbl, col)
                continue
            unit = offset / length
            head = min(7.5, length * 0.78)
            base = end - unit * head
            wing = QPointF(-unit.y(), unit.x()) * (head * 0.46)
            painter.setPen(QPen(col, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(origin, base)
            painter.setBrush(col)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPolygon(QPolygonF([end, base + wing, base - wing]))
            lp = end + unit * 9.0
            painter.setPen(col)
            box_h = max(18.0, float(painter.fontMetrics().height()) + 2.0)
            box_w = max(14.0, box_h * 0.85)
            painter.drawText(
                QRectF(lp.x() - box_w * 0.5, lp.y() - box_h * 0.5, box_w, box_h),
                Qt.AlignmentFlag.AlignCenter,
                lbl,
            )

        if end_on is not None:
            vz, _lbl, col = end_on
            painter.setPen(QPen(col, 1.4))
            painter.setBrush(canvas_bg)
            painter.drawEllipse(origin, 4.8, 4.8)
            if vz > 0:
                painter.setBrush(col)
                painter.drawEllipse(origin, 1.7, 1.7)
            else:
                painter.drawLine(origin + QPointF(-2, -2), origin + QPointF(2, 2))
                painter.drawLine(origin + QPointF(-2, 2), origin + QPointF(2, -2))
