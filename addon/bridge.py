from __future__ import annotations

from dataclasses import dataclass

import bpy
import numpy as np

from addon.uv_transfer import apply_uv_transfer, capture_uv_layer, validate_uv_transfer
from core.uv_transfer import UVLayerSnapshot, UVTransferResult


@dataclass(frozen=True)
class MeshSnapshot:
    verts: np.ndarray
    tris: np.ndarray
    object_name: str
    mesh_name: str
    data_pointer: int
    uv_layer: UVLayerSnapshot | None
    material_pointer: int | None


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
    uv_layer = capture_uv_layer(obj.data, len(tris))
    material_pointer = (
        None
        if len(obj.data.materials) == 0 or obj.data.materials[0] is None
        else int(obj.data.materials[0].as_pointer())
    )
    return MeshSnapshot(
        verts,
        tris,
        obj.name,
        obj.data.name,
        int(obj.data.as_pointer()),
        uv_layer,
        material_pointer,
    )


def commit_mesh(
    obj: bpy.types.Object,
    verts: np.ndarray,
    tris: np.ndarray,
    *,
    uv_transfer: UVTransferResult | None = None,
    uv_snapshot: UVLayerSnapshot | None = None,
) -> CommitResult:
    old_mesh = obj.data
    old_pointer = int(old_mesh.as_pointer())
    was_shared = old_mesh.users > 1
    replacement = bpy.data.meshes.new(f"{old_mesh.name}_optimized")
    try:
        replacement.from_pydata(np.asarray(verts).tolist(), [], np.asarray(tris, dtype=np.int32).tolist())
        for material in old_mesh.materials:
            replacement.materials.append(material)
        if uv_transfer is not None:
            if uv_snapshot is None:
                raise ValueError("uv_snapshot_required")
            apply_uv_transfer(replacement, uv_snapshot, uv_transfer)
        replacement.update(calc_edges=True)
        if uv_transfer is not None:
            validate_uv_transfer(replacement, uv_transfer)
            expected_material = (
                None
                if len(old_mesh.materials) == 0 or old_mesh.materials[0] is None
                else int(old_mesh.materials[0].as_pointer())
            )
            actual_material = (
                None
                if len(replacement.materials) == 0 or replacement.materials[0] is None
                else int(replacement.materials[0].as_pointer())
            )
            if actual_material != expected_material:
                raise ValueError("material_identity_mismatch")
        obj.data = replacement
    except Exception:
        if replacement.users == 0:
            bpy.data.meshes.remove(replacement)
        raise
    return CommitResult(old_pointer, int(replacement.as_pointer()), was_shared)
