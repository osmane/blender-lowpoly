from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import bpy
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import addon
import addon.bridge as bridge_module
from addon.bridge import mesh_arrays
from addon.operator import VOLULITHE_OT_optimize
from addon.preflight import preflight
from addon.transaction import OptimizationTransactionSession
from addon.uv_transfer import capture_uv_layer
from core.contracts import OperationCancelled
from spike.phase0a_common import icosahedron, open_plane


def clear_scene():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)


def make_object(name, verts, tris, *, uv=True, seamed=False):
    mesh = bpy.data.meshes.new(f"{name}_mesh")
    mesh.from_pydata(np.asarray(verts).tolist(), [], np.asarray(tris).tolist())
    material = bpy.data.materials.new(f"{name}_material")
    mesh.materials.append(material)
    if uv:
        layer = mesh.uv_layers.new(name="UVMap")
        loop_uv = np.empty((len(mesh.loops), 2), dtype=np.float32)
        coordinates = np.asarray(verts, dtype=np.float64)
        for polygon in mesh.polygons:
            for loop_index, vertex_id in zip(polygon.loop_indices, polygon.vertices):
                point = coordinates[int(vertex_id)]
                if seamed:
                    offset = float(polygon.index * 4)
                    loop_uv[loop_index] = (offset + float(loop_index % 3), offset + float((loop_index + 1) % 3))
                else:
                    loop_uv[loop_index] = (point[0] * 0.125 + 0.5, point[1] * 0.125 + 0.5)
        layer.uv.foreach_set("vector", loop_uv.reshape(-1))
        layer.active = True
        layer.active_render = True
        layer.active_clone = False
    mesh.update(calc_edges=True)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def activate(obj):
    for candidate in bpy.context.selected_objects:
        candidate.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.context.view_layer.update()


def geometry_bytes(obj):
    verts, tris = mesh_arrays(obj.data)
    return verts.tobytes(), tris.tobytes()


def settings():
    state = bpy.context.scene.volulithe_settings
    state.optimization_mode = "TARGET_RATIO"
    state.target_ratio = 0.75
    state.preserve_surface_shape = False
    state.max_local_volume_drift = 1.0
    state.max_total_volume_drift = 1.0
    state.max_surface_distance_ratio = 1.0
    state.max_normal_deviation_deg = 180.0
    state.min_triangle_angle_deg = 0.001
    state.simplify_primitive = "BOTH"


def main():
    passed = []
    clear_scene()
    addon.register()
    try:
        verts, tris = icosahedron()
        textured = make_object("uv_success", verts, tris, uv=True)
        material_pointer = int(textured.data.materials[0].as_pointer())
        source = capture_uv_layer(textured.data, len(tris))
        activate(textured)
        settings()
        assert preflight(bpy.context, textured) is None
        assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
        result = capture_uv_layer(textured.data, len(textured.data.polygons))
        report = bpy.context.scene.volulithe_report
        assert result is not None and result.fingerprint == report.uv_output_fingerprint
        assert report.uv_layer_preserved and report.uv_layer_name == "UVMap"
        assert report.uv_chart_count == 1 and report.uv_seam_edge_count == 0
        assert report.uv_guard_vertex_count == 0
        assert report.uv_transfer_corner_count == len(textured.data.loops)
        assert int(textured.data.materials[0].as_pointer()) == material_pointer
        assert result.active == source.active
        assert result.active_render == source.active_render
        assert result.active_clone == source.active_clone
        passed.append("continuous_uv_operator_transfer_and_material_identity")

        repeated = make_object("uv_success_repeat", verts, tris, uv=True)
        activate(repeated)
        settings()
        assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
        repeated_uv = capture_uv_layer(repeated.data, len(repeated.data.polygons))
        assert geometry_bytes(repeated) == geometry_bytes(textured)
        assert repeated_uv.fingerprint == result.fingerprint
        passed.append("uv_geometry_and_fingerprint_are_repeatable")

        control = make_object("no_uv_control", verts, tris, uv=False)
        activate(control)
        settings()
        assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
        assert geometry_bytes(control) == geometry_bytes(textured)
        assert not bpy.context.scene.volulithe_report.uv_layer_preserved
        passed.append("continuous_uv_geometry_matches_no_uv_control")

        seamed = make_object("uv_seamed", verts, tris, uv=True, seamed=True)
        seamed_source_geometry = geometry_bytes(seamed)
        seamed_source_uv = capture_uv_layer(seamed.data, len(tris))
        activate(seamed)
        settings()
        assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
        seamed_result_uv = capture_uv_layer(seamed.data, len(seamed.data.polygons))
        seamed_report = bpy.context.scene.volulithe_report
        assert geometry_bytes(seamed) == seamed_source_geometry
        assert seamed_result_uv.fingerprint == seamed_source_uv.fingerprint
        assert seamed_report.uv_seam_edge_count > 0
        assert seamed_report.uv_guard_vertex_count == len(verts)
        passed.append("seamed_uv_guard_preserves_topology_and_exact_corners")

        cancellable = make_object("uv_transfer_cancel", verts, tris, uv=True)
        activate(cancellable)
        settings()
        options = bpy.context.scene.volulithe_settings.to_options()
        session = OptimizationTransactionSession.begin(cancellable)
        operator = SimpleNamespace(cancel_requested=False)
        report_box = {}
        steps = VOLULITHE_OT_optimize._compute_steps(
            operator,
            session.working_verts,
            session.working_tris,
            options,
            report_box,
            session.snapshot.uv_layer,
        )
        before_pointer = int(cancellable.data.as_pointer())
        while True:
            update = next(steps)
            if update.stage == "texture_transfer":
                operator.cancel_requested = True
                break
        try:
            next(steps)
        except OperationCancelled as exc:
            assert str(exc) == "cancelled_during_texture_transfer"
        else:
            raise AssertionError("texture transfer cancellation must stop before commit")
        session.discard()
        assert int(cancellable.data.as_pointer()) == before_pointer
        passed.append("cancel_during_texture_transfer_no_commit")

        guarded = make_object("uv_identity_guard", verts, tris, uv=True)
        session = OptimizationTransactionSession.begin(guarded)
        layer = guarded.data.uv_layers[0]
        values = np.empty(len(guarded.data.loops) * 2, dtype=np.float32)
        layer.uv.foreach_get("vector", values)
        values[0] += 0.125
        layer.uv.foreach_set("vector", values)
        try:
            session.commit(session.working_verts, session.working_tris, active_object=guarded)
        except OperationCancelled as exc:
            assert str(exc) == "mesh_uv_changed_before_commit"
        else:
            raise AssertionError("UV identity mutation must cancel the commit")
        session.discard()
        passed.append("precommit_uv_identity_guard")

        material_guarded = make_object("material_identity_guard", verts, tris, uv=True)
        material_session = OptimizationTransactionSession.begin(material_guarded)
        material_guarded.data.materials[0] = bpy.data.materials.new("replacement_material")
        try:
            material_session.commit(
                material_session.working_verts,
                material_session.working_tris,
                active_object=material_guarded,
            )
        except OperationCancelled as exc:
            assert str(exc) == "mesh_material_changed_before_commit"
        else:
            raise AssertionError("material identity mutation must cancel the commit")
        material_session.discard()
        passed.append("precommit_material_identity_guard")

        failing = make_object("uv_commit_failure", verts, tris, uv=True)
        activate(failing)
        settings()
        before_pointer = int(failing.data.as_pointer())
        mesh_count = len(bpy.data.meshes)
        original_apply = bridge_module.apply_uv_transfer

        def forced_failure(*_args, **_kwargs):
            raise RuntimeError("forced_uv_write_failure")

        bridge_module.apply_uv_transfer = forced_failure
        try:
            try:
                result_code = set(bpy.ops.object.volulithe_optimize())
            except RuntimeError:
                result_code = {"CANCELLED"}
        finally:
            bridge_module.apply_uv_transfer = original_apply
        assert result_code == {"CANCELLED"}
        assert int(failing.data.as_pointer()) == before_pointer
        assert len(bpy.data.meshes) == mesh_count
        passed.append("forced_uv_commit_failure_no_commit_no_orphan")

        open_verts, open_tris = open_plane()
        unsupported = make_object("uv_open_unsupported", open_verts, open_tris, uv=True)
        activate(unsupported)
        open_settings = bpy.context.scene.volulithe_settings
        open_settings.open_mesh_enabled = True
        open_settings.open_goal = "TARGET_RATIO"
        open_settings.boundary_mode = "PRESERVE"
        open_settings.temp_hole_fill = False
        open_settings.target_ratio = 0.75
        open_settings.max_open_local_displacement_ratio = 1.0
        open_settings.max_open_total_volume_ratio = 1.0
        open_settings.max_surface_distance_ratio = 1.0
        open_settings.max_normal_deviation_deg = 180.0
        assert preflight(
            bpy.context,
            unsupported,
            open_mesh=True,
            boundary_mode="PRESERVE",
        ) is None
        assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
        assert bpy.context.scene.volulithe_report.uv_layer_preserved
        passed.append("open_preserve_uv_is_supported")

        unsupported = make_object("uv_open_rejections", open_verts, open_tris, uv=True)
        activate(unsupported)
        issue = preflight(
            bpy.context,
            unsupported,
            open_mesh=True,
            boundary_mode="SIMPLIFY",
        )
        assert issue is not None and issue.code == "uv_boundary_simplify_unsupported"
        issue = preflight(
            bpy.context,
            unsupported,
            open_mesh=True,
            temp_hole_fill=True,
        )
        assert issue is not None and issue.code == "uv_temp_fill_unsupported"
        passed.append("unsupported_open_uv_combinations_are_actionable")

        non_finite = make_object("uv_non_finite", verts, tris, uv=True)
        non_finite_values = np.empty(len(non_finite.data.loops) * 2, dtype=np.float32)
        non_finite.data.uv_layers[0].uv.foreach_get("vector", non_finite_values)
        non_finite_values[0] = np.nan
        non_finite.data.uv_layers[0].uv.foreach_set("vector", non_finite_values)
        activate(non_finite)
        issue = preflight(bpy.context, non_finite)
        assert issue is not None and issue.code == "uv_non_finite"
        passed.append("non_finite_uv_is_actionable")
    finally:
        addon.unregister()
        clear_scene()

    print(json.dumps({"status": "passed", "tests": len(passed), "cases": passed}, indent=2))


if __name__ == "__main__":
    main()
