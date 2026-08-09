from __future__ import annotations

from dataclasses import dataclass

import bpy
import numpy as np


@dataclass(frozen=True)
class MeshSnapshot:
    verts: np.ndarray
    tris: np.ndarray
    object_name: str
    mesh_name: str
    data_pointer: int


@dataclass(frozen=True)
class CommitResult:
    old_data_pointer: int
    new_data_pointer: int
    shared_data_split: bool


def mesh_arrays(mesh: bpy.types.Mesh) -> tuple[np.ndarray, np.ndarray]:
    if any(len(polygon.vertices) != 3 for polygon in mesh.polygons):
        raise ValueError("mesh_not_triangulated")
    verts = np.empty(len(mesh.vertices) * 3, dtype=np.float64)
    mesh.vertices.foreach_get("co", verts)
    tris = np.empty(len(mesh.polygons) * 3, dtype=np.int32)
    mesh.polygons.foreach_get("vertices", tris)
    return verts.reshape((-1, 3)), tris.reshape((-1, 3))


def capture_snapshot(obj: bpy.types.Object) -> MeshSnapshot:
    verts, tris = mesh_arrays(obj.data)
    verts.setflags(write=False)
    tris.setflags(write=False)
    return MeshSnapshot(verts, tris, obj.name, obj.data.name, int(obj.data.as_pointer()))


def commit_mesh(obj: bpy.types.Object, verts: np.ndarray, tris: np.ndarray) -> CommitResult:
    old_mesh = obj.data
    old_pointer = int(old_mesh.as_pointer())
    was_shared = old_mesh.users > 1
    replacement = bpy.data.meshes.new(f"{old_mesh.name}_optimized")
    try:
        replacement.from_pydata(np.asarray(verts).tolist(), [], np.asarray(tris, dtype=np.int32).tolist())
        for material in old_mesh.materials:
            replacement.materials.append(material)
        replacement.update(calc_edges=True)
        obj.data = replacement
    except Exception:
        if replacement.users == 0:
            bpy.data.meshes.remove(replacement)
        raise
    return CommitResult(old_pointer, int(replacement.as_pointer()), was_shared)
