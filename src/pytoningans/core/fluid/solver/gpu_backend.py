"""Offscreen OpenGL 4.3 Core compute-shader backend for the 2D SPH fluid solver."""
from __future__ import annotations

import array, ctypes, sys
from typing import TYPE_CHECKING, Any, Optional, Sequence

from PySide6.QtCore import QThread
from PySide6.QtGui import (
    QGuiApplication,
    QOffscreenSurface,
    QOpenGLContext,
    QSurfaceFormat,
)
from PySide6.QtOpenGL import QOpenGLShader, QOpenGLShaderProgram
from shiboken6 import isValid

from .constants import FRAME_TO_SEC, REST_DENSITY, WALL_BASE_DENSITY
from .gpu_shaders import (
    MAT_TABLE_BYTE_SIZE,
    PARAMS_BYTE_SIZE,
    SHADER_BUILD_GRID,
    SHADER_CLEAR_GRID,
    SHADER_DENSITY,
    SHADER_FORCES_INTEGRATE,
    pack_material_table,
    pack_rects,
    pack_sim_params,
)

if TYPE_CHECKING:
    from PySide6.QtCore import QCoreApplication
    from ...api.fluid import FluidMaterialDTO
    from .constants import RectBounds

__all__ = [
    "FluidGpuComputeBackend",
    "get_shared_fluid_gpu_backend",
    "release_shared_fluid_gpu_backend",
]

_GL_SHADER_STORAGE_BUFFER: int = 0x90D2
_GL_DYNAMIC_DRAW: int = 0x88E8
_GL_SHADER_STORAGE_BARRIER_BIT: int = 0x00002000
_HEADLESS_PLATFORMS: frozenset[str] = frozenset({"offscreen", "minimal", "minimalegl"})


def _load_gl_proc(
    ctx: QOpenGLContext,
    name: str,
    restype: Any,
    *argtypes: Any,
) -> Any:
    addr = ctx.getProcAddress(name.encode("ascii"))
    if not addr:
        raise RuntimeError(f"OpenGL entry point missing: {name}")
    factory = ctypes.WINFUNCTYPE if sys.platform == "win32" else ctypes.CFUNCTYPE
    return factory(restype, *argtypes)(addr)


def _compile_compute_program(source: str) -> QOpenGLShaderProgram:
    prog = QOpenGLShaderProgram()
    if not prog.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Compute, source):
        raise RuntimeError(f"Compute shader compile failed: {prog.log()}")
    if not prog.link():
        raise RuntimeError(f"Compute shader link failed: {prog.log()}")
    return prog


class FluidGpuComputeBackend:
    """Runs 2D 3-rule SPH fluid passes offscreen on OpenGL 4.3 Core compute shaders."""

    def __init__(self) -> None:
        fmt = QSurfaceFormat()
        fmt.setVersion(4, 3)
        fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
        fmt.setRenderableType(QSurfaceFormat.RenderableType.OpenGL)

        self._ctx = QOpenGLContext()
        self._ctx.setFormat(fmt)
        if not self._ctx.create():
            raise RuntimeError("Failed to create OpenGL 4.3 Core context")

        self._surface = QOffscreenSurface()
        self._surface.setFormat(self._ctx.format())
        self._surface.create()
        if not self._surface.isValid():
            raise RuntimeError("Failed to create QOffscreenSurface")

        if not self._ctx.makeCurrent(self._surface):
            self._surface.destroy()
            raise RuntimeError("Failed to make OpenGL 4.3 context current")

        self._destroyed: bool = False
        self._bufs = (ctypes.c_uint * 12)()
        self._cap_particles: int = 0
        self._cap_cells: int = 0
        self._cap_walls: int = 0
        self._cap_rects: int = 0
        self._out_buf: array.array[float] = array.array("f")
        self._last_wall_token: Optional[tuple[int, int, int]] = None

        try:
            self._init_gl_procs()
            self._p_clear = _compile_compute_program(SHADER_CLEAR_GRID)
            self._p_grid = _compile_compute_program(SHADER_BUILD_GRID)
            self._p_dens = _compile_compute_program(SHADER_DENSITY)
            self._p_force = _compile_compute_program(SHADER_FORCES_INTEGRATE)
            self._gl_gen_buffers(12, self._bufs)
            self._init_buffers()
        except Exception:
            self._ctx.doneCurrent()
            self._surface.destroy()
            self._destroyed = True
            raise
        finally:
            if not self._destroyed:
                self._ctx.doneCurrent()

    def _init_gl_procs(self) -> None:
        c_u, c_i, c_sz, c_vp = ctypes.c_uint, ctypes.c_int, ctypes.c_ssize_t, ctypes.c_void_p
        ctx = self._ctx
        self._gl_gen_buffers = _load_gl_proc(
            ctx, "glGenBuffers", None, c_i, ctypes.POINTER(c_u)
        )
        self._gl_delete_buffers = _load_gl_proc(
            ctx, "glDeleteBuffers", None, c_i, ctypes.POINTER(c_u)
        )
        self._gl_bind_buffer = _load_gl_proc(ctx, "glBindBuffer", None, c_u, c_u)
        self._gl_buffer_data = _load_gl_proc(
            ctx, "glBufferData", None, c_u, c_sz, c_vp, c_u
        )
        self._gl_buffer_sub_data = _load_gl_proc(
            ctx, "glBufferSubData", None, c_u, c_sz, c_sz, c_vp
        )
        self._gl_get_buffer_sub_data = _load_gl_proc(
            ctx, "glGetBufferSubData", None, c_u, c_sz, c_sz, c_vp
        )
        self._gl_bind_buffer_base = _load_gl_proc(
            ctx, "glBindBufferBase", None, c_u, c_u, c_u
        )
        self._gl_dispatch_compute = _load_gl_proc(
            ctx, "glDispatchCompute", None, c_u, c_u, c_u
        )
        self._gl_memory_barrier = _load_gl_proc(ctx, "glMemoryBarrier", None, c_u)
        self._gl_get_error = _load_gl_proc(ctx, "glGetError", c_u)
        self._gl_get_string = _load_gl_proc(
            ctx, "glGetString", ctypes.c_char_p, c_u
        )

    def _init_buffers(self) -> None:
        self._b_in: int = int(self._bufs[0])
        self._b_head: int = int(self._bufs[1])
        self._b_next: int = int(self._bufs[2])
        self._b_dens: int = int(self._bufs[3])
        self._b_out: int = int(self._bufs[4])
        self._b_params: int = int(self._bufs[5])
        self._b_wpos: int = int(self._bufs[6])
        self._b_whead: int = int(self._bufs[7])
        self._b_wnext: int = int(self._bufs[8])
        self._b_rects: int = int(self._bufs[9])
        self._b_mats: int = int(self._bufs[10])
        self._b_types: int = int(self._bufs[11])

        self._alloc_ssbo(self._b_params, max(16, PARAMS_BYTE_SIZE))
        self._alloc_ssbo(self._b_mats, max(16, MAT_TABLE_BYTE_SIZE))
        self._ensure_particle_capacity(256)
        self._ensure_cell_capacity(1024)
        self._ensure_wall_capacity(64)
        self._ensure_rect_capacity(16)

    def _alloc_ssbo(self, buf_id: int, byte_size: int) -> None:
        self._gl_bind_buffer(_GL_SHADER_STORAGE_BUFFER, buf_id)
        self._gl_buffer_data(
            _GL_SHADER_STORAGE_BUFFER, max(16, int(byte_size)), None, _GL_DYNAMIC_DRAW
        )

    def _ensure_particle_capacity(self, needed: int) -> None:
        if needed <= self._cap_particles:
            return
        cap: int = max(self._cap_particles * 2, needed, 256)
        self._cap_particles = cap
        self._alloc_ssbo(self._b_in, cap * 16)
        self._alloc_ssbo(self._b_next, cap * 4)
        self._alloc_ssbo(self._b_dens, cap * 4)
        self._alloc_ssbo(self._b_out, cap * 16)
        self._alloc_ssbo(self._b_types, cap * 4)
        self._out_buf = array.array("f", [0.0] * (cap * 4))

    def _ensure_cell_capacity(self, needed: int) -> None:
        if needed <= self._cap_cells:
            return
        cap: int = max(self._cap_cells * 2, needed, 1024)
        self._cap_cells = cap
        self._alloc_ssbo(self._b_head, cap * 4)
        self._alloc_ssbo(self._b_whead, cap * 4)
        self._last_wall_token = None

    def _ensure_wall_capacity(self, needed: int) -> None:
        if needed <= self._cap_walls:
            return
        cap: int = max(self._cap_walls * 2, needed, 64)
        self._cap_walls = cap
        self._alloc_ssbo(self._b_wpos, cap * 8)
        self._alloc_ssbo(self._b_wnext, cap * 4)
        self._last_wall_token = None

    def _ensure_rect_capacity(self, needed: int) -> None:
        if needed <= self._cap_rects:
            return
        cap: int = max(self._cap_rects * 2, needed, 16)
        self._cap_rects = cap
        self._alloc_ssbo(self._b_rects, cap * 16)

    def _upload_walls_if_dirty(
        self,
        wall_xs: list[float],
        wall_ys: list[float],
        wall_head: list[int],
        wall_next: list[int],
        wall_version: int,
        cols: int,
        rows: int,
    ) -> int:
        wall_count: int = len(wall_xs)
        token: tuple[int, int, int] = (wall_version, cols, rows)
        if token == self._last_wall_token:
            return wall_count
        self._last_wall_token = token
        if wall_count <= 0:
            return 0

        total_cells: int = cols * rows
        wpos_arr: array.array[float] = array.array("f", wall_xs)
        wpos_arr.extend(wall_ys)
        whead_arr: array.array[int] = array.array("i", wall_head[:total_cells])
        wnext_arr: array.array[int] = array.array("i", wall_next[:wall_count])

        self._gl_bind_buffer(_GL_SHADER_STORAGE_BUFFER, self._b_wpos)
        self._gl_buffer_sub_data(
            _GL_SHADER_STORAGE_BUFFER,
            0,
            wall_count * 8,
            ctypes.c_void_p(wpos_arr.buffer_info()[0]),
        )
        self._gl_bind_buffer(_GL_SHADER_STORAGE_BUFFER, self._b_whead)
        self._gl_buffer_sub_data(
            _GL_SHADER_STORAGE_BUFFER,
            0,
            len(whead_arr) * 4,
            ctypes.c_void_p(whead_arr.buffer_info()[0]),
        )
        self._gl_bind_buffer(_GL_SHADER_STORAGE_BUFFER, self._b_wnext)
        self._gl_buffer_sub_data(
            _GL_SHADER_STORAGE_BUFFER,
            0,
            wall_count * 4,
            ctypes.c_void_p(wnext_arr.buffer_info()[0]),
        )
        return wall_count

    def _bind_static_ssbos(self) -> None:
        base = self._gl_bind_buffer_base
        base(_GL_SHADER_STORAGE_BUFFER, 1, self._b_head)
        base(_GL_SHADER_STORAGE_BUFFER, 2, self._b_next)
        base(_GL_SHADER_STORAGE_BUFFER, 3, self._b_dens)
        base(_GL_SHADER_STORAGE_BUFFER, 5, self._b_params)
        base(_GL_SHADER_STORAGE_BUFFER, 6, self._b_wpos)
        base(_GL_SHADER_STORAGE_BUFFER, 7, self._b_whead)
        base(_GL_SHADER_STORAGE_BUFFER, 8, self._b_wnext)
        base(_GL_SHADER_STORAGE_BUFFER, 9, self._b_rects)
        base(_GL_SHADER_STORAGE_BUFFER, 10, self._b_mats)
        base(_GL_SHADER_STORAGE_BUFFER, 11, self._b_types)

    def _dispatch_substeps(self, substeps: int, groups_c: int, groups_p: int) -> int:
        dispatch = self._gl_dispatch_compute
        barrier = self._gl_memory_barrier
        bind_base = self._gl_bind_buffer_base
        src_buf: int = self._b_in
        dst_buf: int = self._b_out
        for _ in range(substeps):
            bind_base(_GL_SHADER_STORAGE_BUFFER, 0, src_buf)
            bind_base(_GL_SHADER_STORAGE_BUFFER, 4, dst_buf)
            self._p_clear.bind()
            dispatch(groups_c, 1, 1)
            barrier(_GL_SHADER_STORAGE_BARRIER_BIT)
            self._p_grid.bind()
            dispatch(groups_p, 1, 1)
            barrier(_GL_SHADER_STORAGE_BARRIER_BIT)
            self._p_dens.bind()
            dispatch(groups_p, 1, 1)
            barrier(_GL_SHADER_STORAGE_BARRIER_BIT)
            self._p_force.bind()
            dispatch(groups_p, 1, 1)
            barrier(_GL_SHADER_STORAGE_BARRIER_BIT)
            src_buf, dst_buf = dst_buf, src_buf
        return src_buf

    def step_particles(
        self,
        xs: list[float],
        ys: list[float],
        vxs: list[float],
        vys: list[float],
        *,
        bounds_w: float,
        bounds_h: float,
        dt: float,
        substeps: int,
        material: FluidMaterialDTO,
        type_slots: list[int],
        materials: Sequence[FluidMaterialDTO],
        h: float,
        cols: int,
        rows: int,
        wall_xs: list[float],
        wall_ys: list[float],
        wall_head: list[int],
        wall_next: list[int],
        wall_version: int,
        obstacle_rects: Sequence[RectBounds],
        taskbar_rects: Sequence[RectBounds],
    ) -> bool:
        """
        Executes `substeps` SPH ticks on GPU and writes updated arrays back in-place.
        """
        n: int = len(xs)
        if n <= 0 or self._destroyed:
            return False
        if not isValid(self._ctx) or not isValid(self._surface):
            return False
        if not self._ctx.makeCurrent(self._surface):
            return False

        try:
            total_cells: int = cols * rows
            rect_count: int = len(taskbar_rects) + len(obstacle_rects)
            self._ensure_particle_capacity(n)
            self._ensure_cell_capacity(total_cells)
            self._ensure_wall_capacity(max(1, len(wall_xs)))
            self._ensure_rect_capacity(max(1, rect_count))

            in_arr: array.array[float] = array.array("f", xs)
            in_arr.extend(ys)
            in_arr.extend(vxs)
            in_arr.extend(vys)
            self._gl_bind_buffer(_GL_SHADER_STORAGE_BUFFER, self._b_in)
            self._gl_buffer_sub_data(
                _GL_SHADER_STORAGE_BUFFER,
                0,
                n * 16,
                ctypes.c_void_p(in_arr.buffer_info()[0]),
            )

            wall_count: int = self._upload_walls_if_dirty(
                wall_xs, wall_ys, wall_head, wall_next, wall_version, cols, rows
            )
            if rect_count > 0:
                rect_arr: array.array[float] = pack_rects(taskbar_rects, obstacle_rects)
                self._gl_bind_buffer(_GL_SHADER_STORAGE_BUFFER, self._b_rects)
                self._gl_buffer_sub_data(
                    _GL_SHADER_STORAGE_BUFFER,
                    0,
                    rect_count * 16,
                    ctypes.c_void_p(rect_arr.buffer_info()[0]),
                )

            sub_dt: float = dt / float(max(1, substeps))
            params: bytes = pack_sim_params(
                count=n,
                cols=cols,
                rows=rows,
                total_cells=total_cells,
                inv_cs=1.0 / h,
                h2=h * h,
                inv_h=1.0 / h,
                dt=sub_dt,
                grav_dy=float(material.gravity) * sub_dt,
                damp=float(material.damping) ** (sub_dt * FRAME_TO_SEC),
                pressure_k=float(material.pressure) * 2.2 * sub_dt,
                cohesion_k=float(material.cohesion) * 1.8 * sub_dt,
                visc_k=float(material.viscosity) * 0.40,
                wall_pressure_k=max(float(material.pressure), 140.0) * 2.0 * sub_dt,
                wall_visc_k=max(0.04, float(material.viscosity) * 0.30),
                rest_density2=2.0 * REST_DENSITY,
                wall_base_dens=WALL_BASE_DENSITY,
                radius=max(3.0, float(material.particle_radius)),
                restitution=max(0.0, min(0.95, float(material.restitution))),
                bounds_w=bounds_w,
                bounds_h=bounds_h,
                wall_count=wall_count,
                taskbar_count=len(taskbar_rects),
                obstacle_count=len(obstacle_rects),
            )
            self._gl_bind_buffer(_GL_SHADER_STORAGE_BUFFER, self._b_params)
            self._gl_buffer_sub_data(_GL_SHADER_STORAGE_BUFFER, 0, len(params), params)

            type_arr: array.array[int] = array.array("i", type_slots)
            self._gl_bind_buffer(_GL_SHADER_STORAGE_BUFFER, self._b_types)
            self._gl_buffer_sub_data(
                _GL_SHADER_STORAGE_BUFFER,
                0,
                n * 4,
                ctypes.c_void_p(type_arr.buffer_info()[0]),
            )
            mat_arr: array.array[float] = pack_material_table(materials, sub_dt)
            self._gl_bind_buffer(_GL_SHADER_STORAGE_BUFFER, self._b_mats)
            self._gl_buffer_sub_data(
                _GL_SHADER_STORAGE_BUFFER,
                0,
                MAT_TABLE_BYTE_SIZE,
                ctypes.c_void_p(mat_arr.buffer_info()[0]),
            )

            self._bind_static_ssbos()
            groups_c: int = (total_cells + 255) // 256
            groups_p: int = (n + 127) // 128
            final_buf: int = self._dispatch_substeps(
                max(1, substeps), groups_c, groups_p
            )

            self._gl_bind_buffer(_GL_SHADER_STORAGE_BUFFER, final_buf)
            self._gl_get_buffer_sub_data(
                _GL_SHADER_STORAGE_BUFFER,
                0,
                n * 16,
                ctypes.c_void_p(self._out_buf.buffer_info()[0]),
            )

            flat: list[float] = self._out_buf[: n * 4].tolist()
            xs[:] = flat[0:n]
            ys[:] = flat[n : n * 2]
            vxs[:] = flat[n * 2 : n * 3]
            vys[:] = flat[n * 3 : n * 4]
            return True
        finally:
            self._ctx.doneCurrent()

    def last_gl_error(self) -> int:
        """
        Returns the latest OpenGL error code while making the context current briefly.
        """
        if self._destroyed or not isValid(self._ctx) or not isValid(self._surface):
            return 0
        if not self._ctx.makeCurrent(self._surface):
            return 0
        try:
            return int(self._gl_get_error())
        finally:
            self._ctx.doneCurrent()

    def destroy(self) -> None:
        """Releases all SSBOs, shader programs, offscreen surface, and GL context."""
        if self._destroyed:
            return
        self._destroyed = True
        if isValid(self._ctx) and isValid(self._surface):
            if self._ctx.makeCurrent(self._surface):
                try:
                    self._gl_delete_buffers(12, self._bufs)
                    for prog in (
                        self._p_clear,
                        self._p_grid,
                        self._p_dens,
                        self._p_force,
                    ):
                        prog.removeAllShaders()
                        prog.deleteLater()
                finally:
                    self._ctx.doneCurrent()
        if isValid(self._surface):
            self._surface.destroy()


_shared_backend: Optional[FluidGpuComputeBackend] = None
_shared_init_failed: bool = False
last_init_error: str = ""


def get_shared_fluid_gpu_backend() -> Optional[FluidGpuComputeBackend]:
    """Lazily creates and returns the shared offscreen OpenGL 4.3 compute backend."""
    global _shared_backend, _shared_init_failed, last_init_error
    if _shared_backend is not None:
        return _shared_backend
    if _shared_init_failed:
        return None
    app: Optional[QCoreApplication] = QGuiApplication.instance()
    if not isinstance(app, QGuiApplication):
        return None
    if app.platformName() in _HEADLESS_PLATFORMS:
        return None
    if QThread.currentThread() != app.thread():
        return None
    try:
        _shared_backend = FluidGpuComputeBackend()
        last_init_error = ""
        return _shared_backend
    except Exception as exc:
        last_init_error = str(exc)
        _shared_init_failed = True
        return None


def release_shared_fluid_gpu_backend() -> None:
    """Destroys the shared OpenGL compute backend and resets lazy init state."""
    global _shared_backend, _shared_init_failed, last_init_error
    backend: Optional[FluidGpuComputeBackend] = _shared_backend
    _shared_backend = None
    _shared_init_failed = False
    last_init_error = ""
    if backend is not None:
        backend.destroy()
