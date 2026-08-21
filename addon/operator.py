from __future__ import annotations

import json
import traceback
from dataclasses import asdict

import bpy

from addon.bvh_ref import BlenderBVHReference
from addon.preflight import open_mesh_advisory, preflight
from addon.transaction import run_transaction
from core.contracts import OperationCancelled
from core.hole_fill import HoleFillUnavailable, simplify_with_temporary_fill
from core.mesh_validation import boundary_vertex_mask
from core.simplify import simplify
from core.volume import OpenVolumeState, VolumeState


LOG_PREFIX = "VOLULITHE"

FILL_FALLBACK_MESSAGES = {
    "sheet_like_input": (
        "This mesh encloses no volume once capped; "
        "the local displacement criterion was used instead."
    ),
    "fill_loop_too_large": (
        "A boundary loop is longer than Max Fill Loop Edges; "
        "the local displacement criterion was used instead."
    ),
    "already_closed": (
        "This mesh has no holes to fill; "
        "the local displacement criterion was used instead."
    ),
}


def _log(event: str, **payload) -> None:
    print(f"{LOG_PREFIX} {json.dumps({'event': event, **payload}, sort_keys=True)}")


class VOLULITHE_OT_optimize(bpy.types.Operator):
    bl_idname = "object.volulithe_optimize"
    bl_label = "Optimize with VoluLithe"
    bl_description = "Simplify the active closed or open triangular mesh within quality limits"
    bl_options = {"REGISTER", "UNDO"}

    cancel_requested: bpy.props.BoolProperty(
        default=False,
        options={"HIDDEN", "SKIP_SAVE"},
    )

    def execute(self, context):
        report_state = context.scene.volulithe_report
        report_state.clear()
        try:
            options = context.scene.volulithe_settings.to_options()
        except ValueError as exc:
            _log("invalid_options", error=str(exc))
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}

        obj = context.active_object
        open_mesh = bool(options.open_mesh_enabled)
        issue = preflight(context, obj, open_mesh=open_mesh)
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
            goal = options.open_goal if open_mesh else options.optimization_mode
            surface_shape_enabled = (
                goal == "TARGET_RATIO" or options.preserve_surface_shape
            )
            reference = (
                BlenderBVHReference.from_mesh(verts, tris)
                if surface_shape_enabled
                else None
            )
            fill_fallback = None
            if open_mesh and options.temp_hole_fill:
                try:
                    result, report = simplify_with_temporary_fill(
                        verts,
                        tris,
                        reference,
                        options,
                    )
                except HoleFillUnavailable as exc:
                    fill_fallback = exc
                else:
                    report_box["report"] = report
                    return result

            if open_mesh:
                volume_state = OpenVolumeState.from_mesh(verts, tris)
                advisory = open_mesh_advisory(verts, tris)
                if advisory is not None:
                    report_box["advisory"] = advisory
                # simplify locks the boundary itself under PRESERVE; passing the
                # mask keeps the operator's input explicit and lets a future
                # caller union it with its own locked set.
                locked = (
                    boundary_vertex_mask(tris, len(verts))
                    if options.boundary_mode == "PRESERVE"
                    else None
                )
            else:
                volume_state = VolumeState.from_mesh(verts, tris)
                locked = None
            result, report = simplify(
                verts,
                tris,
                locked=locked,
                reference=reference,
                volume_state=volume_state,
                options=options,
            )
            if fill_fallback is not None:
                report.skipped_loop_count = fill_fallback.skipped_loop_count
                report_box["advisory"] = FILL_FALLBACK_MESSAGES.get(
                    fill_fallback.reason,
                    f"Temporary hole fill was skipped ({fill_fallback.reason}).",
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
        advisory = report_box.get("advisory")
        if advisory is not None:
            self.report({"INFO"}, advisory)
        if report.stop_reason == "displacement_budget_exhausted":
            self.report(
                {"INFO"},
                f"Displacement budget stopped at "
                f"{report.open_total_displacement_ratio:.4%} "
                f"({report.final_triangles} triangles).",
            )
        elif report.stop_reason == "total_volume_limit_reached":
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
                f"No further valid operations were found "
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
