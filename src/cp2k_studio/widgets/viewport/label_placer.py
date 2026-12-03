"""Obstacle-avoiding 2D screen-space label placement geometry helpers."""

from __future__ import annotations

import math
from typing import Sequence, Tuple

from PySide6.QtCore import QRectF

_ANGLES_DEG: Tuple[float, ...] = (
    -90.0, -45.0, -135.0, 0.0, 180.0, 45.0, 135.0, 90.0,
    -67.5, -112.5, -22.5, -157.5, 22.5, 157.5, 67.5, 112.5,
)


def point_to_rect_dist(px: float, py: float, rx: float, ry: float, rw: float, rh: float) -> float:
    cx = min(max(px, rx), rx + rw)
    cy = min(max(py, ry), ry + rh)
    return math.hypot(px - cx, py - cy)


def seg_to_rect_dist(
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
        return point_to_rect_dist(x0, y0, rx, ry, rw, rh)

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
        d = point_to_rect_dist(x0 + dx * t, y0 + dy * t, rx, ry, rw, rh)
        if d < best:
            best = d
            if best == 0.0:
                return 0.0
    return best


def find_clear_label_rect(
    *,
    canvas_w: float,
    canvas_h: float,
    sx: float,
    sy: float,
    sr: float,
    lw: float,
    lh: float,
    ring_pad: float,
    font_scale: float,
    atoms_all: Sequence[Tuple[float, float, float]],
    bond_segs: Sequence[Tuple[float, float, float, float, float]],
    placed_rects: Sequence[QRectF],
) -> Tuple[QRectF, float]:
    """Choose a label rectangle around `(sx, sy)` that avoids atoms, bonds, HUD, and other labels."""
    hx, hy = lw * 0.5, lh * 0.5
    search_r = sr + ring_pad + max(lw, lh) + 32.0

    local_atoms = [
        (ax, ay, ar)
        for ax, ay, ar in atoms_all
        if abs(ax - sx) <= search_r + ar and abs(ay - sy) <= search_r + ar
    ]
    local_bonds = [
        (bx0, by0, bx1, by1, br)
        for bx0, by0, bx1, by1, br in bond_segs
        if max(bx0, bx1) + br >= sx - search_r
        and min(bx0, bx1) - br <= sx + search_r
        and max(by0, by1) + br >= sy - search_r
        and min(by0, by1) - br <= sy + search_r
    ]
    local_placed = [
        pr
        for pr in placed_rects
        if abs(pr.center().x() - sx) <= search_r + pr.width()
        and abs(pr.center().y() - sy) <= search_r + pr.height()
    ]

    hud_top = QRectF(0.0, 0.0, 320.0 * font_scale, 56.0 * font_scale)
    hud_triad = QRectF(max(0.0, canvas_w - 92.0), max(0.0, canvas_h - 92.0), 92.0, 92.0)

    best_rect = QRectF(sx - hx, sy - sr - ring_pad - 6.0 - lh, lw, lh)
    best_total = float("inf")
    best_overlap = float("inf")

    for ring_idx, gap in enumerate((5.5, 13.0)):
        r_ring = sr + ring_pad + gap
        for ang_idx, deg in enumerate(_ANGLES_DEG):
            rad = math.radians(deg)
            cos_t = math.cos(rad)
            sin_t = math.sin(rad)
            m = max(abs(cos_t), abs(sin_t), 1e-6)
            cx = sx + cos_t * r_ring + (cos_t / m) * hx
            cy = sy + sin_t * r_ring + (sin_t / m) * hy
            rx = cx - hx
            ry = cy - hy
            cand = QRectF(rx, ry, lw, lh)

            overlap_cost = 0.0
            if rx < 6.0:
                overlap_cost += 400.0 * (6.0 - rx)
            if ry < 6.0:
                overlap_cost += 400.0 * (6.0 - ry)
            if rx + lw > canvas_w - 6.0:
                overlap_cost += 400.0 * (rx + lw - (canvas_w - 6.0))
            if ry + lh > canvas_h - 6.0:
                overlap_cost += 400.0 * (ry + lh - (canvas_h - 6.0))

            for ax, ay, ar in local_atoms:
                d = point_to_rect_dist(ax, ay, rx, ry, lw, lh)
                if d < ar + 3.0:
                    pen = (ar + 3.0) - d
                    overlap_cost += 120.0 * pen * pen

            for bx0, by0, bx1, by1, br in local_bonds:
                pad = br + 3.0
                if max(bx0, bx1) + pad < rx or min(bx0, bx1) - pad > rx + lw:
                    continue
                if max(by0, by1) + pad < ry or min(by0, by1) - pad > ry + lh:
                    continue
                d = seg_to_rect_dist(bx0, by0, bx1, by1, rx, ry, lw, lh)
                if d < pad:
                    pen = pad - d
                    overlap_cost += 90.0 * pen * pen

            for pr in local_placed:
                exp_pr = pr.adjusted(-2.0, -2.0, 2.0, 2.0)
                if cand.intersects(exp_pr):
                    inter = cand.intersected(exp_pr)
                    overlap_cost += 80.0 * (inter.width() * inter.height() + 8.0)

            if cand.intersects(hud_top) or cand.intersects(hud_triad):
                overlap_cost += 250.0

            total = overlap_cost + ring_idx * 4.0 + ang_idx * 0.05
            if total < best_total:
                best_total = total
                best_overlap = overlap_cost
                best_rect = cand
                if overlap_cost == 0.0 and ring_idx == 0 and ang_idx == 0:
                    return best_rect, 0.0
        if best_overlap == 0.0:
            return best_rect, 0.0

    clamped_x = min(max(6.0, best_rect.x()), max(6.0, canvas_w - lw - 6.0))
    clamped_y = min(max(6.0, best_rect.y()), max(6.0, canvas_h - lh - 6.0))
    return QRectF(clamped_x, clamped_y, lw, lh), best_overlap
