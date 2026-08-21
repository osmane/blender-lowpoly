"""Foreground installed-package acceptance for Phase 8 Open Fuse/Automatic."""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path

import bpy


ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
for entry in (str(ROOT), str(HERE)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from manual_phase7_acceptance import (
    MAX_TRIANGLES,
    _after_double_dash,
    _capture,
    _clear_scene,
    _dismiss_splash,
    _fingerprint,
    _invoke_undo,
    _object,
    _write,
)
from spike.phase0a_common import (
    flag_grid,
    icosahedron,
    open_cylinder,
    sphere_with_holes,
    subdivided_cube,
)


def _settings(
    primitive: str,
    *,
    boundary_mode: str = "PRESERVE",
    temp_fill: bool = False,
) -> None:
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
    settings.show_open_advanced = temp_fill


def _run(args) -> None:
    output = Path(args.output).resolve()
    evidence_dir = Path(args.evidence_dir).resolve()
    registered = False
    addon = None
    try:
        import volulithe as addon

        assert tuple(addon.bl_info["version"]) == (0, 6, 0)
        addon_path = Path(addon.__file__).resolve()
        assert addon_path.parent.name == "volulithe"
        assert "volulithe" in bpy.context.preferences.addons

        if hasattr(bpy.types.Scene, "volulithe_settings"):
            addon.unregister()
        from addon.settings import VOLULITHE_PG_settings
        from addon.ui import VOLULITHE_PT_main, VOLULITHE_PT_result

        VOLULITHE_PT_main.bl_category = "Item"
        VOLULITHE_PT_result.bl_category = "Item"
        addon.register()
        registered = True

        method_items = tuple(
            item.name
            for item in VOLULITHE_PG_settings.bl_rna.properties[
                "simplify_primitive"
            ].enum_items
        )
        assert method_items == ("Remove Vertex", "Fuse", "Automatic")
        assert [cls.__name__ for cls in addon.CLASSES][-2:] == [
            "VOLULITHE_PT_main",
            "VOLULITHE_PT_result",
        ]

        window = max(
            bpy.context.window_manager.windows,
            key=lambda candidate: sum(
                area.width * area.height for area in candidate.screen.areas
            ),
        )
        area = next(area for area in window.screen.areas if area.type == "VIEW_3D")
        area.spaces.active.show_region_toolbar = False
        area.spaces.active.show_region_ui = True
        region = next(region for region in area.regions if region.type == "UI")
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=3)

        results = {
            "status": "running",
            "runtime": "foreground_blender_5_0_1_installed_0_6_0",
            "run_name": args.run_name,
            "addon_path": str(addon_path),
            "method_items": method_items,
        }
        screenshots = []
        max_working = 0

        # 1. Closed Mesh keeps the shared three-method selector and one action.
        cube_verts, cube_tris = subdivided_cube(4)
        assert len(cube_tris) == 192
        max_working = max(max_working, len(cube_tris))
        _clear_scene()
        _object("phase8_closed_methods", cube_verts, cube_tris)
        settings = bpy.context.scene.volulithe_settings
        settings.mesh_type = "CLOSED"
        settings.optimization_mode = "TARGET_RATIO"
        settings.simplify_primitive = "BOTH"
        settings.show_advanced = False
        bpy.context.scene.volulithe_report.clear()
        path = evidence_dir / f"{args.run_name}-closed-methods.png"
        _capture(window, region, path)
        screenshots.append(str(path))

        # 2. Open PRESERVE + Fuse, with a real fuse result in Last Result.
        flag_verts, flag_tris = flag_grid(8, 6)
        assert len(flag_tris) == 96
        max_working = max(max_working, len(flag_tris))
        _clear_scene()
        _object("phase8_open_preserve_fuse", flag_verts, flag_tris)
        _settings("FUSE")
        assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
        report = bpy.context.scene.volulithe_report
        assert report.simplify_primitive == "FUSE"
        assert report.accepted_fuses > 0 and report.boundary_removed_count == 0
        results["open_preserve_fuse"] = {
            "initial_triangles": report.initial_triangles,
            "final_triangles": report.final_triangles,
            "accepted_fuses": report.accepted_fuses,
            "boundary_removed_count": report.boundary_removed_count,
        }
        path = evidence_dir / f"{args.run_name}-open-preserve-fuse-result.png"
        _capture(window, region, path, scroll_down=8)
        screenshots.append(str(path))

        # 3. Open SIMPLIFY + Fuse must shorten, but not destroy, both loops.
        cylinder_verts, cylinder_tris = open_cylinder(12, 4)
        assert len(cylinder_tris) == 96
        max_working = max(max_working, len(cylinder_tris))
        _clear_scene()
        cylinder = _object(
            "phase8_open_boundary_fuse",
            cylinder_verts,
            cylinder_tris,
        )
        _settings("FUSE", boundary_mode="SIMPLIFY")
        assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
        report = bpy.context.scene.volulithe_report
        assert report.simplify_primitive == "FUSE"
        assert report.boundary_removed_count > 0
        from addon.bridge import mesh_arrays
        from core.mesh_validation import boundary_loops

        loops = boundary_loops(mesh_arrays(cylinder.data)[1])
        assert len(loops) == 2 and all(len(loop) >= 3 for loop in loops)
        results["open_simplify_fuse"] = {
            "initial_triangles": report.initial_triangles,
            "final_triangles": report.final_triangles,
            "accepted_fuses": report.accepted_fuses,
            "boundary_removed_count": report.boundary_removed_count,
            "loop_lengths": [len(loop) for loop in loops],
        }
        path = evidence_dir / f"{args.run_name}-open-simplify-fuse-result.png"
        _capture(window, region, path, scroll_down=10)
        screenshots.append(str(path))

        # 4. Automatic reports both the requested method and real journal counts.
        _clear_scene()
        _object("phase8_open_automatic", flag_verts, flag_tris)
        _settings("BOTH", boundary_mode="SIMPLIFY")
        path = evidence_dir / f"{args.run_name}-narrow-top.png"
        _capture(window, region, path)
        screenshots.append(str(path))
        assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
        report = bpy.context.scene.volulithe_report
        assert report.simplify_primitive == "BOTH"
        assert report.accepted_fuses > 0 and report.fuse_tie_wins > 0
        assert report.accepted_removals + report.accepted_fuses == (
            report.committed_removals
        )
        results["open_automatic"] = {
            "initial_triangles": report.initial_triangles,
            "final_triangles": report.final_triangles,
            "accepted_removals": report.accepted_removals,
            "accepted_fuses": report.accepted_fuses,
            "fuse_tie_wins": report.fuse_tie_wins,
        }
        path = evidence_dir / f"{args.run_name}-open-automatic-result.png"
        _capture(window, region, path, scroll_down=10)
        screenshots.append(str(path))
        path = evidence_dir / f"{args.run_name}-narrow-result.png"
        _capture(window, region, path, scroll_down=14)
        screenshots.append(str(path))

        # 5. Temporary Hole Fill + Automatic strips the virtual fan.
        hole_verts, hole_tris = sphere_with_holes(2, 2)
        virtual_triangles = sum(len(loop) for loop in boundary_loops(hole_tris))
        working_triangles = len(hole_tris) + virtual_triangles
        assert working_triangles == 324 <= MAX_TRIANGLES
        max_working = max(max_working, working_triangles)
        _clear_scene()
        hole = _object("phase8_temp_fill_automatic", hole_verts, hole_tris)
        _settings("BOTH", temp_fill=True)
        assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
        report = bpy.context.scene.volulithe_report
        assert report.simplify_primitive == "BOTH"
        assert report.filled_loop_count == 2
        assert report.virtual_triangle_count == virtual_triangles
        assert report.accepted_fuses > 0
        stripped_verts, stripped_tris = mesh_arrays(hole.data)
        assert int(stripped_tris.max()) < len(stripped_verts)
        results["temporary_fill_automatic"] = {
            "initial_triangles": report.initial_triangles,
            "working_triangles": working_triangles,
            "final_triangles": report.final_triangles,
            "accepted_fuses": report.accepted_fuses,
            "virtual_triangle_count": report.virtual_triangle_count,
        }
        path = evidence_dir / f"{args.run_name}-temp-fill-automatic-result.png"
        _capture(window, region, path, scroll_down=14)
        screenshots.append(str(path))

        # 6. One real UI-event operator call and one Undo restore geometry/link.
        _clear_scene()
        undo_verts, undo_tris = icosahedron()
        active = _object("phase8_undo_active", undo_verts, undo_tris)
        sibling = bpy.data.objects.new("phase8_undo_sibling", active.data)
        bpy.context.scene.collection.objects.link(sibling)
        active_before = _fingerprint(active)
        sibling_before = _fingerprint(sibling)
        settings = bpy.context.scene.volulithe_settings
        settings.mesh_type = "CLOSED"
        settings.optimization_mode = "TARGET_RATIO"
        settings.target_ratio = 0.90
        settings.simplify_primitive = "REMOVAL"
        settings.max_total_volume_drift = 1.0
        settings.max_local_volume_drift = 1.0
        settings.max_surface_distance_ratio = 1.0
        settings.max_normal_deviation_deg = 180.0
        bpy.ops.ed.undo_push(message="Phase 8 foreground acceptance baseline")
        keyconfig = bpy.context.window_manager.keyconfigs.addon
        keymap = keyconfig.keymaps.get("Window") or keyconfig.keymaps.new(
            name="Window", space_type="EMPTY"
        )
        keymap_item = keymap.keymap_items.new(
            "object.volulithe_optimize",
            type="F8",
            value="PRESS",
            ctrl=True,
            shift=True,
            alt=True,
        )
        window.event_simulate(
            type="F8", value="PRESS", ctrl=True, shift=True, alt=True
        )
        window.event_simulate(
            type="F8", value="RELEASE", ctrl=True, shift=True, alt=True
        )
        attempts = {"count": 0}

        def finish():
            try:
                attempts["count"] += 1
                committed = bpy.data.objects.get("phase8_undo_active")
                if (
                    committed is not None
                    and _fingerprint(committed)["triangles"] == 20
                    and attempts["count"] < 50
                ):
                    return 0.1
                committed_sibling = bpy.data.objects["phase8_undo_sibling"]
                assert _fingerprint(committed)["triangles"] == 18
                assert committed.data is not committed_sibling.data
                assert _fingerprint(committed_sibling) == sibling_before
                _invoke_undo()
                restored = bpy.data.objects["phase8_undo_active"]
                restored_sibling = bpy.data.objects["phase8_undo_sibling"]
                assert _fingerprint(restored) == active_before
                assert _fingerprint(restored_sibling) == sibling_before
                assert restored.data is restored_sibling.data
                restored_settings = bpy.context.scene.volulithe_settings
                assert restored_settings.mesh_type == "CLOSED"
                assert restored_settings.simplify_primitive == "REMOVAL"
                results["single_undo"] = {
                    "undo_calls": 1,
                    "geometry_restored": True,
                    "shared_data_link_restored": True,
                    "ui_settings_preserved": True,
                }
                assert max_working <= MAX_TRIANGLES
                results["max_initial_or_working_triangles"] = max_working
                results["screenshots"] = screenshots
                results["status"] = "passed"
                _write(output, results)
                print(json.dumps(results, indent=2))
            except Exception:
                payload = {"status": "failed", "traceback": traceback.format_exc()}
                _write(output, payload)
                traceback.print_exc()
            try:
                keymap.keymap_items.remove(keymap_item)
            except (ReferenceError, RuntimeError):
                pass
            bpy.ops.wm.quit_blender()

        bpy.app.timers.register(finish, first_interval=0.2)
    except Exception:
        payload = {"status": "failed", "traceback": traceback.format_exc()}
        _write(output, payload)
        traceback.print_exc()
        bpy.ops.wm.quit_blender()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--evidence-dir", required=True)
    parser.add_argument("--run-name", required=True)
    args = parser.parse_args(_after_double_dash())
    bpy.app.timers.register(_dismiss_splash, first_interval=0.25)
    bpy.app.timers.register(lambda: _run(args), first_interval=1.0)


if __name__ == "__main__":
    main()
