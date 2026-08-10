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
            layout.prop(settings, "minimum_retained_volume_ratio")
            layout.label(text="Triangle count is not used as a stop target", icon="INFO")
            layout.label(text="Only topology and the volume floor are enforced", icon="ERROR")
        else:
            layout.prop(settings, "target_ratio")
            layout.prop(settings, "max_total_volume_drift")

        if settings.optimization_mode == "TARGET_RATIO":
            row = layout.row(align=True)
            row.prop(
                settings,
                "show_advanced",
                text="Advanced",
                icon="TRIA_DOWN" if settings.show_advanced else "TRIA_RIGHT",
                emboss=False,
            )
            if settings.show_advanced:
                box = layout.box()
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
                box.label(text=f"Minimum volume: {report.minimum_retained_volume_ratio:.1%}")
                box.label(text=f"Retained volume: {report.final_retained_volume_ratio:.4%}")
            else:
                box.label(text=f"Requested: {report.requested_ratio:.1%}")
            box.label(text=f"Achieved: {report.achieved_ratio:.1%}")
            box.label(text=f"Accepted collapses: {report.accepted_collapses}")
            box.label(text=f"Volume drift: {report.final_volume_drift:.4%}")
            box.label(text=f"Stop: {report.stop_reason}")
            rejected = json.loads(report.rejected_by_reason_json)
            if rejected:
                column = box.column(align=True)
                column.label(text="Rejected candidates:")
                for reason, count in sorted(rejected.items()):
                    column.label(text=f"{reason}: {count}")
