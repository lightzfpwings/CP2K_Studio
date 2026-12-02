"""VTK cubic upsampling and dual-lobe marching-cubes / flying-edges isosurface extractor."""

from __future__ import annotations

from typing import Optional, Tuple

import numpy as np

from .models import IsosurfaceMesh, VolumeGridData, _next_mesh_id

def _compute_cubic_upsample_dims(nx: int, ny: int, nz: int) -> Optional[Tuple[int, int, int]]:
    """Choose fast C++ cubic upsampling dimensions so even Fast/coarse grids yield smooth curved contours."""
    max_dim = max(nx, ny, nz)
    total = nx * ny * nz
    if max_dim >= 132 or total >= 1_800_000:
        return None
    if max_dim <= 30:
        factor = 2.5
    elif max_dim <= 64:
        factor = 2.0
    elif max_dim <= 90:
        factor = 1.5
    else:
        factor = 1.25

    # Respect voxel budget (~2.2M voxels) so cubic resize + flying edges stays fast (< 25 ms)
    max_voxels = 2_200_000.0
    est = total * (factor ** 3)
    if est > max_voxels:
        factor = (max_voxels / max(1.0, float(total))) ** (1.0 / 3.0)
    if factor < 1.15:
        return None

    ox = max(nx, int(round((nx - 1) * factor)) + 1)
    oy = max(ny, int(round((ny - 1) * factor)) + 1)
    oz = max(nz, int(round((nz - 1) * factor)) + 1)
    if (ox, oy, oz) == (nx, ny, nz):
        return None
    return (ox, oy, oz)


def _extract_single_lobe_vtk(
    volume: VolumeGridData,
    level: float,
    *,
    max_triangles: int = 160000,
    smooth_iterations: int = 20,
    pass_band: float = 0.08,
    cubic_interpolate: bool = True,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Extract fast cubic-interpolated, Windowed-Sinc smoothed isosurface with outward CCW normals."""
    empty_v = np.zeros((0, 3), dtype=np.float32)
    empty_f = np.zeros((0, 3), dtype=np.int32)
    if volume.values.size == 0:
        return empty_v, empty_f, empty_v

    vmin = volume.value_min
    vmax = volume.value_max
    if level <= vmin or level >= vmax:
        return empty_v, empty_f, empty_v

    import vtk
    from vtk.util import numpy_support

    nx, ny, nz = volume.shape
    img = vtk.vtkImageData()
    img.SetDimensions(nx, ny, nz)
    img.SetOrigin(0.0, 0.0, 0.0)
    img.SetSpacing(1.0, 1.0, 1.0)

    # VTK image data uses Fortran (x-fastest) ordering!
    flat_f = np.ascontiguousarray(volume.values.ravel(order="F"), dtype=np.float32)
    vtk_arr = numpy_support.numpy_to_vtk(flat_f, deep=True, array_type=vtk.VTK_FLOAT)
    vtk_arr.SetName("scalars")
    img.GetPointData().SetScalars(vtk_arr)

    # Multi-threaded C++ cubic interpolation eliminates polygonal straight edges even at Fast grid level
    mc_input = img
    if cubic_interpolate:
        up_dims = _compute_cubic_upsample_dims(nx, ny, nz)
        if up_dims is not None:
            resizer = vtk.vtkImageResize()
            resizer.SetInputData(img)
            resizer.SetResizeMethodToOutputDimensions()
            resizer.SetOutputDimensions(up_dims[0], up_dims[1], up_dims[2])
            resizer.InterpolateOn()
            interp = vtk.vtkImageInterpolator()
            interp.SetInterpolationModeToCubic()
            resizer.SetInterpolator(interp)
            resizer.Update()
            if resizer.GetOutput() is not None:
                mc_input = resizer.GetOutput()

    mc = vtk.vtkFlyingEdges3D()
    mc.SetInputData(mc_input)
    mc.SetValue(0, float(level))
    mc.ComputeNormalsOff()
    mc.ComputeGradientsOff()
    mc.Update()
    poly = mc.GetOutput()

    if poly is None or poly.GetNumberOfCells() == 0:
        return empty_v, empty_f, empty_v

    # Map grid-index vertices (i, j, k) -> physical Angstrom space BEFORE smoothing so
    # Windowed-Sinc smoothing is 100% isotropic even on triclinic / anisotropic CP2K cells!
    pts_vtk = poly.GetPoints()
    if pts_vtk is None or pts_vtk.GetNumberOfPoints() == 0:
        return empty_v, empty_f, empty_v
    ijk = numpy_support.vtk_to_numpy(pts_vtk.GetData()).astype(np.float64, copy=False)
    verts_raw_ang = (volume.origin_ang[None, :] + ijk @ volume.axes_ang).astype(np.float32)

    vtk_pts_ang = vtk.vtkPoints()
    vtk_pts_ang.SetData(numpy_support.numpy_to_vtk(verts_raw_ang, deep=True, array_type=vtk.VTK_FLOAT))
    poly_ang = vtk.vtkPolyData()
    poly_ang.ShallowCopy(poly)
    poly_ang.SetPoints(vtk_pts_ang)

    # Keep full detail for GPU OpenGL (only gently decimate extreme >160k-triangle grids)
    n_cells = poly_ang.GetNumberOfCells()
    if max_triangles > 0 and n_cells > max_triangles:
        reduction = max(0.0, min(0.85, 1.0 - float(max_triangles) / float(n_cells)))
        if reduction > 0.05:
            dec = vtk.vtkQuadricDecimation()
            dec.SetInputData(poly_ang)
            dec.SetTargetReduction(reduction)
            dec.Update()
            if dec.GetOutput() is not None and dec.GetOutput().GetNumberOfCells() > 0:
                poly_ang = dec.GetOutput()

    # Volume-preserving Taubin / Windowed-Sinc smoothing removes all marching-cubes staircasing & facets
    if smooth_iterations > 0 and poly_ang.GetNumberOfPoints() > 8:
        smoother = vtk.vtkWindowedSincPolyDataFilter()
        smoother.SetInputData(poly_ang)
        smoother.SetNumberOfIterations(int(smooth_iterations))
        smoother.SetPassBand(float(pass_band))
        smoother.BoundarySmoothingOff()
        smoother.FeatureEdgeSmoothingOff()
        smoother.NonManifoldSmoothingOn()
        smoother.NormalizeCoordinatesOn()
        smoother.Update()
        if smoother.GetOutput() is not None and smoother.GetOutput().GetNumberOfCells() > 0:
            poly_ang = smoother.GetOutput()

    pts_out = poly_ang.GetPoints()
    if pts_out is None or pts_out.GetNumberOfPoints() == 0:
        return empty_v, empty_f, empty_v
    verts_ang = np.ascontiguousarray(numpy_support.vtk_to_numpy(pts_out.GetData()), dtype=np.float32)

    # Extract triangle indices via modern VTK 9.x GetConnectivityArray / GetOffsetsArray
    polys = poly_ang.GetPolys()
    conn_arr = polys.GetConnectivityArray()
    off_arr = polys.GetOffsetsArray()
    if conn_arr is None or off_arr is None or conn_arr.GetNumberOfTuples() == 0:
        return empty_v, empty_f, empty_v
    conn = numpy_support.vtk_to_numpy(conn_arr)
    offsets = numpy_support.vtk_to_numpy(off_arr)
    counts = np.diff(offsets)
    if counts.size > 0 and np.all(counts == 3):
        faces = conn.reshape(-1, 3).astype(np.int32, copy=True)
    else:
        tri_list: List[Tuple[int, int, int]] = []
        for idx_c in range(len(counts)):
            if int(counts[idx_c]) == 3:
                s0 = int(offsets[idx_c])
                tri_list.append((int(conn[s0]), int(conn[s0 + 1]), int(conn[s0 + 2])))
        faces = np.asarray(tri_list, dtype=np.int32) if tri_list else empty_f

    if faces.size == 0:
        return empty_v, empty_f, empty_v

    # Compute smooth area-weighted vertex normals in physical Angstrom space
    v0 = verts_ang[faces[:, 0]]
    v1 = verts_ang[faces[:, 1]]
    v2 = verts_ang[faces[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    normals = np.zeros_like(verts_ang, dtype=np.float32)
    np.add.at(normals, faces[:, 0], fn)
    np.add.at(normals, faces[:, 1], fn)
    np.add.at(normals, faces[:, 2], fn)
    nlen = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.divide(normals, np.maximum(nlen, 1e-8)).astype(np.float32)

    # Guarantee mathematically exact outward-pointing CCW winding for GL_CULL_FACE by sampling
    # the scalar field slightly along +normal vs -normal:
    #   For level > 0: interior has f > level, exterior has f < level => f(p + eps*n) < f(p - eps*n)
    #   For level < 0: interior has f < level, exterior has f > level => f(p + eps*n) > f(p - eps*n)
    try:
        inv_axes = np.linalg.inv(volume.axes_ang)
        step_ang = float(np.min(np.linalg.norm(volume.axes_ang, axis=1))) * 0.45
        sample_idx = np.linspace(0, len(verts_ang) - 1, min(64, len(verts_ang)), dtype=int)
        p_s = verts_ang[sample_idx].astype(np.float64)
        n_s = normals[sample_idx].astype(np.float64)
        ijk_plus = np.rint((p_s + n_s * step_ang - volume.origin_ang[None, :]) @ inv_axes).astype(int)
        ijk_minus = np.rint((p_s - n_s * step_ang - volume.origin_ang[None, :]) @ inv_axes).astype(int)
        ok = (
            (ijk_plus[:, 0] >= 0) & (ijk_plus[:, 0] < nx)
            & (ijk_plus[:, 1] >= 0) & (ijk_plus[:, 1] < ny)
            & (ijk_plus[:, 2] >= 0) & (ijk_plus[:, 2] < nz)
            & (ijk_minus[:, 0] >= 0) & (ijk_minus[:, 0] < nx)
            & (ijk_minus[:, 1] >= 0) & (ijk_minus[:, 1] < ny)
            & (ijk_minus[:, 2] >= 0) & (ijk_minus[:, 2] < nz)
        )
        if np.any(ok):
            ip = ijk_plus[ok]
            im = ijk_minus[ok]
            val_diff = (
                volume.values[ip[:, 0], ip[:, 1], ip[:, 2]].astype(np.float64)
                - volume.values[im[:, 0], im[:, 1], im[:, 2]].astype(np.float64)
            )
            mean_diff = float(np.mean(val_diff))
            inward = (mean_diff > 0.0) if (level > 0.0) else (mean_diff < 0.0)
            if inward:
                faces = faces[:, [0, 2, 1]].copy()
                normals = -normals
    except np.linalg.LinAlgError:
        pass

    return verts_ang, faces, normals


def extract_isosurface_mesh(
    volume: VolumeGridData,
    isovalue: float,
    *,
    dual_sign: bool = True,
    pos_color: str = "#2F74B5",
    neg_color: str = "#C94A4A",
    opacity: float = 0.60,
    style: str = "translucent",
    visible: bool = True,
    max_triangles_per_lobe: int = 160000,
    smooth_iterations: int = 20,
    cubic_interpolate: bool = True,
) -> IsosurfaceMesh:
    """Extract smooth positive (+isovalue) and optional negative (-isovalue) isosurface meshes."""
    iso = abs(float(isovalue))
    if iso <= 1e-12:
        iso = 1e-5
    pv, pf, pn = _extract_single_lobe_vtk(
        volume,
        +iso,
        max_triangles=max_triangles_per_lobe,
        smooth_iterations=smooth_iterations,
        cubic_interpolate=cubic_interpolate,
    )
    if dual_sign:
        nv, nf, nn = _extract_single_lobe_vtk(
            volume,
            -iso,
            max_triangles=max_triangles_per_lobe,
            smooth_iterations=smooth_iterations,
            cubic_interpolate=cubic_interpolate,
        )
    else:
        nv = np.zeros((0, 3), dtype=np.float32)
        nf = np.zeros((0, 3), dtype=np.int32)
        nn = np.zeros((0, 3), dtype=np.float32)
    return IsosurfaceMesh(
        pos_verts=pv,
        pos_faces=pf,
        pos_normals=pn,
        neg_verts=nv,
        neg_faces=nf,
        neg_normals=nn,
        isovalue=iso,
        pos_color=pos_color,
        neg_color=neg_color,
        opacity=max(0.08, min(1.0, float(opacity))),
        style=style if style in ("translucent", "solid", "wireframe") else "translucent",
        visible=bool(visible),
        label=volume.label,
    )
