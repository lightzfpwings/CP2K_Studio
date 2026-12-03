"""GLSL 1.20 / OpenGL 2.1+ shader sources for hardware-accelerated Matte Ceramic 3D molecules.

Provides analytic raycasted sphere impostors, exact orthographic ray-cylinder bond impostors,
and depth-tested wireframe lines — delivering identical Studio Matte Ceramic shading to the
CPU QPainter pipeline at 60-144+ FPS across Intel, AMD, and NVIDIA GPUs with zero PyOpenGL
or Core-Profile instancing dependencies.
"""

from __future__ import annotations

import numpy as np

SPHERE_VERT_SHADER = """
attribute vec3 aCenter;
attribute vec3 aColor;
attribute vec4 aCornerRadiusAlpha;

uniform vec3 uCenter;
uniform vec3 uCamRow0;
uniform vec3 uCamRow1;
uniform vec3 uCamRow2;
// uViewParams = (scale_px, 2.0/lw, 2.0/lh, scale_z)
uniform vec4 uViewParams;
// uPanAndMin = (pan_ndc_x, pan_ndc_y, min_radius_px, 0.0)
uniform vec4 uPanAndMin;

varying vec2 vLocal;
varying vec3 vColor;
varying float vCamZ;
varying float vRadiusPx;
varying float vRadiusWorld;
varying float vAlpha;

void main() {
    float scalePx = uViewParams.x;
    vec2 invHalfSize = uViewParams.yz;
    float scaleZ = uViewParams.w;
    vec2 panNDC = uPanAndMin.xy;
    float minRadiusPx = uPanAndMin.z;

    vec3 p = aCenter - uCenter;
    vec3 rel = vec3(dot(uCamRow0, p), dot(uCamRow1, p), dot(uCamRow2, p));
    float rPx = max(minRadiusPx, aCornerRadiusAlpha.z * scalePx);
    float totalPx = rPx + 1.5;
    float padRatio = totalPx / max(rPx, 0.5);
    vec2 corner = aCornerRadiusAlpha.xy;

    float ndcX = panNDC.x + (rel.x * scalePx + corner.x * totalPx) * invHalfSize.x;
    float ndcY = panNDC.y + (rel.y * scalePx + corner.y * totalPx) * invHalfSize.y;
    float ndcZ = -rel.z * scaleZ;
    gl_Position = vec4(ndcX, ndcY, ndcZ, 1.0);

    vLocal = corner * padRatio;
    vColor = aColor;
    vCamZ = rel.z;
    vRadiusPx = rPx;
    vRadiusWorld = rPx / max(scalePx, 1e-6);
    vAlpha = aCornerRadiusAlpha.w;
}
"""

SPHERE_FRAG_SHADER = """
varying vec2 vLocal;
varying vec3 vColor;
varying float vCamZ;
varying float vRadiusPx;
varying float vRadiusWorld;
varying float vAlpha;

uniform vec3 uCanvasBg;
// uDepthParams = (z_max, z_span, scale_z, style_mode: 0=ceramic, 1=stick, 2=wireframe)
uniform vec4 uDepthParams;
// uPassParams = (pass_mode: 0=opaque_core, 1=aa_fringe, 2=ghost_depth, 3=ghost_color, dpr)
uniform vec2 uPassParams;

void main() {
    float r2 = dot(vLocal, vLocal);
    float r = sqrt(r2);
    float dpr = max(uPassParams.y, 1.0);
    float aa = 1.0 / max(vRadiusPx * dpr, 1.0);
    float edgeAlpha = 1.0 - smoothstep(1.0 - 0.75 * aa, 1.0 + 0.50 * aa, r);

    float passMode = uPassParams.x;
    if (passMode < 0.5) {
        if (edgeAlpha < 0.95) discard;
    } else if (passMode < 1.5) {
        if (edgeAlpha >= 0.95 || edgeAlpha <= 0.02) discard;
    } else if (passMode < 2.5) {
        if (edgeAlpha < 0.50) discard;
    } else {
        if (edgeAlpha <= 0.02) discard;
    }

    float nz = sqrt(max(0.0, 1.0 - min(r2, 1.0)));
    float zHit = vCamZ + vRadiusWorld * nz;
    gl_FragDepth = clamp(0.5 - 0.5 * zHit * uDepthParams.z, 0.0, 1.0);

    if (passMode > 1.5 && passMode < 2.5) {
        gl_FragColor = vec4(0.0);
        return;
    }

    float depthFade = clamp((uDepthParams.x - vCamZ) / max(uDepthParams.y, 1e-4), 0.0, 1.0) * 0.10;
    vec3 baseCol = mix(vColor, uCanvasBg, depthFade);
    float styleMode = uDepthParams.w;

    vec3 col;
    if (styleMode > 1.5) {
        // Wireframe vertex dot
        col = baseCol;
    } else if (styleMode > 0.5) {
        // Stick joint sphere (3-stop smooth ceramic)
        float t = clamp(length(vLocal - vec2(-0.28, 0.34)) / 1.44, 0.0, 1.0);
        vec3 c0 = mix(min(baseCol * 1.15, vec3(1.0)), vec3(1.0, 0.992, 0.973), 0.10);
        vec3 c1 = baseCol;
        vec3 c2 = baseCol / 1.26;
        if (t < 0.40) {
            col = mix(c0, c1, t / 0.40);
        } else {
            col = mix(c1, c2, (t - 0.40) / 0.60);
        }
    } else {
        // 5-stop Studio Matte Ceramic sphere shading + subtle 0.75px rim outline
        float t = clamp(length(vLocal - vec2(-0.28, 0.34)) / 1.44, 0.0, 1.0);
        vec3 c0 = mix(min(baseCol * 1.13, vec3(1.0)), vec3(1.0, 0.992, 0.973), 0.14);
        vec3 c1 = baseCol;
        vec3 c2 = baseCol / 1.15;
        vec3 c3 = baseCol / 1.36;
        vec3 c4 = baseCol / 1.23;
        if (t < 0.36) {
            col = mix(c0, c1, t / 0.36);
        } else if (t < 0.74) {
            col = mix(c1, c2, (t - 0.36) / 0.38);
        } else if (t < 0.92) {
            col = mix(c2, c3, (t - 0.74) / 0.18);
        } else {
            col = mix(c3, c4, (t - 0.92) / 0.08);
        }
        vec3 rimCol = baseCol / 1.28;
        float rimWidth = 0.75 / max(vRadiusPx, 1.0);
        float rimBlend = smoothstep(1.0 - rimWidth - aa * 0.5, 1.0 - rimWidth * 0.15, r);
        col = mix(col, rimCol, rimBlend * 0.85);
    }

    float outAlpha = (passMode < 0.5) ? 1.0 : ((passMode < 1.5) ? edgeAlpha : (vAlpha * edgeAlpha));
    gl_FragColor = vec4(col, outAlpha);
}
"""

BOND_VERT_SHADER = """
attribute vec3 aP0;
attribute vec3 aP1;
attribute vec3 aC0;
attribute vec3 aC1;
attribute vec4 aCornerMeta;
attribute vec2 aAtomRadii;

uniform vec3 uCenter;
uniform vec3 uCamRow0;
uniform vec3 uCamRow1;
uniform vec3 uCamRow2;
// uViewParams = (scale_px, 2.0/lw, 2.0/lh, scale_z)
uniform vec4 uViewParams;
// uPanAndMins = (pan_ndc_x, pan_ndc_y, min_half_width_px, min_atom_px)
uniform vec4 uPanAndMins;

varying vec2 vFragXY;
varying vec3 vP0;
varying vec3 vAxis;
varying vec4 vGeom;
varying vec2 vAtomRWorld;
varying vec3 vC0;
varying vec3 vC1;

void main() {
    float scalePx = uViewParams.x;
    vec2 invHalfSize = uViewParams.yz;
    float scaleZ = uViewParams.w;
    vec2 panNDC = uPanAndMins.xy;
    float minHalfWidthPx = uPanAndMins.z;
    float minAtomPx = uPanAndMins.w;

    vec3 w0 = aP0 - uCenter;
    vec3 w1 = aP1 - uCenter;
    vec3 p0 = vec3(dot(uCamRow0, w0), dot(uCamRow1, w0), dot(uCamRow2, w0));
    vec3 p1 = vec3(dot(uCamRow0, w1), dot(uCamRow1, w1), dot(uCamRow2, w1));

    vec3 d = p1 - p0;
    float L = length(d);
    vec3 u = (L > 1e-6) ? (d / L) : vec3(1.0, 0.0, 0.0);

    float rPx = max(minHalfWidthPx, aCornerMeta.z * scalePx);
    float invScale = 1.0 / max(scalePx, 1e-6);
    float rWorld = rPx * invScale;
    float padWorld = (rPx + 1.5) * invScale;

    vec2 dxy = p1.xy - p0.xy;
    float lenXY = length(dxy);
    vec2 axis2D = (lenXY > 1e-5) ? (dxy / lenXY) : vec2(1.0, 0.0);
    vec2 perp2D = vec2(-axis2D.y, axis2D.x);

    vec2 baseXY = (aCornerMeta.x < 0.0) ? p0.xy : p1.xy;
    vec2 qXY = baseXY + aCornerMeta.x * padWorld * axis2D + aCornerMeta.y * padWorld * perp2D;

    float midZ = 0.5 * (p0.z + p1.z);
    float ndcX = panNDC.x + qXY.x * scalePx * invHalfSize.x;
    float ndcY = panNDC.y + qXY.y * scalePx * invHalfSize.y;
    gl_Position = vec4(ndcX, ndcY, -midZ * scaleZ, 1.0);

    vFragXY = qXY;
    vP0 = p0;
    vAxis = u;
    vGeom = vec4(L, rWorld, rPx, aCornerMeta.w);
    vAtomRWorld = vec2(
        max(minAtomPx, aAtomRadii.x * scalePx) * invScale,
        max(minAtomPx, aAtomRadii.y * scalePx) * invScale
    );
    vC0 = aC0;
    vC1 = aC1;
}
"""

BOND_FRAG_SHADER = """
varying vec2 vFragXY;
varying vec3 vP0;
varying vec3 vAxis;
varying vec4 vGeom;
varying vec2 vAtomRWorld;
varying vec3 vC0;
varying vec3 vC1;

uniform vec3 uCanvasBg;
uniform vec3 uBondLight;
uniform vec3 uBondMid;
uniform vec3 uBondDark;
// uDepthParams = (z_max, z_span, scale_z, style_mode: 0=ball-and-stick, 1=stick)
uniform vec4 uDepthParams;
// uPassParams = (pass_mode: 0=opaque_core, 1=aa_fringe, 2=ghost_depth, 3=ghost_color, dpr)
uniform vec2 uPassParams;

void main() {
    vec3 u = normalize(vAxis);
    float A = max(0.0, 1.0 - u.z * u.z);
    if (A < 1e-5) discard;

    float lenXY = sqrt(A);
    vec2 w = vFragXY - vP0.xy;
    float sPerp = (w.x * (-u.y) + w.y * u.x) / lenXY;
    float dPerp = abs(sPerp);
    float r = max(vGeom.y, 1e-6);
    float normD = dPerp / r;

    float dpr = max(uPassParams.y, 1.0);
    float aa = 1.0 / max(vGeom.z * dpr, 1.0);
    float edgeAlpha = 1.0 - smoothstep(1.0 - 0.75 * aa, 1.0 + 0.50 * aa, normD);

    float passMode = uPassParams.x;
    if (passMode < 0.5) {
        if (edgeAlpha < 0.95) discard;
    } else if (passMode < 1.5) {
        if (edgeAlpha >= 0.95 || edgeAlpha <= 0.02) discard;
    } else if (passMode < 2.5) {
        if (edgeAlpha < 0.50) discard;
    } else {
        if (edgeAlpha <= 0.02) discard;
    }

    float wu = w.x * u.x + w.y * u.y;
    float clampedPerp = min(dPerp, r);
    float disc = max(0.0, A * (r * r - clampedPerp * clampedPerp));
    float dz = (wu * u.z + sqrt(disc)) / A;
    float sAlong = wu + dz * u.z;
    float L = max(vGeom.x, 1e-6);
    float t = sAlong / L;
    if (t < 0.0 || t > 1.0) discard;

    float zHit = vP0.z + dz;
    gl_FragDepth = clamp(0.5 - 0.5 * zHit * uDepthParams.z, 0.0, 1.0);

    if (passMode > 1.5 && passMode < 2.5) {
        gl_FragColor = vec4(0.0);
        return;
    }

    vec3 hitRel = vec3(w.x, w.y, dz);
    vec3 N = normalize(hitRel - sAlong * u);

    vec3 lightDir = normalize(vec3(-0.36, 0.52, 0.77));
    float lt = clamp(0.5 - 0.5 * dot(N, lightDir), 0.0, 1.0);
    float depthFade = clamp((uDepthParams.x - zHit) / max(uDepthParams.y, 1e-4), 0.0, 1.0) * 0.10;

    vec3 col;
    if (uDepthParams.w < 0.5) {
        // Ball-and-stick ceramic bond gradient + contact AO at sphere junctions
        vec3 lc = mix(uBondLight, uCanvasBg, depthFade);
        vec3 mc = mix(uBondMid, uCanvasBg, depthFade);
        vec3 dc = mix(uBondDark, uCanvasBg, depthFade);
        vec3 bc = mix(dc, mc, 0.24);
        if (lt < 0.36) {
            col = mix(lc, mc, lt / 0.36);
        } else if (lt < 0.84) {
            col = mix(mc, dc, (lt - 0.36) / 0.48);
        } else {
            col = mix(dc, bc, (lt - 0.84) / 0.16);
        }
        float s0 = sqrt(max(0.0, vAtomRWorld.x * vAtomRWorld.x - r * r));
        float s1 = sqrt(max(0.0, vAtomRWorld.y * vAtomRWorld.y - r * r));
        float dNear = min(max(0.0, sAlong - s0), max(0.0, (L - sAlong) - s1));
        float ao = 1.0 - 0.18 * exp(-dNear / max(r * 1.4, 1e-4));
        col *= ao;
    } else {
        // Stick two-tone split cylinder shading
        vec3 baseRaw = (t < 0.5) ? vC0 : vC1;
        vec3 baseCol = mix(baseRaw, uCanvasBg, depthFade);
        vec3 hi = mix(min(baseCol * 1.15, vec3(1.0)), vec3(1.0, 0.992, 0.973), 0.10);
        vec3 mid = baseCol;
        vec3 sh = baseCol / 1.26;
        if (lt < 0.38) {
            col = mix(hi, mid, lt / 0.38);
        } else {
            col = mix(mid, sh, (lt - 0.38) / 0.62);
        }
    }

    float outAlpha = (passMode < 0.5) ? 1.0 : ((passMode < 1.5) ? edgeAlpha : (vGeom.w * edgeAlpha));
    gl_FragColor = vec4(col, outAlpha);
}
"""

WIRE_VERT_SHADER = """
attribute vec3 aPos;
attribute vec4 aColorAlpha;

uniform vec3 uCenter;
uniform vec3 uCamRow0;
uniform vec3 uCamRow1;
uniform vec3 uCamRow2;
uniform vec3 uScaleXYZ;
uniform vec2 uPanNDC;

varying vec4 vColorAlpha;
varying float vCamZ;

void main() {
    vec3 p = aPos - uCenter;
    vec3 rel = vec3(dot(uCamRow0, p), dot(uCamRow1, p), dot(uCamRow2, p));
    gl_Position = vec4(
        uPanNDC.x + rel.x * uScaleXYZ.x,
        uPanNDC.y + rel.y * uScaleXYZ.y,
        -rel.z * uScaleXYZ.z,
        1.0
    );
    vColorAlpha = aColorAlpha;
    vCamZ = rel.z;
}
"""

WIRE_FRAG_SHADER = """
varying vec4 vColorAlpha;
varying float vCamZ;

uniform vec3 uCanvasBg;
uniform vec2 uZRange;

void main() {
    float depthFade = clamp((uZRange.x - vCamZ) / max(uZRange.y, 1e-4), 0.0, 1.0) * 0.10;
    vec3 col = mix(vColorAlpha.rgb, uCanvasBg, depthFade);
    gl_FragColor = vec4(col, vColorAlpha.a);
}
"""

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
