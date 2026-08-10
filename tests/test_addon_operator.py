from __future__ import annotations

import json
import sys
from pathlib import Path

import bpy
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import addon
import addon.operator as operator_module
from addon.bridge import mesh_arrays
from spike.phase0a_common import icosahedron, open_plane


def _clear_scene() -> None:
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)


def _object(name: str, verts, tris):
    mesh = bpy.data.meshes.new(f"{name}_mesh")
    mesh.from_pydata(np.asarray(verts).tolist(), [], np.asarray(tris).tolist())
    mesh.update(calc_edges=True)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _activate(obj) -> None:
    for candidate in bpy.context.selected_objects:
        candidate.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.context.view_layer.update()


def _fingerprint(obj) -> tuple[int, bytes, bytes]:
    verts, tris = mesh_arrays(obj.data)
    return int(obj.data.as_pointer()), verts.tobytes(), tris.tobytes()


def _permissive_settings() -> None:
    settings = bpy.context.scene.low_poly_settings
    settings.optimization_mode = "TARGET_RATIO"
    settings.limit_volume_change_per_collapse = False
    settings.preserve_surface_shape = False
    settings.target_ratio = 0.90
    settings.max_total_volume_drift = 1.0
    settings.max_local_volume_drift = 1.0
    settings.max_surface_distance_ratio = 1.0
    settings.max_normal_deviation_deg = 180.0


def _expect_error_cancel(**properties) -> None:
    try:
        result = set(bpy.ops.object.low_poly_optimize(**properties))
    except RuntimeError as exc:
        assert "Error:" in str(exc)
    else:
        assert result == {"CANCELLED"}


def main() -> None:
    passed = []
    addon.register()
    try:
        assert hasattr(bpy.types.Scene, "low_poly_settings")
        assert hasattr(bpy.types.Scene, "low_poly_report")
        assert "UNDO" in operator_module.LOWPOLY_OT_optimize.bl_options
        defaults = bpy.context.scene.low_poly_settings
        assert defaults.optimization_mode == "TARGET_RATIO"
        assert defaults.target_ratio == 0.50
        assert np.isclose(defaults.minimum_retained_volume_ratio, 0.90)
        assert not defaults.limit_volume_change_per_collapse
        assert not defaults.preserve_surface_shape
        assert np.isclose(defaults.max_local_volume_drift, 0.005)
        assert np.isclose(defaults.max_total_volume_drift, 0.01)
        passed.append("register_defaults_panel")

        bpy.ops.wm.obj_import(filepath=str(ROOT / "closed_cube_108_triangles.obj"))
        volume_cube = bpy.context.active_object
        _activate(volume_cube)
        settings = bpy.context.scene.low_poly_settings
        settings.optimization_mode = "VOLUME_LIMIT"
        settings.max_local_volume_drift = 1.0
        settings.max_total_volume_drift = 1.0
        settings.preserve_surface_shape = False
        settings.max_surface_distance_ratio = 0.01
        settings.max_normal_deviation_deg = 25.0
        original_reference_type = operator_module.BlenderBVHReference

        class ForbiddenFastPathReference:
            @classmethod
            def from_mesh(cls, _verts, _tris):
                raise AssertionError("Fast / Planar must not build a BVH reference")

        operator_module.BlenderBVHReference = ForbiddenFastPathReference
        try:
            assert set(bpy.ops.object.low_poly_optimize()) == {"FINISHED"}
        finally:
            operator_module.BlenderBVHReference = original_reference_type
        report = bpy.context.scene.low_poly_report
        assert report.optimization_mode == "VOLUME_LIMIT"
        assert report.final_triangles < 108
        assert report.accepted_priority_collapses > 0
        assert report.accepted_collapses == (
            report.accepted_priority_collapses + report.accepted_total_collapses
        )
        assert report.independent_region_pass_complete
        assert report.max_local_volume_drift == 1.0
        assert report.max_total_volume_drift == 1.0
        assert not report.preserve_surface_shape
        passed.append("volume_limit_two_stage_path_runs_without_bvh")

        verts, tris = icosahedron()
        protected = _object("operator_shape_protected", verts, tris)
        _activate(protected)
        settings = bpy.context.scene.low_poly_settings
        settings.optimization_mode = "VOLUME_LIMIT"
        settings.max_local_volume_drift = 1.0
        settings.max_total_volume_drift = 1.0
        settings.preserve_surface_shape = True
        settings.max_surface_distance_ratio = 1.0
        settings.max_normal_deviation_deg = 180.0
        bvh_builds = 0

        class RecordingShapeReference:
            @classmethod
            def from_mesh(cls, shape_verts, shape_tris):
                nonlocal bvh_builds
                bvh_builds += 1
                return original_reference_type.from_mesh(shape_verts, shape_tris)

        operator_module.BlenderBVHReference = RecordingShapeReference
        try:
            assert set(bpy.ops.object.low_poly_optimize()) == {"FINISHED"}
        finally:
            operator_module.BlenderBVHReference = original_reference_type
        report = bpy.context.scene.low_poly_report
        assert bvh_builds == 1
        assert report.preserve_surface_shape
        assert report.max_local_volume_drift == 1.0
        assert report.max_total_volume_drift == 1.0
        assert report.max_surface_distance_ratio == 1.0
        assert report.max_normal_deviation_deg == 180.0
        passed.append("volume_shape_protection_builds_bvh_and_reports_limits")

        rejected_shape = _object("operator_shape_rejected", verts, tris)
        _activate(rejected_shape)
        settings = bpy.context.scene.low_poly_settings
        settings.optimization_mode = "VOLUME_LIMIT"
        settings.max_local_volume_drift = 1.0
        settings.max_total_volume_drift = 1.0
        settings.preserve_surface_shape = True
        settings.max_surface_distance_ratio = 0.0
        settings.max_normal_deviation_deg = 180.0
        rejected_shape_before = _fingerprint(rejected_shape)
        assert set(bpy.ops.object.low_poly_optimize()) == {"FINISHED"}
        report = bpy.context.scene.low_poly_report
        rejected_shape_after = _fingerprint(rejected_shape)
        assert report.stop_reason == "shape_budget_exhausted"
        assert report.accepted_collapses == 0
        assert json.loads(report.rejected_by_reason_json).get("surface_distance", 0) > 0
        assert rejected_shape_after[1:] == rejected_shape_before[1:]
        passed.append("shape_rejection_preserves_mesh_geometry")

        active = _object("operator_success", verts, tris)
        sibling = bpy.data.objects.new("operator_success_sibling", active.data)
        bpy.context.scene.collection.objects.link(sibling)
        _activate(active)
        _permissive_settings()
        active_before = _fingerprint(active)
        sibling_before = _fingerprint(sibling)
        assert set(bpy.ops.object.low_poly_optimize()) == {"FINISHED"}
        report = bpy.context.scene.low_poly_report
        assert report.has_report and report.stop_reason == "target_reached"
        assert report.initial_triangles == 20 and report.final_triangles == 18
        assert _fingerprint(active)[0] != active_before[0]
        assert _fingerprint(sibling) == sibling_before
        assert active.data is not sibling.data
        passed.append("success_single_commit_shared_split")

        strict = _object("operator_quality_stop", verts, tris)
        _activate(strict)
        settings = bpy.context.scene.low_poly_settings
        settings.optimization_mode = "TARGET_RATIO"
        settings.target_ratio = 0.50
        settings.max_total_volume_drift = 0.01
        settings.max_local_volume_drift = 0.005
        settings.max_surface_distance_ratio = 0.01
        settings.max_normal_deviation_deg = 25.0
        assert set(bpy.ops.object.low_poly_optimize()) == {"FINISHED"}
        report = bpy.context.scene.low_poly_report
        assert report.has_report and report.stop_reason == "quality_budget_exhausted"
        assert report.achieved_ratio > settings.target_ratio
        passed.append("quality_stop_finishes_with_report")

        plane_verts, plane_tris = open_plane()
        unsupported = _object("operator_unsupported", plane_verts, plane_tris)
        _activate(unsupported)
        unsupported_before = _fingerprint(unsupported)
        _expect_error_cancel()
        assert _fingerprint(unsupported) == unsupported_before
        assert not bpy.context.scene.low_poly_report.has_report
        passed.append("preflight_no_commit")

        imported_builtin = _object("operator_builtin_attribute", verts, tris)
        imported_builtin.data.attributes.new("material_index", "INT", "FACE")
        _activate(imported_builtin)
        _permissive_settings()
        assert set(bpy.ops.object.low_poly_optimize()) == {"FINISHED"}
        passed.append("builtin_material_index_allowed")

        custom_attribute = _object("operator_custom_attribute", verts, tris)
        custom_attribute.data.attributes.new("custom_weight", "FLOAT", "POINT")
        _activate(custom_attribute)
        custom_attribute_before = _fingerprint(custom_attribute)
        _expect_error_cancel()
        assert _fingerprint(custom_attribute) == custom_attribute_before
        passed.append("custom_attribute_rejected")

        cancelled = _object("operator_cancelled", verts, tris)
        _activate(cancelled)
        _permissive_settings()
        cancelled_before = _fingerprint(cancelled)
        assert set(bpy.ops.object.low_poly_optimize(cancel_requested=True)) == {"CANCELLED"}
        assert _fingerprint(cancelled) == cancelled_before
        passed.append("cancel_no_commit")

        failing = _object("operator_exception", verts, tris)
        _activate(failing)
        failing_before = _fingerprint(failing)
        original_simplify = operator_module.simplify

        def raise_failure(*_args, **_kwargs):
            raise RuntimeError("forced_operator_failure")

        operator_module.simplify = raise_failure
        try:
            _expect_error_cancel()
        finally:
            operator_module.simplify = original_simplify
        assert _fingerprint(failing) == failing_before
        passed.append("exception_no_commit")
    finally:
        addon.unregister()
        _clear_scene()

    assert not hasattr(bpy.types.Scene, "low_poly_settings")
    assert not hasattr(bpy.types.Scene, "low_poly_report")

    print(json.dumps({"status": "passed", "tests": len(passed), "cases": passed}, indent=2))


if __name__ == "__main__":
    main()
