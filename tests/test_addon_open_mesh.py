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
import addon.ui as ui_module
from addon.bridge import mesh_arrays
from addon.preflight import open_mesh_advisory, preflight
from core.mesh_validation import boundary_loops, boundary_vertex_mask
from spike.phase0a_common import (
    flag_grid,
    open_cylinder,
    pinched_boundary,
    sphere_with_holes,
    subdivided_icosphere,
)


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


def _loop_points(verts, tris) -> list[np.ndarray]:
    verts = np.asarray(verts, dtype=np.float64)
    return [verts[list(loop)] for loop in boundary_loops(tris)]


def _loops_match(source, result, atol: float = 1e-5) -> bool:
    """Compare boundary loops by position.

    Blender stores coordinates in single precision and the optimizer compacts
    vertex indices, so neither indices nor exact doubles survive the round trip;
    the loop geometry does.
    """

    if sorted(len(loop) for loop in source) != sorted(len(loop) for loop in result):
        return False
    remaining = list(result)
    for loop in source:
        for index, candidate in enumerate(remaining):
            if len(candidate) != len(loop):
                continue
            distances = np.linalg.norm(loop - candidate[0], axis=1)
            start = int(np.argmin(distances))
            if distances[start] > atol:
                continue
            if np.allclose(np.roll(loop, -start, axis=0), candidate, rtol=0.0, atol=atol):
                remaining.pop(index)
                break
        else:
            return False
    return not remaining


def _open_settings(**overrides) -> None:
    settings = bpy.context.scene.volulithe_settings
    settings.mesh_type = "OPEN"
    settings.open_goal = "TARGET_RATIO"
    settings.target_ratio = 0.60
    settings.max_open_local_displacement_ratio = 0.01
    settings.max_open_total_volume_ratio = 0.05
    settings.preserve_surface_shape = False
    settings.max_surface_distance_ratio = 0.05
    settings.max_normal_deviation_deg = 90.0
    # Reset every carry-over so each case states exactly what it exercises.
    settings.boundary_mode = "PRESERVE"
    settings.max_boundary_distance_ratio = 0.005
    settings.temp_hole_fill = False
    settings.max_fill_loop_edges = 64
    settings.max_local_volume_drift = 0.005
    settings.max_total_volume_drift = 0.01
    for name, value in overrides.items():
        setattr(settings, name, value)


def _expect_error_cancel() -> None:
    try:
        result = set(bpy.ops.object.volulithe_optimize())
    except RuntimeError as exc:
        assert "Error:" in str(exc)
    else:
        assert result == {"CANCELLED"}, result


def main() -> None:
    passed = []
    _clear_scene()
    addon.register()
    try:
        assert ui_module.VOLULITHE_PT_main.bl_category == "VoluLithe"
        assert ui_module.VOLULITHE_PT_result.bl_category == "VoluLithe"
        assert not hasattr(ui_module, "VOLULITHE_PT_open_mesh")
        settings = bpy.context.scene.volulithe_settings
        assert settings.open_mesh_enabled is False
        assert settings.mesh_type == "CLOSED"
        assert settings.open_goal == "TARGET_RATIO"
        assert settings.boundary_mode == "PRESERVE"
        assert np.isclose(settings.max_open_local_displacement_ratio, 0.005)
        assert np.isclose(settings.max_open_total_volume_ratio, 0.005)
        assert settings.max_fill_loop_edges == 64
        assert settings.temp_hole_fill is False
        options = settings.to_options()
        assert options.open_mesh_enabled is False
        assert options.max_fill_loop_edges == 64
        passed.append("open_mode_registers_with_conservative_defaults")

        flag_verts, flag_tris = flag_grid(10, 8)
        flag = _object("open_flag", flag_verts, flag_tris)
        _activate(flag)
        settings.open_mesh_enabled = False
        issue = preflight(bpy.context, flag)
        assert issue is not None and issue.code == "open_mesh_unsupported"
        assert "Select Open Mesh" in issue.action
        _expect_error_cancel()
        assert preflight(bpy.context, flag, open_mesh=True) is None
        passed.append("boundary_input_is_gated_by_the_open_mesh_toggle")

        pinch_verts, pinch_tris = pinched_boundary()
        pinch = _object("open_pinch", pinch_verts, pinch_tris)
        _activate(pinch)
        issue = preflight(bpy.context, pinch, open_mesh=True)
        assert issue is not None and issue.code == "boundary_non_manifold", issue
        _open_settings()
        _expect_error_cancel()
        assert len(pinch.data.polygons) == 2
        passed.append("pinched_boundary_is_refused_without_touching_the_mesh")

        _activate(flag)
        _open_settings(target_ratio=0.60)
        before_pointer = int(flag.data.as_pointer())
        assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
        result_verts, result_tris = mesh_arrays(flag.data)
        report = bpy.context.scene.volulithe_report
        assert report.has_report and report.open_mesh_enabled
        assert report.boundary_mode == "PRESERVE"
        assert report.open_goal == "TARGET_RATIO"
        assert report.final_triangles < len(flag_tris)
        assert report.committed_removals > 0
        assert report.boundary_vertex_count == report.boundary_locked_count
        assert report.boundary_vertex_count == int(
            boundary_vertex_mask(flag_tris, len(flag_verts)).sum()
        )
        assert report.boundary_removed_count == 0
        assert report.open_max_local_displacement_ratio <= (
            report.max_open_local_displacement_ratio + 1e-12
        )
        assert report.open_total_displacement_ratio <= (
            report.max_open_total_volume_ratio + 1e-12
        )
        assert _loops_match(
            _loop_points(flag_verts, flag_tris),
            _loop_points(result_verts, result_tris),
        )
        assert int(flag.data.as_pointer()) != before_pointer
        passed.append("flag_sheet_optimizes_with_its_boundary_frozen")

        # Background Blender has no undo stack, so the single-transaction
        # contract is checked the way the closed suite checks it: the source
        # data-block is replaced once and its contents were never mutated in
        # place.  Undo itself stays part of the foreground manual acceptance.
        source_mesh = next(
            mesh for mesh in bpy.data.meshes if int(mesh.as_pointer()) == before_pointer
        )
        source_verts, source_tris = mesh_arrays(source_mesh)
        assert len(source_tris) == len(flag_tris)
        assert np.allclose(source_verts, flag_verts, atol=1e-5)
        assert len(result_tris) < len(flag_tris)
        passed.append("open_mode_commit_leaves_the_source_data_block_intact")

        cylinder_verts, cylinder_tris = open_cylinder(12, 4)
        cylinder = _object("open_cylinder", cylinder_verts, cylinder_tris)
        _activate(cylinder)
        _open_settings(target_ratio=0.70)
        assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
        cylinder_result = mesh_arrays(cylinder.data)
        assert _loops_match(
            _loop_points(cylinder_verts, cylinder_tris),
            _loop_points(*cylinder_result),
        )
        assert bpy.context.scene.volulithe_report.boundary_removed_count == 0
        passed.append("uncapped_cylinder_keeps_both_loops_through_the_operator")

        hole_verts, hole_tris = sphere_with_holes(2, 3)
        holed = _object("open_holed_sphere", hole_verts, hole_tris)
        _activate(holed)
        _open_settings(target_ratio=0.70)
        assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
        assert _loops_match(
            _loop_points(hole_verts, hole_tris),
            _loop_points(*mesh_arrays(holed.data)),
        )
        passed.append("punched_sphere_optimizes_through_the_operator")

        sphere_verts, sphere_tris = subdivided_icosphere(2)
        assert open_mesh_advisory(sphere_verts, sphere_tris) is not None
        assert open_mesh_advisory(flag_verts, flag_tris) is None
        closed_in_open = _object("open_mode_closed_input", sphere_verts, sphere_tris)
        _activate(closed_in_open)
        _open_settings(target_ratio=0.70)
        assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
        advisory_report = bpy.context.scene.volulithe_report
        assert advisory_report.boundary_vertex_count == 0
        assert advisory_report.final_triangles < len(sphere_tris)
        passed.append("closed_input_only_advises_and_still_runs_mode_a")

        # Mode B: cap, run the closed pipeline, strip, and report the caps.
        fill_verts, fill_tris = sphere_with_holes(2, 2)
        filled = _object("open_fill_sphere", fill_verts, fill_tris)
        _activate(filled)
        _open_settings(
            target_ratio=0.70,
            temp_hole_fill=True,
            max_fill_loop_edges=64,
            max_local_volume_drift=0.05,
            max_total_volume_drift=0.10,
        )
        assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
        fill_report = bpy.context.scene.volulithe_report
        assert fill_report.open_mesh_enabled
        assert fill_report.filled_loop_count == 2
        assert fill_report.virtual_triangle_count == 6
        assert fill_report.skipped_loop_count == 0
        assert fill_report.initial_triangles == len(fill_tris)
        assert fill_report.final_triangles < len(fill_tris)
        assert _loops_match(
            _loop_points(fill_verts, fill_tris),
            _loop_points(*mesh_arrays(filled.data)),
        )
        passed.append("temporary_hole_fill_runs_the_closed_pipeline_and_strips_it")

        # T6: a sheet cannot be capped meaningfully, so Mode A finishes the job.
        sheet = _object("open_fill_sheet", flag_verts, flag_tris)
        _activate(sheet)
        _open_settings(target_ratio=0.60, temp_hole_fill=True)
        assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
        sheet_report = bpy.context.scene.volulithe_report
        assert sheet_report.filled_loop_count == 0
        assert sheet_report.virtual_triangle_count == 0
        assert sheet_report.boundary_locked_count > 0
        assert sheet_report.final_triangles < len(flag_tris)
        assert _loops_match(
            _loop_points(flag_verts, flag_tris),
            _loop_points(*mesh_arrays(sheet.data)),
        )
        passed.append("sheet_input_falls_back_from_mode_b_to_mode_a")

        # A loop longer than the budget is reported, not silently half-filled.
        wide_verts, wide_tris = open_cylinder(20, 3)
        wide = _object("open_fill_wide", wide_verts, wide_tris)
        _activate(wide)
        _open_settings(target_ratio=0.70, temp_hole_fill=True, max_fill_loop_edges=8)
        assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
        wide_report = bpy.context.scene.volulithe_report
        assert wide_report.filled_loop_count == 0
        assert wide_report.skipped_loop_count == 2
        assert _loops_match(
            _loop_points(wide_verts, wide_tris),
            _loop_points(*mesh_arrays(wide.data)),
        )
        passed.append("oversized_fill_loops_fall_back_and_are_counted")

        # v2: SIMPLIFY lets the boundary loop shorten while staying a loop.
        curve_verts, curve_tris = open_cylinder(12, 5)
        curved = _object("open_boundary_simplify", curve_verts, curve_tris)
        _activate(curved)
        _open_settings(
            target_ratio=0.45,
            boundary_mode="SIMPLIFY",
            max_boundary_distance_ratio=0.05,
            max_open_local_displacement_ratio=0.02,
            max_open_total_volume_ratio=0.2,
            max_surface_distance_ratio=0.05,
            max_normal_deviation_deg=60.0,
        )
        assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
        curve_report = bpy.context.scene.volulithe_report
        assert curve_report.boundary_mode == "SIMPLIFY"
        assert curve_report.boundary_locked_count == 0
        assert curve_report.boundary_removed_count > 0
        curve_result = mesh_arrays(curved.data)
        result_loops = boundary_loops(curve_result[1])
        assert len(result_loops) == 2
        assert all(len(loop) < 12 for loop in result_loops)
        # No boundary point was invented: every surviving one is an original.
        original_points = {
            tuple(np.round(curve_verts[vertex], 5))
            for loop in boundary_loops(curve_tris)
            for vertex in loop
        }
        result_points = {
            tuple(np.round(curve_result[0][vertex], 5))
            for loop in result_loops
            for vertex in loop
        }
        assert result_points <= original_points
        passed.append("boundary_simplify_shortens_loops_through_the_operator")

        # R1 through the add-on: the closed path is untouched while the toggle
        # is off, whatever the open properties are set to.
        settings = bpy.context.scene.volulithe_settings
        settings.mesh_type = "CLOSED"
        settings.max_open_local_displacement_ratio = 1.0
        settings.max_open_total_volume_ratio = 1.0
        settings.temp_hole_fill = True
        settings.optimization_mode = "TARGET_RATIO"
        settings.target_ratio = 0.80
        settings.max_total_volume_drift = 1.0
        settings.max_local_volume_drift = 1.0
        settings.max_surface_distance_ratio = 1.0
        settings.max_normal_deviation_deg = 180.0
        baseline = _object("closed_regression", sphere_verts, sphere_tris)
        _activate(baseline)
        assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
        closed_report = bpy.context.scene.volulithe_report
        assert closed_report.open_mesh_enabled is False
        assert closed_report.boundary_vertex_count == 0
        assert closed_report.open_total_displacement_ratio == 0.0
        assert closed_report.stop_reason in ("target_reached", "no_progress")
        passed.append("closed_path_is_unaffected_by_the_open_properties")
    finally:
        addon.unregister()

    print(json.dumps({"status": "passed", "tests": len(passed), "cases": passed}, indent=2))


if __name__ == "__main__":
    main()
