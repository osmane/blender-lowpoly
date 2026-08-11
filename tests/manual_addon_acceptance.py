from __future__ import annotations

import argparse
import hashlib
import json
import sys
import traceback
from pathlib import Path

import bpy
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import addon
from addon.bridge import mesh_arrays
from addon.operator import VOLULITHE_OT_optimize
from spike.phase0a_common import icosahedron


STATE = None


def _after_double_dash() -> list[str]:
    return sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []


def _write(output: Path, payload: dict) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _fingerprint(obj) -> dict:
    verts, tris = mesh_arrays(obj.data)
    digest = hashlib.sha256(verts.astype("<f8").tobytes() + tris.astype("<i4").tobytes()).hexdigest()
    return {
        "data_pointer": int(obj.data.as_pointer()),
        "geometry_sha256": digest,
        "triangles": len(tris),
    }


def _popup(title: str, lines: list[str], icon: str = "INFO") -> None:
    def draw(self, _context):
        for line in lines:
            self.layout.label(text=line)

    bpy.context.window_manager.popup_menu(draw, title=title, icon=icon)


def _pair():
    verts, tris = icosahedron()
    mesh = bpy.data.meshes.new("volulithe_manual_mesh")
    mesh.from_pydata(verts.tolist(), [], tris.tolist())
    mesh.update(calc_edges=True)
    active = bpy.data.objects.new("volulithe_manual_active", mesh)
    sibling = bpy.data.objects.new("volulithe_manual_sibling", mesh)
    bpy.context.scene.collection.objects.link(active)
    bpy.context.scene.collection.objects.link(sibling)
    active.select_set(True)
    sibling.select_set(False)
    bpy.context.view_layer.objects.active = active
    bpy.context.view_layer.update()
    return active, sibling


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
                    result = set(bpy.ops.ed.undo())
                    if result != {"FINISHED"}:
                        raise RuntimeError(f"Unexpected Undo result: {sorted(result)}")
                    return
    raise RuntimeError("No editor context accepted one-step Undo")


def _undo_post(*_args) -> None:
    global STATE
    if STATE is None or not STATE.get("commit_seen"):
        return
    try:
        active = bpy.data.objects["volulithe_manual_active"]
        sibling = bpy.data.objects["volulithe_manual_sibling"]
        assert _fingerprint(active) == STATE["active_before"]
        assert _fingerprint(sibling) == STATE["sibling_before"]
        assert active.data is sibling.data
        _write(
            STATE["output"],
            {
                "status": "passed",
                "runtime": "foreground_blender_manual_ui",
                "operator": VOLULITHE_OT_optimize.bl_idname,
                "operator_options": sorted(VOLULITHE_OT_optimize.bl_options),
                "undo_calls": 1,
                "geometry_restored": True,
                "shared_data_link_restored": True,
                "sibling_unchanged_during_commit": True,
            },
        )
        _popup(
            "VoluLithe Acceptance Passed",
            ["One UI click committed the result.", "One automatic Undo restored geometry and shared data."],
            "CHECKMARK",
        )
        bpy.app.handlers.undo_post.remove(_undo_post)
        STATE = None
    except Exception:
        _write(
            STATE["output"],
            {
                "status": "failed",
                "stage": "verify_undo",
                "traceback": traceback.format_exc(),
            },
        )
        _popup("VoluLithe Acceptance Failed", ["Undo verification failed. See the result JSON."], "ERROR")


def _watch_commit():
    if STATE is None:
        return None
    try:
        active = bpy.data.objects["volulithe_manual_active"]
        sibling = bpy.data.objects["volulithe_manual_sibling"]
        if int(active.data.as_pointer()) == STATE["active_before"]["data_pointer"]:
            return 0.2
        report = bpy.context.scene.volulithe_report
        assert report.has_report and report.stop_reason == "target_reached"
        assert report.initial_triangles == 20 and report.final_triangles == 18
        assert active.data is not sibling.data
        assert _fingerprint(sibling) == STATE["sibling_before"]
        STATE["commit_seen"] = True
        _invoke_undo()
    except Exception:
        _write(
            STATE["output"],
            {
                "status": "failed",
                "stage": "verify_commit_or_invoke_undo",
                "traceback": traceback.format_exc(),
            },
        )
        _popup("VoluLithe Acceptance Failed", ["Commit verification failed. See the result JSON."], "ERROR")
    return None


def _start(output: Path):
    global STATE
    try:
        addon.register()
        active, sibling = _pair()
        settings = bpy.context.scene.volulithe_settings
        settings.target_ratio = 0.90
        settings.max_total_volume_drift = 1.0
        settings.max_local_volume_drift = 1.0
        settings.max_surface_distance_ratio = 1.0
        settings.max_normal_deviation_deg = 180.0
        baseline = sorted(set(bpy.ops.ed.undo_push(message="VoluLithe manual acceptance baseline")))
        STATE = {
            "output": output,
            "active_before": _fingerprint(active),
            "sibling_before": _fingerprint(sibling),
            "commit_seen": False,
        }
        bpy.app.handlers.undo_post.append(_undo_post)
        _write(
            output,
            {
                "status": "ready_for_manual_ui",
                "undo_baseline": baseline,
                "steps": ["Click the Optimize and Verify button once", "Wait for the pass/fail popup"],
            },
        )

        def draw(self, _context):
            self.layout.label(text="This runs the real add-on operator, then one automatic Undo.")
            self.layout.operator(VOLULITHE_OT_optimize.bl_idname, text="Optimize and Verify", icon="PLAY")
            self.layout.label(text="Do not click the scene or press Ctrl+Z while it runs.")

        bpy.context.window_manager.popup_menu(draw, title="VoluLithe Manual Acceptance", icon="INFO")
        bpy.app.timers.register(_watch_commit, first_interval=0.2)
    except Exception:
        _write(output, {"status": "failed", "stage": "setup", "traceback": traceback.format_exc()})
        _popup("VoluLithe Acceptance Failed", ["Setup failed. See the result JSON."], "ERROR")
    return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(ROOT / "results" / "phase1" / "foreground-addon-undo.json"))
    args = parser.parse_args(_after_double_dash())
    output = Path(args.output).resolve()
    bpy.app.timers.register(lambda: _start(output), first_interval=0.5)


if __name__ == "__main__":
    main()
