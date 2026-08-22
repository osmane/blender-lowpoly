"""Automatic foreground diagnostic for Phase 10 modal one-step Undo."""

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

import addon
from addon.operator import VOLULITHE_OT_optimize
from manual_phase7_acceptance import _clear_scene, _fingerprint, _invoke_undo, _object
from manual_phase10_interactive_acceptance import _mesh_state
from spike.phase0a_common import icosahedron


STATE = {}


def _after_double_dash() -> list[str]:
    return sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []


def _write(payload: dict) -> None:
    output = STATE["output"]
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _finish(payload: dict) -> None:
    _write(payload)
    print(json.dumps(payload, indent=2, sort_keys=True))
    def quit_blender():
        bpy.ops.wm.quit_blender()
        return None

    bpy.app.timers.register(quit_blender, first_interval=0.1)


def _undo_post(*_args) -> None:
    try:
        active = bpy.data.objects.get("phase10_undo_active")
        sibling = bpy.data.objects.get("phase10_undo_sibling")
        restored = None if active is None else _fingerprint(active)
        sibling_restored = None if sibling is None else _fingerprint(sibling)
        shared = active is not None and sibling is not None and active.data == sibling.data
        active_pointer = None if active is None else int(active.data.as_pointer())
        sibling_pointer = None if sibling is None else int(sibling.data.as_pointer())
        active_state = None if active is None else _mesh_state(active)
        sibling_state = None if sibling is None else _mesh_state(sibling)
        passed = (
            restored == STATE["active_before"]
            and sibling_restored == STATE["sibling_before"]
            and shared
            and active_state == STATE["active_state_before"]
            and sibling_state == STATE["sibling_state_before"]
        )
        _finish(
            {
                "status": "passed" if passed else "failed",
                "stage": "after_one_undo",
                "active_before": STATE["active_before"],
                "active_restored": restored,
                "sibling_before": STATE["sibling_before"],
                "sibling_restored": sibling_restored,
                "shared_data_restored": shared,
                "active_pointer_before": STATE["active_pointer_before"],
                "active_pointer_restored": active_pointer,
                "sibling_pointer_before": STATE["sibling_pointer_before"],
                "sibling_pointer_restored": sibling_pointer,
                "active_exact_state_restored": active_state == STATE["active_state_before"],
                "sibling_exact_state_restored": sibling_state == STATE["sibling_state_before"],
                "job": VOLULITHE_OT_optimize._last_job_evidence,
            }
        )
    except Exception:
        _finish({"status": "failed", "stage": "undo_post", "traceback": traceback.format_exc()})
    finally:
        if _undo_post in bpy.app.handlers.undo_post:
            bpy.app.handlers.undo_post.remove(_undo_post)


def _watch_job():
    try:
        if VOLULITHE_OT_optimize._active_instance is not None:
            return 0.05
        evidence = VOLULITHE_OT_optimize._last_job_evidence
        if not evidence:
            return 0.05
        active = bpy.data.objects["phase10_undo_active"]
        sibling = bpy.data.objects["phase10_undo_sibling"]
        STATE["active_after"] = _fingerprint(active)
        STATE["shared_after"] = active.data == sibling.data
        if evidence["status"] != "FINISHED":
            _finish({"status": "failed", "stage": "job", "job": evidence})
            return None
        bpy.app.handlers.undo_post.append(_undo_post)
        _invoke_undo()
    except Exception:
        _finish({"status": "failed", "stage": "watch_job", "traceback": traceback.format_exc()})
    return None


def _start():
    try:
        addon.register()
        _clear_scene()
        asset = STATE.get("asset")
        if asset is None:
            verts, tris = icosahedron()
            active = _object("phase10_undo_active", verts, tris)
        else:
            result = set(bpy.ops.wm.obj_import(filepath=str(asset)))
            if result != {"FINISHED"}:
                raise RuntimeError(f"OBJ import failed: {sorted(result)}")
            active = bpy.context.active_object
            active.name = "phase10_undo_active"
        sibling = bpy.data.objects.new("phase10_undo_sibling", active.data)
        bpy.context.scene.collection.objects.link(sibling)
        sibling.hide_set(True)

        settings = bpy.context.scene.volulithe_settings
        settings.mesh_type = "CLOSED"
        settings.optimization_mode = "TARGET_RATIO"
        settings.target_ratio = 0.50 if asset is not None else 0.90
        settings.simplify_primitive = "REMOVAL"
        settings.preserve_surface_shape = asset is not None
        settings.max_local_volume_drift = 0.005 if asset is not None else 1.0
        settings.max_total_volume_drift = 0.01 if asset is not None else 1.0
        settings.max_surface_distance_ratio = 0.01 if asset is not None else 1.0
        settings.max_normal_deviation_deg = 25.0 if asset is not None else 180.0

        STATE["active_before"] = _fingerprint(active)
        STATE["sibling_before"] = _fingerprint(sibling)
        STATE["active_pointer_before"] = int(active.data.as_pointer())
        STATE["sibling_pointer_before"] = int(sibling.data.as_pointer())
        STATE["active_state_before"] = _mesh_state(active)
        STATE["sibling_state_before"] = _mesh_state(sibling)
        STATE["undo_baseline"] = sorted(
            set(bpy.ops.ed.undo_push(message="Phase 10 modal Undo diagnostic baseline"))
        )

        window = bpy.context.window_manager.windows[0]
        area = next(area for area in window.screen.areas if area.type == "VIEW_3D")
        region = next(region for region in area.regions if region.type == "WINDOW")
        with bpy.context.temp_override(window=window, screen=window.screen, area=area, region=region):
            result = set(bpy.ops.object.volulithe_optimize("INVOKE_DEFAULT"))
        if result != {"RUNNING_MODAL"}:
            raise RuntimeError(f"Unexpected invoke result: {sorted(result)}")
        bpy.app.timers.register(_watch_job, first_interval=0.05)
    except Exception:
        _finish({"status": "failed", "stage": "setup", "traceback": traceback.format_exc()})
    return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--asset")
    args = parser.parse_args(_after_double_dash())
    STATE["output"] = Path(args.output).resolve()
    STATE["asset"] = None if args.asset is None else Path(args.asset).resolve()
    bpy.app.timers.register(_start, first_interval=0.5)


if __name__ == "__main__":
    main()
