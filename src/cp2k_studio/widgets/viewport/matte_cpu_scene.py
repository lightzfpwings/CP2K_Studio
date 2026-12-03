"""CPU QPainter atom sphere shading and depth-sorted molecular scene renderer."""

from __future__ import annotations

import math
from typing import List, Optional, Tuple

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QRadialGradient

from cp2k_studio.core.color_packs import get_color_pack_manager
from cp2k_studio.core.structure import get_display_radius
from cp2k_studio.core.volumetric import IsosurfaceMesh

from .geometry import _blend_qcolor, _element_qcolor


class _MatteCpuSceneMixin:
    """Renders depth-sorted matte ceramic atoms and bonds via Qt QPainter."""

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
            grad = QRadialGradient(QPointF(sx - sr * 0.28, sy - sr * 0.34), sr * 1.44)
            c0 = _blend_qcolor(color.lighter(113), QColor("#FFFDF8"), 0.14)
            c1 = QColor(color)
            c2 = color.darker(115)
            c3 = color.darker(136)
            c4 = color.darker(123)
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
                            z_key = 0.5 * ((z0 + t0 * u_z) + (z1 - t1 * u_z))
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
