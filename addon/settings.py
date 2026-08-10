from __future__ import annotations

import json

import bpy

from core.contracts import SimplifyOptions, SimplifyReport


class LOWPOLY_PG_settings(bpy.types.PropertyGroup):
    optimization_mode: bpy.props.EnumProperty(
        name="Optimization Goal",
        description="Choose whether triangle count or retained volume stops optimization",
        items=(
            ("TARGET_RATIO", "Triangle Target", "Stop at the requested triangle ratio"),
            (
                "VOLUME_LIMIT",
                "Volume Limit",
                "Ignore triangle count and continue while minimum retained volume is preserved",
            ),
        ),
        default="TARGET_RATIO",
    )
    target_ratio: bpy.props.FloatProperty(
        name="Target Ratio",
        description="Requested final triangle ratio",
        default=0.50,
        min=0.000001,
        max=1.0,
        soft_min=0.05,
        subtype="FACTOR",
    )
    minimum_retained_volume_ratio: bpy.props.FloatProperty(
        name="Minimum Retained Volume",
        description="Minimum absolute closed volume retained from the original mesh",
        default=0.90,
        min=0.0,
        max=1.0,
        subtype="FACTOR",
    )
    max_total_volume_drift: bpy.props.FloatProperty(
        name="Max Total Volume Drift",
        description="Maximum accumulated absolute volume drift from the original mesh",
        default=0.01,
        min=0.0,
        max=1.0,
        subtype="FACTOR",
    )
    show_advanced: bpy.props.BoolProperty(name="Advanced", default=False)
    max_local_volume_drift: bpy.props.FloatProperty(
        name="Max Local Volume Drift",
        description="Maximum absolute volume drift for one collapse",
        default=0.005,
        min=0.0,
        max=1.0,
        subtype="FACTOR",
    )
    max_surface_distance_ratio: bpy.props.FloatProperty(
        name="Max Surface Distance",
        description="Maximum sampled surface distance as a fraction of the bounding-box diagonal",
        default=0.01,
        min=0.0,
        max=1.0,
        subtype="FACTOR",
    )
    max_normal_deviation_deg: bpy.props.FloatProperty(
        name="Max Normal Deviation (Degrees)",
        description="Maximum geometric normal deviation in degrees",
        default=25.0,
        min=0.0,
        max=180.0,
    )

    def to_options(self) -> SimplifyOptions:
        return SimplifyOptions(
            optimization_mode=str(self.optimization_mode),
            target_ratio=round(float(self.target_ratio), 6),
            minimum_retained_volume_ratio=round(
                float(self.minimum_retained_volume_ratio),
                6,
            ),
            max_local_volume_drift=round(float(self.max_local_volume_drift), 6),
            max_total_volume_drift=round(float(self.max_total_volume_drift), 6),
            max_surface_distance_ratio=round(float(self.max_surface_distance_ratio), 6),
            max_normal_deviation_deg=round(float(self.max_normal_deviation_deg), 6),
        )


class LOWPOLY_PG_report(bpy.types.PropertyGroup):
    has_report: bpy.props.BoolProperty(default=False, options={"HIDDEN", "SKIP_SAVE"})
    initial_triangles: bpy.props.IntProperty(default=0, options={"HIDDEN", "SKIP_SAVE"})
    final_triangles: bpy.props.IntProperty(default=0, options={"HIDDEN", "SKIP_SAVE"})
    optimization_mode: bpy.props.StringProperty(default="", options={"HIDDEN", "SKIP_SAVE"})
    requested_ratio: bpy.props.FloatProperty(default=1.0, options={"HIDDEN", "SKIP_SAVE"})
    minimum_retained_volume_ratio: bpy.props.FloatProperty(
        default=0.90,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    achieved_ratio: bpy.props.FloatProperty(default=1.0, options={"HIDDEN", "SKIP_SAVE"})
    accepted_collapses: bpy.props.IntProperty(default=0, options={"HIDDEN", "SKIP_SAVE"})
    final_volume_drift: bpy.props.FloatProperty(default=0.0, options={"HIDDEN", "SKIP_SAVE"})
    final_retained_volume_ratio: bpy.props.FloatProperty(
        default=1.0,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    stop_reason: bpy.props.StringProperty(default="", options={"HIDDEN", "SKIP_SAVE"})
    rejected_by_reason_json: bpy.props.StringProperty(default="{}", options={"HIDDEN", "SKIP_SAVE"})
    warnings_json: bpy.props.StringProperty(default="[]", options={"HIDDEN", "SKIP_SAVE"})

    def clear(self) -> None:
        self.has_report = False

    def set_report(self, report: SimplifyReport) -> None:
        self.initial_triangles = report.initial_triangles
        self.final_triangles = report.final_triangles
        self.optimization_mode = report.optimization_mode
        self.requested_ratio = report.requested_ratio
        self.minimum_retained_volume_ratio = report.minimum_retained_volume_ratio
        self.achieved_ratio = report.achieved_ratio
        self.accepted_collapses = report.accepted_collapses
        self.final_volume_drift = report.final_volume_drift
        self.final_retained_volume_ratio = report.final_retained_volume_ratio
        self.stop_reason = report.stop_reason
        self.rejected_by_reason_json = json.dumps(report.rejected_by_reason, sort_keys=True)
        self.warnings_json = json.dumps(report.warnings)
        self.has_report = True
