"""Blender operator coverage for Phase 8 Open Fuse and Automatic."""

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
from addon.bridge import mesh_arrays
from core.mesh_validation import boundary_loops, topology_preflight
from spike.phase0a_common import flag_grid, open_cylinder, sphere_with_holes


MAX_TRIANGLES = 10_000


def _clear_scene() -> None:
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)


def _object(name, verts, tris):
    print(f"FIXTURE {name}: V={len(verts)} T={len(tris)}")
    assert len(tris) <= MAX_TRIANGLES, (name, len(tris))
    mesh = bpy.data.meshes.new(f"{name}_mesh")
    mesh.from_pydata(np.asarray(verts).tolist(), [], np.asarray(tris).tolist())
    mesh.update(calc_edges=True)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    for candidate in bpy.context.selected_objects:
        candidate.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.context.view_layer.update()
    return obj


def _settings(primitive: str, *, boundary_mode="PRESERVE", temp_fill=False):
    settings = bpy.context.scene.volulithe_settings
    settings.mesh_type = "OPEN"
    settings.open_goal = "TARGET_RATIO"
    settings.target_ratio = 0.50 if boundary_mode == "SIMPLIFY" else 0.70
    settings.simplify_primitive = primitive
    settings.boundary_mode = boundary_mode
    settings.max_boundary_distance_ratio = 1.0
    settings.max_open_local_displacement_ratio = 0.10
    settings.max_open_total_volume_ratio = 0.20
    settings.max_surface_distance_ratio = 0.10
    settings.max_normal_deviation_deg = 90.0
    settings.temp_hole_fill = temp_fill
    settings.max_fill_loop_edges = 64
    settings.max_local_volume_drift = 0.05
    settings.max_total_volume_drift = 0.10
    return settings


def _run(name, mesh, primitive, *, boundary_mode="PRESERVE", temp_fill=False):
    _clear_scene()
    verts, tris = mesh
    obj = _object(name, verts, tris)
    settings = _settings(
        primitive,
        boundary_mode=boundary_mode,
        temp_fill=temp_fill,
    )
    assert settings.to_options().simplify_primitive == primitive
    assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
    return verts, tris, mesh_arrays(obj.data), bpy.context.scene.volulithe_report


def main() -> None:
    passed = []
    addon.register()
    try:
        settings = bpy.context.scene.volulithe_settings
        settings.simplify_primitive = "FUSE"
        settings.mesh_type = "OPEN"
        assert settings.to_options().simplify_primitive == "FUSE"
        settings.mesh_type = "CLOSED"
        assert settings.simplify_primitive == "FUSE"
        settings.mesh_type = "OPEN"
        settings.simplify_primitive = "BOTH"
        assert settings.to_options().simplify_primitive == "BOTH"
        passed.append("method_value_survives_closed_open_round_trips")

        verts, tris, result, report = _run(
            "phase8_open_preserve_fuse",
            flag_grid(8, 6),
            "FUSE",
        )
        assert report.simplify_primitive == "FUSE"
        assert report.accepted_fuses > 0 and report.accepted_removals == 0
        assert report.boundary_removed_count == 0
        assert report.boundary_locked_count == report.boundary_vertex_count
        assert topology_preflight(result[1], allow_boundary=True) is None
        assert len(result[1]) < len(tris)
        passed.append("preserve_fuse_reaches_the_real_open_engine")

        verts, tris, result, report = _run(
            "phase8_open_boundary_fuse",
            open_cylinder(12, 4),
            "FUSE",
            boundary_mode="SIMPLIFY",
        )
        assert report.simplify_primitive == "FUSE"
        assert report.boundary_removed_count > 0
        assert len(boundary_loops(result[1])) == 2
        assert all(len(loop) >= 3 for loop in boundary_loops(result[1]))
        assert len(tris) - len(result[1]) == (
            2 * report.accepted_fuses - report.boundary_removed_count
        )
        passed.append("simplify_fuse_reports_real_boundary_collapses")

        verts, tris, result, report = _run(
            "phase8_open_automatic",
            flag_grid(8, 6),
            "BOTH",
            boundary_mode="SIMPLIFY",
        )
        assert report.simplify_primitive == "BOTH"
        assert report.accepted_fuses > 0 and report.fuse_tie_wins > 0
        assert report.accepted_removals + report.accepted_fuses == (
            report.committed_removals
        )
        assert topology_preflight(result[1], allow_boundary=True) is None
        passed.append("automatic_reports_real_primitive_and_journal_counters")

        verts, tris, result, report = _run(
            "phase8_open_temp_fill_automatic",
            sphere_with_holes(2, 2),
            "BOTH",
            temp_fill=True,
        )
        assert report.simplify_primitive == "BOTH"
        assert report.filled_loop_count == 2
        assert report.virtual_triangle_count == 6
        assert report.accepted_fuses > 0
        assert topology_preflight(result[1], allow_boundary=True) is None
        assert int(result[1].max()) < len(result[0])
        passed.append("temporary_fill_automatic_strips_virtual_geometry")
    finally:
        addon.unregister()

    assert len(passed) == 5
    print(json.dumps({"status": "passed", "tests": len(passed), "cases": passed}, indent=2))


if __name__ == "__main__":
    main()
