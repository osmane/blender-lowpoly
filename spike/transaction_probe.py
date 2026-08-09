from __future__ import annotations

import hashlib
import bpy
import numpy as np

from spike.phase0a_common import triangulated_cube


def _mesh_arrays(mesh: bpy.types.Mesh) -> tuple[np.ndarray, np.ndarray]:
    verts = np.empty(len(mesh.vertices) * 3, dtype=np.float64)
    mesh.vertices.foreach_get("co", verts)
    verts = verts.reshape((-1, 3))
    if any(len(polygon.vertices) != 3 for polygon in mesh.polygons):
        raise AssertionError("Transaction probe expects triangles")
    tris = np.empty(len(mesh.polygons) * 3, dtype=np.int32)
    mesh.polygons.foreach_get("vertices", tris)
    return verts, tris.reshape((-1, 3))


def _fingerprint(obj: bpy.types.Object) -> dict:
    verts, tris = _mesh_arrays(obj.data)
    digest = hashlib.sha256()
    digest.update(verts.astype("<f8", copy=False).tobytes())
    digest.update(tris.astype("<i4", copy=False).tobytes())
    return {
        "data_pointer": int(obj.data.as_pointer()),
        "data_name": obj.data.name,
        "vertices": len(verts),
        "triangles": len(tris),
        "geometry_sha256": digest.hexdigest(),
    }


def _commit_once(obj: bpy.types.Object, mode: str) -> dict:
    verts, tris = _mesh_arrays(obj.data)
    working_verts = verts.copy()
    working_tris = tris.copy()

    if mode == "exception":
        working_verts[0] *= 0.9
        raise RuntimeError("intentional_transaction_probe_exception")
    if mode == "cancel":
        return {"status": "cancelled", "commit_count": 0}
    if mode != "success":
        raise ValueError(mode)

    working_verts[0] *= 0.9
    replacement = bpy.data.meshes.new(f"{obj.data.name}_phase0a_result")
    replacement.from_pydata(working_verts.tolist(), [], working_tris.tolist())
    replacement.update(calc_edges=True)
    obj.data = replacement
    return {"status": "committed", "commit_count": 1}


def _new_shared_pair(prefix: str):
    verts, tris = triangulated_cube()
    mesh = bpy.data.meshes.new(f"{prefix}_mesh")
    mesh.from_pydata(verts.tolist(), [], tris.tolist())
    mesh.update(calc_edges=True)
    active = bpy.data.objects.new(f"{prefix}_active", mesh)
    sibling = bpy.data.objects.new(f"{prefix}_sibling", mesh)
    bpy.context.scene.collection.objects.link(active)
    bpy.context.scene.collection.objects.link(sibling)
    return active, sibling


def _cleanup(objects) -> None:
    meshes = {obj.data for obj in objects if obj and obj.data}
    for obj in objects:
        if obj and obj.name in bpy.data.objects:
            bpy.data.objects.remove(obj, do_unlink=True)
    for mesh in meshes:
        if mesh and mesh.name in bpy.data.meshes and mesh.users == 0:
            bpy.data.meshes.remove(mesh)


def run() -> dict:
    cases = {}
    created = []
    try:
        active, sibling = _new_shared_pair("phase0a_success")
        created.extend((active, sibling))
        active_before = _fingerprint(active)
        sibling_before = _fingerprint(sibling)
        success = _commit_once(active, "success")
        active_after = _fingerprint(active)
        sibling_after = _fingerprint(sibling)
        assert success["commit_count"] == 1
        assert active_after["data_pointer"] != active_before["data_pointer"]
        assert active_after["geometry_sha256"] != active_before["geometry_sha256"]
        assert sibling_after == sibling_before
        assert active.data is not sibling.data
        cases["success_shared_data"] = {
            "passed": True,
            "commit_count": 1,
            "active_became_single_user": True,
            "sibling_unchanged": True,
        }

        active, sibling = _new_shared_pair("phase0a_exception")
        created.extend((active, sibling))
        active_before = _fingerprint(active)
        sibling_before = _fingerprint(sibling)
        caught = None
        try:
            _commit_once(active, "exception")
        except RuntimeError as exc:
            caught = str(exc)
        assert caught == "intentional_transaction_probe_exception"
        assert _fingerprint(active) == active_before
        assert _fingerprint(sibling) == sibling_before
        assert active.data is sibling.data
        cases["intentional_exception"] = {
            "passed": True,
            "commit_count": 0,
            "mesh_and_data_link_unchanged": True,
        }

        active, sibling = _new_shared_pair("phase0a_cancel")
        created.extend((active, sibling))
        active_before = _fingerprint(active)
        sibling_before = _fingerprint(sibling)
        cancelled = _commit_once(active, "cancel")
        assert cancelled == {"status": "cancelled", "commit_count": 0}
        assert _fingerprint(active) == active_before
        assert _fingerprint(sibling) == sibling_before
        assert active.data is sibling.data
        cases["user_cancel"] = {
            "passed": True,
            "commit_count": 0,
            "mesh_and_data_link_unchanged": True,
        }
    finally:
        _cleanup(created)

    return {
        "status": "passed",
        "cases": cases,
        "foreground_undo": {
            "status": "manual_acceptance_required",
            "reason": "Background Blender cannot validate the interactive single-step Undo UX.",
        },
    }
