"""GLSL 430 compute shaders and std430 packing helpers for GPU SPH fluid simulation."""
from __future__ import annotations

import array, struct
from typing import TYPE_CHECKING, Sequence

from .constants import FRAME_TO_SEC, MAX_FLUID_TYPES

if TYPE_CHECKING:
    from ...api.fluid import FluidMaterialDTO
    from .constants import RectBounds

__all__ = [
    "SHADER_CLEAR_GRID",
    "SHADER_BUILD_GRID",
    "SHADER_DENSITY",
    "SHADER_FORCES_INTEGRATE",
    "PARAMS_STRUCT_FMT",
    "PARAMS_BYTE_SIZE",
    "MAX_GPU_FLUID_TYPES",
    "MAT_TABLE_BYTE_SIZE",
    "pack_sim_params",
    "pack_rects",
    "pack_material_table",
]

# 24 × 4-byte scalars (zero std430 padding)
PARAMS_STRUCT_FMT: str = "4i17f3i"
PARAMS_BYTE_SIZE: int = struct.calcsize(PARAMS_STRUCT_FMT)  # 96 bytes
MAX_GPU_FLUID_TYPES: int = MAX_FLUID_TYPES
MAT_VEC4_STRIDE: int = 3
MAT_TABLE_BYTE_SIZE: int = MAX_GPU_FLUID_TYPES * MAT_VEC4_STRIDE * 16  # 768 bytes

_PARAMS_BLOCK: str = """
layout(std430, binding = 5) readonly buffer Params {
    int count;
    int cols;
    int rows;
    int totalCells;
    float invCs;
    float h2;
    float invH;
    float dt;
    float gravDy;
    float damp;
    float pressureK;
    float cohesionK;
    float viscK;
    float wallPressureK;
    float wallViscK;
    float restDensity2;
    float wallBaseDens;
    float radius;
    float restitution;
    float boundsW;
    float boundsH;
    int wallCount;
    int taskbarCount;
    int obstacleCount;
};
"""

SHADER_CLEAR_GRID: str = (
    """#version 430 core
layout(local_size_x = 256) in;
layout(std430, binding = 1) writeonly buffer CellHead { int head[]; };
"""
    + _PARAMS_BLOCK
    + """
void main() {
    uint i = gl_GlobalInvocationID.x;
    if (int(i) >= totalCells) return;
    head[i] = -1;
}
"""
)

SHADER_BUILD_GRID: str = (
    """#version 430 core
layout(local_size_x = 128) in;
layout(std430, binding = 0) readonly buffer InState { float s[]; };
layout(std430, binding = 1) buffer CellHead { int head[]; };
layout(std430, binding = 2) writeonly buffer ParticleNext { int pnext[]; };
"""
    + _PARAMS_BLOCK
    + """
void main() {
    uint i = gl_GlobalInvocationID.x;
    int idx = int(i);
    if (idx >= count) return;
    float px = s[idx];
    float py = s[count + idx];
    int cx = clamp(int(px * invCs), 0, cols - 1);
    int cy = clamp(int(py * invCs), 0, rows - 1);
    int cell = cy * cols + cx;
    pnext[idx] = atomicExchange(head[cell], idx);
}
"""
)

SHADER_DENSITY: str = (
    """#version 430 core
layout(local_size_x = 128) in;
layout(std430, binding = 0) readonly buffer InState { float s[]; };
layout(std430, binding = 1) readonly buffer CellHead { int head[]; };
layout(std430, binding = 2) readonly buffer ParticleNext { int pnext[]; };
layout(std430, binding = 3) writeonly buffer Densities { float dens[]; };
"""
    + _PARAMS_BLOCK
    + """
layout(std430, binding = 6) readonly buffer WallPos { float wpos[]; };
layout(std430, binding = 7) readonly buffer WallHead { int whead[]; };
layout(std430, binding = 8) readonly buffer WallNext { int wnext[]; };

void main() {
    uint i = gl_GlobalInvocationID.x;
    int idx = int(i);
    if (idx >= count) return;
    int N = count;
    float xi = s[idx];
    float yi = s[N + idx];
    int cx = clamp(int(xi * invCs), 0, cols - 1);
    int cy = clamp(int(yi * invCs), 0, rows - 1);
    int x0 = max(0, cx - 1);
    int x1 = min(cols - 1, cx + 1);
    int y0 = max(0, cy - 1);
    int y1 = min(rows - 1, cy + 1);

    float d_acc = 1.0;
    for (int ny = y0; ny <= y1; ++ny) {
        int row = ny * cols;
        for (int nx = x0; nx <= x1; ++nx) {
            int j = head[row + nx];
            while (j != -1) {
                if (j != idx) {
                    float dx = s[j] - xi;
                    float dy = s[N + j] - yi;
                    float d2 = dx * dx + dy * dy;
                    if (d2 < h2) {
                        float q = (d2 < 1e-6) ? 1.0 : (1.0 - sqrt(d2) * invH);
                        d_acc += q * q;
                    }
                }
                j = pnext[j];
            }
        }
    }

    if (wallCount > 0) {
        int W = wallCount;
        for (int ny = y0; ny <= y1; ++ny) {
            int row = ny * cols;
            for (int nx = x0; nx <= x1; ++nx) {
                int wj = whead[row + nx];
                while (wj != -1) {
                    float dx = wpos[wj] - xi;
                    float dy = wpos[W + wj] - yi;
                    float d2 = dx * dx + dy * dy;
                    if (d2 < h2) {
                        float q = (d2 < 1e-6) ? 1.0 : (1.0 - sqrt(d2) * invH);
                        d_acc += q * q * 1.5;
                    }
                    wj = wnext[wj];
                }
            }
        }
    }

    dens[idx] = d_acc;
}
"""
)

SHADER_FORCES_INTEGRATE: str = (
    """#version 430 core
layout(local_size_x = 128) in;
layout(std430, binding = 0) readonly buffer InState { float s[]; };
layout(std430, binding = 1) readonly buffer CellHead { int head[]; };
layout(std430, binding = 2) readonly buffer ParticleNext { int pnext[]; };
layout(std430, binding = 3) readonly buffer Densities { float dens[]; };
layout(std430, binding = 4) writeonly buffer OutState { float outS[]; };
"""
    + _PARAMS_BLOCK
    + """
layout(std430, binding = 6) readonly buffer WallPos { float wpos[]; };
layout(std430, binding = 7) readonly buffer WallHead { int whead[]; };
layout(std430, binding = 8) readonly buffer WallNext { int wnext[]; };
layout(std430, binding = 9) readonly buffer Rects { vec4 rects[]; };
layout(std430, binding = 10) readonly buffer MaterialTable { vec4 matData[48]; };
layout(std430, binding = 11) readonly buffer TypeSlots { int typeSlot[]; };

void main() {
    uint i = gl_GlobalInvocationID.x;
    int idx = int(i);
    if (idx >= count) return;

    int N = count;
    float xi = s[idx];
    float yi = s[N + idx];
    float vxi = s[2 * N + idx];
    float vyi = s[3 * N + idx];
    float di = dens[idx];

    int ti = clamp(typeSlot[idx], 0, 15);
    vec4 mi0 = matData[ti * 3];
    vec4 mi1 = matData[ti * 3 + 1];
    vec4 mi2 = matData[ti * 3 + 2];
    float pGravDy = mi0.x;
    float pDamp = mi0.y;
    float pPressureK = mi0.z;
    float pCohesionK = mi0.w;
    float pViscK = mi1.x;
    float pWallPressureK = mi1.y;
    float pWallViscK = mi1.z;
    float pRestitution = mi1.w;
    float pMass = mi2.x;

    int cx = clamp(int(xi * invCs), 0, cols - 1);
    int cy = clamp(int(yi * invCs), 0, rows - 1);
    int x0 = max(0, cx - 1);
    int x1 = min(cols - 1, cx + 1);
    int y0 = max(0, cy - 1);
    int y1 = min(rows - 1, cy + 1);

    float dvx = 0.0;
    float dvy = 0.0;
    float viscW = 0.0;
    vec2 viscSum = vec2(0.0);

    for (int ny = y0; ny <= y1; ++ny) {
        int row = ny * cols;
        for (int nx = x0; nx <= x1; ++nx) {
            int j = head[row + nx];
            while (j != -1) {
                if (j != idx) {
                    float dx = s[j] - xi;
                    float dy = s[N + j] - yi;
                    float d2 = dx * dx + dy * dy;
                    if (d2 < h2) {
                        float dirx;
                        float diry;
                        float q;
                        if (d2 < 1e-6) {
                            float ang = float(((idx * 73 + j * 37) & 63)) * 0.09817477;
                            dirx = cos(ang);
                            diry = sin(ang);
                            q = 1.0;
                        } else {
                            float d = sqrt(d2);
                            float invD = 1.0 / d;
                            dirx = dx * invD;
                            diry = dy * invD;
                            q = 1.0 - d * invH;
                        }
                        int tj = clamp(typeSlot[j], 0, 15);
                        float pairP = pPressureK;
                        float pairC = pCohesionK;
                        float pairV = pViscK;
                        float dsum = di + dens[j];
                        float normP = (dsum - restDensity2) / dsum;
                        float f;
                        if (tj != ti) {
                            vec4 mj0 = matData[tj * 3];
                            vec4 mj1 = matData[tj * 3 + 1];
                            vec4 mj2 = matData[tj * 3 + 2];
                            pairP = 0.5 * (pPressureK + mj0.z) * 1.35;
                            pairC = 0.0;
                            pairV = 0.5 * (pViscK + mj1.x);
                            float strat = (pMass - mj2.x) / max(0.2, pMass + mj2.x);
                            dvy += strat * 260.0 * dt * q;
                            f = pairP * max(normP, 0.55) * q;
                        } else {
                            f = (normP > 0.0 ? pairP : pairC) * normP * q;
                        }
                        dvx -= dirx * f;
                        dvy -= diry * f;
                        if (pairV > 0.0) {
                            float wv = pairV * q;
                            viscW += wv;
                            viscSum.x += (s[2 * N + j] - vxi) * wv;
                            viscSum.y += (s[3 * N + j] - vyi) * wv;
                        }
                    }
                }
                j = pnext[j];
            }
        }
    }

    if (viscW > 0.0) {
        float blend = min(0.55, viscW) / viscW;
        dvx += viscSum.x * blend;
        dvy += viscSum.y * blend;
    }

    vxi += dvx;
    vyi += dvy;

    if (wallCount > 0) {
        int W = wallCount;
        for (int ny = y0; ny <= y1; ++ny) {
            int row = ny * cols;
            for (int nx = x0; nx <= x1; ++nx) {
                int wj = whead[row + nx];
                while (wj != -1) {
                    float dx = wpos[wj] - xi;
                    float dy = wpos[W + wj] - yi;
                    float d2 = dx * dx + dy * dy;
                    if (d2 < h2) {
                        float dirx;
                        float diry;
                        float q;
                        if (d2 < 1e-6) {
                            dirx = 0.0;
                            diry = 1.0;
                            q = 1.0;
                        } else {
                            float d = sqrt(d2);
                            float invD = 1.0 / d;
                            dirx = dx * invD;
                            diry = dy * invD;
                            q = 1.0 - d * invH;
                        }
                        float wSum = di + wallBaseDens;
                        float normW = (wSum - restDensity2) / wSum;
                        if (normW > 0.0) {
                            float wf = pWallPressureK * normW * q;
                            vxi -= dirx * wf;
                            vyi -= diry * wf;
                        }
                        float keep = 1.0 - min(0.25, pWallViscK * q);
                        vxi *= keep;
                        vyi *= keep;
                    }
                    wj = wnext[wj];
                }
            }
        }
    }

    vxi *= pDamp;
    vyi = (vyi + pGravDy) * pDamp;

    float spd2 = vxi * vxi + vyi * vyi;
    if (spd2 > 1322500.0) {
        float sc = 1150.0 / sqrt(spd2);
        vxi *= sc;
        vyi *= sc;
    }

    xi += vxi * dt;
    yi += vyi * dt;

    float r = radius;
    for (int t = 0; t < taskbarCount; ++t) {
        vec4 rc = rects[t];
        float tl = rc.x;
        float tt = rc.y;
        float tr = rc.z;
        float tb = rc.w;
        if (tb >= boundsH - 10.0 && tl - r <= xi && xi <= tr + r && yi > tt - r) {
            yi = tt - r;
            vxi *= 0.96;
            if (vyi > 0.0) vyi = -vyi * pRestitution;
        } else if (tt <= 10.0 && tl - r <= xi && xi <= tr + r && yi < tb + r) {
            yi = tb + r;
            vxi *= 0.96;
            if (vyi < 0.0) vyi = -vyi * pRestitution;
        } else if (tl <= 10.0 && tt - r <= yi && yi <= tb + r && xi < tr + r) {
            xi = tr + r;
            if (vxi < 0.0) vxi = -vxi * pRestitution;
            vyi *= 0.96;
        } else if (tr >= boundsW - 10.0 && tt - r <= yi && yi <= tb + r && xi > tl - r) {
            xi = tl - r;
            if (vxi > 0.0) vxi = -vxi * pRestitution;
            vyi *= 0.96;
        }
    }

    int obsEnd = taskbarCount + obstacleCount;
    for (int o = taskbarCount; o < obsEnd; ++o) {
        vec4 rc = rects[o];
        float ol = rc.x;
        float ot = rc.y;
        float or_ = rc.z;
        float ob = rc.w;
        if (xi <= ol || xi >= or_ || yi <= ot || yi >= ob) continue;
        float penTop = yi - ot;
        float penBottom = ob - yi;
        float penLeft = xi - ol;
        float penRight = or_ - xi;
        float minPen = min(min(penTop, penBottom), min(penLeft, penRight));
        if (minPen == penTop) {
            yi = ot - r;
            vxi *= 0.96;
            if (vyi > 0.0) vyi = -vyi * pRestitution;
        } else if (minPen == penBottom) {
            yi = ob + r;
            vxi *= 0.96;
            if (vyi < 0.0) vyi = -vyi * pRestitution;
        } else if (minPen == penLeft) {
            xi = ol - r;
            if (vxi > 0.0) vxi = -vxi * pRestitution;
            vyi *= 0.96;
        } else {
            xi = or_ + r;
            if (vxi < 0.0) vxi = -vxi * pRestitution;
            vyi *= 0.96;
        }
    }

    float minX = r;
    float maxX = max(r, boundsW - r);
    float minY = r;
    float maxY = max(r, boundsH - r);
    if (xi < minX) {
        xi = minX;
        if (vxi < 0.0) vxi = -vxi * pRestitution;
    } else if (xi > maxX) {
        xi = maxX;
        if (vxi > 0.0) vxi = -vxi * pRestitution;
    }
    if (yi < minY) {
        yi = minY;
        if (vyi < 0.0) vyi = -vyi * pRestitution;
    } else if (yi > maxY) {
        yi = maxY;
        if (vyi > 0.0) vyi = -vyi * pRestitution;
        vxi *= 0.97;
    }

    outS[idx] = xi;
    outS[N + idx] = yi;
    outS[2 * N + idx] = vxi;
    outS[3 * N + idx] = vyi;
}
"""
)


def pack_sim_params(
    *,
    count: int,
    cols: int,
    rows: int,
    total_cells: int,
    inv_cs: float,
    h2: float,
    inv_h: float,
    dt: float,
    grav_dy: float,
    damp: float,
    pressure_k: float,
    cohesion_k: float,
    visc_k: float,
    wall_pressure_k: float,
    wall_visc_k: float,
    rest_density2: float,
    wall_base_dens: float,
    radius: float,
    restitution: float,
    bounds_w: float,
    bounds_h: float,
    wall_count: int,
    taskbar_count: int,
    obstacle_count: int,
) -> bytes:
    """Packs simulation parameters in exact std430 layout for binding 5."""
    return struct.pack(
        PARAMS_STRUCT_FMT,
        int(count),
        int(cols),
        int(rows),
        int(total_cells),
        float(inv_cs),
        float(h2),
        float(inv_h),
        float(dt),
        float(grav_dy),
        float(damp),
        float(pressure_k),
        float(cohesion_k),
        float(visc_k),
        float(wall_pressure_k),
        float(wall_visc_k),
        float(rest_density2),
        float(wall_base_dens),
        float(radius),
        float(restitution),
        float(bounds_w),
        float(bounds_h),
        int(wall_count),
        int(taskbar_count),
        int(obstacle_count),
    )


def pack_rects(
    taskbar_rects: Sequence[RectBounds],
    obstacle_rects: Sequence[RectBounds],
) -> array.array[float]:
    """Flattens taskbar rects followed by obstacle rects into a float32 vec4 array."""
    buf: array.array[float] = array.array("f")
    for l, t, r, b in taskbar_rects:
        buf.extend((float(l), float(t), float(r), float(b)))
    for l, t, r, b in obstacle_rects:
        buf.extend((float(l), float(t), float(r), float(b)))
    if not buf:
        buf.extend((0.0, 0.0, 0.0, 0.0))
    return buf


def pack_material_table(
    materials: Sequence[FluidMaterialDTO], sub_dt: float
) -> array.array[float]:
    """Packs up to 16 fluid materials into 3×vec4 std430 entries (768 bytes total)."""
    buf: array.array[float] = array.array("f")
    count: int = len(materials)
    fallback: FluidMaterialDTO = materials[0]
    time_scale: float = sub_dt * FRAME_TO_SEC
    for slot in range(MAX_GPU_FLUID_TYPES):
        mat: FluidMaterialDTO = materials[slot] if slot < count else fallback
        buf.extend((
            float(mat.gravity) * sub_dt,
            float(mat.damping) ** time_scale,
            float(mat.pressure) * 2.2 * sub_dt,
            float(mat.cohesion) * 1.8 * sub_dt,
            float(mat.viscosity) * 0.40,
            max(float(mat.pressure), 140.0) * 2.0 * sub_dt,
            max(0.04, float(mat.viscosity) * 0.30),
            max(0.0, min(0.95, float(mat.restitution))),
            max(0.1, float(mat.density_mass)),
            0.0,
            0.0,
            0.0,
        ))
    return buf
