"""Background lifecycle coverage for the Phase 10 modal operator.

Foreground event delivery, ESC latency, and Undo remain manual acceptance gates.
"""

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
from addon.bridge import mesh_arrays
from addon.operator import VOLULITHE_OT_optimize
from addon.uv_transfer import capture_uv_layer
from spike.phase0a_common import icosahedron


class OperatorHarness:
    """Plain-Python host for the registered operator's lifecycle methods."""

    TIMER_INTERVAL_SECONDS = VOLULITHE_OT_optimize.TIMER_INTERVAL_SECONDS
    CALLBACK_BUDGET_SECONDS = VOLULITHE_OT_optimize.CALLBACK_BUDGET_SECONDS
    _active_instance = None

    def __init__(self):
        self.cancel_requested = False
        self.reports = []

    def report(self, levels, message):
        self.reports.append((set(levels), message))


for _method_name in (
    "_prepare_request",
    "_compute_steps",
    "_consume_steps",
    "invoke",
    "modal",
    "_advance_modal",
    "cancel",
    "_discard_transaction",
    "_cleanup_modal",
    "_set_status",
    "_set_panel_progress",
    "_show_progress",
    "_record_terminal_evidence",
    "shutdown_active_job",
    "_publish_success",
):
    setattr(OperatorHarness, _method_name, VOLULITHE_OT_optimize.__dict__[_method_name])


class FakeWindowManager:
    def __init__(self):
        self.timer = object()
        self.timer_adds = 0
        self.timer_removes = 0
        self.progress_begins = 0
        self.progress_updates = []
        self.progress_ends = 0
        self.modal_handlers = 0

    def event_timer_add(self, interval, *, window):
        assert 0.05 <= interval <= 0.1
        self.timer_adds += 1
        return self.timer

    def event_timer_remove(self, timer):
        assert timer is self.timer
        self.timer_removes += 1

    def progress_begin(self, minimum, maximum):
        assert (minimum, maximum) == (0, 100)
        self.progress_begins += 1

    def progress_update(self, value):
        assert 0.0 <= value <= 100.0
        self.progress_updates.append(float(value))

    def progress_end(self):
        self.progress_ends += 1

    def modal_handler_add(self, _operator):
        self.modal_handlers += 1


class FakeWorkspace:
    def __init__(self):
        self.status = []

    def status_text_set(self, text):
        self.status.append(text)


def _clear_scene() -> None:
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)


def _object(name: str, *, uv: bool = False):
    verts, tris = icosahedron()
    mesh = bpy.data.meshes.new(f"{name}_mesh")
    mesh.from_pydata(np.asarray(verts).tolist(), [], np.asarray(tris).tolist())
    if uv:
        layer = mesh.uv_layers.new(name="UVMap")
        values = np.empty((len(mesh.loops), 2), dtype=np.float32)
        for polygon in mesh.polygons:
            for loop_index, vertex_id in zip(polygon.loop_indices, polygon.vertices):
                point = verts[int(vertex_id)]
                values[loop_index] = (point[0] * 0.125 + 0.5, point[1] * 0.125 + 0.5)
        layer.uv.foreach_set("vector", values.reshape(-1))
    mesh.update(calc_edges=True)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.context.view_layer.update()
    return obj


def _fingerprint(obj):
    verts, tris = mesh_arrays(obj.data)
    return int(obj.data.as_pointer()), verts.tobytes(), tris.tobytes()


def _context(obj):
    manager = FakeWindowManager()
    workspace = FakeWorkspace()
    return SimpleNamespace(
        scene=bpy.context.scene,
        active_object=obj,
        mode="OBJECT",
        window=None,
        window_manager=manager,
        workspace=workspace,
    )


def _settings():
    settings = bpy.context.scene.volulithe_settings
    settings.mesh_type = "CLOSED"
    settings.optimization_mode = "TARGET_RATIO"
    settings.target_ratio = 0.50
    settings.simplify_primitive = "BOTH"
    settings.max_local_volume_drift = 1.0
    settings.max_total_volume_drift = 1.0
    settings.max_surface_distance_ratio = 1.0
    settings.max_normal_deviation_deg = 180.0
    settings.min_triangle_angle_deg = 0.001


def _timer(context):
    return SimpleNamespace(type="TIMER", timer=context.window_manager.timer)


def _run_to_completion(operator, context):
    for _ in range(1000):
        result = operator.modal(context, _timer(context))
        if result != {"RUNNING_MODAL"}:
            return result
    raise AssertionError("modal operator did not finish")


def _assert_clean(operator, context):
    manager = context.window_manager
    assert manager.timer_adds == manager.timer_removes == 1
    assert manager.progress_begins == manager.progress_ends == 1
    assert manager.modal_handlers == 1
    assert context.workspace.status[-1] is None
    assert OperatorHarness._active_instance is None
    assert operator._timer is None
    assert not context.scene.volulithe_report.is_running
    assert context.scene.volulithe_report.progress_text == ""


def main() -> None:
    passed = []
    addon.register()
    old_budget = OperatorHarness.CALLBACK_BUDGET_SECONDS
    OperatorHarness.CALLBACK_BUDGET_SECONDS = 0.0
    try:
        _clear_scene()
        _settings()

        success_obj = _object("modal_success")
        success_before = _fingerprint(success_obj)
        success_context = _context(success_obj)
        success = OperatorHarness()
        assert success.invoke(success_context, None) == {"RUNNING_MODAL"}
        assert bpy.context.scene.volulithe_report.is_running
        assert bpy.context.scene.volulithe_report.progress_text == "Preparing mesh..."
        # Real Blender can wrap the owned wmTimer in a different Python object.
        # A TIMER heartbeat must advance the sole active VoluLithe job without
        # relying on wrapper identity.
        mismatched_timer = SimpleNamespace(type="TIMER", timer=object())
        assert success.modal(success_context, mismatched_timer) == {"RUNNING_MODAL"}
        assert success_context.window_manager.progress_updates
        assert _run_to_completion(success, success_context) == {"FINISHED"}
        assert _fingerprint(success_obj) != success_before
        assert success_context.window_manager.progress_updates
        assert any("Esc to cancel" in text for text in success_context.workspace.status if text)
        _assert_clean(success, success_context)
        assert OperatorHarness._last_job_evidence["status"] == "FINISHED"
        assert OperatorHarness._last_job_evidence["progress_event_count"] > 0
        passed.append("modal_success_single_commit_progress_cleanup")

        uv_success_obj = _object("modal_uv_success", uv=True)
        uv_success_context = _context(uv_success_obj)
        uv_success = OperatorHarness()
        assert uv_success.invoke(uv_success_context, None) == {"RUNNING_MODAL"}
        assert _run_to_completion(uv_success, uv_success_context) == {"FINISHED"}
        uv_result = capture_uv_layer(
            uv_success_obj.data,
            len(uv_success_obj.data.polygons),
        )
        assert uv_result is not None
        assert bpy.context.scene.volulithe_report.uv_layer_preserved
        assert bpy.context.scene.volulithe_report.uv_output_fingerprint == uv_result.fingerprint
        assert any("texture_transfer" in text for text in uv_success_context.workspace.status if text)
        _assert_clean(uv_success, uv_success_context)
        passed.append("modal_uv_success_transfer_progress_cleanup")

        uv_cancel_obj = _object("modal_uv_transfer_cancel", uv=True)
        uv_cancel_before = _fingerprint(uv_cancel_obj)
        uv_cancel_source = capture_uv_layer(uv_cancel_obj.data, 20).fingerprint
        uv_cancel_context = _context(uv_cancel_obj)
        uv_cancel = OperatorHarness()
        assert uv_cancel.invoke(uv_cancel_context, None) == {"RUNNING_MODAL"}
        for _ in range(1000):
            assert uv_cancel.modal(uv_cancel_context, _timer(uv_cancel_context)) == {"RUNNING_MODAL"}
            if uv_cancel._last_progress.stage == "texture_transfer":
                break
        else:
            raise AssertionError("texture_transfer checkpoint was not reached")
        assert uv_cancel.modal(
            uv_cancel_context,
            SimpleNamespace(type="ESC", timer=None),
        ) == {"CANCELLED"}
        assert _fingerprint(uv_cancel_obj) == uv_cancel_before
        assert capture_uv_layer(uv_cancel_obj.data, 20).fingerprint == uv_cancel_source
        _assert_clean(uv_cancel, uv_cancel_context)
        assert OperatorHarness._last_job_evidence["stage"] == "cancelled_during_texture_transfer"
        passed.append("modal_uv_transfer_cancel_no_commit_cleanup")

        cancel_obj = _object("modal_cancel")
        cancel_before = _fingerprint(cancel_obj)
        cancel_context = _context(cancel_obj)
        cancel = OperatorHarness()
        assert cancel.invoke(cancel_context, None) == {"RUNNING_MODAL"}
        assert cancel.modal(cancel_context, _timer(cancel_context)) == {"RUNNING_MODAL"}

        competing = OperatorHarness()
        assert competing.invoke(cancel_context, None) == {"CANCELLED"}
        assert cancel.modal(cancel_context, SimpleNamespace(type="ESC", timer=None)) == {"CANCELLED"}
        assert _fingerprint(cancel_obj) == cancel_before
        _assert_clean(cancel, cancel_context)
        assert OperatorHarness._last_job_evidence["status"] == "CANCELLED"
        assert OperatorHarness._last_job_evidence["cancel_latency_seconds"] is not None
        passed.append("escape_cancel_no_commit_second_job_rejected_cleanup")

        restart_context = _context(cancel_obj)
        restart = OperatorHarness()
        assert restart.invoke(restart_context, None) == {"RUNNING_MODAL"}
        assert _run_to_completion(restart, restart_context) == {"FINISHED"}
        _assert_clean(restart, restart_context)
        passed.append("new_job_can_start_immediately_after_cancel")

        error_obj = _object("modal_error")
        error_before = _fingerprint(error_obj)
        error_context = _context(error_obj)
        error = OperatorHarness()
        assert error.invoke(error_context, None) == {"RUNNING_MODAL"}

        def fail_steps():
            raise RuntimeError("forced_modal_failure")
            yield

        error._steps = fail_steps()
        assert error.modal(error_context, _timer(error_context)) == {"CANCELLED"}
        assert _fingerprint(error_obj) == error_before
        _assert_clean(error, error_context)
        assert OperatorHarness._last_job_evidence["status"] == "FAILED"
        passed.append("modal_exception_no_commit_cleanup")

        shutdown_obj = _object("modal_unregister")
        shutdown_context = _context(shutdown_obj)
        shutdown = OperatorHarness()
        assert shutdown.invoke(shutdown_context, None) == {"RUNNING_MODAL"}
        OperatorHarness.shutdown_active_job(shutdown_context)
        _assert_clean(shutdown, shutdown_context)
        passed.append("unregister_shutdown_discards_active_job")
    finally:
        OperatorHarness.CALLBACK_BUDGET_SECONDS = old_budget
        addon.unregister()
        _clear_scene()

    print(json.dumps({"status": "passed", "tests": len(passed), "cases": passed}, indent=2))


if __name__ == "__main__":
    main()
