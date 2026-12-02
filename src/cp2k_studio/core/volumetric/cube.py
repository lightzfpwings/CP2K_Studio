"""Gaussian / CP2K CUBE volumetric file parser."""

from __future__ import annotations

from pathlib import Path
from typing import List

import numpy as np

from cp2k_studio.core.structure_bridge import BOHR_TO_ANGSTROM, StructureData
from .models import (
    CubeDataset,
    PathLike,
    VolumeGridData,
    _atomic_number_to_symbol,
    _parse_fortran_float,
)

def parse_cube_file(path: PathLike) -> CubeDataset:
    """Parse a standard Gaussian/CP2K `.cube` file into `CubeDataset` (fast streaming slice)."""
    p = Path(path)
    text = p.read_text(encoding="utf-8", errors="replace")

    # Fast header scan without splitting multi-megabyte data tail into millions of Python line strings
    pos = 0
    text_len = len(text)

    def _next_line() -> str:
        nonlocal pos
        if pos >= text_len:
            return ""
        nl = text.find("\n", pos)
        if nl < 0:
            line = text[pos:]
            pos = text_len
        else:
            line = text[pos:nl]
            pos = nl + 1
        return line.rstrip("\r")

    title = _next_line().strip() or p.stem
    comment = _next_line().strip()

    h3_line = _next_line()
    h3 = h3_line.split()
    if len(h3) < 4:
        raise ValueError(f"Invalid CUBE header line 3 in {p.name}")
    raw_natoms = int(h3[0])
    is_mo_cube = raw_natoms < 0
    natoms = abs(raw_natoms)
    nval = int(h3[4]) if len(h3) >= 5 else 1
    origin_raw = np.array(
        [_parse_fortran_float(h3[1]), _parse_fortran_float(h3[2]), _parse_fortran_float(h3[3])],
        dtype=float,
    )

    counts: List[int] = []
    axes_ang = np.zeros((3, 3), dtype=float)
    axis_in_angstrom = False
    for idx in range(3):
        toks = _next_line().split()
        if len(toks) < 4:
            raise ValueError(f"Invalid CUBE axis line {4 + idx} in {p.name}")
        nv = int(toks[0])
        if nv == 0:
            raise ValueError(f"Zero grid dimension on axis {idx} in {p.name}")
        scale = 1.0 if nv < 0 else BOHR_TO_ANGSTROM
        if nv < 0:
            axis_in_angstrom = True
        counts.append(abs(nv))
        axes_ang[idx] = [
            _parse_fortran_float(toks[1]) * scale,
            _parse_fortran_float(toks[2]) * scale,
            _parse_fortran_float(toks[3]) * scale,
        ]

    # Origin & atom coordinates share the unit convention of the header (Bohr unless negative counts)
    coord_scale = 1.0 if axis_in_angstrom else BOHR_TO_ANGSTROM
    origin_ang = origin_raw * coord_scale

    symbols: List[str] = []
    positions = np.zeros((natoms, 3), dtype=float)
    for i in range(natoms):
        atom_line = _next_line()
        if not atom_line:
            raise ValueError(f"Unexpected EOF while reading atom {i + 1}/{natoms} in {p.name}")
        toks = atom_line.split()
        if len(toks) < 5:
            raise ValueError(f"Malformed atom line in {p.name}: {toks}")
        z = int(round(_parse_fortran_float(toks[0])))
        symbols.append(_atomic_number_to_symbol(z))
        positions[i] = [
            _parse_fortran_float(toks[2]) * coord_scale,
            _parse_fortran_float(toks[3]) * coord_scale,
            _parse_fortran_float(toks[4]) * coord_scale,
        ]

    # Parse remaining numeric tokens directly from the single tail slice (zero line-list overhead)
    tail = text[pos:]
    if "D" in tail or "d" in tail:
        tail = tail.replace("D", "E").replace("d", "e")
    raw_nums = np.fromstring(tail, sep=" ", dtype=np.float32)

    mo_ids: List[int] = []
    n_fields = max(1, nval)
    offset = 0
    if is_mo_cube:
        if raw_nums.size < 2:
            raise ValueError(f"Missing MO index header in multi-MO CUBE file {p.name}")
        nmo = int(round(raw_nums[0]))
        if nmo <= 0 or raw_nums.size < 1 + nmo:
            raise ValueError(f"Malformed MO header in CUBE file {p.name}")
        mo_ids = [int(round(x)) for x in raw_nums[1 : 1 + nmo]]
        n_fields = nmo
        offset = 1 + nmo

    nx, ny, nz = counts
    expected = nx * ny * nz * n_fields
    data_slice = raw_nums[offset:]
    if data_slice.size < expected:
        raise ValueError(
            f"CUBE data truncated in {p.name}: got {data_slice.size} values, expected {expected} ({nx}x{ny}x{nz}x{n_fields})"
        )
    data_slice = data_slice[:expected]

    grids: List[VolumeGridData] = []
    if n_fields == 1:
        arr = data_slice.reshape((nx, ny, nz)).astype(np.float32, copy=False)
        grids.append(
            VolumeGridData(
                origin_ang=origin_ang.copy(),
                axes_ang=axes_ang.copy(),
                values=arr,
                label=p.name,
            )
        )
    else:
        arr4 = data_slice.reshape((nx, ny, nz, n_fields)).astype(np.float32, copy=False)
        for k in range(n_fields):
            mo_tag = f"MO #{mo_ids[k]}" if k < len(mo_ids) else f"Field #{k + 1}"
            grids.append(
                VolumeGridData(
                    origin_ang=origin_ang.copy(),
                    axes_ang=axes_ang.copy(),
                    values=np.ascontiguousarray(arr4[:, :, :, k]),
                    label=f"{p.name} ({mo_tag})",
                )
            )

    # Construct periodic cell if the grid defines a non-degenerate box starting near origin
    # (CP2K crystal cubes have cell = [nx*vx, ny*vy, nz*vz])
    box_cell = np.vstack([nx * axes_ang[0], ny * axes_ang[1], nz * axes_ang[2]])
    vol = abs(float(np.linalg.det(box_cell)))
    has_cell = vol > 1e-3 and float(np.linalg.norm(origin_ang)) < 1e-3
    structure = StructureData(
        symbols=symbols,
        kinds=list(symbols),
        positions=positions,
        cell=box_cell if has_cell else None,
        pbc=(True, True, True) if has_cell else (False, False, False),
        source_note=f"Loaded: {p.name}",
    )
    return CubeDataset(
        path=p,
        title=title,
        comment=comment,
        structure=structure,
        grids=grids,
        mo_ids=mo_ids,
    )
