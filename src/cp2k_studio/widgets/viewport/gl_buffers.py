"""GPU VBO buffer management and scene synchronization for GLMolecularRenderer."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

import numpy as np
from PySide6.QtOpenGL import QOpenGLBuffer

from cp2k_studio.core.color_packs import get_color_pack_manager
from cp2k_studio.core.structure import DisplayScene, get_display_radius
from cp2k_studio.widgets.themes import ThemeName

from .geometry import _element_qcolor
from .gl_vbo_packers import aabb_corners, pack_bond_quads, pack_sphere_quads, pack_wire_lines


@dataclass
class VBOChunk:
    vbo: Optional[QOpenGLBuffer] = None
    vertex_count: int = 0

    def destroy(self) -> None:
        if self.vbo is not None:
            self.vbo.destroy()
            self.vbo = None
        self.vertex_count = 0

    def upload(self, data: np.ndarray) -> None:
        self.destroy()
        if data.size == 0 or len(data) == 0:
            return
        buf = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
        if not buf.create():
            return
        buf.bind()
        buf.setUsagePattern(QOpenGLBuffer.UsagePattern.StaticDraw)
        raw = np.ascontiguousarray(data, dtype=np.float32).tobytes()
        buf.allocate(raw, len(raw))
        buf.release()
        self.vbo = buf
        self.vertex_count = int(len(data))


class GLMolecularBuffers:
    """Caches and uploads opaque and ghost sphere/bond/wireframe VBO chunks."""

    def __init__(self) -> None:
        self.cache_key: Optional[Tuple] = None
        self.cached_corners: np.ndarray = np.zeros((1, 3), dtype=np.float64)
        self.cached_model: str = "ball-and-stick"

        self.opaque_spheres = VBOChunk()
        self.ghost_spheres = VBOChunk()
        self.opaque_bonds = VBOChunk()
        self.ghost_bonds = VBOChunk()
        self.opaque_wires = VBOChunk()
        self.ghost_wires = VBOChunk()

    def clear(self) -> None:
        self.opaque_spheres.destroy()
        self.ghost_spheres.destroy()
        self.opaque_bonds.destroy()
        self.ghost_bonds.destroy()
        self.opaque_wires.destroy()
        self.ghost_wires.destroy()
        self.cache_key = None

    def sync_scene(
        self,
        scene: DisplayScene,
        *,
        scene_version: int,
        model: str,
        theme: ThemeName,
    ) -> None:
        color_pack_id = get_color_pack_manager().current_id
        m_atoms = len(scene.symbols)
        key = (id(scene), scene_version, m_atoms, len(scene.bonds), model, theme, color_pack_id)
        if key == self.cache_key:
            return

        self.clear()
        self.cache_key = key
        self.cached_model = model

        if m_atoms == 0:
            self.cached_corners = np.zeros((1, 3), dtype=np.float64)
            return

        pos = np.asarray(scene.positions, dtype=np.float32)
        self.cached_corners = aabb_corners(scene.positions)

        sym_radii: dict[str, float] = {}
        sym_rgb: dict[str, Tuple[float, float, float]] = {}
        for sym in set(scene.symbols):
            sym_radii[sym] = 0.0 if model == "wireframe" else float(get_display_radius(sym, model))
            qc = _element_qcolor(sym, model, theme)
            sym_rgb[sym] = (qc.redF(), qc.greenF(), qc.blueF())

        radii_ang = np.fromiter((sym_radii[s] for s in scene.symbols), dtype=np.float32, count=m_atoms)
        colors_rgb = np.array([sym_rgb[s] for s in scene.symbols], dtype=np.float32)
        roles = np.asarray(scene.roles, dtype=np.int32)
        solid_atom_mask = roles != 2
        ghost_atom_mask = ~solid_atom_mask

        self.opaque_spheres.upload(
            pack_sphere_quads(pos[solid_atom_mask], colors_rgb[solid_atom_mask], radii_ang[solid_atom_mask], 1.0)
        )
        if np.any(ghost_atom_mask):
            self.ghost_spheres.upload(
                pack_sphere_quads(
                    pos[ghost_atom_mask],
                    colors_rgb[ghost_atom_mask],
                    radii_ang[ghost_atom_mask],
                    160.0 / 255.0,
                )
            )

        if model != "space-filling" and scene.bonds:
            bonds_arr = np.asarray(scene.bonds, dtype=np.int32)
            idx0 = bonds_arr[:, 0]
            idx1 = bonds_arr[:, 1]
            solid_bond_mask = (roles[idx0] != 2) & (roles[idx1] != 2)
            ghost_bond_mask = ~solid_bond_mask

            if model == "wireframe":
                self.opaque_wires.upload(
                    pack_wire_lines(pos, colors_rgb, idx0[solid_bond_mask], idx1[solid_bond_mask], 1.0)
                )
                if np.any(ghost_bond_mask):
                    self.ghost_wires.upload(
                        pack_wire_lines(
                            pos,
                            colors_rgb,
                            idx0[ghost_bond_mask],
                            idx1[ghost_bond_mask],
                            148.0 / 255.0,
                        )
                    )
            else:
                if model == "ball-and-stick":
                    is_h = np.fromiter((s == "H" for s in scene.symbols), dtype=bool, count=m_atoms)
                    half_w = np.where(is_h[idx0] | is_h[idx1], 0.068, 0.088).astype(np.float32)
                else:
                    half_w = np.full(len(idx0), 0.13, dtype=np.float32)

                self.opaque_bonds.upload(
                    pack_bond_quads(
                        pos,
                        colors_rgb,
                        radii_ang,
                        idx0[solid_bond_mask],
                        idx1[solid_bond_mask],
                        half_w[solid_bond_mask],
                        1.0,
                    )
                )
                if np.any(ghost_bond_mask):
                    self.ghost_bonds.upload(
                        pack_bond_quads(
                            pos,
                            colors_rgb,
                            radii_ang,
                            idx0[ghost_bond_mask],
                            idx1[ghost_bond_mask],
                            half_w[ghost_bond_mask],
                            148.0 / 255.0,
                        )
                    )
