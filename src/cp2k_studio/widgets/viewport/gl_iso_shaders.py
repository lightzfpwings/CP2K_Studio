"""GLSL per-pixel Phong/Fresnel isosurface shaders and triangle/wireframe VBO packers."""

from __future__ import annotations

import numpy as np

ISO_VERT_SHADER = """
attribute vec3 aPos;
attribute vec3 aNormal;

uniform vec3 uCenter;
uniform vec3 uCamRow0;
uniform vec3 uCamRow1;
uniform vec3 uCamRow2;
uniform vec3 uScaleXYZ;
uniform vec2 uPanNDC;

varying vec3 vNormal;

void main() {
    vec3 p = aPos - uCenter;
    vec3 rel = vec3(dot(uCamRow0, p), dot(uCamRow1, p), dot(uCamRow2, p));
    float ndcX = uPanNDC.x + rel.x * uScaleXYZ.x;
    float ndcY = uPanNDC.y + rel.y * uScaleXYZ.y;
    float ndcZ = -rel.z * uScaleXYZ.z;
    gl_Position = vec4(ndcX, ndcY, ndcZ, 1.0);
    vNormal = vec3(dot(uCamRow0, aNormal), dot(uCamRow1, aNormal), dot(uCamRow2, aNormal));
}
"""

ISO_FRAG_SHADER = """
varying vec3 vNormal;

uniform vec3 uColor;
// uParams = (opacity, back_atten, is_wire, premultiply_alpha)
uniform vec4 uParams;

void main() {
    float uOpacity = uParams.x;
    float uBackAtten = uParams.y;
    float uIsWire = uParams.z;
    float uPremult = uParams.w;

    if (uIsWire > 0.5) {
        float a = clamp(uOpacity, 0.08, 1.0);
        vec3 outC = (uPremult > 0.5) ? (uColor * a) : uColor;
        gl_FragColor = vec4(outC, a);
        return;
    }

    vec3 N = normalize(vNormal);
    if (!gl_FrontFacing) {
        N = -N;
    }

    vec3 L1 = normalize(vec3(-0.38, 0.54, 0.75));
    vec3 L2 = normalize(vec3( 0.65, -0.25, 0.72));
    vec3 L3 = normalize(vec3( 0.00, -0.70, 0.45));
    vec3 H1 = normalize(L1 + vec3(0.0, 0.0, 1.0));

    float wrap1 = clamp((dot(N, L1) + 0.22) / 1.22, 0.0, 1.0);
    float diff2 = max(dot(N, L2), 0.0);
    float diff3 = max(dot(N, L3), 0.0);
    float spec  = pow(max(dot(N, H1), 0.0), 30.0) * 0.34;
    float fres  = pow(1.0 - clamp(abs(N.z), 0.0, 1.0), 2.1);

    float lit = 0.24 + 0.58 * wrap1 + 0.16 * diff2 + 0.08 * diff3;
    vec3 col = uColor * lit + mix(vec3(1.0), uColor, 0.22) * spec;
    col = mix(col, min(uColor * 1.25 + vec3(0.07), vec3(1.0)), fres * 0.20);
    col = clamp(col, 0.0, 1.0);

    float alpha = uOpacity;
    if (alpha < 0.999) {
        alpha = clamp(uOpacity * uBackAtten * (0.74 + 0.44 * fres), 0.06, 0.96);
    }
    vec3 outCol = (uPremult > 0.5) ? (col * alpha) : col;
    gl_FragColor = vec4(outCol, alpha);
}
"""


def build_interleaved_triangles(verts: np.ndarray, faces: np.ndarray, normals: np.ndarray) -> np.ndarray:
    """Pack `(pos_xyz, norm_xyz)` per triangle vertex into a contiguous `(3*Nf, 6)` float32 array."""
    if len(verts) == 0 or len(faces) == 0:
        return np.zeros((0, 6), dtype=np.float32)
    flat_idx = faces.ravel()
    out = np.empty((flat_idx.size, 6), dtype=np.float32)
    out[:, :3] = verts[flat_idx]
    out[:, 3:] = normals[flat_idx]
    return np.ascontiguousarray(out, dtype=np.float32)


def build_interleaved_wireframe(verts: np.ndarray, faces: np.ndarray, normals: np.ndarray) -> np.ndarray:
    """Pack deduplicated triangle edges as `(pos_xyz, norm_xyz)` pairs for `GL_LINES`."""
    if len(verts) == 0 or len(faces) == 0:
        return np.zeros((0, 6), dtype=np.float32)
    edges = np.vstack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    lo = np.minimum(edges[:, 0], edges[:, 1])
    hi = np.maximum(edges[:, 0], edges[:, 1])
    keys = lo.astype(np.int64) * (len(verts) + 1) + hi.astype(np.int64)
    _, uniq_idx = np.unique(keys, return_index=True)
    uniq_edges = edges[uniq_idx].ravel()
    out = np.empty((uniq_edges.size, 6), dtype=np.float32)
    out[:, :3] = verts[uniq_edges]
    out[:, 3:] = normals[uniq_edges]
    return np.ascontiguousarray(out, dtype=np.float32)
