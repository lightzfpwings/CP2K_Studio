"""Matte ceramic 3D drawing primitives (isosurface lobes, unit cell, bond cylinders)."""

from __future__ import annotations

import math
from typing import List, Tuple

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF

from cp2k_studio.core.color_packs import get_color_pack_manager
from cp2k_studio.core.volumetric import IsosurfaceMesh

from .geometry import _blend_qcolor, _cell_edges
from .matte_cpu_scene import _MatteCpuSceneMixin


class _MattePrimitivesMixin(_MatteCpuSceneMixin):
    """Draws studio ceramic spheres, cylinder-seam bonds, unit cells, and volumetric facets."""

    def _append_isosurface_draw_items(
        self,
        draw_items: List[Tuple[float, int, object]],
        iso: IsosurfaceMesh,
        project_batch,
        cam_t: np.ndarray,
    ) -> None:
        """Project and shade orbital/volumetric isosurface triangles for depth-sorted painting."""
        l1 = np.array([-0.38, 0.54, 0.75], dtype=np.float64)
        l1 /= np.linalg.norm(l1)
        l2 = np.array([0.65, -0.25, 0.72], dtype=np.float64)
        l2 /= np.linalg.norm(l2)
        h1 = l1 + np.array([0.0, 0.0, 1.0], dtype=np.float64)
        h1 /= np.linalg.norm(h1)

        is_wire = iso.style == "wireframe"
        is_solid = iso.style == "solid"
        base_opacity = 1.0 if is_solid else max(0.08, min(1.0, float(iso.opacity)))

        lobes = (
            (iso.pos_verts, iso.pos_faces, iso.pos_normals, QColor(iso.pos_color)),
            (iso.neg_verts, iso.neg_faces, iso.neg_normals, QColor(iso.neg_color)),
        )
        for verts, faces, normals, base_col in lobes:
            n_faces = len(faces)
            if len(verts) == 0 or n_faces == 0:
                continue

            step = max(1, n_faces // 2200) if n_faces > 2200 else 1
            f_use = faces[::step] if step > 1 else faces

            pv = project_batch(verts.astype(np.float64, copy=False))
            pn = normals.astype(np.float64, copy=False) @ cam_t

            tri_pts = pv[f_use]
            fz = tri_pts[:, :, 2].mean(axis=1)

            fn = pn[f_use].mean(axis=1)
            fn_len = np.linalg.norm(fn, axis=1, keepdims=True)
            fn = np.divide(fn, np.maximum(fn_len, 1e-8))

            ax = tri_pts[:, 1, 0] - tri_pts[:, 0, 0]
            ay = tri_pts[:, 1, 1] - tri_pts[:, 0, 1]
            bx = tri_pts[:, 2, 0] - tri_pts[:, 0, 0]
            by = tri_pts[:, 2, 1] - tri_pts[:, 0, 1]
            area2 = np.abs(ax * by - ay * bx)

            nz = fn[:, 2]
            keep = ((area2 > 0.35) & (nz >= -0.06)) if is_solid else (area2 > 0.35)
            if not np.any(keep):
                continue

            tri_pts = tri_pts[keep]
            fz = fz[keep]
            fn = fn[keep]
            nz = nz[keep]

            sign = np.where(nz >= 0.0, 1.0, -1.0)
            fn_v = fn * sign[:, None]
            diff1 = np.clip(fn_v @ l1, 0.0, 1.0)
            diff2 = np.clip(fn_v @ l2, 0.0, 1.0)
            spec = (np.clip(fn_v @ h1, 0.0, 1.0) ** 18.0) * 0.28
            rim = (1.0 - np.clip(fn_v[:, 2], 0.0, 1.0)) ** 2.2

            lit = 0.28 + 0.60 * diff1 + 0.16 * diff2
            br, bg, bb = float(base_col.red()), float(base_col.green()), float(base_col.blue())
            rr = np.clip(br * lit + (255.0 - br) * spec, 0.0, 255.0).astype(np.int32)
            gg = np.clip(bg * lit + (255.0 - bg) * spec, 0.0, 255.0).astype(np.int32)
            bb_arr = np.clip(bb * lit + (255.0 - bb) * spec, 0.0, 255.0).astype(np.int32)

            if is_wire:
                alphas = np.full(len(fz), int(round(max(0.25, base_opacity) * 210)), dtype=np.int32)
            elif is_solid:
                alphas = np.full(len(fz), 255, dtype=np.int32)
            else:
                back_mul = np.where(nz >= 0.0, 1.0, 0.58)
                eff_op = np.clip(base_opacity * back_mul * (0.76 + 0.38 * rim), 0.06, 0.96)
                alphas = np.round(eff_op * 255.0).astype(np.int32)

            x0, y0 = tri_pts[:, 0, 0].tolist(), tri_pts[:, 0, 1].tolist()
            x1, y1 = tri_pts[:, 1, 0].tolist(), tri_pts[:, 1, 1].tolist()
            x2, y2 = tri_pts[:, 2, 0].tolist(), tri_pts[:, 2, 1].tolist()
            zs, rs, gs, bs, als = fz.tolist(), rr.tolist(), gg.tolist(), bb_arr.tolist(), alphas.tolist()

            for k in range(len(zs)):
                draw_items.append(
                    (zs[k], 2, (x0[k], y0[k], x1[k], y1[k], x2[k], y2[k], rs[k], gs[k], bs[k], als[k], is_wire, is_solid))
                )

    @staticmethod
    def _draw_isosurface_triangle(
        painter: QPainter,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        r: int,
        g: int,
        b: int,
        alpha: int,
        is_wire: bool,
        is_solid: bool,
    ) -> None:
        poly = QPolygonF((QPointF(x0, y0), QPointF(x1, y1), QPointF(x2, y2)))
        col = QColor(r, g, b, alpha)
        if is_wire:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(col, 0.75))
            painter.drawPolygon(poly)
        else:
            painter.setBrush(QBrush(col))
            painter.setPen(QPen(col, 0.45) if is_solid else Qt.PenStyle.NoPen)
            painter.drawPolygon(poly)

    def _draw_unit_cell(self, painter: QPainter, cell: np.ndarray, project_batch) -> None:
        edges = _cell_edges(cell)
        pts = np.vstack([p for edge in edges for p in edge])
        proj = project_batch(pts)

        axis_colors = (QColor("#B85A50"), QColor("#3D8265"), QColor("#3E74AB"))
        axis_names = ("a", "b", "c")
        box_color = QColor("#C6BEB2") if self._theme == "light" else QColor("#4A5052")

        for k in range(len(edges)):
            p0 = QPointF(float(proj[2 * k, 0]), float(proj[2 * k, 1]))
            p1 = QPointF(float(proj[2 * k + 1, 0]), float(proj[2 * k + 1, 1]))
            if k < 3:
                pen = QPen(axis_colors[k], 1.65, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
                painter.setPen(pen)
                painter.drawLine(p0, p1)
                vec = p1 - p0
                vlen = math.hypot(vec.x(), vec.y())
                if vlen > 18.0:
                    tip = p1 + QPointF(vec.x() / vlen * 9.0, vec.y() / vlen * 9.0)
                    painter.setFont(self._mono_font)
                    painter.setPen(axis_colors[k])
                    painter.drawText(
                        QRectF(tip.x() - 7, tip.y() - 9, 14, 18),
                        Qt.AlignmentFlag.AlignCenter,
                        axis_names[k],
                    )
            else:
                pen = QPen(box_color, 1.1, Qt.PenStyle.DashLine)
                pen.setDashPattern([4.5, 3.5])
                painter.setPen(pen)
                painter.drawLine(p0, p1)

    def _draw_matte_bond(
        self,
        painter: QPainter,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        width: float,
        u_z: float,
        has_front_collar: bool,
        c0: QColor,
        c1: QColor,
        is_primary: bool,
        depth_fade: float,
        canvas_bg: QColor,
    ) -> None:
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy)
        if length < 0.4:
            return
        alpha = 255 if is_primary else 148
        r_px = width * 0.5
        nx, ny = -dy / length, dx / length
        light_sign = 1.0 if (nx * -0.36 + ny * -0.52 >= 0.0) else -1.0

        if self._model == "ball-and-stick":
            ry_cap = r_px * u_z if has_front_collar else 0.0

            painter.save()
            painter.translate(x0, y0)
            painter.rotate(math.degrees(math.atan2(dy, dx)))

            path = QPainterPath()
            path.moveTo(length, -r_px)
            path.lineTo(0.0, -r_px)
            if ry_cap > 0.15:
                path.arcTo(QRectF(-ry_cap, -r_px, 2.0 * ry_cap, 2.0 * r_px), 90.0, 180.0)
            else:
                path.lineTo(0.0, r_px)
            path.lineTo(length, r_px)
            path.closeSubpath()

            grad = QLinearGradient(0.0, light_sign * r_px, 0.0, -light_sign * r_px)
            bond_cols = getattr(self, "_frame_bond_colors", None)
            if bond_cols is None:
                b_l_hex, b_m_hex, b_d_hex = get_color_pack_manager().resolve_bond_hex()
                bond_cols = (QColor(b_l_hex), QColor(b_m_hex), QColor(b_d_hex))
            l_c = _blend_qcolor(bond_cols[0], canvas_bg, depth_fade)
            m_c = _blend_qcolor(bond_cols[1], canvas_bg, depth_fade)
            d_c = _blend_qcolor(bond_cols[2], canvas_bg, depth_fade)
            b_c = _blend_qcolor(d_c, m_c, 0.24)
            for c in (l_c, m_c, d_c, b_c):
                c.setAlpha(alpha)
            grad.setColorAt(0.00, l_c)
            grad.setColorAt(0.36, m_c)
            grad.setColorAt(0.84, d_c)
            grad.setColorAt(1.00, b_c)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(grad))
            painter.drawPath(path)

            if has_front_collar and r_px >= 1.5:
                ao_len = min(length, max(3.0, r_px * 1.45))
                ao_alpha = round((26.0 + 38.0 * u_z) * (alpha / 255.0))
                ao_grad = QLinearGradient(-ry_cap, 0.0, ao_len, 0.0)
                ao_grad.setColorAt(0.0, QColor(20, 26, 30, ao_alpha))
                ao_grad.setColorAt(1.0, QColor(20, 26, 30, 0))
                painter.setBrush(QBrush(ao_grad))
                painter.drawPath(path)

                if ry_cap > 0.45:
                    seam = QPainterPath()
                    seam.moveTo(0.0, -r_px)
                    seam.arcTo(QRectF(-ry_cap, -r_px, 2.0 * ry_cap, 2.0 * r_px), 90.0, 180.0)
                    seam_alpha = round((28.0 + 52.0 * u_z) * (alpha / 255.0))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.setPen(QPen(QColor(22, 28, 32, seam_alpha), 0.75))
                    painter.drawPath(seam)

            painter.restore()
        elif self._model == "stick":
            a0 = _blend_qcolor(c0, canvas_bg, depth_fade)
            a1 = _blend_qcolor(c1, canvas_bg, depth_fade)
            half_len = length * 0.5
            ry_mid = r_px * u_z

            def _cyl_brush(base: QColor) -> QBrush:
                hi = _blend_qcolor(base.lighter(115), QColor("#FFFDF8"), 0.10)
                mid = QColor(base)
                sh = base.darker(126)
                for col in (hi, mid, sh):
                    col.setAlpha(alpha)
                g = QLinearGradient(0.0, light_sign * r_px, 0.0, -light_sign * r_px)
                g.setColorAt(0.0, hi)
                g.setColorAt(0.38, mid)
                g.setColorAt(1.0, sh)
                return QBrush(g)

            painter.save()
            painter.translate(x0, y0)
            painter.rotate(math.degrees(math.atan2(dy, dx)))
            painter.setPen(Qt.PenStyle.NoPen)

            p0 = QPainterPath()
            p0.moveTo(half_len + 0.35, -r_px)
            p0.lineTo(0.0, -r_px)
            if has_front_collar and ry_mid > 0.15:
                p0.arcTo(QRectF(-ry_mid, -r_px, 2.0 * ry_mid, 2.0 * r_px), 90.0, 180.0)
            else:
                p0.lineTo(0.0, r_px)
            p0.lineTo(half_len + 0.35, r_px)
            p0.closeSubpath()
            painter.setBrush(_cyl_brush(a0))
            painter.drawPath(p0)

            p1 = QPainterPath()
            p1.moveTo(length, -r_px)
            p1.lineTo(half_len, -r_px)
            if ry_mid > 0.15:
                p1.arcTo(QRectF(half_len - ry_mid, -r_px, 2.0 * ry_mid, 2.0 * r_px), 90.0, 180.0)
            else:
                p1.lineTo(half_len, r_px)
            p1.lineTo(length, r_px)
            p1.closeSubpath()
            painter.setBrush(_cyl_brush(a1))
            painter.drawPath(p1)
            painter.restore()
        else:
            a0 = _blend_qcolor(c0, canvas_bg, depth_fade)
            a1 = _blend_qcolor(c1, canvas_bg, depth_fade)
            a0.setAlpha(alpha)
            a1.setAlpha(alpha)
            mx, my = (x0 + x1) * 0.5, (y0 + y1) * 0.5
            painter.setPen(QPen(a0, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            painter.drawLine(QPointF(x0, y0), QPointF(mx, my))
            painter.setPen(QPen(a1, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            painter.drawLine(QPointF(mx, my), QPointF(x1, y1))
