from __future__ import annotations

import ctypes
import math
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from spike.phase0a_common import bbox_diagonal, signed_volume


def _triangle_data(verts: np.ndarray, tris: np.ndarray):
    points = np.asarray(verts, dtype=np.float64)[np.asarray(tris, dtype=np.int32)]
    cross = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])
    double_area = np.linalg.norm(cross, axis=1)
    normals = np.zeros_like(cross)
    valid = double_area > 0.0
    normals[valid] = cross[valid] / double_area[valid, None]
    return points, double_area * 0.5, normals


def _surface_samples(verts: np.ndarray, tris: np.ndarray, count: int, seed: int):
    points, areas, normals = _triangle_data(verts, tris)
    total = float(areas.sum())
    if total <= 0.0:
        raise ValueError("surface_area_too_small")
    rng = np.random.default_rng(seed)
    face_indices = rng.choice(len(tris), size=count, p=areas / total)
    r1 = np.sqrt(rng.random(count))
    r2 = rng.random(count)
    weights = np.column_stack((1.0 - r1, r1 * (1.0 - r2), r1 * r2))
    sampled = np.einsum("ni,nij->nj", weights, points[face_indices])
    return sampled, normals[face_indices]


def _bvh(verts: np.ndarray, tris: np.ndarray) -> BVHTree:
    return BVHTree.FromPolygons(verts.tolist(), tris.tolist(), all_triangles=True)


def _nearest(bvh: BVHTree, points: np.ndarray, source_normals: np.ndarray | None = None):
    distances = np.empty(len(points), dtype=np.float64)
    angles = np.empty(len(points), dtype=np.float64) if source_normals is not None else None
    for index, point in enumerate(points):
        _nearest_point, normal, _face, distance = bvh.find_nearest(Vector(point))
        if distance is None or normal is None:
            raise RuntimeError("BVH nearest returned no result")
        distances[index] = distance
        if angles is not None:
            cosine = np.clip(np.dot(source_normals[index], np.asarray(normal, dtype=np.float64)), -1.0, 1.0)
            angles[index] = np.degrees(np.arccos(cosine))
    return distances, angles


def _triangle_angles(verts: np.ndarray, tris: np.ndarray) -> np.ndarray:
    points = np.asarray(verts, dtype=np.float64)[np.asarray(tris, dtype=np.int32)]
    result = []
    for index in range(3):
        u = points[:, (index + 1) % 3] - points[:, index]
        v = points[:, (index + 2) % 3] - points[:, index]
        denominator = np.linalg.norm(u, axis=1) * np.linalg.norm(v, axis=1)
        cosine = np.divide(np.einsum("ij,ij->i", u, v), denominator, out=np.ones(len(points)), where=denominator > 0.0)
        result.append(np.degrees(np.arccos(np.clip(cosine, -1.0, 1.0))))
    return np.concatenate(result)


class _ProcessMemoryCounters(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_ulong),
        ("PageFaultCount", ctypes.c_ulong),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def peak_memory_bytes() -> int:
    if not hasattr(ctypes, "windll"):
        return 0
    counters = _ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    get_current_process = ctypes.windll.kernel32.GetCurrentProcess
    get_current_process.argtypes = []
    get_current_process.restype = ctypes.c_void_p
    get_process_memory_info = ctypes.windll.psapi.GetProcessMemoryInfo
    get_process_memory_info.argtypes = [ctypes.c_void_p, ctypes.POINTER(_ProcessMemoryCounters), ctypes.c_ulong]
    get_process_memory_info.restype = ctypes.c_int
    handle = get_current_process()
    ok = get_process_memory_info(handle, ctypes.byref(counters), counters.cb)
    return int(counters.PeakWorkingSetSize) if ok else 0


def geometric_metrics(
    original_verts: np.ndarray,
    original_tris: np.ndarray,
    result_verts: np.ndarray,
    result_tris: np.ndarray,
    sample_count: int,
    seed: int,
) -> dict:
    original_bvh = _bvh(original_verts, original_tris)
    result_bvh = _bvh(result_verts, result_tris)
    result_points, result_normals = _surface_samples(result_verts, result_tris, sample_count, seed)
    original_points, _original_normals = _surface_samples(original_verts, original_tris, sample_count, seed + 1)
    forward, normal_angles = _nearest(original_bvh, result_points, result_normals)
    backward, _ = _nearest(result_bvh, original_points)
    initial_volume = abs(signed_volume(original_verts, original_tris))
    result_volume = abs(signed_volume(result_verts, result_tris))
    volume_drift = abs(result_volume - initial_volume) / initial_volume if initial_volume > 0.0 else None
    angles = _triangle_angles(result_verts, result_tris)
    return {
        "tri_count": int(len(result_tris)),
        "vert_count": int(len(set(map(int, result_tris.ravel())))),
        "sampled_hausdorff_fwd": float(forward.max()),
        "sampled_hausdorff_bwd": float(backward.max()),
        "sampled_surface_distance_mean": float(np.concatenate((forward, backward)).mean()),
        "volume_drift": float(volume_drift) if volume_drift is not None else None,
        "normal_dev_p50": float(np.percentile(normal_angles, 50)),
        "normal_dev_p95": float(np.percentile(normal_angles, 95)),
        "normal_dev_max": float(normal_angles.max()),
        "min_tri_angle": float(angles.min()),
        "tri_angle_p01": float(np.percentile(angles, 1)),
        "sample_count": int(sample_count),
        "seed": int(seed),
        "bbox_diagonal": bbox_diagonal(original_verts),
    }


def _render_one_mesh(verts: np.ndarray, tris: np.ndarray, resolution: int) -> np.ndarray:
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = resolution
    scene.render.resolution_y = resolution
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.world.color = (0.08, 0.08, 0.08)

    mesh = bpy.data.meshes.new("phase0b_render_mesh")
    mesh.from_pydata(verts.tolist(), [], tris.tolist())
    obj = bpy.data.objects.new("phase0b_render_object", mesh)
    scene.collection.objects.link(obj)
    material = bpy.data.materials.new("phase0b_render_material")
    material.diffuse_color = (0.8, 0.8, 0.8, 1.0)
    material.roughness = 0.8
    mesh.materials.append(material)
    camera_data = bpy.data.cameras.new("phase0b_render_camera")
    camera = bpy.data.objects.new("phase0b_render_camera", camera_data)
    scene.collection.objects.link(camera)
    scene.camera = camera
    light_data = bpy.data.lights.new("phase0b_render_light", "SUN")
    light_data.energy = 2.0
    light_data.angle = math.radians(20.0)
    light = bpy.data.objects.new("phase0b_render_light", light_data)
    scene.collection.objects.link(light)
    light.rotation_euler = (math.radians(35.0), 0.0, math.radians(25.0))
    camera_data.type = "ORTHO"
    center = (verts.min(axis=0) + verts.max(axis=0)) * 0.5
    diagonal = bbox_diagonal(verts)
    camera_data.ortho_scale = max(diagonal * 1.15, 1e-6)
    frames = []
    try:
        with tempfile.TemporaryDirectory(prefix="phase0b-render-") as temp_dir:
            for view_index, azimuth in enumerate(np.linspace(0.0, 2.0 * math.pi, 8, endpoint=False)):
                direction = np.asarray([math.cos(azimuth), math.sin(azimuth), 0.35], dtype=np.float64)
                direction /= np.linalg.norm(direction)
                camera.location = center + direction * max(diagonal * 2.0, 1.0)
                camera.rotation_euler = (Vector(center) - camera.location).to_track_quat("-Z", "Y").to_euler()
                image_path = str(Path(temp_dir) / f"view-{view_index}.png")
                scene.render.filepath = image_path
                bpy.ops.render.render(write_still=True)
                image = bpy.data.images.load(image_path, check_existing=False)
                try:
                    pixels = np.asarray(image.pixels[:], dtype=np.float32).reshape((resolution, resolution, 4))
                    frames.append(pixels[:, :, :3].copy())
                finally:
                    bpy.data.images.remove(image)
    finally:
        scene.camera = None
        bpy.data.objects.remove(light, do_unlink=True)
        bpy.data.lights.remove(light_data)
        bpy.data.objects.remove(camera, do_unlink=True)
        bpy.data.cameras.remove(camera_data)
        bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.meshes.remove(mesh)
        bpy.data.materials.remove(material)
    return np.stack(frames)


def render_signature(verts: np.ndarray, tris: np.ndarray, resolution: int) -> np.ndarray:
    return _render_one_mesh(verts, tris, resolution)


def render_difference(reference: np.ndarray, verts: np.ndarray, tris: np.ndarray, resolution: int) -> float:
    candidate = _render_one_mesh(verts, tris, resolution)
    return float(np.mean(np.abs(reference - candidate)))
