"""Blender-side regression contract for the Phase 7 UI hierarchy.

Run with:

    blender --background --factory-startup --python tests/test_addon_ui_hierarchy.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import bpy


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import addon
import addon.ui as ui_module


class RecordingLayout:
    def __init__(self, state=None, path="root"):
        self.state = state or {
            "properties": [],
            "labels": [],
            "operators": [],
            "operator_contexts": [],
            "progress": [],
        }
        self.path = path
        self.enabled = True

    @property
    def operator_context(self):
        return self.state["operator_contexts"][-1][1] if self.state["operator_contexts"] else None

    @operator_context.setter
    def operator_context(self, value):
        self.state["operator_contexts"].append((self.path, value))

    @property
    def properties(self):
        return [name for _path, name in self.state["properties"]]

    @property
    def labels(self):
        return [text for _path, text in self.state["labels"]]

    @property
    def operators(self):
        return [identifier for _path, identifier in self.state["operators"]]

    def prop(self, _owner, name, **_kwargs):
        self.state["properties"].append((self.path, name))
        return self

    def label(self, *, text="", **_kwargs):
        self.state["labels"].append((self.path, text))
        return self

    def operator(self, identifier, **_kwargs):
        self.state["operators"].append((self.path, identifier))
        return self

    def progress(self, **kwargs):
        self.state["progress"].append((self.path, kwargs))
        return self

    def separator(self):
        return self

    def _child(self, kind):
        return RecordingLayout(self.state, f"{self.path}/{kind}")

    def row(self, **_kwargs):
        return self._child("row")

    def column(self, **_kwargs):
        return self._child("column")

    def box(self):
        return self._child("box")


def _draw(panel_type):
    layout = RecordingLayout()
    panel_type.draw(SimpleNamespace(layout=layout), bpy.context)
    return layout


def _set_report(*, open_mesh: bool, primitive: str) -> None:
    report = bpy.context.scene.volulithe_report
    report.has_report = True
    report.open_mesh_enabled = open_mesh
    report.simplify_primitive = primitive
    report.initial_triangles = 192
    report.final_triangles = 12
    report.optimization_mode = "TARGET_RATIO"
    report.requested_ratio = 0.5
    report.achieved_ratio = 0.0625
    report.stop_reason = "target_reached"
    report.rejected_by_reason_json = "{}"


def main() -> None:
    passed = []
    registered = False
    addon.register()
    registered = True
    try:
        settings = bpy.context.scene.volulithe_settings

        settings.mesh_type = "OPEN"
        assert settings.open_mesh_enabled and settings.mesh_type == "OPEN"
        settings.mesh_type = "CLOSED"
        assert not settings.open_mesh_enabled and settings.mesh_type == "CLOSED"
        passed.append("facade_round_trip_matches_the_legacy_bool")

        settings.open_mesh_enabled = True
        assert settings.mesh_type == "OPEN"
        settings.open_mesh_enabled = False
        assert settings.mesh_type == "CLOSED"
        passed.append("legacy_bool_changes_are_visible_through_the_facade")

        settings.mesh_type = "CLOSED"
        settings.optimization_mode = "TARGET_RATIO"
        settings.show_advanced = False
        closed = _draw(ui_module.VOLULITHE_PT_main)
        assert {"mesh_type", "optimization_mode", "target_ratio", "simplify_primitive"} <= set(
            closed.properties
        )
        assert not {
            "open_goal",
            "max_open_local_displacement_ratio",
            "max_open_total_volume_ratio",
            "boundary_mode",
        } & set(closed.properties)
        passed.append("closed_mode_draws_only_closed_goal_method_and_constraints")

        settings.open_goal = "TARGET_RATIO"
        settings.show_open_advanced = False
        settings.mesh_type = "OPEN"
        opened = _draw(ui_module.VOLULITHE_PT_main)
        assert {
            "mesh_type",
            "open_goal",
            "target_ratio",
            "simplify_primitive",
            "max_open_local_displacement_ratio",
            "max_open_total_volume_ratio",
            "boundary_mode",
        } <= set(opened.properties)
        assert "optimization_mode" not in opened.properties
        assert "Fuse and Automatic are not available" not in opened.labels
        passed.append("open_mode_draws_the_shared_method_and_open_constraints")

        assert closed.operators == ["object.volulithe_optimize"]
        assert opened.operators == ["object.volulithe_optimize"]
        assert closed.operator_context == opened.operator_context == "INVOKE_DEFAULT"
        passed.append("each_mode_owns_exactly_one_shared_action")

        report = bpy.context.scene.volulithe_report
        report.begin_progress("Pass Scan - 120 triangles - 50.0%")
        running = _draw(ui_module.VOLULITHE_PT_main)
        assert "Optimization in progress" in running.labels
        assert "Press Esc to cancel safely" in running.labels
        assert running.state["progress"][0][1] == {
            "factor": 0.0,
            "type": "BAR",
            "text": "Pass Scan - 120 triangles - 50.0%",
        }
        report.end_progress()
        passed.append("running_job_draws_persistent_panel_progress_and_cancel_hint")

        _set_report(open_mesh=False, primitive="FUSE")
        settings.mesh_type = "OPEN"
        main_layout = _draw(ui_module.VOLULITHE_PT_main)
        result_layout = _draw(ui_module.VOLULITHE_PT_result)
        assert not any(text.startswith("Triangles:") for text in main_layout.labels)
        assert result_layout.operators == []
        assert any(text.startswith("Triangles:") for text in result_layout.labels)
        passed.append("main_owns_no_report_metrics_and_result_owns_no_action")

        bpy.context.scene.volulithe_report.clear()
        empty = _draw(ui_module.VOLULITHE_PT_result)
        assert empty.labels == ["No optimization has been run yet"]
        passed.append("empty_result_panel_keeps_a_stable_placeholder")

        _set_report(open_mesh=False, primitive="FUSE")
        assert "Closed Mesh • Fuse" in _draw(
            ui_module.VOLULITHE_PT_result
        ).labels
        _set_report(open_mesh=True, primitive="REMOVAL")
        assert "Open Mesh • Remove Vertex" in _draw(
            ui_module.VOLULITHE_PT_result
        ).labels
        _set_report(open_mesh=True, primitive="FUSE")
        assert "Open Mesh • Fuse" in _draw(ui_module.VOLULITHE_PT_result).labels
        passed.append("result_identity_uses_the_actual_mesh_type_and_method")

        _set_report(open_mesh=False, primitive="BOTH")
        settings.mesh_type = "OPEN"
        before = _draw(ui_module.VOLULITHE_PT_result).labels
        settings.mesh_type = "CLOSED"
        after = _draw(ui_module.VOLULITHE_PT_result).labels
        assert "Closed Mesh • Automatic" in before and before == after
        passed.append("tab_switch_does_not_reinterpret_the_last_result")

        assert ui_module.VOLULITHE_PT_main.bl_order == 0
        assert ui_module.VOLULITHE_PT_result.bl_order == 1
        assert not hasattr(ui_module, "VOLULITHE_PT_open_mesh")
        assert [cls.__name__ for cls in addon.CLASSES][-2:] == [
            "VOLULITHE_PT_main",
            "VOLULITHE_PT_result",
        ]
        addon.unregister()
        registered = False
        assert not hasattr(bpy.types.Scene, "volulithe_settings")
        assert not hasattr(bpy.types.Scene, "volulithe_report")
        addon.register()
        registered = True
        assert hasattr(bpy.types.Scene, "volulithe_settings")
        assert hasattr(bpy.types.Scene, "volulithe_report")
        passed.append("registration_is_clean_and_contains_no_legacy_open_panel")
    finally:
        if registered:
            addon.unregister()

    assert len(passed) == 11
    print(json.dumps({"status": "passed", "tests": len(passed), "cases": passed}, indent=2))


if __name__ == "__main__":
    main()
