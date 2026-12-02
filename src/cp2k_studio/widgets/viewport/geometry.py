"""3D geometry, SO(3) camera rotation math, and element color helpers for the viewport."""

from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple

import numpy as np
from PySide6.QtGui import QColor

from cp2k_studio.core.structure_bridge import get_element_visuals

_ACCENT_LIGHT = QColor("#1E5B58")
_ACCENT_DARK = QColor("#6FC2BC")
_FIXED_RING = QColor("#C67D38")


def _cell_edges(cell: np.ndarray) -> List[Tuple[np.ndarray, np.ndarray]]:
    o = np.zeros(3, dtype=float)
    a, b, c = cell[0], cell[1], cell[2]
    corners = [o, a, b, c, a + b, a + c, b + c, a + b + c]
    edge_idx = [
        (0, 1), (0, 2), (0, 3),
        (1, 4), (1, 5),
        (2, 4), (2, 6),
        (3, 5), (3, 6),
        (4, 7), (5, 7), (6, 7),
    ]
    return [(corners[i], corners[j]) for i, j in edge_idx]


def _supercell_shifts(cell: Optional[np.ndarray], repeat: Tuple[int, int, int]) -> List[np.ndarray]:
    if cell is None or repeat == (1, 1, 1):
        return [np.zeros(3, dtype=float)]
    shifts: List[np.ndarray] = []
    for ix in range(repeat[0]):
        for iy in range(repeat[1]):
            for iz in range(repeat[2]):
                shifts.append(ix * cell[0] + iy * cell[1] + iz * cell[2])
    return shifts


def _nearest_so3(mat: np.ndarray) -> np.ndarray:
    """Project a 3x3 matrix to the nearest proper rotation matrix in SO(3)."""
    u, _, vt = np.linalg.svd(mat)
    r = u @ vt
    if np.linalg.det(r) < 0:
        u[:, -1] *= -1.0
        r = u @ vt
    return r


_ROTATE_AXES = {
    "left": (0.0, -1.0, 0.0),   # Yaw -theta around vertical screen axis (front moves left)
    "right": (0.0, 1.0, 0.0),   # Yaw +theta around vertical screen axis (front moves right)
    "up": (-1.0, 0.0, 0.0),     # Pitch -theta around horizontal screen axis (front tilts up)
    "down": (1.0, 0.0, 0.0),    # Pitch +theta around horizontal screen axis (front tilts down)
    "front": (0.0, 0.0, 1.0),   # Roll +theta around viewing +Z axis (counter-clockwise)
    "back": (0.0, 0.0, -1.0),   # Roll -theta around viewing -Z axis (clockwise)
}


def _axis_angle_matrix(axis: Sequence[float], angle_rad: float) -> np.ndarray:
    """Construct a proper SO(3) rotation matrix via Rodrigues' rotation formula."""
    k = np.asarray(axis, dtype=float)
    norm = float(np.linalg.norm(k))
    if norm < 1e-12 or abs(angle_rad) < 1e-12:
        return np.eye(3, dtype=float)
    kx, ky, kz = (k / norm).tolist()
    c = math.cos(angle_rad)
    s = math.sin(angle_rad)
    omc = 1.0 - c
    return np.array(
        [
            [c + kx * kx * omc, kx * ky * omc - kz * s, kx * kz * omc + ky * s],
            [ky * kx * omc + kz * s, c + ky * ky * omc, ky * kz * omc - kx * s],
            [kz * kx * omc - ky * s, kz * ky * omc + kx * s, c + kz * kz * omc],
        ],
        dtype=float,
    )


def _so3_axis_angle(rot: np.ndarray) -> Tuple[np.ndarray, float]:
    """Decompose a proper SO(3) matrix into (unit_axis, angle_rad in [0, pi])."""
    cos_a = max(-1.0, min(1.0, 0.5 * (float(np.trace(rot)) - 1.0)))
    angle = math.acos(cos_a)
    if angle < 1e-8:
        return np.array([0.0, 0.0, 1.0], dtype=float), 0.0
    if math.pi - angle < 1e-4:
        r_plus = rot + np.eye(3, dtype=float)
        norms = np.linalg.norm(r_plus, axis=0)
        col = int(np.argmax(norms))
        if norms[col] > 1e-8:
            return r_plus[:, col] / norms[col], angle
        return np.array([0.0, 0.0, 1.0], dtype=float), angle
    axis = np.array(
        [rot[2, 1] - rot[1, 2], rot[0, 2] - rot[2, 0], rot[1, 0] - rot[0, 1]],
        dtype=float,
    ) / (2.0 * math.sin(angle))
    norm = float(np.linalg.norm(axis))
    if norm < 1e-12:
        return np.array([0.0, 0.0, 1.0], dtype=float), 0.0
    return axis / norm, angle


def _blend_qcolor(c1: QColor, c2: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(
        round(c1.red() * (1.0 - t) + c2.red() * t),
        round(c1.green() * (1.0 - t) + c2.green() * t),
        round(c1.blue() * (1.0 - t) + c2.blue() * t),
        round(c1.alpha() * (1.0 - t) + c2.alpha() * t),
    )


def _element_qcolor(symbol: str, model: str, theme: ThemeName) -> QColor:
    _, rgb = get_element_visuals(symbol)
    c = QColor.fromRgbF(rgb[0], rgb[1], rgb[2])
    if model in ("stick", "wireframe") and theme == "light":
        luma = 0.2126 * c.red() + 0.7152 * c.green() + 0.0722 * c.blue()
        if luma > 148:
            c = c.darker(round(100 * luma / 148))
    return c
