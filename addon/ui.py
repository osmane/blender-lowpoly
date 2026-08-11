from __future__ import annotations

import json

import bpy


class LOWPOLY_PT_main(bpy.types.Panel):
    bl_label = "Low-Poly Optimizer"
    bl_idname = "LOWPOLY_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Low-Poly"

    def draw(self, context):
        layout = self.layout
        settings = context.scene.low_poly_settings
        report = context.scene.low_poly_report

        layout.prop(settings, "optimization_mode", expand=True)
        if settings.optimization_mode == "VOLUME_LIMIT":
            layout.prop(settings, "max_local_volume_drift")
            layout.prop(settings, "max_total_volume_drift")
            layout.label(text="Triangle count is not used as a stop target", icon="INFO")
            layout.label(
                text="Accumulated volume is checked per candidate and after each pass",
                icon="INFO",
            )
        else:
            layout.prop(settings, "target_ratio")
            layout.prop(settings, "max_total_volume_drift")

        row = layout.row(align=True)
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
            box = layout.box()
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
        layout.operator("object.low_poly_optimize", icon="MOD_DECIM")

        if report.has_report:
            box = layout.box()
            box.label(text="Last Result", icon="CHECKMARK")
            box.label(text=f"Triangles: {report.initial_triangles} → {report.final_triangles}")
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
            rejected = json.loads(report.rejected_by_reason_json)
            if rejected:
                column = box.column(align=True)
                column.label(text="Rejected candidates:")
                for reason, count in sorted(rejected.items()):
                    column.label(text=f"{reason}: {count}")
