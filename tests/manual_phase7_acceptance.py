"""Foreground Blender acceptance for the Phase 7 UI hierarchy.

This harness is intentionally limited to fixtures whose initial and working
meshes stay at or below 10,000 triangles.  It runs in a visible Blender window,
captures the required UI states, and verifies one real Undo call.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import traceback
from pathlib import Path
from types import SimpleNamespace

import bpy
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from spike.phase0a_common import flag_grid, icosahedron, sphere_with_holes, subdivided_cube


MAX_TRIANGLES = 10_000


def _after_double_dash() -> list[str]:
    return sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _clear_scene() -> None:
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)


def _object(name: str, verts, tris):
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


def _fingerprint(obj) -> dict:
    from addon.bridge import mesh_arrays

    verts, tris = mesh_arrays(obj.data)
    digest = hashlib.sha256(
        verts.astype("<f8").tobytes() + tris.astype("<i4").tobytes()
    ).hexdigest()
    return {
        "geometry_sha256": digest,
        "triangles": len(tris),
    }


def _closed_settings(primitive: str) -> None:
    settings = bpy.context.scene.volulithe_settings
    settings.mesh_type = "CLOSED"
    settings.optimization_mode = "VOLUME_LIMIT"
    settings.simplify_primitive = primitive
    settings.preserve_surface_shape = True
    settings.max_local_volume_drift = 0.005
    settings.max_total_volume_drift = 0.05
    settings.max_surface_distance_ratio = 0.02
    settings.max_normal_deviation_deg = 45.0
    settings.show_advanced = False


def _open_settings(*, temp_hole_fill: bool = False) -> None:
    settings = bpy.context.scene.volulithe_settings
    settings.mesh_type = "OPEN"
    settings.open_goal = "TARGET_RATIO"
    settings.target_ratio = 0.60 if not temp_hole_fill else 0.70
    settings.max_open_local_displacement_ratio = 0.01
    settings.max_open_total_volume_ratio = 0.05
    settings.boundary_mode = "PRESERVE"
    settings.preserve_surface_shape = False
    settings.max_surface_distance_ratio = 0.05
    settings.max_normal_deviation_deg = 90.0
    settings.temp_hole_fill = temp_hole_fill
    settings.max_fill_loop_edges = 64
    settings.max_local_volume_drift = 0.05 if temp_hole_fill else 0.005
    settings.max_total_volume_drift = 0.10 if temp_hole_fill else 0.01
    settings.show_open_advanced = temp_hole_fill


class LabelRecorder:
    def __init__(self):
        self.labels = []
        self.enabled = True

    def label(self, *, text="", **_kwargs):
        self.labels.append(text)
        return self

    def prop(self, *_args, **_kwargs):
        return self

    def operator(self, *_args, **_kwargs):
        return self

    def separator(self):
        return self

    def row(self, **_kwargs):
        return self

    def column(self, **_kwargs):
        return self

    def box(self):
        return self


def _invoke_undo() -> None:
    window = bpy.context.window_manager.windows[0]
    for area in window.screen.areas:
        regions = [region for region in area.regions if region.type == "WINDOW"] or [None]
        for region in regions:
            override = {"window": window, "screen": window.screen, "area": area}
            if region is not None:
                override["region"] = region
            with bpy.context.temp_override(**override):
                if bpy.ops.ed.undo.poll():
                    assert set(bpy.ops.ed.undo()) == {"FINISHED"}
                    return
    raise RuntimeError("No foreground editor context accepted Undo")


def _capture(window, region, path: Path, *, scroll_down: int = 0) -> None:
    area = next(
        area
        for area in window.screen.areas
        if any(candidate.as_pointer() == region.as_pointer() for candidate in area.regions)
    )
    override = {
        "window": window,
        "screen": window.screen,
        "area": area,
        "region": region,
    }
    with bpy.context.temp_override(**override):
        for _ in range(30):
            bpy.ops.view2d.scroll_up(deltay=40)
        for _ in range(scroll_down):
            bpy.ops.view2d.scroll_down(deltay=40)
    bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=5)
    path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.screen.screenshot(filepath=str(path), check_existing=False)


def _dismiss_splash() -> None:
    """Queue ESC before the acceptance callback so Blender can process it."""

    window = max(
        bpy.context.window_manager.windows,
        key=lambda candidate: sum(
            area.width * area.height for area in candidate.screen.areas
        ),
    )
    window.event_simulate(type="ESC", value="PRESS")
    window.event_simulate(type="ESC", value="RELEASE")


def _run(args) -> None:
    output = Path(args.output).resolve()
    evidence_dir = Path(args.evidence_dir).resolve()
    readme_screenshot = (
        Path(args.readme_screenshot).resolve() if args.readme_screenshot else None
    )
    addon = None
    registered = False
    try:
        if args.installed:
            import volulithe as addon
        else:
            import addon

        # Enabled installed add-ons are already registered.  Re-register only in
        # this disposable foreground process so their real panels appear in the
        # factory-active Item category for deterministic screenshots.
        if hasattr(bpy.types.Scene, "volulithe_settings"):
            addon.unregister()
        from addon.ui import VOLULITHE_PT_main, VOLULITHE_PT_result

        VOLULITHE_PT_main.bl_category = "Item"
        VOLULITHE_PT_result.bl_category = "Item"
        addon.register()
        registered = True

        assert [cls.__name__ for cls in addon.CLASSES][-2:] == [
            "VOLULITHE_PT_main",
            "VOLULITHE_PT_result",
        ]
        assert not hasattr(sys.modules["addon.ui"], "VOLULITHE_PT_open_mesh")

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

        results = {"runtime": "foreground_blender_5_0_1", "run_name": args.run_name}
        max_working_triangles = 0

        _clear_scene()
        cube_verts, cube_tris = subdivided_cube(4)
        assert len(cube_tris) == 192
        max_working_triangles = max(max_working_triangles, len(cube_tris))
        for primitive in ("REMOVAL", "FUSE", "BOTH"):
            _clear_scene()
            _object(f"phase7_closed_{primitive.lower()}", cube_verts, cube_tris)
            _closed_settings(primitive)
            assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
            report = bpy.context.scene.volulithe_report
            assert report.simplify_primitive == primitive
            assert report.initial_triangles == 192
            assert report.final_triangles <= 192
            results[f"closed_{primitive.lower()}"] = {
                "initial_triangles": report.initial_triangles,
                "final_triangles": report.final_triangles,
                "accepted_removals": report.accepted_removals,
                "accepted_fuses": report.accepted_fuses,
            }

        assert results["closed_removal"]["final_triangles"] == 68
        assert results["closed_fuse"]["final_triangles"] == 12
        assert results["closed_both"]["final_triangles"] == 12

        # Closed default: stable empty result panel and equal-level mode tabs.
        _clear_scene()
        _object("phase7_closed_default", cube_verts, cube_tris)
        settings = bpy.context.scene.volulithe_settings
        settings.mesh_type = "CLOSED"
        settings.optimization_mode = "TARGET_RATIO"
        settings.simplify_primitive = "REMOVAL"
        settings.show_advanced = False
        bpy.context.scene.volulithe_report.clear()
        closed_default = evidence_dir / f"{args.run_name}-closed-default.png"
        _capture(window, region, closed_default)
        if readme_screenshot is not None:
            _capture(window, region, readme_screenshot)

        # Closed Automatic + actual result.
        _clear_scene()
        _object("phase7_closed_automatic_capture", cube_verts, cube_tris)
        _closed_settings("BOTH")
        assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
        closed_automatic = evidence_dir / f"{args.run_name}-closed-automatic-result.png"
        _capture(window, region, closed_automatic, scroll_down=8)

        # Open removal-only on a sheet.
        _clear_scene()
        flag_verts, flag_tris = flag_grid(10, 8)
        assert len(flag_tris) == 160
        max_working_triangles = max(max_working_triangles, len(flag_tris))
        _object("phase7_open_flag", flag_verts, flag_tris)
        _open_settings()
        settings.simplify_primitive = "FUSE"  # hidden Closed choice must survive.
        assert settings.to_options().simplify_primitive == "REMOVAL"
        assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
        open_report = bpy.context.scene.volulithe_report
        assert open_report.open_mesh_enabled
        assert open_report.simplify_primitive == "REMOVAL"
        assert open_report.final_triangles < len(flag_tris)
        assert not any(
            "vertex removal only" in warning
            for warning in json.loads(open_report.warnings_json)
        )
        results["open_removal"] = {
            "initial_triangles": open_report.initial_triangles,
            "final_triangles": open_report.final_triangles,
            "boundary_locked_count": open_report.boundary_locked_count,
        }
        open_remove = evidence_dir / f"{args.run_name}-open-remove-only.png"
        _capture(window, region, open_remove)

        # Temporary Hole Fill: capped working mesh remains far below the cap.
        _clear_scene()
        hole_verts, hole_tris = sphere_with_holes(2, 2)
        from core.mesh_validation import boundary_loops

        virtual_triangles = sum(len(loop) for loop in boundary_loops(hole_tris))
        assert len(hole_tris) + virtual_triangles <= MAX_TRIANGLES
        max_working_triangles = max(
            max_working_triangles, len(hole_tris) + virtual_triangles
        )
        _object("phase7_open_hole_fill", hole_verts, hole_tris)
        _open_settings(temp_hole_fill=True)
        assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
        fill_report = bpy.context.scene.volulithe_report
        assert fill_report.open_mesh_enabled
        assert fill_report.simplify_primitive == "REMOVAL"
        assert fill_report.filled_loop_count == 2
        assert fill_report.virtual_triangle_count == virtual_triangles
        results["temporary_hole_fill"] = {
            "initial_triangles": fill_report.initial_triangles,
            "final_triangles": fill_report.final_triangles,
            "filled_loop_count": fill_report.filled_loop_count,
            "virtual_triangle_count": fill_report.virtual_triangle_count,
            "working_triangle_count": len(hole_tris) + virtual_triangles,
        }
        open_fill = evidence_dir / f"{args.run_name}-open-hole-fill-result.png"
        _capture(window, region, open_fill, scroll_down=14)

        # The report is a snapshot; switching the selected tab cannot reinterpret it.
        settings.mesh_type = "CLOSED"
        labels = LabelRecorder()
        VOLULITHE_PT_result.draw(SimpleNamespace(layout=labels), bpy.context)
        assert "Open Mesh • Remove Vertex" in labels.labels
        results["tab_switch_identity_preserved"] = True

        # One foreground Undo restores both geometry and a shared data link.
        _clear_scene()
        undo_verts, undo_tris = icosahedron()
        assert len(undo_tris) == 20
        active = _object("phase7_undo_active", undo_verts, undo_tris)
        sibling = bpy.data.objects.new("phase7_undo_sibling", active.data)
        bpy.context.scene.collection.objects.link(sibling)
        active_before = _fingerprint(active)
        sibling_before = _fingerprint(sibling)
        settings.mesh_type = "CLOSED"
        settings.optimization_mode = "TARGET_RATIO"
        settings.target_ratio = 0.90
        settings.simplify_primitive = "REMOVAL"
        settings.max_total_volume_drift = 1.0
        settings.max_local_volume_drift = 1.0
        settings.max_surface_distance_ratio = 1.0
        settings.max_normal_deviation_deg = 180.0
        bpy.ops.ed.undo_push(message="Phase 7 foreground acceptance baseline")
        bpy.context.view_layer.update()
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=3)
        assert bpy.context.view_layer.objects.active is active
        assert bpy.context.active_object is active

        # Invoke the real operator from Blender's UI event system so its UNDO
        # option creates the same stack entry as a physical button click.
        keyconfig = bpy.context.window_manager.keyconfigs.addon
        keymap = keyconfig.keymaps.get("Window")
        if keymap is None:
            keymap = keyconfig.keymaps.new(name="Window", space_type="EMPTY")
        keymap_item = keymap.keymap_items.new(
            "object.volulithe_optimize",
            type="F8",
            value="PRESS",
            ctrl=True,
            shift=True,
            alt=True,
        )
        attempts = {"count": 0}
        window.event_simulate(
            type="F8",
            value="PRESS",
            ctrl=True,
            shift=True,
            alt=True,
        )
        window.event_simulate(
            type="F8",
            value="RELEASE",
            ctrl=True,
            shift=True,
            alt=True,
        )

        def finish_undo():
            try:
                attempts["count"] += 1
                committed_active = bpy.data.objects.get("phase7_undo_active")
                if (
                    committed_active is not None
                    and _fingerprint(committed_active)["triangles"] == 20
                    and attempts["count"] < 50
                ):
                    return 0.1
                committed_sibling = bpy.data.objects["phase7_undo_sibling"]
                assert _fingerprint(committed_active)["triangles"] == 18
                assert committed_active.data is not committed_sibling.data
                assert _fingerprint(committed_sibling) == sibling_before

                _invoke_undo()
                restored_active = bpy.data.objects["phase7_undo_active"]
                restored_sibling = bpy.data.objects["phase7_undo_sibling"]
                assert _fingerprint(restored_active) == active_before
                assert _fingerprint(restored_sibling) == sibling_before
                assert restored_active.data is restored_sibling.data
                results["single_undo"] = {
                    "undo_calls": 1,
                    "geometry_restored": True,
                    "shared_data_link_restored": True,
                }

                assert max_working_triangles <= MAX_TRIANGLES
                results["max_initial_or_working_triangles"] = max_working_triangles
                results["screenshots"] = [
                    str(closed_default),
                    str(closed_automatic),
                    str(open_remove),
                    str(open_fill),
                ]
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
            if registered and not args.installed:
                addon.unregister()
            bpy.ops.wm.quit_blender()

        bpy.app.timers.register(finish_undo, first_interval=0.2)
    except Exception:
        payload = {"status": "failed", "traceback": traceback.format_exc()}
        _write(output, payload)
        traceback.print_exc()
        if registered and not args.installed:
            addon.unregister()
        bpy.ops.wm.quit_blender()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--evidence-dir", required=True)
    parser.add_argument("--run-name", required=True)
    parser.add_argument("--readme-screenshot")
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args(_after_double_dash())
    bpy.app.timers.register(_dismiss_splash, first_interval=0.25)
    bpy.app.timers.register(lambda: _run(args), first_interval=1.0)


if __name__ == "__main__":
    main()
