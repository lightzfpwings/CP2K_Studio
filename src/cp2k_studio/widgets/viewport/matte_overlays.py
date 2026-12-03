"""Obstacle-avoiding labels, selection measurements, overlay text, and axes triad."""

from __future__ import annotations

import math
from typing import List, Tuple

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPolygonF, QRadialGradient

from cp2k_studio.core.i18n import tr
from cp2k_studio.core.structure_bridge import measure_angle, measure_dihedral, measure_distance
from cp2k_studio.widgets.themes import make_monospace_font
from .geometry import _ACCENT_DARK, _ACCENT_LIGHT, _FIXED_RING


class _MatteOverlaysMixin:
    """Renders collision-avoiding bond/angle labels, status overlays, and XYZ axes triad."""

    @staticmethod
    def _point_to_rect_dist(px: float, py: float, rx: float, ry: float, rw: float, rh: float) -> float:
        cx = min(max(px, rx), rx + rw)
        cy = min(max(py, ry), ry + rh)
        return math.hypot(px - cx, py - cy)

    @staticmethod
    def _seg_to_rect_dist(
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        rx: float,
        ry: float,
        rw: float,
        rh: float,
    ) -> float:
        """Accurate minimum Euclidean distance between a 2D bond segment and a label box."""
        cx = rx + rw * 0.5
        cy = ry + rh * 0.5
        dx = x1 - x0
        dy = y1 - y0
        denom = dx * dx + dy * dy
        if denom < 1e-9:
            return _MatteOverlaysMixin._point_to_rect_dist(x0, y0, rx, ry, rw, rh)

        # Sample closest point to box center, endpoints, interior quarters, and box corner projections
        ts = [
            0.0,
            0.25,
            0.5,
            0.75,
            1.0,
            min(1.0, max(0.0, ((cx - x0) * dx + (cy - y0) * dy) / denom)),
        ]
        for corner_x, corner_y in ((rx, ry), (rx + rw, ry), (rx, ry + rh), (rx + rw, ry + rh)):
            ts.append(min(1.0, max(0.0, ((corner_x - x0) * dx + (corner_y - y0) * dy) / denom)))

        best = float("inf")
        for t in ts:
            px = x0 + dx * t
            py = y0 + dy * t
            d = _MatteOverlaysMixin._point_to_rect_dist(px, py, rx, ry, rw, rh)
            if d < best:
                best = d
                if best == 0.0:
                    return 0.0
        return best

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
        """Choose a label rectangle around `(sx, sy)` that avoids atoms, bonds, HUD, and other labels."""
        w, h = float(self.width()), float(self.height())
        hx, hy = lw * 0.5, lh * 0.5
        search_r = sr + ring_pad + max(lw, lh) + 32.0

        # Pre-filter local obstacles for O(1) scoring per label even on large COF/MOF structures
        local_atoms = [
            (ax, ay, ar)
            for ax, ay, ar in self._projected_atoms_all
            if abs(ax - sx) <= search_r + ar and abs(ay - sy) <= search_r + ar
        ]
        local_bonds = [
            (bx0, by0, bx1, by1, br)
            for bx0, by0, bx1, by1, br in self._projected_bond_segs
            if max(bx0, bx1) + br >= sx - search_r
            and min(bx0, bx1) - br <= sx + search_r
            and max(by0, by1) + br >= sy - search_r
            and min(by0, by1) - br <= sy + search_r
        ]
        local_placed = [
            pr for pr in placed_rects
            if abs(pr.center().x() - sx) <= search_r + pr.width()
            and abs(pr.center().y() - sy) <= search_r + pr.height()
        ]

        # Preferred angles in screen space (-90 = above atom, 0 = right, +90 = below, 180 = left)
        angles_deg = (
            -90.0, -45.0, -135.0, 0.0, 180.0, 45.0, 135.0, 90.0,
            -67.5, -112.5, -22.5, -157.5, 22.5, 157.5, 67.5, 112.5,
        )
        hud_top = QRectF(0.0, 0.0, 320.0, 56.0)
        hud_triad = QRectF(max(0.0, w - 92.0), max(0.0, h - 92.0), 92.0, 92.0)

        best_rect = QRectF(sx - hx, sy - sr - ring_pad - 6.0 - lh, lw, lh)
        best_total = float("inf")
        best_overlap = float("inf")

        for ring_idx, gap in enumerate((5.5, 13.0)):
            r_ring = sr + ring_pad + gap
            for ang_idx, deg in enumerate(angles_deg):
                rad = math.radians(deg)
                cos_t = math.cos(rad)
                sin_t = math.sin(rad)
                m = max(abs(cos_t), abs(sin_t), 1e-6)
                ux = cos_t / m
                uy = sin_t / m
                cx = sx + cos_t * r_ring + ux * hx
                cy = sy + sin_t * r_ring + uy * hy
                rx = cx - hx
                ry = cy - hy
                cand = QRectF(rx, ry, lw, lh)

                overlap_cost = 0.0
                # 1. Keep inside canvas margins
                if rx < 6.0:
                    overlap_cost += 400.0 * (6.0 - rx)
                if ry < 6.0:
                    overlap_cost += 400.0 * (6.0 - ry)
                if rx + lw > w - 6.0:
                    overlap_cost += 400.0 * (rx + lw - (w - 6.0))
                if ry + lh > h - 6.0:
                    overlap_cost += 400.0 * (ry + lh - (h - 6.0))

                # 2. Avoid all rendered atom spheres
                for ax, ay, ar in local_atoms:
                    d = self._point_to_rect_dist(ax, ay, rx, ry, lw, lh)
                    if d < ar + 3.0:
                        pen = (ar + 3.0) - d
                        overlap_cost += 120.0 * pen * pen

                # 3. Avoid all rendered bond cylinders
                for bx0, by0, bx1, by1, br in local_bonds:
                    pad = br + 3.0
                    if max(bx0, bx1) + pad < rx or min(bx0, bx1) - pad > rx + lw:
                        continue
                    if max(by0, by1) + pad < ry or min(by0, by1) - pad > ry + lh:
                        continue
                    d = self._seg_to_rect_dist(bx0, by0, bx1, by1, rx, ry, lw, lh)
                    if d < pad:
                        pen = pad - d
                        overlap_cost += 90.0 * pen * pen

                # 4. Avoid other placed labels
                for pr in local_placed:
                    exp_pr = pr.adjusted(-2.0, -2.0, 2.0, 2.0)
                    if cand.intersects(exp_pr):
                        inter = cand.intersected(exp_pr)
                        overlap_cost += 80.0 * (inter.width() * inter.height() + 8.0)

                # 5. Gently avoid HUD text & bottom-right XYZ triad
                if cand.intersects(hud_top) or cand.intersects(hud_triad):
                    overlap_cost += 250.0

                # Subtle aesthetic preference for Ring 1 and clean top/diagonal cardinal directions
                tie_bias = ring_idx * 4.0 + ang_idx * 0.05
                total = overlap_cost + tie_bias
                if total < best_total:
                    best_total = total
                    best_overlap = overlap_cost
                    best_rect = cand
                    if overlap_cost == 0.0 and ring_idx == 0 and ang_idx == 0:
                        return best_rect, 0.0
            if best_overlap == 0.0:
                return best_rect, 0.0

        # Clamp strictly into canvas if every candidate was tight
        clamped_x = min(max(6.0, best_rect.x()), max(6.0, w - lw - 6.0))
        clamped_y = min(max(6.0, best_rect.y()), max(6.0, h - lh - 6.0))
        return QRectF(clamped_x, clamped_y, lw, lh), best_overlap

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
        """Render atom/charge annotation cleanly without an opaque box covering atoms or bonds."""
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
        if canvas_size is not None:
            cw, ch = float(canvas_size[0]), float(canvas_size[1])
        else:
            cw, ch = float(self.width()), float(self.height())

        def _is_on_screen(x: float, y: float, r: float) -> bool:
            return (-r <= x <= cw + r) and (-r <= y <= ch + r)

        # 1. Selected atom rings + smart obstacle-avoiding transparent labels (highest priority)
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

        # 2. All-atom labels (when Labels toggle is active), avoiding atoms, bonds, and selection labels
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

        painter.setFont(self.font())
        painter.setPen(muted_ink)
        painter.drawText(16, 24, tr("viewport.overlay.geometry", model=model_label))

        cell_info = st.cell_lengths_angles()
        if cell_info is not None:
            a, b, c, al, be, ga, _ = cell_info
            pbc_str = "".join(ax for ax, fl in zip(("X", "Y", "Z"), st.pbc) if fl) or "NONE"
            cell_line = f"PBC {pbc_str}  ·  a={a:.2f}  b={b:.2f}  c={c:.2f} Å  ({al:.1f}°, {be:.1f}°, {ga:.1f}°)"
        else:
            cell_line = tr("viewport.overlay.non_periodic")
        painter.setFont(self._mono_font)
        painter.drawText(16, 46, cell_line)

        if self._selected:
            if len(self._selected) <= 4:
                names = ", ".join(f"{st.symbols[i]}{i + 1}" for i in self._selected)
                sel_text = tr("viewport.overlay.selected_names", names=names)
            else:
                sel_text = tr("viewport.overlay.selected_count", count=len(self._selected))
            painter.setFont(self.font())
            painter.setPen(accent)
            tw = painter.fontMetrics().horizontalAdvance(sel_text)
            painter.drawText(int(cw) - 18 - tw, 24, sel_text)

    def _draw_axes_triad(
        self,
        painter: QPainter,
        canvas_bg: QColor,
        *,
        canvas_size: Optional[Tuple[float, float]] = None,
    ) -> None:
        if canvas_size is not None:
            cw, ch = float(canvas_size[0]), float(canvas_size[1])
        else:
            cw, ch = float(self.width()), float(self.height())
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
            painter.drawText(QRectF(lp.x() - 7, lp.y() - 9, 14, 18), Qt.AlignmentFlag.AlignCenter, lbl)

        if end_on is not None:
            vz, lbl, col = end_on
            painter.setPen(QPen(col, 1.4))
            painter.setBrush(canvas_bg)
            painter.drawEllipse(origin, 4.8, 4.8)
            if vz > 0:
                painter.setBrush(col)
                painter.drawEllipse(origin, 1.7, 1.7)
            else:
                painter.drawLine(origin + QPointF(-2, -2), origin + QPointF(2, 2))
                painter.drawLine(origin + QPointF(-2, 2), origin + QPointF(2, -2))
