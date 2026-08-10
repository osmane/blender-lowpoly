from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import bpy
import numpy as np

from addon.bridge import capture_snapshot, mesh_arrays
from addon.preflight import preflight
from addon.transaction import run_transaction
from core.contracts import OperationCancelled, SimplifyOptions
from spike.phase0a_common import bow_tie_vertex, open_plane, triangulated_cube


def _clear_scene() -> None:
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)


def _object(name: str, verts, faces):
    mesh = bpy.data.meshes.new(f"{name}_mesh")
    mesh.from_pydata(np.asarray(verts).tolist(), [], np.asarray(faces).tolist())
    mesh.update(calc_edges=True)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    return obj


def _fingerprint(obj) -> tuple[int, str]:
    verts, tris = mesh_arrays(obj.data)
    digest = hashlib.sha256(verts.astype("<f8").tobytes() + tris.astype("<i4").tobytes()).hexdigest()
    return int(obj.data.as_pointer()), digest


def _fresh_cube(name: str):
    verts, tris = triangulated_cube()
    return _object(name, verts, tris)


def _expect_code(obj, code: str) -> None:
    issue = preflight(bpy.context, obj)
    assert issue is not None and issue.code == code, (code, issue)
    assert issue.message and issue.action


def main() -> None:
    _clear_scene()
    passed = []

    cube = _fresh_cube("supported_cube")
    assert preflight(bpy.context, cube) is None
    snapshot = capture_snapshot(cube)
    assert not snapshot.verts.flags.writeable and not snapshot.tris.flags.writeable
    passed.append("supported_snapshot")

    verts, tris = open_plane()
    _expect_code(_object("open_plane", verts, tris), "open_mesh_unsupported")
    verts, tris = bow_tie_vertex()
    _expect_code(_object("bow_tie", verts, tris), "non_manifold_vertex")
    flat_verts = np.asarray(
        ((1.0, 1.0, 0.0), (-1.0, -1.0, 0.0), (-1.0, 1.0, 0.0), (1.0, -1.0, 0.0))
    )
    flat_tris = np.asarray(((0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)))
    _expect_code(_object("zero_volume", flat_verts, flat_tris), "initial_volume_too_small")
    passed.extend(("open_mesh", "bow_tie", "zero_volume"))

    scaled = _fresh_cube("scaled")
    scaled.scale = (2.0, 1.0, 1.0)
    _expect_code(scaled, "scale_not_applied")
    modified = _fresh_cube("modified")
    modified.modifiers.new("Unsupported", "DECIMATE")
    _expect_code(modified, "modifiers_unsupported")
    quad = _object("quad", [[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]], [[0, 1, 2, 3]])
    _expect_code(quad, "mesh_not_triangulated")
    passed.extend(("scale", "modifier", "triangulation"))

    material_obj = _fresh_cube("materials")
    material_obj.data.materials.append(bpy.data.materials.new("phase1_mat_a"))
    material_obj.data.materials.append(bpy.data.materials.new("phase1_mat_b"))
    _expect_code(material_obj, "multiple_materials_unsupported")
    uv_obj = _fresh_cube("uv")
    uv_obj.data.uv_layers.new(name="UVMap")
    _expect_code(uv_obj, "uv_unsupported")
    shape_obj = _fresh_cube("shape")
    shape_obj.shape_key_add(name="Basis")
    _expect_code(shape_obj, "shape_keys_unsupported")
    group_obj = _fresh_cube("groups")
    group_obj.vertex_groups.new(name="Group")
    _expect_code(group_obj, "vertex_groups_unsupported")
    attribute_obj = _fresh_cube("attributes")
    attribute_obj.data.attributes.new("custom_weight", "FLOAT", "POINT")
    _expect_code(attribute_obj, "custom_attributes_unsupported")
    passed.extend(("materials", "uv", "shape_keys", "vertex_groups", "custom_attributes"))

    active = _fresh_cube("transaction_active")
    sibling = bpy.data.objects.new("transaction_sibling", active.data)
    bpy.context.scene.collection.objects.link(sibling)
    sibling_before = _fingerprint(sibling)
    object_name = active.name
    matrix_before = active.matrix_world.copy()

    def compute(verts, tris):
        verts[0] *= 0.9
        return verts, tris

    _snapshot, commit = run_transaction(active, compute)
    assert commit.shared_data_split
    assert active.data is not sibling.data
    assert _fingerprint(sibling) == sibling_before
    assert active.name == object_name and active.matrix_world == matrix_before
    passed.append("shared_single_commit")

    exception_obj = _fresh_cube("transaction_exception")
    before = _fingerprint(exception_obj)

    def fail_compute(verts, tris):
        verts[0] *= 0.5
        raise RuntimeError("intentional")

    try:
        run_transaction(exception_obj, fail_compute)
        raise AssertionError("Expected compute exception")
    except RuntimeError as exc:
        assert str(exc) == "intentional"
    assert _fingerprint(exception_obj) == before
    passed.append("exception_no_commit")

    cancel_obj = _fresh_cube("transaction_cancel")
    before = _fingerprint(cancel_obj)
    compute_called = False

    def should_not_run(verts, tris):
        nonlocal compute_called
        compute_called = True
        return verts, tris

    try:
        run_transaction(cancel_obj, should_not_run, is_cancelled=lambda: True)
        raise AssertionError("Expected cancellation")
    except OperationCancelled as exc:
        assert str(exc) == "cancelled_before_compute"
    assert not compute_called and _fingerprint(cancel_obj) == before
    passed.append("cancel_no_commit")

    options = SimplifyOptions()
    assert options.optimization_mode == "TARGET_RATIO"
    assert options.target_ratio == 0.50 and options.max_normal_deviation_deg == 25.0
    assert options.minimum_retained_volume_ratio == 0.90
    assert not options.limit_volume_change_per_collapse
    assert not options.preserve_surface_shape
    try:
        SimplifyOptions(target_ratio=0.0)
        raise AssertionError("Expected option validation")
    except ValueError:
        pass
    try:
        SimplifyOptions(limit_volume_change_per_collapse=1)
        raise AssertionError("Expected boolean option validation")
    except ValueError:
        pass
    passed.append("frozen_options")

    print(json.dumps({"status": "passed", "tests": len(passed), "cases": passed}, indent=2))


if __name__ == "__main__":
    main()
