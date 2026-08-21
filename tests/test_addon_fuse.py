"""Blender-side wiring for the Phase 5 primitive selector (handoff section 6).

Run with:

    blender --background --factory-startup --python tests/test_addon_fuse.py
"""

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
from spike.phase0a_common import flag_grid, subdivided_cube


def _clear_scene() -> None:
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)


def _object(name: str, verts, tris):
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


def _closed_settings(primitive: str) -> None:
    settings = bpy.context.scene.volulithe_settings
    settings.open_mesh_enabled = False
    settings.optimization_mode = "VOLUME_LIMIT"
    settings.simplify_primitive = primitive
    settings.max_local_volume_drift = 0.005
    settings.max_total_volume_drift = 0.05
    settings.max_surface_distance_ratio = 0.02
    settings.max_normal_deviation_deg = 45.0


def main() -> None:
    passed = []
    addon.register()
    try:
        settings = bpy.context.scene.volulithe_settings
        assert settings.simplify_primitive == "REMOVAL"
        assert not settings.preserve_surface_shape
        passed.append("primitive_defaults_to_vertex_removal")

        # Section 6.2: leaving REMOVAL arms the surface gate for the user.
        settings.simplify_primitive = "FUSE"
        assert settings.preserve_surface_shape
        settings.preserve_surface_shape = False
        settings.simplify_primitive = "BOTH"
        assert settings.preserve_surface_shape
        assert settings.to_options().simplify_primitive == "BOTH"
        settings.simplify_primitive = "REMOVAL"
        assert settings.to_options().simplify_primitive == "REMOVAL"
        passed.append("switching_primitive_arms_the_surface_gate_and_reaches_options")

        # A cube is the case removal cannot touch and fuse can.
        _clear_scene()
        cube_verts, cube_tris = subdivided_cube(4)
        _object("cube4", cube_verts, cube_tris)
        _closed_settings("REMOVAL")
        assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
        report = bpy.context.scene.volulithe_report
        removal_triangles = report.final_triangles
        assert report.simplify_primitive == "REMOVAL"
        assert report.accepted_fuses == 0
        assert report.accepted_removals == report.committed_removals

        _clear_scene()
        _object("cube4_fuse", cube_verts, cube_tris)
        _closed_settings("BOTH")
        assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
        report = bpy.context.scene.volulithe_report
        assert report.simplify_primitive == "BOTH"
        assert report.accepted_fuses > 0
        assert report.accepted_removals + report.accepted_fuses == report.committed_removals
        assert report.max_accepted_valence > 0
        assert report.final_triangles < removal_triangles, (
            report.final_triangles,
            removal_triangles,
        )
        result_verts, _result_tris = mesh_arrays(bpy.context.active_object.data)
        corners = np.asarray(
            [point for point in cube_verts if int(np.sum(np.isclose(np.abs(point), 1.0))) == 3],
            dtype=np.float64,
        )
        assert len(corners) == 8
        kept = sum(
            bool(np.any(np.all(np.isclose(result_verts, corner, atol=1e-5), axis=1)))
            for corner in corners
        )
        assert kept == 8, kept
        passed.append("both_mode_beats_removal_on_a_cube_without_losing_a_corner")

        # Phase 8: the shared Open selector reaches the real fuse engine.
        _clear_scene()
        flag_verts, flag_tris = flag_grid(8, 6)
        _object("flag", flag_verts, flag_tris)
        settings = bpy.context.scene.volulithe_settings
        settings.mesh_type = "OPEN"
        settings.open_goal = "TARGET_RATIO"
        settings.target_ratio = 0.60
        settings.simplify_primitive = "FUSE"
        settings.boundary_mode = "PRESERVE"
        assert settings.to_options().simplify_primitive == "FUSE"
        settings.max_open_local_displacement_ratio = 0.05
        settings.max_open_total_volume_ratio = 0.10
        settings.max_surface_distance_ratio = 0.05
        settings.max_normal_deviation_deg = 80.0
        assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
        report = bpy.context.scene.volulithe_report
        assert report.open_mesh_enabled
        assert report.simplify_primitive == "FUSE"
        assert report.accepted_fuses > 0
        assert report.accepted_removals == 0
        assert report.boundary_removed_count == 0
        warnings = json.loads(report.warnings_json)
        assert not any("vertex removal only" in warning for warning in warnings), warnings
        assert settings.simplify_primitive == "FUSE"
        passed.append("open_ui_reaches_fuse_without_losing_the_shared_method")
    finally:
        addon.unregister()

    print(json.dumps({"status": "passed", "tests": len(passed), "cases": passed}, indent=2))


if __name__ == "__main__":
    main()
