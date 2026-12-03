"""Matte ceramic 3D drawing primitives (isosurface lobes, unit cell, bonds, spheres)."""

from __future__ import annotations

import math
from typing import List, Optional, Tuple

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)

from cp2k_studio.core.color_packs import get_color_pack_manager
from cp2k_studio.core.structure_bridge import get_display_radius
from cp2k_studio.core.volumetric import IsosurfaceMesh
from .geometry import _ACCENT_DARK, _ACCENT_LIGHT, _FIXED_RING, _blend_qcolor, _cell_edges, _element_qcolor


class _MattePrimitivesMixin:
    """Draws studio ceramic spheres, cylinder-seam bonds, unit cells, and volumetric facets."""

    def _append_isosurface_draw_items(
        self,
        draw_items: List[Tuple[float, int, object]],
        iso: IsosurfaceMesh,
        project_batch,
        cam_t: np.ndarray,
    ) -> None:
        """Project and shade orbital/volumetric isosurface triangles for depth-sorted painting."""
        # Studio 3-point key + fill lights aligned with ceramic sphere highlights
        l1 = np.array([-0.38, 0.54, 0.75], dtype=np.float64)
        l1 /= np.linalg.norm(l1)
        l2 = np.array([0.65, -0.25, 0.72], dtype=np.float64)
        l2 /= np.linalg.norm(l2)
        h1 = l1 + np.array([0.0, 0.0, 1.0], dtype=np.float64)
        h1 /= np.linalg.norm(h1)

        is_wire = iso.style == "wireframe"
        is_solid = iso.style == "solid"
        base_opacity = 1.0 if is_solid else max(0.08, min(1.0, float(iso.opacity)))
        is_dragging = self._button is not None

        lobes = (
            (iso.pos_verts, iso.pos_faces, iso.pos_normals, QColor(iso.pos_color)),
            (iso.neg_verts, iso.neg_faces, iso.neg_normals, QColor(iso.neg_color)),
        )
        for verts, faces, normals, base_col in lobes:
            n_faces = len(faces)
            if len(verts) == 0 or n_faces == 0:
                continue

            # Headless-only software fallback: cap triangle budget so CPU never stalls
            step = max(1, n_faces // 2200) if n_faces > 2200 else 1
            f_use = faces[::step] if step > 1 else faces

            pv = project_batch(verts.astype(np.float64, copy=False))
            pn = normals.astype(np.float64, copy=False) @ cam_t

            tri_pts = pv[f_use]  # (Nf, 3, 3)
            fz = tri_pts[:, :, 2].mean(axis=1)

            fn = pn[f_use].mean(axis=1)
            fn_len = np.linalg.norm(fn, axis=1, keepdims=True)
            fn = np.divide(fn, np.maximum(fn_len, 1e-8))

            # Screen-space signed area to skip degenerate zero-area slivers
            ax = tri_pts[:, 1, 0] - tri_pts[:, 0, 0]
            ay = tri_pts[:, 1, 1] - tri_pts[:, 0, 1]
            bx = tri_pts[:, 2, 0] - tri_pts[:, 0, 0]
            by = tri_pts[:, 2, 1] - tri_pts[:, 0, 1]
            area2 = np.abs(ax * by - ay * bx)

            nz = fn[:, 2]
            if is_solid:
                keep = (area2 > 0.35) & (nz >= -0.06)
            else:
                keep = area2 > 0.35
            if not np.any(keep):
                continue

            tri_pts = tri_pts[keep]
            fz = fz[keep]
            fn = fn[keep]
            nz = nz[keep]

            # Two-sided shading normal facing viewer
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
                # Fresnel glass-like rim enhancement + subtle back-face attenuation
                back_mul = np.where(nz >= 0.0, 1.0, 0.58)
                eff_op = np.clip(base_opacity * back_mul * (0.76 + 0.38 * rim), 0.06, 0.96)
                alphas = np.round(eff_op * 255.0).astype(np.int32)

            x0 = tri_pts[:, 0, 0].tolist()
            y0 = tri_pts[:, 0, 1].tolist()
            x1 = tri_pts[:, 1, 0].tolist()
            y1 = tri_pts[:, 1, 1].tolist()
            x2 = tri_pts[:, 2, 0].tolist()
            y2 = tri_pts[:, 2, 1].tolist()
            zs = fz.tolist()
            rs = rr.tolist()
            gs = gg.tolist()
            bs = bb_arr.tolist()
            als = alphas.tolist()

            for k in range(len(zs)):
                draw_items.append(
                    (
                        zs[k],
                        2,
                        (x0[k], y0[k], x1[k], y1[k], x2[k], y2[k], rs[k], gs[k], bs[k], als[k], is_wire, is_solid),
                    )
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
            if is_solid:
                painter.setPen(QPen(col, 0.45))
            else:
                painter.setPen(Qt.PenStyle.NoPen)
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

            # Subtle contact ambient occlusion where the cylinder emerges from the back sphere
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

            # Back half (0 -> mid) with foreshortened elliptical wrap at the back joint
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

            # Front half (mid -> length) with exact foreshortened elliptical cross-section at midpoint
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

    def _draw_matte_atom(
        self,
        painter: QPainter,
        idx: int,
        sx: float,
        sy: float,
        sr: float,
        base_color: QColor,
        is_primary: bool,
        depth_fade: float,
        canvas_bg: QColor,
    ) -> None:
        if is_primary and self._hover_idx == idx:
            outer = sr + 8.0
            halo = QRadialGradient(QPointF(sx, sy), outer)
            halo.setColorAt(sr / outer, QColor(30, 91, 88, 190))
            halo.setColorAt((sr + 3.2) / outer, QColor(90, 175, 169, 130))
            halo.setColorAt(1.0, QColor(90, 175, 169, 0))
            painter.setBrush(halo)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(sx, sy), outer, outer)

        color = _blend_qcolor(base_color, canvas_bg, depth_fade)
        alpha = 255 if is_primary else 160
        color.setAlpha(alpha)

        if self._model == "wireframe":
            painter.setBrush(color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(sx, sy), sr, sr)
        elif self._model == "stick":
            grad = QRadialGradient(QPointF(sx - sr * 0.28, sy - sr * 0.34), sr * 1.44)
            c0 = _blend_qcolor(color.lighter(115), QColor("#FFFDF8"), 0.10)
            c1 = QColor(color)
            c2 = color.darker(126)
            for c in (c0, c1, c2):
                c.setAlpha(alpha)
            grad.setColorAt(0.00, c0)
            grad.setColorAt(0.40, c1)
            grad.setColorAt(1.00, c2)
            painter.setBrush(QBrush(grad))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(sx, sy), sr, sr)
        else:
            # 5-stop studio ceramic matte sphere shading with soft warm highlight & subtle bounce edge
            grad = QRadialGradient(QPointF(sx - sr * 0.28, sy - sr * 0.34), sr * 1.44)
            c0 = _blend_qcolor(color.lighter(113), QColor("#FFFDF8"), 0.14)
            c1 = QColor(color)
            c2 = color.darker(115)
            c3 = color.darker(136)
            c4 = color.darker(123)  # Gentle studio bounce-light rim
            for c in (c0, c1, c2, c3, c4):
                c.setAlpha(alpha)
            grad.setColorAt(0.00, c0)
            grad.setColorAt(0.36, c1)
            grad.setColorAt(0.74, c2)
            grad.setColorAt(0.92, c3)
            grad.setColorAt(1.00, c4)
            rim = color.darker(128)
            rim.setAlpha(alpha)
            painter.setBrush(QBrush(grad))
            painter.setPen(QPen(rim, 0.75))
            painter.drawEllipse(QPointF(sx, sy), sr, sr)

    def _paint_cpu_molecules(
        self,
        painter: QPainter,
        *,
        canvas_bg: QColor,
        scale: float,
        project_batch,
        cam_t: np.ndarray,
        iso: Optional[IsosurfaceMesh],
        iso_used_gpu: bool,
    ) -> None:
        """Depth-sorted CPU QPainter fallback for software mode, headless CI, and vector PDF export."""
        scene = self._display_scene
        m_atoms = len(scene.symbols)
        draw_items: List[Tuple[float, int, object]] = []
        primary_list: List[Tuple[int, float, float, float, float]] = []
        pickable_list: List[Tuple[int, float, float, float, float]] = []
        pick_bonds_list: List[Tuple[int, float, float, float, float, float, float]] = []
        atoms_all_list: List[Tuple[float, float, float]] = []
        bond_segs_list: List[Tuple[float, float, float, float, float]] = []
        b_l_hex, b_m_hex, b_d_hex = get_color_pack_manager().resolve_bond_hex()
        self._frame_bond_colors = (QColor(b_l_hex), QColor(b_m_hex), QColor(b_d_hex))

        if m_atoms > 0:
            proj = project_batch(scene.positions)
            z_min = float(proj[:, 2].min())
            z_max = float(proj[:, 2].max())
            z_span = max(z_max - z_min, 1e-4)

            vis_key = (id(scene), m_atoms, self._model, self._theme, get_color_pack_manager().current_id)
            if self._cached_visual_key != vis_key or self._cached_radii_ang is None or self._cached_colors is None:
                self._cached_radii_ang = [get_display_radius(sym, self._model) for sym in scene.symbols]
                self._cached_colors = [_element_qcolor(sym, self._model, self._theme) for sym in scene.symbols]
                self._cached_visual_key = vis_key
            radii_ang = self._cached_radii_ang
            colors = self._cached_colors

            if self._model != "space-filling" and scene.bonds:
                for i, j in scene.bonds:
                    x0, y0, z0 = float(proj[i, 0]), float(proj[i, 1]), float(proj[i, 2])
                    x1, y1, z1 = float(proj[j, 0]), float(proj[j, 1]), float(proj[j, 2])
                    c0, c1 = colors[i], colors[j]
                    sr0 = 2.0 if self._model == "wireframe" else max(2.4, radii_ang[i] * scale)
                    sr1 = 2.0 if self._model == "wireframe" else max(2.4, radii_ang[j] * scale)
                    is_solid = scene.roles[i] != 2 and scene.roles[j] != 2

                    if z0 > z1:
                        x0, y0, z0, x1, y1, z1 = x1, y1, z1, x0, y0, z0
                        c0, c1 = c1, c0
                        sr0, sr1 = sr1, sr0

                    dx_px = x1 - x0
                    dy_px = y1 - y0
                    d_xy_px = math.hypot(dx_px, dy_px)
                    dz = z1 - z0
                    d_xy_3d = d_xy_px / max(scale, 1e-9)
                    dist_3d = math.hypot(d_xy_3d, dz)
                    if dist_3d < 1e-6:
                        continue

                    u_z = dz / dist_3d

                    if self._model == "ball-and-stick":
                        bw = 0.068 if ("H" in (scene.symbols[i], scene.symbols[j])) else 0.088
                        width = max(1.4, 2.0 * bw * scale)
                        r_px = width * 0.5
                        if d_xy_px < 0.5:
                            continue
                        r0_eff = sr0 / scale
                        r1_eff = sr1 / scale
                        rb_eff = r_px / scale
                        t0 = math.sqrt(max(0.0, r0_eff * r0_eff - rb_eff * rb_eff))
                        t1 = math.sqrt(max(0.0, r1_eff * r1_eff - rb_eff * rb_eff))
                        if dist_3d <= t0 + t1:
                            continue
                        has_front_collar = dz > 1e-6
                        if has_front_collar:
                            s0_frac = t0 / dist_3d
                            s1_frac = 0.85 * t1 / dist_3d
                            z_start = z0 + t0 * u_z
                            z_end = z1 - t1 * u_z
                            z_key = 0.5 * (z_start + z_end)
                        else:
                            s0_frac = 0.85 * t0 / dist_3d
                            s1_frac = 0.85 * t1 / dist_3d
                            z_key = z0
                        bx0 = x0 + dx_px * s0_frac
                        by0 = y0 + dy_px * s0_frac
                        bx1 = x1 - dx_px * s1_frac
                        by1 = y1 - dy_px * s1_frac
                    elif self._model == "stick":
                        width = max(1.6, 2.0 * 0.13 * scale)
                        if d_xy_px < 0.4:
                            continue
                        has_front_collar = dz > 1e-6
                        z_key = 0.5 * (z0 + z1) if has_front_collar else z0
                        bx0, by0, bx1, by1 = x0, y0, x1, y1
                    else:
                        width = 1.6
                        if d_xy_px < 0.4:
                            continue
                        has_front_collar = False
                        z_key = 0.5 * (z0 + z1) if dz > 1e-6 else z0
                        bx0, by0, bx1, by1 = x0, y0, x1, y1

                    depth_fade = max(0.0, min(1.0, (z_max - z_key) / z_span)) * 0.10
                    bond_segs_list.append((bx0, by0, bx1, by1, width * 0.5))
                    if is_solid:
                        pick_bonds_list.append(
                            (scene.orig_indices[i], bx0, by0, bx1, by1, z_key, width * 0.5)
                        )
                    draw_items.append(
                        (
                            z_key,
                            0,
                            (bx0, by0, bx1, by1, width, u_z, has_front_collar, c0, c1, is_solid, depth_fade, canvas_bg),
                        )
                    )

            for idx in range(m_atoms):
                sx, sy, sz = float(proj[idx, 0]), float(proj[idx, 1]), float(proj[idx, 2])
                sr = 2.0 if self._model == "wireframe" else max(2.4, radii_ang[idx] * scale)
                role = scene.roles[idx]
                orig_idx = scene.orig_indices[idx]
                is_solid = role != 2
                depth_fade = max(0.0, min(1.0, (z_max - sz) / z_span)) * 0.10
                atoms_all_list.append((sx, sy, sr))
                draw_items.append(
                    (sz, 1, (orig_idx, sx, sy, sr, colors[idx], is_solid, depth_fade, canvas_bg))
                )
                if role == 0:
                    primary_list.append((orig_idx, sx, sy, sz, sr))
                    pickable_list.append((orig_idx, sx, sy, sz, sr))
                elif role == 1:
                    pickable_list.append((orig_idx, sx, sy, sz, sr))

        self._projected_primary_data = primary_list
        self._projected_pickable_data = pickable_list
        self._projected_pickable_bonds_data = pick_bonds_list
        self._projected_atoms_all_data = atoms_all_list
        self._projected_bond_segs_data = bond_segs_list
        self._proj_lists_dirty = False

        if iso is not None and not iso_used_gpu and iso.style == "translucent":
            self._append_isosurface_draw_items(draw_items, iso, project_batch, cam_t)

        draw_items.sort(key=lambda item: (item[0], item[1]))
        for _, kind, payload in draw_items:
            if kind == 0:
                self._draw_matte_bond(painter, *payload)
            elif kind == 1:
                self._draw_matte_atom(painter, *payload)
            else:
                self._draw_isosurface_triangle(painter, *payload)
