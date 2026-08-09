from __future__ import annotations

import math
import time
from dataclasses import dataclass

import bpy
import numpy as np


@dataclass(frozen=True)
class DecimateResult:
    verts: np.ndarray
    tris: np.ndarray
    runtime_seconds: float
    parameter: float
    search_trace: list[dict]
    search_mode: str


def _evaluate(verts: np.ndarray, tris: np.ndarray, mode: str, parameter: float) -> tuple[np.ndarray, np.ndarray, float]:
    mesh = bpy.data.meshes.new("phase0b_decimate_source")
    mesh.from_pydata(verts.tolist(), [], tris.tolist())
    mesh.update(calc_edges=True)
    obj = bpy.data.objects.new("phase0b_decimate_object", mesh)
    bpy.context.scene.collection.objects.link(obj)
    modifier = obj.modifiers.new("Phase 0B Decimate", "DECIMATE")
    if mode == "collapse":
        modifier.decimate_type = "COLLAPSE"
        modifier.ratio = float(parameter)
        modifier.use_collapse_triangulate = True
    elif mode == "planar":
        modifier.decimate_type = "DISSOLVE"
        modifier.angle_limit = float(parameter)
    else:
        raise ValueError(mode)

    started = time.perf_counter()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    evaluated_mesh = evaluated.to_mesh()
    try:
        evaluated_mesh.calc_loop_triangles()
        out_verts = np.asarray([vertex.co[:] for vertex in evaluated_mesh.vertices], dtype=np.float64)
        out_tris = np.asarray([triangle.vertices[:] for triangle in evaluated_mesh.loop_triangles], dtype=np.int32)
        elapsed = time.perf_counter() - started
    finally:
        evaluated.to_mesh_clear()
        bpy.data.objects.remove(obj, do_unlink=True)
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)
    return out_verts, out_tris, elapsed


def collapse(verts: np.ndarray, tris: np.ndarray, ratio: float) -> DecimateResult:
    out_verts, out_tris, elapsed = _evaluate(verts, tris, "collapse", ratio)
    return DecimateResult(out_verts, out_tris, elapsed, ratio, [], "direct_ratio")


def planar(verts: np.ndarray, tris: np.ndarray, ratio: float, binary_steps: int = 24) -> DecimateResult:
    target = max(1, int(len(tris) * ratio))
    cache: dict[float, tuple[np.ndarray, np.ndarray, float]] = {}

    def measure(angle: float):
        key = float(angle)
        if key not in cache:
            cache[key] = _evaluate(verts, tris, "planar", key)
        return cache[key]

    low, high = 0.0, math.pi
    measure(low)
    measure(high)
    for _ in range(binary_steps):
        midpoint = (low + high) * 0.5
        _verts, candidate_tris, _elapsed = measure(midpoint)
        if len(candidate_tris) > target:
            low = midpoint
        else:
            high = midpoint

    ordered = sorted((angle, len(value[1])) for angle, value in cache.items())
    monotonic = all(ordered[index][1] >= ordered[index + 1][1] for index in range(len(ordered) - 1))
    search_mode = "binary_24"
    if not monotonic:
        search_mode = "grid_0_5_deg_fallback"
        for degree_times_two in range(0, 361):
            measure(math.radians(degree_times_two * 0.5))

    best_angle, (best_verts, best_tris, _best_elapsed) = min(
        cache.items(),
        key=lambda item: (abs(len(item[1][1]) - target), item[0]),
    )
    trace = [
        {"angle_deg": math.degrees(angle), "triangle_count": len(value[1])}
        for angle, value in sorted(cache.items())
    ]
    total_runtime = sum(value[2] for value in cache.values())
    return DecimateResult(best_verts, best_tris, total_runtime, best_angle, trace, search_mode)
