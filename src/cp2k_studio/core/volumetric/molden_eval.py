"""Vectorized GTO molecular orbital evaluator on 3D Cartesian grids."""

from __future__ import annotations

import math
from typing import List, Tuple

import numpy as np

from cp2k_studio.core.structure_bridge import BOHR_TO_ANGSTROM
from .models import GTOShell, MoldenDataset, VolumeGridData, _ANG_TO_BOHR
from .molden_parser import _cart_gto_norm, _radial_shell_norm, _shell_ao_count

def _eval_shell_angular_and_norms(
    shell_type: str,
    dx: np.ndarray,
    dy: np.ndarray,
    dz: np.ndarray,
    r2: np.ndarray,
    exps: np.ndarray,
    coeffs: np.ndarray,
    *,
    spherical_d: bool,
    spherical_f: bool,
    spherical_g: bool,
) -> List[np.ndarray]:
    """Evaluate all AO components for one contracted GTO shell at masked points (Bohr)."""
    st = shell_type.lower()

    # Radial contraction helper: sum_k c_k * N_k * exp(-a_k * r^2)
    # Shape of exp_mat: (nprim, npts)
    exp_mat = np.exp(-exps[:, None] * r2[None, :])

    if st == "s":
        norms = np.array([_cart_gto_norm(float(a), 0, 0, 0) for a in exps], dtype=np.float64)
        rad = (coeffs * norms) @ exp_mat
        return [rad]

    if st == "p":
        # Molden order: px, py, pz
        norms = np.array([_cart_gto_norm(float(a), 1, 0, 0) for a in exps], dtype=np.float64)
        rad = (coeffs * norms) @ exp_mat
        return [rad * dx, rad * dy, rad * dz]

    if st == "d":
        if spherical_d:
            # Molden [5D] order: d0, d+1, d-1, d+2, d-2
            # = (3z^2 - r^2)/(2*sqrt(3)), xz, yz, (x^2 - y^2)/2, xy  (normalized real solid harmonics)
            norms = np.array([_radial_shell_norm(float(a), 2) for a in exps], dtype=np.float64)
            rad = (coeffs * norms) @ exp_mat
            inv_2s3 = 0.5 / math.sqrt(3.0)
            return [
                rad * (3.0 * dz * dz - r2) * inv_2s3,
                rad * (dx * dz),
                rad * (dy * dz),
                rad * 0.5 * (dx * dx - dy * dy),
                rad * (dx * dy),
            ]
        # Molden Cartesian 6D order: xx, yy, zz, xy, xz, yz
        exponents_6d = ((2, 0, 0), (0, 2, 0), (0, 0, 2), (1, 1, 0), (1, 0, 1), (0, 1, 1))
        polys = (dx * dx, dy * dy, dz * dz, dx * dy, dx * dz, dy * dz)
        out = []
        for (lx, ly, lz), poly in zip(exponents_6d, polys):
            norms = np.array([_cart_gto_norm(float(a), lx, ly, lz) for a in exps], dtype=np.float64)
            out.append(((coeffs * norms) @ exp_mat) * poly)
        return out

    if st == "f":
        if spherical_f:
            # Molden [7F] order: f0, f+1, f-1, f+2, f-2, f+3, f-3
            norms = np.array([_radial_shell_norm(float(a), 3) for a in exps], dtype=np.float64)
            rad = (coeffs * norms) @ exp_mat
            x2, y2, z2 = dx * dx, dy * dy, dz * dz
            return [
                rad * (dz * (5.0 * z2 - 3.0 * r2)) / (2.0 * math.sqrt(15.0)),
                rad * (dx * (5.0 * z2 - r2)) / (2.0 * math.sqrt(10.0)),
                rad * (dy * (5.0 * z2 - r2)) / (2.0 * math.sqrt(10.0)),
                rad * (dz * (x2 - y2)) * 0.5,
                rad * (dx * dy * dz),
                rad * (dx * (x2 - 3.0 * y2)) / (2.0 * math.sqrt(6.0)),
                rad * (dy * (3.0 * x2 - y2)) / (2.0 * math.sqrt(6.0)),
            ]
        # Molden Cartesian 10F order: xxx, yyy, zzz, xyy, xxy, xxz, xzz, yzz, yyz, xyz
        exponents_10f = (
            (3, 0, 0), (0, 3, 0), (0, 0, 3),
            (1, 2, 0), (2, 1, 0), (2, 0, 1),
            (1, 0, 2), (0, 1, 2), (0, 2, 1), (1, 1, 1),
        )
        polys = (
            dx ** 3, dy ** 3, dz ** 3,
            dx * dy * dy, dx * dx * dy, dx * dx * dz,
            dx * dz * dz, dy * dz * dz, dy * dy * dz, dx * dy * dz,
        )
        out = []
        for (lx, ly, lz), poly in zip(exponents_10f, polys):
            norms = np.array([_cart_gto_norm(float(a), lx, ly, lz) for a in exps], dtype=np.float64)
            out.append(((coeffs * norms) @ exp_mat) * poly)
        return out

    if st == "g":
        if spherical_g:
            # Molden [9G] order: g0, g+1, g-1, g+2, g-2, g+3, g-3, g+4, g-4
            norms = np.array([_radial_shell_norm(float(a), 4) for a in exps], dtype=np.float64)
            rad = (coeffs * norms) @ exp_mat
            x2, y2, z2 = dx * dx, dy * dy, dz * dz
            r4 = r2 * r2
            return [
                rad * (35.0 * z2 * z2 - 30.0 * z2 * r2 + 3.0 * r4) / (8.0 * math.sqrt(35.0)),
                rad * (dx * dz * (7.0 * z2 - 3.0 * r2)) / (2.0 * math.sqrt(14.0)),
                rad * (dy * dz * (7.0 * z2 - 3.0 * r2)) / (2.0 * math.sqrt(14.0)),
                rad * ((x2 - y2) * (7.0 * z2 - r2)) / (4.0 * math.sqrt(7.0)),
                rad * (dx * dy * (7.0 * z2 - r2)) / (2.0 * math.sqrt(7.0)),
                rad * (dx * dz * (x2 - 3.0 * y2)) / (2.0 * math.sqrt(2.0)),
                rad * (dy * dz * (3.0 * x2 - y2)) / (2.0 * math.sqrt(2.0)),
                rad * (x2 * x2 - 6.0 * x2 * y2 + y2 * y2) / 8.0,
                rad * (dx * dy * (x2 - y2)) * 0.5,
            ]
        # Molden Cartesian 15G order
        exponents_15g = (
            (4, 0, 0), (0, 4, 0), (0, 0, 4),
            (3, 1, 0), (3, 0, 1), (1, 3, 0), (0, 3, 1), (1, 0, 3), (0, 1, 3),
            (2, 2, 0), (2, 0, 2), (0, 2, 2),
            (2, 1, 1), (1, 2, 1), (1, 1, 2),
        )
        out = []
        for lx, ly, lz in exponents_15g:
            norms = np.array([_cart_gto_norm(float(a), lx, ly, lz) for a in exps], dtype=np.float64)
            poly = (dx ** lx) * (dy ** ly) * (dz ** lz)
            out.append(((coeffs * norms) @ exp_mat) * poly)
        return out

    return []


def evaluate_molden_orbital(
    dataset: MoldenDataset,
    mo_index: int,
    *,
    grid_points: int = 56,
    padding_ang: float = 3.2,
) -> VolumeGridData:
    """Evaluate molecular orbital `dataset.mos[mo_index]` on an automatic 3D grid (Angstrom).

    Uses vectorized NumPy evaluation with per-shell exponential screening for fast interactive response.
    """
    if not dataset.mos:
        raise ValueError("Molden dataset contains no [MO] orbitals.")
    idx = max(0, min(int(mo_index), len(dataset.mos) - 1))
    mo = dataset.mos[idx]

    pos_ang = dataset.structure.positions
    if len(pos_ang) == 0:
        raise ValueError("Molden dataset has no atomic coordinates.")

    pmin = pos_ang.min(axis=0) - float(padding_ang)
    pmax = pos_ang.max(axis=0) + float(padding_ang)
    spans = np.maximum(pmax - pmin, 1.0)
    max_span = float(spans.max())
    target_n = max(20, min(160, int(grid_points)))
    step = max_span / float(target_n - 1)

    nx = max(18, int(round(spans[0] / step)) + 1)
    ny = max(18, int(round(spans[1] / step)) + 1)
    nz = max(18, int(round(spans[2] / step)) + 1)

    xs = np.linspace(pmin[0], pmax[0], nx, dtype=np.float64)
    ys = np.linspace(pmin[1], pmax[1], ny, dtype=np.float64)
    zs = np.linspace(pmin[2], pmax[2], nz, dtype=np.float64)
    step_x = float(xs[1] - xs[0]) if nx > 1 else step
    step_y = float(ys[1] - ys[0]) if ny > 1 else step
    step_z = float(zs[1] - zs[0]) if nz > 1 else step

    xs_bohr = xs * _ANG_TO_BOHR
    ys_bohr = ys * _ANG_TO_BOHR
    zs_bohr = zs * _ANG_TO_BOHR
    psi_3d = np.zeros((nx, ny, nz), dtype=np.float64)

    coeffs_mo = mo.coeffs
    ao_cursor = 0
    # Group active shells by atom_index so (dx, dy, dz, r2) is computed ONCE per atom on a tight 3D sub-box
    shells_by_atom: Dict[int, List[Tuple[GTOShell, np.ndarray, float]]] = {}
    for sh in dataset.shells:
        n_comp = _shell_ao_count(sh.shell_type, dataset.spherical_d, dataset.spherical_f, dataset.spherical_g)
        if n_comp <= 0:
            continue
        sh_mo = coeffs_mo[ao_cursor : ao_cursor + n_comp]
        ao_cursor += n_comp
        if sh_mo.size == 0 or float(np.max(np.abs(sh_mo))) < 1e-8:
            continue
        if sh.atom_index < 0 or sh.atom_index >= len(pos_ang) or sh.exponents.size == 0:
            continue
        alpha_min = max(float(np.min(sh.exponents)), 1e-4)
        shells_by_atom.setdefault(sh.atom_index, []).append((sh, sh_mo, 22.0 / alpha_min))

    for atom_idx, atom_shells in shells_by_atom.items():
        cx, cy, cz = (pos_ang[atom_idx] * _ANG_TO_BOHR).tolist()
        max_r2_atom = max(item[2] for item in atom_shells)
        r_cut = math.sqrt(max_r2_atom)

        ix0 = int(np.searchsorted(xs_bohr, cx - r_cut, side="left"))
        ix1 = int(np.searchsorted(xs_bohr, cx + r_cut, side="right"))
        iy0 = int(np.searchsorted(ys_bohr, cy - r_cut, side="left"))
        iy1 = int(np.searchsorted(ys_bohr, cy + r_cut, side="right"))
        iz0 = int(np.searchsorted(zs_bohr, cz - r_cut, side="left"))
        iz1 = int(np.searchsorted(zs_bohr, cz + r_cut, side="right"))
        if ix0 >= ix1 or iy0 >= iy1 or iz0 >= iz1:
            continue

        lx = xs_bohr[ix0:ix1] - cx
        ly = ys_bohr[iy0:iy1] - cy
        lz = zs_bohr[iz0:iz1] - cz
        dx3, dy3, dz3 = np.meshgrid(lx, ly, lz, indexing="ij")
        dx_f = dx3.ravel()
        dy_f = dy3.ravel()
        dz_f = dz3.ravel()
        r2_f = dx_f * dx_f + dy_f * dy_f + dz_f * dz_f

        atom_mask = r2_f <= max_r2_atom
        if not np.any(atom_mask):
            continue

        dx_m = dx_f[atom_mask]
        dy_m = dy_f[atom_mask]
        dz_m = dz_f[atom_mask]
        r2_m = r2_f[atom_mask]
        atom_contrib = np.zeros(dx_m.shape[0], dtype=np.float64)

        for sh, sh_mo, sh_r2_cut in atom_shells:
            if sh_r2_cut < max_r2_atom * 0.999:
                sub = r2_m <= sh_r2_cut
                if not np.any(sub):
                    continue
                comps = _eval_shell_angular_and_norms(
                    sh.shell_type,
                    dx_m[sub],
                    dy_m[sub],
                    dz_m[sub],
                    r2_m[sub],
                    sh.exponents,
                    sh.coefficients,
                    spherical_d=dataset.spherical_d,
                    spherical_f=dataset.spherical_f,
                    spherical_g=dataset.spherical_g,
                )
                sh_sum = np.zeros(int(np.count_nonzero(sub)), dtype=np.float64)
                for c_mo, ao_vals in zip(sh_mo, comps):
                    if abs(float(c_mo)) >= 1e-8:
                        sh_sum += float(c_mo) * ao_vals
                atom_contrib[sub] += sh_sum
            else:
                comps = _eval_shell_angular_and_norms(
                    sh.shell_type,
                    dx_m,
                    dy_m,
                    dz_m,
                    r2_m,
                    sh.exponents,
                    sh.coefficients,
                    spherical_d=dataset.spherical_d,
                    spherical_f=dataset.spherical_f,
                    spherical_g=dataset.spherical_g,
                )
                for c_mo, ao_vals in zip(sh_mo, comps):
                    if abs(float(c_mo)) >= 1e-8:
                        atom_contrib += float(c_mo) * ao_vals

        box_view = psi_3d[ix0:ix1, iy0:iy1, iz0:iz1].ravel()
        box_view[atom_mask] += atom_contrib

    return VolumeGridData(
        origin_ang=np.array([xs[0], ys[0], zs[0]], dtype=float),
        axes_ang=np.diag([step_x, step_y, step_z]),
        values=psi_3d.astype(np.float32),
        label=mo.display_label(),
        unit_label="a.u.^-3/2",
    )
