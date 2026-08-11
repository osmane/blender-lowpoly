from __future__ import annotations

import json
import traceback
from dataclasses import asdict

import bpy

from addon.bvh_ref import BlenderBVHReference
from addon.preflight import preflight
from addon.transaction import run_transaction
from core.contracts import OperationCancelled
from core.simplify import simplify
from core.volume import VolumeState


LOG_PREFIX = "BLENDER_LOW_POLY"


def _log(event: str, **payload) -> None:
    print(f"{LOG_PREFIX} {json.dumps({'event': event, **payload}, sort_keys=True)}")


class LOWPOLY_OT_optimize(bpy.types.Operator):
    bl_idname = "object.low_poly_optimize"
    bl_label = "Optimize Low-Poly Mesh"
    bl_description = "Simplify the active closed triangular mesh within quality limits"
    bl_options = {"REGISTER", "UNDO"}

    cancel_requested: bpy.props.BoolProperty(
        default=False,
        options={"HIDDEN", "SKIP_SAVE"},
    )

    def execute(self, context):
        report_state = context.scene.low_poly_report
        report_state.clear()
        try:
            options = context.scene.low_poly_settings.to_options()
        except ValueError as exc:
            _log("invalid_options", error=str(exc))
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}

        obj = context.active_object
        issue = preflight(context, obj)
        if issue is not None:
            _log(
                "preflight_rejected",
                code=issue.code,
                message=issue.message,
                action=issue.action,
                object=getattr(obj, "name", None),
            )
            self.report({"ERROR"}, f"{issue.message} {issue.action}")
            return {"CANCELLED"}

        report_box = {}

        def compute(verts, tris):
            surface_shape_enabled = (
                options.optimization_mode == "TARGET_RATIO"
                or options.preserve_surface_shape
            )
            reference = (
                BlenderBVHReference.from_mesh(verts, tris)
                if surface_shape_enabled
                else None
            )
            volume_state = VolumeState.from_mesh(verts, tris)
            result, report = simplify(
                verts,
                tris,
                locked=None,
                reference=reference,
                volume_state=volume_state,
                options=options,
            )
            report_box["report"] = report
            return result

        try:
            _snapshot, commit = run_transaction(
                obj,
                compute,
                is_cancelled=lambda: self.cancel_requested,
            )
        except OperationCancelled as exc:
            _log("cancelled", stage=str(exc), object=obj.name)
            self.report({"INFO"}, "Optimization cancelled; mesh was not changed.")
            return {"CANCELLED"}
        except Exception as exc:
            _log("failed", error=type(exc).__name__, message=str(exc), object=obj.name)
            traceback.print_exc()
            self.report({"ERROR"}, "Optimization failed; mesh was not changed. See console for details.")
            return {"CANCELLED"}

        report = report_box["report"]
        report_state.set_report(report)
        _log(
            "completed",
            object=obj.name,
            report=asdict(report),
            shared_data_split=commit.shared_data_split,
        )
        if report.stop_reason == "total_volume_limit_reached":
            self.report(
                {"INFO"},
                f"Total volume drift stopped at {report.final_volume_drift:.1%} "
                f"({report.final_triangles} triangles).",
            )
        elif report.stop_reason == "shape_budget_exhausted":
            self.report(
                {"WARNING"},
                f"Shape protection stopped at {report.final_retained_volume_ratio:.1%} "
                f"retained volume ({report.final_triangles} triangles).",
            )
        elif report.stop_reason == "quality_budget_exhausted":
            self.report(
                {"WARNING"},
                f"Quality limits stopped at {report.achieved_ratio:.1%} "
                f"({report.final_triangles} triangles).",
            )
        elif report.stop_reason == "no_progress":
            self.report(
                {"INFO"},
                f"No further valid vertex removals were found "
                f"({report.final_triangles} triangles).",
            )
        elif report.stop_reason == "pass_safety_limit":
            self.report(
                {"WARNING"},
                f"The deterministic pass safety limit stopped optimization "
                f"({report.final_triangles} triangles).",
            )
        else:
            self.report(
                {"INFO"},
                f"Optimization finished at {report.achieved_ratio:.1%} "
                f"({report.final_triangles} triangles).",
            )
        return {"FINISHED"}
