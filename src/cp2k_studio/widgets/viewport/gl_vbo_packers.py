"""Vectorized NumPy vertex-buffer packers for OpenGL molecular spheres, bonds, and wireframes."""

from __future__ import annotations

import numpy as np

_QUAD_CORNERS = np.array(
    [[-1.0, -1.0], [1.0, -1.0], [1.0, 1.0], [-1.0, -1.0], [1.0, 1.0], [-1.0, 1.0]],
    dtype=np.float32,
)


def pack_sphere_quads(
    positions: np.ndarray,
    colors_rgb: np.ndarray,
    radii_ang: np.ndarray,
    alpha: float,
) -> np.ndarray:
    """Pack N spheres into `(6*N, 10)` float32 quad vertices `[pos3, rgb3, qx, qy, rad, alpha]`."""
    n = len(positions)
    if n == 0:
        return np.zeros((0, 10), dtype=np.float32)
    out = np.empty((n, 6, 10), dtype=np.float32)
    out[:, :, 0:3] = positions[:, None, :]
    out[:, :, 3:6] = colors_rgb[:, None, :]
    out[:, :, 6:8] = _QUAD_CORNERS[None, :, :]
    out[:, :, 8] = radii_ang[:, None]
    out[:, :, 9] = float(alpha)
    return out.reshape(n * 6, 10)


def pack_bond_quads(
    positions: np.ndarray,
    colors_rgb: np.ndarray,
    radii_ang: np.ndarray,
    idx0: np.ndarray,
    idx1: np.ndarray,
    half_widths: np.ndarray,
    alpha: float,
) -> np.ndarray:
    """Pack B bonds into `(6*B, 18)` float32 quad vertices for analytic ray-cylinder shading."""
    b = len(idx0)
    if b == 0:
        return np.zeros((0, 18), dtype=np.float32)
    out = np.empty((b, 6, 18), dtype=np.float32)
    out[:, :, 0:3] = positions[idx0, None, :]
    out[:, :, 3:6] = positions[idx1, None, :]
    out[:, :, 6:9] = colors_rgb[idx0, None, :]
    out[:, :, 9:12] = colors_rgb[idx1, None, :]
    out[:, :, 12:14] = _QUAD_CORNERS[None, :, :]
    out[:, :, 14] = half_widths[:, None]
    out[:, :, 15] = float(alpha)
    out[:, :, 16] = radii_ang[idx0, None]
    out[:, :, 17] = radii_ang[idx1, None]
    return out.reshape(b * 6, 18)


def pack_wire_lines(
    positions: np.ndarray,
    colors_rgb: np.ndarray,
    idx0: np.ndarray,
    idx1: np.ndarray,
    alpha: float,
) -> np.ndarray:
    """Pack B two-tone wireframe bonds into `(4*B, 7)` float32 vertices `[pos3, rgb3, alpha]`."""
    b = len(idx0)
    if b == 0:
        return np.zeros((0, 7), dtype=np.float32)
    p0 = positions[idx0]
    p1 = positions[idx1]
    mid = 0.5 * (p0 + p1)
    c0 = colors_rgb[idx0]
    c1 = colors_rgb[idx1]
    out = np.empty((b, 4, 7), dtype=np.float32)
    out[:, 0, 0:3] = p0
    out[:, 1, 0:3] = mid
    out[:, 2, 0:3] = mid
    out[:, 3, 0:3] = p1
    out[:, 0, 3:6] = c0
    out[:, 1, 3:6] = c0
    out[:, 2, 3:6] = c1
    out[:, 3, 3:6] = c1
    out[:, :, 6] = float(alpha)
    return out.reshape(b * 4, 7)


def aabb_corners(positions: np.ndarray) -> np.ndarray:
    """Return the 8 axis-aligned bounding-box corners of `positions` for O(1) depth bounds."""
    if len(positions) == 0:
        return np.zeros((1, 3), dtype=np.float64)
    lo = positions.min(axis=0)
    hi = positions.max(axis=0)
    return np.array(
        [
            [lo[0], lo[1], lo[2]],
            [hi[0], lo[1], lo[2]],
            [lo[0], hi[1], lo[2]],
            [hi[0], hi[1], lo[2]],
            [lo[0], lo[1], hi[2]],
            [hi[0], lo[1], hi[2]],
            [lo[0], hi[1], hi[2]],
            [hi[0], hi[1], hi[2]],
        ],
        dtype=np.float64,
    )
