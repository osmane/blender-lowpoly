from __future__ import annotations

import json

import bpy


def _draw_rejections(box, report) -> None:
    rejected = json.loads(report.rejected_by_reason_json)
    if not rejected:
        return
    column = box.column(align=True)
    column.label(text="Rejected candidates:")
    for reason, count in sorted(rejected.items()):
        column.label(text=f"{reason}: {count}")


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

        if settings.open_mesh_enabled:
            note = layout.box()
            note.label(text="Open Mesh mode is active", icon="MOD_EDGESPLIT")
            note.label(text="Its settings live in the Open Mesh panel")

        body = layout.column()
        body.enabled = not settings.open_mesh_enabled

        body.prop(settings, "optimization_mode", expand=True)
        if settings.optimization_mode == "VOLUME_LIMIT":
            body.prop(settings, "max_local_volume_drift")
            body.prop(settings, "max_total_volume_drift")
            body.label(text="Triangle count is not used as a stop target", icon="INFO")
            body.label(
                text="Accumulated volume is checked per candidate and after each pass",
                icon="INFO",
            )
        else:
            body.prop(settings, "target_ratio")
            body.prop(settings, "max_total_volume_drift")

        body.separator()
        body.prop(settings, "simplify_primitive")
        if settings.simplify_primitive == "REMOVAL":
            body.label(text="Sharp edges resist vertex removal", icon="INFO")
        else:
            body.label(
                text="Merged vertices stay on the original surface",
                icon="INFO",
            )
            if (
                settings.optimization_mode == "VOLUME_LIMIT"
                and not settings.preserve_surface_shape
            ):
                # Section 6.2: the volume budget alone does not protect corners,
                # and Volume Limit is the only mode where the gate can be off.
                body.label(
                    text="Enable Preserve Surface Shape to protect sharp corners",
                    icon="ERROR",
                )

        row = body.row(align=True)
        row.prop(
            settings,
            "show_advanced",
            text="Advanced / Shape Protection"
            if settings.optimization_mode == "VOLUME_LIMIT"
            else "Advanced",
            icon="TRIA_DOWN" if settings.show_advanced else "TRIA_RIGHT",
            emboss=False,
        )
        if settings.show_advanced:
            box = body.box()
            if settings.optimization_mode == "VOLUME_LIMIT":
                box.label(text="Shape Protection", icon="MODIFIER")
                box.prop(settings, "preserve_surface_shape")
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

        layout.separator()
        layout.operator("object.volulithe_optimize", icon="MOD_DECIM")

        if not report.has_report:
            return

        box = layout.box()
        box.label(text="Last Result", icon="CHECKMARK")
        box.label(text=f"Triangles: {report.initial_triangles} → {report.final_triangles}")
        if report.simplify_primitive != "REMOVAL":
            box.label(
                text=(
                    "Removed / fused vertices: "
                    f"{report.accepted_removals} / {report.accepted_fuses}"
                )
            )
        if report.open_mesh_enabled:
            if report.filled_loop_count:
                # Mode B ran the closed pipeline on a capped mesh, so the closed
                # volume budget is the number that actually constrained it.
                box.label(
                    text=(
                        "Temporary hole fill: "
                        f"{report.filled_loop_count} loops, "
                        f"{report.virtual_triangle_count} virtual triangles"
                    ),
                    icon="MESH_CIRCLE",
                )
                box.label(
                    text=(
                        "Volume drift: "
                        f"{report.final_volume_drift:.4%} "
                        f"(limit {report.max_total_volume_drift:.4%})"
                    )
                )
            else:
                # An open mesh has no meaningful volume percentage; the
                # displacement budget and boundary counters take its place.
                box.label(
                    text=(
                        "Total displacement: "
                        f"{report.open_total_displacement_ratio:.4%} "
                        f"(limit {report.max_open_total_volume_ratio:.4%})"
                    )
                )
                box.label(
                    text=(
                        "Max local displacement: "
                        f"{report.open_max_local_displacement_ratio:.4%} of BBox "
                        f"(limit {report.max_open_local_displacement_ratio:.4%})"
                    )
                )
                if report.skipped_loop_count:
                    box.label(
                        text=f"Skipped fill loops: {report.skipped_loop_count}",
                        icon="INFO",
                    )
            box.label(
                text=(
                    "Boundary vertices locked / removed: "
                    f"{report.boundary_locked_count} / {report.boundary_removed_count}"
                )
            )
            if report.boundary_mode == "SIMPLIFY":
                box.label(
                    text=(
                        "Boundary chord limit: "
                        f"{report.max_boundary_distance_ratio:.4%} of BBox"
                    )
                )
            if report.max_sampled_surface_distance_ratio >= 0.0:
                box.label(
                    text=(
                        "Accepted max sampled distance: "
                        f"{report.max_sampled_surface_distance_ratio:.4%} of BBox"
                    )
                )
            box.label(text=f"Achieved: {report.achieved_ratio:.1%}")
            box.label(text=f"Committed removals: {report.committed_removals}")
            box.label(text=f"Stop: {report.stop_reason}")
            _draw_rejections(box, report)
            return

        if report.optimization_mode == "VOLUME_LIMIT":
            box.label(text=f"Retained volume: {report.final_retained_volume_ratio:.4%}")
            box.label(text=f"Local-drift limit: {report.max_local_volume_drift:.4%}")
            box.label(text=f"Total-drift limit: {report.max_total_volume_drift:.4%}")
            box.label(
                text=(
                    "Completed / accepted passes: "
                    f"{report.completed_passes} / {report.accepted_passes}"
                )
            )
            box.label(
                text=(
                    "Attempted / committed removals: "
                    f"{report.attempted_removals} / {report.committed_removals}"
                )
            )
            if report.recovery_status == "salvaged":
                box.label(
                    text=f"Recovered prefix: {report.salvaged_prefix_length}",
                    icon="RECOVER_LAST",
                )
            elif report.recovery_status not in ("", "not_needed"):
                box.label(text=f"Recovery: {report.recovery_status}", icon="INFO")
            if not report.preserve_surface_shape:
                box.label(text="Surface shape gates: Off")
            else:
                box.label(
                    text=(
                        "Surface distance / BBox: "
                        f"{report.max_surface_distance_ratio:.4%}"
                    )
                )
                box.label(
                    text=(
                        "Normal / min angle: "
                        f"{report.max_normal_deviation_deg:.1f} / "
                        f"{report.min_triangle_angle_deg:.1f} degrees"
                    )
                )
                if report.max_sampled_surface_distance_ratio >= 0.0:
                    box.label(
                        text=(
                            "Accepted max sampled distance: "
                            f"{report.max_sampled_surface_distance_ratio:.4%} of BBox"
                        )
                    )
                if report.max_sampled_normal_deviation_deg >= 0.0:
                    box.label(
                        text=(
                            "Accepted max sampled normal: "
                            f"{report.max_sampled_normal_deviation_deg:.2f} degrees"
                        )
                    )
        else:
            box.label(text=f"Requested: {report.requested_ratio:.1%}")
        box.label(text=f"Achieved: {report.achieved_ratio:.1%}")
        box.label(text=f"Committed removals: {report.committed_removals}")
        box.label(text=f"Volume drift: {report.final_volume_drift:.4%}")
        box.label(text=f"Stop: {report.stop_reason}")
        _draw_rejections(box, report)


class VOLULITHE_PT_open_mesh(bpy.types.Panel):
    """Mode A: bound each removal by its local displacement, not by a global volume."""

    bl_label = "Open Mesh"
    bl_idname = "VOLULITHE_PT_open_mesh"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "VoluLithe"
    bl_order = 1
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        settings = context.scene.volulithe_settings

        layout.prop(settings, "open_mesh_enabled")
        if not settings.open_mesh_enabled:
            layout.label(text="Simplifies meshes that have boundary edges", icon="INFO")
            return

        if settings.simplify_primitive != "REMOVAL":
            # A boundary edge carries one face, so a merge across it cannot even
            # be simulated yet; the operator falls back and says so.
            layout.label(
                text="Open Mesh currently supports vertex removal only",
                icon="INFO",
            )

        layout.prop(settings, "open_goal", expand=True)
        if settings.open_goal == "TARGET_RATIO":
            layout.prop(settings, "target_ratio")
        else:
            layout.label(text="Triangle count is not used as a stop target", icon="INFO")
        layout.prop(settings, "max_open_local_displacement_ratio")
        layout.prop(settings, "max_open_total_volume_ratio")
        layout.label(text="Both limits are relative to the BBox diagonal", icon="INFO")
        layout.prop(settings, "boundary_mode", expand=True)
        if settings.boundary_mode == "SIMPLIFY":
            layout.prop(settings, "max_boundary_distance_ratio")
            layout.label(text="Boundary loops stay closed but lose vertices", icon="INFO")
        else:
            layout.label(text="Boundary vertices are never removed", icon="LOCKED")

        row = layout.row(align=True)
        row.prop(
            settings,
            "show_open_advanced",
            text="Advanced / Shape Protection",
            icon="TRIA_DOWN" if settings.show_open_advanced else "TRIA_RIGHT",
            emboss=False,
        )
        if settings.show_open_advanced:
            box = layout.box()
            box.label(text="Shape Protection", icon="MODIFIER")
            box.prop(settings, "preserve_surface_shape")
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

        layout.separator()
        layout.operator("object.volulithe_optimize", icon="MOD_DECIM")
