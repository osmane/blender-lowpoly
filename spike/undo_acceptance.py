from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import bpy

from spike.transaction_probe import _fingerprint, _mesh_arrays, _new_shared_pair


OPERATOR_EXECUTIONS = 0
MANUAL_STATE = None


def _after_double_dash() -> list[str]:
    return sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []


class PHASE0A_OT_transaction_undo(bpy.types.Operator):
    bl_idname = "phase0a.transaction_undo"
    bl_label = "Phase 0A Transaction Undo Probe"
    bl_options = {"REGISTER", "UNDO"}
    def execute(self, context):
        global OPERATOR_EXECUTIONS
        OPERATOR_EXECUTIONS += 1
        obj = context.active_object
        if obj is None or obj.type != "MESH":
            self.report({"ERROR"}, "Active mesh required")
            return {"CANCELLED"}
        verts, tris = _mesh_arrays(obj.data)
        verts[0] *= 0.9
        replacement = bpy.data.meshes.new(f"{obj.data.name}_undo_result")
        replacement.from_pydata(verts.tolist(), [], tris.tolist())
        replacement.update(calc_edges=True)
        obj.data = replacement
        if MANUAL_STATE is not None:
            sibling = bpy.data.objects.get("phase0a_foreground_undo_sibling")
            if sibling is None or _fingerprint(sibling) != MANUAL_STATE["sibling_before"]:
                raise RuntimeError("Sibling changed during the transaction commit")
            MANUAL_STATE["commit_seen"] = True
            _write_result(
                MANUAL_STATE["output"],
                {
                    "status": "operator_committed_waiting_for_single_ctrl_z",
                    "runtime": "foreground_blender_manual_ui",
                    "operator_executions": OPERATOR_EXECUTIONS,
                },
            )
            # The button invocation is a real foreground UI event. Wait until
            # Blender has pushed this UNDO-enabled operator, then invoke exactly
            # one Blender undo operation without relying on keyboard focus.
            bpy.app.timers.register(_perform_manual_ui_undo, first_interval=0.3)
        return {"FINISHED"}


def _write_result(output: Path, payload: dict) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _popup(title: str, message: str, icon: str = "INFO") -> None:
    def draw(self, _context):
        for line in message.split("\n"):
            self.layout.label(text=line)

    bpy.context.window_manager.popup_menu(draw, title=title, icon=icon)


def _manual_start_popup() -> None:
    def draw(self, _context):
        layout = self.layout
        layout.label(text="Click once; commit and one-step Undo will be verified automatically.")
        layout.operator(
            PHASE0A_OT_transaction_undo.bl_idname,
            text="1. Run Transaction Probe",
            icon="PLAY",
        )
        layout.label(text="Do not click the scene or press Ctrl+Z.")

    bpy.context.window_manager.popup_menu(
        draw,
        title="Phase 0A Undo Acceptance",
        icon="INFO",
    )


def _perform_manual_ui_undo():
    if MANUAL_STATE is None or not MANUAL_STATE.get("commit_seen"):
        return None
    try:
        window = bpy.context.window_manager.windows[0]
        selected_context = None
        poll_matrix = []
        for area in window.screen.areas:
            regions = [region for region in area.regions if region.type == "WINDOW"] or [None]
            for region in regions:
                override = {"window": window, "screen": window.screen, "area": area}
                if region is not None:
                    override["region"] = region
                with bpy.context.temp_override(**override):
                    can_undo = bool(bpy.ops.ed.undo.poll())
                poll_matrix.append({"area": area.type, "can_undo": can_undo})
                if can_undo and selected_context is None:
                    selected_context = override
        if selected_context is None:
            raise RuntimeError(f"No editor context accepted one-step Undo: {poll_matrix}")
        with bpy.context.temp_override(**selected_context):
            undo_result = set(bpy.ops.ed.undo())
        if undo_result != {"FINISHED"}:
            raise RuntimeError(f"Unexpected Undo result: {sorted(undo_result)}")
    except Exception:
        if MANUAL_STATE is not None:
            _write_result(
                MANUAL_STATE["output"],
                {
                    "status": "failed",
                    "runtime": "foreground_blender_manual_ui",
                    "stage": "automatic_single_undo_after_ui_commit",
                    "traceback": traceback.format_exc(),
                },
            )
        _popup("Phase 0A Undo Failed", "See results/phase0a/foreground-undo.json", "ERROR")
    return None


def _manual_undo_post(*_args) -> None:
    global MANUAL_STATE
    if MANUAL_STATE is None or not MANUAL_STATE.get("commit_seen"):
        return
    try:
        active = bpy.data.objects.get("phase0a_foreground_undo_active")
        sibling = bpy.data.objects.get("phase0a_foreground_undo_sibling")
        assert active is not None and sibling is not None
        assert _fingerprint(active)["geometry_sha256"] == MANUAL_STATE["active_before"]["geometry_sha256"]
        assert _fingerprint(sibling)["geometry_sha256"] == MANUAL_STATE["sibling_before"]["geometry_sha256"]
        assert active.data is sibling.data
        _write_result(
            MANUAL_STATE["output"],
            {
                "status": "passed",
                "runtime": "foreground_blender_manual_ui",
                "operator_bl_options": ["REGISTER", "UNDO"],
                "operator_executions": OPERATOR_EXECUTIONS,
                "undo_baseline": MANUAL_STATE["baseline_result"],
                "undo_calls": 1,
                "geometry_restored": True,
                "shared_data_link_restored": True,
                "sibling_unchanged_during_commit": True,
            },
        )
        _popup("Phase 0A Undo Passed", "Geometry and shared mesh-data link restored with one Ctrl+Z.", "CHECKMARK")
        bpy.app.handlers.undo_post.remove(_manual_undo_post)
        MANUAL_STATE = None
    except Exception:
        _write_result(
            MANUAL_STATE["output"],
            {
                "status": "failed",
                "runtime": "foreground_blender_manual_ui",
                "stage": "manual_undo_post",
                "traceback": traceback.format_exc(),
            },
        )
        _popup("Phase 0A Undo Failed", "See results/phase0a/foreground-undo.json", "ERROR")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(ROOT / "results" / "phase0a" / "foreground-undo.json"))
    parser.add_argument("--manual", action="store_true")
    args = parser.parse_args(_after_double_dash())
    output = Path(args.output)
    if not output.is_absolute():
        output = (ROOT / output).resolve()

    if args.manual:
        def setup_manual():
            global MANUAL_STATE
            try:
                bpy.utils.register_class(PHASE0A_OT_transaction_undo)
                active, sibling = _new_shared_pair("phase0a_foreground_undo")
                bpy.context.view_layer.objects.active = active
                active.select_set(True)
                sibling.select_set(False)
                bpy.context.view_layer.update()
                # The test fixtures are created by the startup script rather
                # than a UI operator. Push them as the explicit baseline so one
                # Undo after the probe returns to this state, not factory-startup.
                baseline_result = set(bpy.ops.ed.undo_push(message="Phase 0A transaction baseline"))
                assert baseline_result == {"FINISHED"}
                MANUAL_STATE = {
                    "output": output,
                    "active_before": _fingerprint(active),
                    "sibling_before": _fingerprint(sibling),
                    "commit_seen": False,
                    "baseline_result": sorted(baseline_result),
                }
                bpy.app.handlers.undo_post.append(_manual_undo_post)
                _write_result(
                    output,
                    {
                        "status": "ready_for_manual_ui",
                        "undo_baseline": sorted(baseline_result),
                        "steps": [
                            "Click '1. Run Transaction Probe' in the message",
                            "Wait for the automatic pass/fail result",
                        ],
                    },
                )
                _manual_start_popup()
            except Exception:
                _write_result(
                    output,
                    {
                        "status": "failed",
                        "runtime": "foreground_blender_manual_ui",
                        "stage": "setup_manual_undo_baseline",
                        "traceback": traceback.format_exc(),
                    },
                )
                _popup("Phase 0A Setup Failed", "See results/phase0a/foreground-undo.json", "ERROR")
            return None

        bpy.app.timers.register(setup_manual, first_interval=0.5)
        return

    probe_state = {}

    def quit_soon():
        bpy.app.timers.register(lambda: bpy.ops.wm.quit_blender(), first_interval=0.1)

    def fail(stage: str):
        _write_result(
            output,
            {
                "status": "failed",
                "runtime": "foreground_blender",
                "stage": stage,
                "traceback": traceback.format_exc(),
            },
        )
        quit_soon()

    def verify_undo():
        try:
            active_restored = bpy.data.objects.get("phase0a_foreground_undo_active")
            sibling_restored = bpy.data.objects.get("phase0a_foreground_undo_sibling")
            assert active_restored is not None and sibling_restored is not None
            active_after_undo = _fingerprint(active_restored)
            sibling_after_undo = _fingerprint(sibling_restored)
            assert active_after_undo["geometry_sha256"] == probe_state["active_before"]["geometry_sha256"]
            assert sibling_after_undo["geometry_sha256"] == probe_state["sibling_before"]["geometry_sha256"]
            assert active_restored.data is sibling_restored.data

            _write_result(
                output,
                {
                    "status": "passed",
                    "runtime": "foreground_blender",
                    "operator_bl_options": ["REGISTER", "UNDO"],
                    "operator_dispatch": "Window.event_simulate(F3 search and Enter)",
                    "operator_executions": OPERATOR_EXECUTIONS,
                    "undo_calls": 1,
                    "undo_dispatch": "Window.event_simulate(Ctrl+Z)",
                    "geometry_restored": True,
                    "shared_data_link_restored": True,
                    "sibling_unchanged_during_commit": True,
                },
            )
        except Exception:
            fail("verify_undo")
            return None
        quit_soon()
        return None

    def verify_commit_and_send_undo():
        try:
            active = bpy.data.objects.get("phase0a_foreground_undo_active")
            sibling = bpy.data.objects.get("phase0a_foreground_undo_sibling")
            assert active is not None and sibling is not None
            active_after_commit = _fingerprint(active)
            sibling_after_commit = _fingerprint(sibling)
            assert active_after_commit["geometry_sha256"] != probe_state["active_before"]["geometry_sha256"]
            assert active.data is not sibling.data
            assert sibling_after_commit == probe_state["sibling_before"]
            assert OPERATOR_EXECUTIONS == 1
            window = bpy.context.window_manager.windows[0]
            window.event_simulate(type="Z", value="PRESS", ctrl=True)
            window.event_simulate(type="Z", value="RELEASE", ctrl=True)
            bpy.app.timers.register(verify_undo, first_interval=0.4)
        except Exception:
            fail("verify_commit_and_send_undo")
        return None

    def submit_operator_search():
        try:
            window = bpy.context.window_manager.windows[0]
            window.event_simulate(type="RET", value="PRESS", x=100, y=100)
            window.event_simulate(type="RET", value="RELEASE", x=100, y=100)
            bpy.app.timers.register(verify_commit_and_send_undo, first_interval=0.5)
        except Exception:
            fail("submit_operator_search")
        return None

    def paste_operator_search():
        try:
            window = bpy.context.window_manager.windows[0]
            window.event_simulate(type="V", value="PRESS", ctrl=True, x=100, y=100)
            window.event_simulate(type="V", value="RELEASE", ctrl=True, x=100, y=100)
            bpy.app.timers.register(submit_operator_search, first_interval=0.2)
        except Exception:
            fail("paste_operator_search")
        return None

    def setup_and_send_operator():
        try:
            bpy.utils.register_class(PHASE0A_OT_transaction_undo)
            active, sibling = _new_shared_pair("phase0a_foreground_undo")
            bpy.context.view_layer.objects.active = active
            active.select_set(True)
            sibling.select_set(False)
            active_before = _fingerprint(active)
            sibling_before = _fingerprint(sibling)
            probe_state.update(
                active_before=active_before,
                sibling_before=sibling_before,
            )
            bpy.context.window_manager.clipboard = PHASE0A_OT_transaction_undo.bl_label
            window = bpy.context.window_manager.windows[0]
            window.event_simulate(type="F3", value="PRESS", x=100, y=100)
            window.event_simulate(type="F3", value="RELEASE", x=100, y=100)
            bpy.app.timers.register(paste_operator_search, first_interval=0.3)
        except Exception:
            fail("setup_and_send_operator")
        return None

    # Let Blender finish creating the foreground window and its undo stack.
    bpy.app.timers.register(setup_and_send_operator, first_interval=0.5)


if __name__ == "__main__":
    main()
