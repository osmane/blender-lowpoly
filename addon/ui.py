from __future__ import annotations

import json

import bpy


_METHOD_LABELS = {
    "REMOVAL": "Remove Vertex",
    "FUSE": "Fuse",
    "BOTH": "Automatic",
}


def _draw_rejections(box, report) -> None:
    rejected = json.loads(report.rejected_by_reason_json)
    if not rejected:
        return
    column = box.column(align=True)
    column.label(text="Rejected candidates:")
    for reason, count in sorted(rejected.items()):
        column.label(text=f"{reason}: {count}")


def _draw_result(layout, report) -> None:
    if not report.has_report:
        layout.label(text="No optimization has been run yet", icon="INFO")
        return

    mesh_type = "Open Mesh" if report.open_mesh_enabled else "Closed Mesh"
    method = _METHOD_LABELS.get(report.simplify_primitive, report.simplify_primitive)
    layout.label(text=f"{mesh_type} • {method}", icon="CHECKMARK")
    layout.label(text=f"Triangles: {report.initial_triangles} → {report.final_triangles}")
    if report.uv_layer_preserved:
        layout.label(text=f"UV layer preserved: {report.uv_layer_name}", icon="UV")
        layout.label(
            text=(
                "UV charts / seams / guarded vertices: "
                f"{report.uv_chart_count} / {report.uv_seam_edge_count} / "
                f"{report.uv_guard_vertex_count}"
            )
        )
        layout.label(text=f"Transferred UV corners: {report.uv_transfer_corner_count}")
    if report.simplify_primitive != "REMOVAL":
        layout.label(
            text=(
                "Removed / fused vertices: "
                f"{report.accepted_removals} / {report.accepted_fuses}"
            )
        )
    if report.open_mesh_enabled:
        if report.filled_loop_count:
            # Mode B ran the closed pipeline on a capped mesh, so the closed
            # volume budget is the number that actually constrained it.
            layout.label(
                text=(
                    "Temporary hole fill: "
                    f"{report.filled_loop_count} loops, "
                    f"{report.virtual_triangle_count} virtual triangles"
                ),
                icon="MESH_CIRCLE",
            )
            layout.label(
                text=(
                    "Volume drift: "
                    f"{report.final_volume_drift:.4%} "
                    f"(limit {report.max_total_volume_drift:.4%})"
                )
            )
        else:
            # An open mesh has no meaningful volume percentage; the
            # displacement budget and boundary counters take its place.
            layout.label(
                text=(
                    "Total displacement: "
                    f"{report.open_total_displacement_ratio:.4%} "
                    f"(limit {report.max_open_total_volume_ratio:.4%})"
                )
            )
            layout.label(
                text=(
                    "Max local displacement: "
                    f"{report.open_max_local_displacement_ratio:.4%} of BBox "
                    f"(limit {report.max_open_local_displacement_ratio:.4%})"
                )
            )
            if report.skipped_loop_count:
                layout.label(
                    text=f"Skipped fill loops: {report.skipped_loop_count}",
                    icon="INFO",
                )
        layout.label(
            text=(
                "Boundary vertices locked / removed: "
                f"{report.boundary_locked_count} / {report.boundary_removed_count}"
            )
        )
        if report.boundary_mode == "SIMPLIFY":
            layout.label(
                text=(
                    "Boundary chord limit: "
                    f"{report.max_boundary_distance_ratio:.4%} of BBox"
                )
            )
        if report.max_sampled_surface_distance_ratio >= 0.0:
            layout.label(
                text=(
                    "Accepted max sampled distance: "
                    f"{report.max_sampled_surface_distance_ratio:.4%} of BBox"
                )
            )
        layout.label(text=f"Achieved: {report.achieved_ratio:.1%}")
        layout.label(text=f"Committed removals: {report.committed_removals}")
        layout.label(text=f"Stop: {report.stop_reason}")
        _draw_rejections(layout, report)
        return

    if report.optimization_mode == "VOLUME_LIMIT":
        layout.label(text=f"Retained volume: {report.final_retained_volume_ratio:.4%}")
        layout.label(text=f"Local-drift limit: {report.max_local_volume_drift:.4%}")
        layout.label(text=f"Total-drift limit: {report.max_total_volume_drift:.4%}")
        layout.label(
            text=(
                "Completed / accepted passes: "
                f"{report.completed_passes} / {report.accepted_passes}"
            )
        )
        layout.label(
            text=(
                "Attempted / committed removals: "
                f"{report.attempted_removals} / {report.committed_removals}"
            )
        )
        if report.recovery_status == "salvaged":
            layout.label(
                text=f"Recovered prefix: {report.salvaged_prefix_length}",
                icon="RECOVER_LAST",
            )
        elif report.recovery_status not in ("", "not_needed"):
            layout.label(text=f"Recovery: {report.recovery_status}", icon="INFO")
        if not report.preserve_surface_shape:
            layout.label(text="Surface shape gates: Off")
        else:
            layout.label(
                text=(
                    "Surface distance / BBox: "
                    f"{report.max_surface_distance_ratio:.4%}"
                )
            )
            layout.label(
                text=(
                    "Normal / min angle: "
                    f"{report.max_normal_deviation_deg:.1f} / "
                    f"{report.min_triangle_angle_deg:.1f} degrees"
                )
            )
            if report.max_sampled_surface_distance_ratio >= 0.0:
                layout.label(
                    text=(
                        "Accepted max sampled distance: "
                        f"{report.max_sampled_surface_distance_ratio:.4%} of BBox"
                    )
                )
            if report.max_sampled_normal_deviation_deg >= 0.0:
                layout.label(
                    text=(
                        "Accepted max sampled normal: "
                        f"{report.max_sampled_normal_deviation_deg:.2f} degrees"
                    )
                )
    else:
        layout.label(text=f"Requested: {report.requested_ratio:.1%}")
    layout.label(text=f"Achieved: {report.achieved_ratio:.1%}")
    layout.label(text=f"Committed removals: {report.committed_removals}")
    layout.label(text=f"Volume drift: {report.final_volume_drift:.4%}")
    layout.label(text=f"Stop: {report.stop_reason}")
    _draw_rejections(layout, report)


def _draw_mesh_type(layout, settings) -> None:
    layout.label(text="Mesh Type")
    layout.prop(settings, "mesh_type", expand=True)


def _draw_method(layout, settings, *, open_mode: bool) -> None:
    layout.label(text="Method")
    layout.prop(settings, "simplify_primitive", text="")
    if settings.simplify_primitive == "REMOVAL":
        layout.label(text="Sharp edges resist vertex removal", icon="INFO")
        return
    layout.label(text="Merged vertices stay on the original surface", icon="INFO")
    volume_limit = (
        settings.open_goal == "DISPLACEMENT_LIMIT"
        if open_mode
        else settings.optimization_mode == "VOLUME_LIMIT"
    )
    if volume_limit and not settings.preserve_surface_shape:
        layout.label(
            text="Enable Preserve Surface Shape to protect sharp corners",
            icon="ERROR",
        )


def _draw_shape_protection(layout, settings, *, open_mode: bool) -> None:
    show_property = "show_open_advanced" if open_mode else "show_advanced"
    expanded = getattr(settings, show_property)
    row = layout.row(align=True)
    row.prop(
        settings,
        show_property,
        text="Advanced / Shape Protection"
        if open_mode or settings.optimization_mode == "VOLUME_LIMIT"
        else "Advanced",
        icon="TRIA_DOWN" if expanded else "TRIA_RIGHT",
        emboss=False,
    )
    if not expanded:
        return

    box = layout.box()
    box.label(text="Shape Protection", icon="MODIFIER")
    if open_mode or settings.optimization_mode == "VOLUME_LIMIT":
        box.prop(settings, "preserve_surface_shape")
    if open_mode:
        if settings.open_goal == "TARGET_RATIO" or settings.preserve_surface_shape:
            box.prop(settings, "max_surface_distance_ratio")
            box.prop(settings, "max_normal_deviation_deg")
            box.label(text="Minimum triangle angle: 5 degrees", icon="INFO")
        box.separator()
        box.label(text="Temporary Hole Fill", icon="MESH_CIRCLE")
        box.prop(settings, "temp_hole_fill")
        if settings.temp_hole_fill:
            box.prop(settings, "max_fill_loop_edges")
            box.prop(settings, "max_local_volume_drift")
            box.prop(settings, "max_total_volume_drift")
            box.label(text="Capped meshes use the closed volume budget", icon="INFO")
            box.label(text="Sheet-like inputs fall back to the local criterion", icon="INFO")
        return

    if settings.optimization_mode == "VOLUME_LIMIT":
        if settings.preserve_surface_shape:
            box.prop(settings, "max_surface_distance_ratio")
            box.label(text="Distance is relative to the BBox diagonal", icon="INFO")
            box.prop(settings, "max_normal_deviation_deg")
            box.label(text="Minimum triangle angle: 5 degrees", icon="INFO")
    else:
        box.prop(settings, "max_local_volume_drift")
        box.prop(settings, "max_surface_distance_ratio")
        box.label(text="Distance is relative to the BBox diagonal", icon="INFO")
        box.prop(settings, "max_normal_deviation_deg")


def _draw_closed_settings(layout, settings) -> None:
    layout.label(text="Goal")
    layout.prop(settings, "optimization_mode", expand=True)
    if settings.optimization_mode == "VOLUME_LIMIT":
        layout.label(text="Triangle count is not used as a stop target", icon="INFO")
    else:
        layout.prop(settings, "target_ratio")
    layout.separator()
    _draw_method(layout, settings, open_mode=False)
    layout.separator()
    layout.label(text="Constraints")
    if settings.optimization_mode == "VOLUME_LIMIT":
        layout.prop(settings, "max_local_volume_drift")
        layout.prop(settings, "max_total_volume_drift")
        layout.label(
            text="Accumulated volume is checked per candidate and after each pass",
            icon="INFO",
        )
    else:
        layout.prop(settings, "max_total_volume_drift")
    _draw_shape_protection(layout, settings, open_mode=False)


def _draw_open_settings(layout, settings) -> None:
    layout.label(text="Goal")
    layout.prop(settings, "open_goal", expand=True)
    if settings.open_goal == "TARGET_RATIO":
        layout.prop(settings, "target_ratio")
    else:
        layout.label(text="Triangle count is not used as a stop target", icon="INFO")
    layout.separator()
    _draw_method(layout, settings, open_mode=True)
    layout.separator()
    layout.label(text="Constraints")
    layout.prop(settings, "max_open_local_displacement_ratio")
    layout.prop(settings, "max_open_total_volume_ratio")
    layout.label(text="Both limits are relative to the BBox diagonal", icon="INFO")
    layout.label(text="Boundary")
    layout.prop(settings, "boundary_mode", expand=True)
    if settings.boundary_mode == "SIMPLIFY":
        layout.prop(settings, "max_boundary_distance_ratio")
        layout.label(text="Boundary loops stay closed but lose vertices", icon="INFO")
    else:
        layout.label(text="Boundary vertices are never removed", icon="LOCKED")
    _draw_shape_protection(layout, settings, open_mode=True)


class VOLULITHE_PT_main(bpy.types.Panel):
    bl_label = "VoluLithe"
    bl_idname = "VOLULITHE_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "VoluLithe"
    bl_order = 0

    def draw(self, context):
        layout = self.layout
        settings = context.scene.volulithe_settings
        report = context.scene.volulithe_report
        if context.scene.get("volulithe_phase10_instruction"):
            test_box = layout.box()
            test_box.label(text="Phase 10 test mode is active", icon="EXPERIMENTAL")
            test_box.label(text="Follow the status-bar instruction")
        content = layout.column()
        content.enabled = not report.is_running
        _draw_mesh_type(content, settings)
        content.separator()
        if settings.open_mesh_enabled:
            _draw_open_settings(content, settings)
        else:
            _draw_closed_settings(content, settings)
        content.separator()
        content.operator_context = "INVOKE_DEFAULT"
        action = content.row()
        action.enabled = not report.is_running
        action.operator("object.volulithe_optimize", icon="MOD_DECIM")

        if report.is_running:
            progress = layout.box()
            progress.label(text="Optimization in progress", icon="TIME")
            progress.progress(
                factor=report.progress_factor,
                type="BAR",
                text=report.progress_text,
            )
            progress.label(text="Press Esc to cancel safely", icon="EVENT_ESC")


class VOLULITHE_PT_result(bpy.types.Panel):
    bl_label = "Last Result"
    bl_idname = "VOLULITHE_PT_result"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "VoluLithe"
    bl_order = 1

    def draw(self, context):
        _draw_result(self.layout, context.scene.volulithe_report)
