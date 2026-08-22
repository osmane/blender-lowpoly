from __future__ import annotations

import json
import time
import traceback
from dataclasses import asdict

import bpy
import numpy as np

from addon.bvh_ref import BlenderBVHReference
from addon.preflight import open_mesh_advisory, preflight
from addon.transaction import OptimizationTransactionSession
from addon.uv_transfer import UVTransferStats
from core.contracts import OperationCancelled, SimplifyProgress
from core.hole_fill import HoleFillUnavailable, simplify_with_temporary_fill_steps
from core.mesh_validation import boundary_vertex_mask
from core.simplify import simplify_outcome_steps, simplify_steps
from core.uv_transfer import analyze_uv_charts, reconstruct_output_uv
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

    TIMER_INTERVAL_SECONDS = 0.1
    CALLBACK_BUDGET_SECONDS = 0.04
    _active_instance = None
    _last_job_evidence = None

    cancel_requested: bpy.props.BoolProperty(
        default=False,
        options={"HIDDEN", "SKIP_SAVE"},
    )

    def _prepare_request(self, context):
        report_state = context.scene.volulithe_report
        report_state.clear()
        try:
            options = context.scene.volulithe_settings.to_options()
        except ValueError as exc:
            _log("invalid_options", error=str(exc))
            self.report({"ERROR"}, str(exc))
            return None

        obj = context.active_object
        open_mesh = bool(options.open_mesh_enabled)
        issue = preflight(
            context,
            obj,
            open_mesh=open_mesh,
            boundary_mode=options.boundary_mode,
            temp_hole_fill=options.temp_hole_fill,
        )
        if issue is not None:
            _log(
                "preflight_rejected",
                code=issue.code,
                message=issue.message,
                action=issue.action,
                object=getattr(obj, "name", None),
            )
            self.report({"ERROR"}, f"{issue.message} {issue.action}")
            return None
        return obj, options

    def _compute_steps(self, verts, tris, options, report_box, uv_snapshot=None):
        open_mesh = bool(options.open_mesh_enabled)
        goal = options.open_goal if open_mesh else options.optimization_mode
        target = int(len(tris) * options.target_ratio) if goal == "TARGET_RATIO" else None

        def initial_progress():
            if self.cancel_requested:
                raise OperationCancelled("cancelled_during_compute")
            return SimplifyProgress(
                stage="prepare",
                pass_index=0,
                candidate_index=0,
                candidate_count=len(verts),
                initial_triangles=len(tris),
                current_triangles=len(tris),
                target_triangles=target,
                accepted_operations=0,
            )

        yield initial_progress()
        surface_shape_enabled = goal == "TARGET_RATIO" or options.preserve_surface_shape
        reference = (
            BlenderBVHReference.from_mesh(verts, tris)
            if surface_shape_enabled
            else None
        )
        yield initial_progress()

        fill_fallback = None
        if open_mesh and options.temp_hole_fill:
            try:
                result, report = yield from simplify_with_temporary_fill_steps(
                    verts,
                    tris,
                    reference,
                    options,
                    is_cancelled=lambda: self.cancel_requested,
                )
            except HoleFillUnavailable as exc:
                fill_fallback = exc
            else:
                report_box["report"] = report
                return result[0], result[1], None

        uv_chart = None
        uv_guard = None
        if uv_snapshot is not None:
            uv_chart = analyze_uv_charts(tris, uv_snapshot.loop_uv)
            uv_guard = np.zeros(len(verts), dtype=bool)
            uv_guard[: len(uv_chart.guard_vertices)] = uv_chart.guard_vertices

        if open_mesh:
            volume_state = OpenVolumeState.from_mesh(verts, tris)
            advisory = open_mesh_advisory(verts, tris)
            if advisory is not None:
                report_box["advisory"] = advisory
            locked = (
                boundary_vertex_mask(tris, len(verts))
                if options.boundary_mode == "PRESERVE"
                else None
            )
        else:
            volume_state = VolumeState.from_mesh(verts, tris)
            locked = None

        if uv_guard is not None:
            locked = uv_guard if locked is None else (locked | uv_guard)

        if uv_snapshot is None:
            result, report = yield from simplify_steps(
                verts,
                tris,
                locked=locked,
                reference=reference,
                volume_state=volume_state,
                options=options,
                is_cancelled=lambda: self.cancel_requested,
            )
            result_verts, result_tris = result
            transfer = None
        else:
            outcome = yield from simplify_outcome_steps(
                verts,
                tris,
                locked=locked,
                reference=reference,
                volume_state=volume_state,
                options=options,
                is_cancelled=lambda: self.cancel_requested,
            )
            report = outcome.report
            yield SimplifyProgress(
                stage="texture_transfer",
                pass_index=report.current_pass_id,
                candidate_index=0,
                candidate_count=len(outcome.tris),
                initial_triangles=report.initial_triangles,
                current_triangles=report.final_triangles,
                target_triangles=(
                    int(report.initial_triangles * options.target_ratio)
                    if goal == "TARGET_RATIO"
                    else None
                ),
                accepted_operations=report.committed_removals,
            )
            if self.cancel_requested:
                raise OperationCancelled("cancelled_during_texture_transfer")
            transfer_started = time.perf_counter()
            transfer = reconstruct_output_uv(
                tris,
                outcome.tris,
                uv_snapshot,
                uv_chart,
                outcome.provenance,
            )
            transfer_seconds = time.perf_counter() - transfer_started
            report_box["uv_transfer"] = UVTransferStats(
                layer_name=uv_snapshot.name,
                chart_count=uv_chart.chart_count,
                seam_edge_count=len(uv_chart.seam_edges),
                guard_vertex_count=int(uv_guard.sum()),
                transfer_corner_count=transfer.corner_count,
                transfer_seconds=transfer_seconds,
                output_fingerprint=transfer.fingerprint,
            )
            result_verts, result_tris = outcome.verts, outcome.tris
        if fill_fallback is not None:
            report.skipped_loop_count = fill_fallback.skipped_loop_count
            report_box["advisory"] = FILL_FALLBACK_MESSAGES.get(
                fill_fallback.reason,
                f"Temporary hole fill was skipped ({fill_fallback.reason}).",
            )
        report_box["report"] = report
        return result_verts, result_tris, transfer

    @staticmethod
    def _consume_steps(steps, progress=None):
        while True:
            try:
                update = next(steps)
            except StopIteration as completed:
                return completed.value
            if progress is not None:
                progress(update)

    def execute(self, context):
        if self.__class__._active_instance not in (None, self):
            self.report({"WARNING"}, "Another VoluLithe optimization is already running.")
            return {"CANCELLED"}

        prepared = self._prepare_request(context)
        if prepared is None:
            return {"CANCELLED"}
        obj, options = prepared
        session = None
        report_box = {}

        try:
            session = OptimizationTransactionSession.begin(obj)
            if self.cancel_requested:
                raise OperationCancelled("cancelled_before_compute")
            result_verts, result_tris, uv_transfer = self._consume_steps(
                self._compute_steps(
                    session.working_verts,
                    session.working_tris,
                    options,
                    report_box,
                    session.snapshot.uv_layer,
                )
            )
            if self.cancel_requested:
                raise OperationCancelled("cancelled_before_commit")
            commit = session.commit(
                result_verts,
                result_tris,
                active_object=context.active_object,
                uv_transfer=uv_transfer,
            )
        except OperationCancelled as exc:
            if session is not None:
                session.discard()
            _log("cancelled", stage=str(exc), object=obj.name)
            self.report({"INFO"}, "Optimization cancelled; mesh was not changed.")
            return {"CANCELLED"}
        except Exception as exc:
            if session is not None:
                session.discard()
            _log("failed", error=type(exc).__name__, message=str(exc), object=obj.name)
            traceback.print_exc()
            self.report({"ERROR"}, "Optimization failed; mesh was not changed. See console for details.")
            return {"CANCELLED"}

        self._publish_success(context, obj, commit, report_box)
        return {"FINISHED"}

    def invoke(self, context, _event):
        if self.__class__._active_instance is not None:
            self.report({"WARNING"}, "Another VoluLithe optimization is already running.")
            return {"CANCELLED"}
        self.__class__._last_job_evidence = None
        prepared = self._prepare_request(context)
        if prepared is None:
            return {"CANCELLED"}
        obj, options = prepared

        try:
            self._transaction = OptimizationTransactionSession.begin(obj)
            self._report_box = {}
            self._steps = self._compute_steps(
                self._transaction.working_verts,
                self._transaction.working_tris,
                options,
                self._report_box,
                self._transaction.snapshot.uv_layer,
            )
            self._modal_object = obj
            self._last_progress = None
            self._job_started_at = time.perf_counter()
            self._last_progress_at = self._job_started_at
            self._max_progress_gap = 0.0
            self._progress_event_count = 0
            self._cancel_requested_at = None
            self._timer = context.window_manager.event_timer_add(
                self.TIMER_INTERVAL_SECONDS,
                window=context.window,
            )
            context.window_manager.progress_begin(0, 100)
            self._progress_started = True
            self._set_panel_progress(context, True, 0.0, "Preparing mesh...")
            context.window_manager.modal_handler_add(self)
            self.__class__._active_instance = self
            self._set_status(context, "Preparing - Esc to cancel")
        except Exception as exc:
            self._discard_transaction()
            self._cleanup_modal(context)
            _log("failed", error=type(exc).__name__, message=str(exc), object=obj.name)
            traceback.print_exc()
            self.report({"ERROR"}, "Optimization failed before it could start.")
            return {"CANCELLED"}
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if event.type == "ESC":
            if self._cancel_requested_at is None:
                self._cancel_requested_at = time.perf_counter()
            self.cancel_requested = True
            return self._advance_modal(context)
        # Blender may expose a fresh RNA wrapper for the same timer when the
        # event reaches Python, so object equality is not a reliable ownership
        # check in a real foreground window.  This operator is the sole active
        # VoluLithe job and can safely consume TIMER heartbeats while it owns
        # its modal handler.
        if event.type == "TIMER":
            return self._advance_modal(context)
        if event.type in {
            "MIDDLEMOUSE",
            "WHEELUPMOUSE",
            "WHEELDOWNMOUSE",
            "NDOF_MOTION",
            "NDOF_BUTTON_MENU",
        }:
            return {"PASS_THROUGH"}
        return {"RUNNING_MODAL"}

    def _advance_modal(self, context):
        deadline = time.perf_counter() + self.CALLBACK_BUDGET_SECONDS
        latest = None
        try:
            while latest is None or time.perf_counter() < deadline:
                try:
                    latest = next(self._steps)
                except StopIteration as completed:
                    result_verts, result_tris, uv_transfer = completed.value
                    if self.cancel_requested:
                        raise OperationCancelled("cancelled_before_commit")
                    commit = self._transaction.commit(
                        result_verts,
                        result_tris,
                        active_object=context.active_object,
                        uv_transfer=uv_transfer,
                    )
                    self._publish_success(
                        context,
                        self._modal_object,
                        commit,
                        self._report_box,
                    )
                    self._record_terminal_evidence("FINISHED")
                    self._cleanup_modal(context)
                    return {"FINISHED"}
        except OperationCancelled as exc:
            self._discard_transaction()
            _log("cancelled", stage=str(exc), object=self._modal_object.name)
            self.report({"INFO"}, "Optimization cancelled; mesh was not changed.")
            self._record_terminal_evidence("CANCELLED", stage=str(exc))
            self._cleanup_modal(context)
            return {"CANCELLED"}
        except Exception as exc:
            self._discard_transaction()
            _log(
                "failed",
                error=type(exc).__name__,
                message=str(exc),
                object=self._modal_object.name,
            )
            traceback.print_exc()
            self.report({"ERROR"}, "Optimization failed; mesh was not changed. See console for details.")
            self._record_terminal_evidence("FAILED", stage=type(exc).__name__)
            self._cleanup_modal(context)
            return {"CANCELLED"}

        if latest is not None:
            self._last_progress = latest
            self._show_progress(context, latest)
        return {"RUNNING_MODAL"}

    def cancel(self, context):
        if getattr(self, "_cancel_requested_at", None) is None:
            self._cancel_requested_at = time.perf_counter()
        self.cancel_requested = True
        self._discard_transaction()
        self._record_terminal_evidence("CANCELLED", stage="operator_cancel")
        self._cleanup_modal(context)

    def _discard_transaction(self):
        transaction = getattr(self, "_transaction", None)
        if transaction is not None and not transaction.finished:
            transaction.discard()
        steps = getattr(self, "_steps", None)
        if steps is not None:
            steps.close()

    def _cleanup_modal(self, context):
        timer = getattr(self, "_timer", None)
        if timer is not None:
            try:
                context.window_manager.event_timer_remove(timer)
            except (ReferenceError, RuntimeError):
                pass
            self._timer = None
        if getattr(self, "_progress_started", False):
            try:
                context.window_manager.progress_end()
            except (ReferenceError, RuntimeError):
                pass
            self._progress_started = False
        self._set_panel_progress(context, False)
        self._set_status(context, None)
        if self.__class__._active_instance is self:
            self.__class__._active_instance = None

    @staticmethod
    def _set_status(context, text):
        workspace = getattr(context, "workspace", None)
        if workspace is not None:
            try:
                workspace.status_text_set(text)
            except (ReferenceError, RuntimeError):
                pass

    @staticmethod
    def _set_panel_progress(context, running, factor=0.0, text=""):
        scene = getattr(context, "scene", None)
        report_state = getattr(scene, "volulithe_report", None)
        if report_state is not None:
            if running:
                report_state.update_progress(factor, text)
            else:
                report_state.end_progress()

        screen = getattr(context, "screen", None)
        if screen is None:
            window = getattr(context, "window", None)
            screen = getattr(window, "screen", None)
        for area in getattr(screen, "areas", ()):
            if area.type == "VIEW_3D":
                area.tag_redraw()

    def _show_progress(self, context, update: SimplifyProgress):
        now = time.perf_counter()
        self._max_progress_gap = max(
            self._max_progress_gap,
            now - self._last_progress_at,
        )
        self._last_progress_at = now
        self._progress_event_count += 1
        if update.target_triangles is not None:
            span = max(1, update.initial_triangles - update.target_triangles)
            percent = 100.0 * (
                update.initial_triangles - update.current_triangles
            ) / span
            percent = max(0.0, min(100.0, percent))
            detail = f"{update.current_triangles} triangles - {percent:.1f}%"
        else:
            percent = 100.0 * update.candidate_index / max(1, update.candidate_count)
            detail = (
                f"{update.current_triangles} triangles - pass {update.pass_index}, "
                f"candidate {update.candidate_index}/{update.candidate_count}"
            )
        context.window_manager.progress_update(percent)
        panel_text = f"{update.stage.replace('_', ' ').title()} - {detail}"
        self._set_panel_progress(context, True, percent / 100.0, panel_text)
        self._set_status(
            context,
            f"VoluLithe {update.stage}: {detail} - Esc to cancel",
        )

    def _record_terminal_evidence(self, status, *, stage=None):
        now = time.perf_counter()
        last_progress_at = getattr(self, "_last_progress_at", now)
        max_progress_gap = max(
            getattr(self, "_max_progress_gap", 0.0),
            now - last_progress_at,
        )
        cancel_requested_at = getattr(self, "_cancel_requested_at", None)
        self.__class__._last_job_evidence = {
            "status": status,
            "stage": stage,
            "duration_seconds": now - getattr(self, "_job_started_at", now),
            "max_progress_gap_seconds": max_progress_gap,
            "progress_event_count": getattr(self, "_progress_event_count", 0),
            "cancel_latency_seconds": (
                None
                if cancel_requested_at is None
                else now - cancel_requested_at
            ),
        }

    @classmethod
    def shutdown_active_job(cls, context=None):
        instance = cls._active_instance
        if instance is None:
            return
        instance.cancel_requested = True
        instance._discard_transaction()
        instance._cleanup_modal(context or bpy.context)

    def _publish_success(self, context, obj, commit, report_box):
        report_state = context.scene.volulithe_report
        report = report_box["report"]
        report_state.set_report(report)
        uv_transfer = report_box.get("uv_transfer")
        if uv_transfer is not None:
            report_state.set_uv_transfer(uv_transfer)
        _log(
            "completed",
            object=obj.name,
            report=asdict(report),
            shared_data_split=commit.shared_data_split,
            **({"uv_transfer": asdict(uv_transfer)} if uv_transfer is not None else {}),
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
