from __future__ import annotations

import json

import bpy

from core.contracts import SimplifyOptions, SimplifyReport


class LOWPOLY_PG_settings(bpy.types.PropertyGroup):
    optimization_mode: bpy.props.EnumProperty(
        name="Optimization Goal",
        description="Choose triangle targeting or two-stage volume-limited simplification",
        items=(
            ("TARGET_RATIO", "Triangle Target", "Stop at the requested triangle ratio"),
            (
                "VOLUME_LIMIT",
                "Volume Limit",
                "Prioritize one collapse in independent regions, then enforce total volume drift",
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
        description="Deprecated compatibility value; not used by Volume Limit mode",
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
    limit_volume_change_per_collapse: bpy.props.BoolProperty(
        name="Limit Volume Change Per Collapse",
        description=(
            "Deprecated compatibility toggle; the independent-region limit is "
            "always active in Volume Limit mode"
        ),
        default=False,
    )
    preserve_surface_shape: bpy.props.BoolProperty(
        name="Preserve Surface Shape",
        description=(
            "Enable normal-flip, minimum-triangle-quality, sampled surface-distance, "
            "and normal-deviation gates in Volume Limit mode"
        ),
        default=False,
    )
    max_local_volume_drift: bpy.props.FloatProperty(
        name="Max Volume Change Per Independent Region",
        description=(
            "Maximum absolute volume change for the priority collapse in one "
            "independent region, as a fraction of initial absolute volume"
        ),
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
            limit_volume_change_per_collapse=bool(
                self.limit_volume_change_per_collapse
            ),
            preserve_surface_shape=bool(self.preserve_surface_shape),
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
    preserve_surface_shape: bpy.props.BoolProperty(
        default=False,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    max_local_volume_drift: bpy.props.FloatProperty(
        default=0.005,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    max_total_volume_drift: bpy.props.FloatProperty(
        default=0.01,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    max_surface_distance_ratio: bpy.props.FloatProperty(
        default=0.01,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    max_normal_deviation_deg: bpy.props.FloatProperty(
        default=25.0,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    min_triangle_angle_deg: bpy.props.FloatProperty(
        default=5.0,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    max_sampled_surface_distance_ratio: bpy.props.FloatProperty(
        default=-1.0,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    max_sampled_normal_deviation_deg: bpy.props.FloatProperty(
        default=-1.0,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    achieved_ratio: bpy.props.FloatProperty(default=1.0, options={"HIDDEN", "SKIP_SAVE"})
    accepted_collapses: bpy.props.IntProperty(default=0, options={"HIDDEN", "SKIP_SAVE"})
    accepted_priority_collapses: bpy.props.IntProperty(
        default=0,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    accepted_total_collapses: bpy.props.IntProperty(
        default=0,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    adjacency_deferred_candidates: bpy.props.IntProperty(
        default=0,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    local_limit_deferred_candidates: bpy.props.IntProperty(
        default=0,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    region_lock_rejections: bpy.props.IntProperty(
        default=0,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    independent_region_pass_complete: bpy.props.BoolProperty(
        default=False,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    priority_exceeded_total_limit: bpy.props.BoolProperty(
        default=False,
        options={"HIDDEN", "SKIP_SAVE"},
    )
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
        self.preserve_surface_shape = report.preserve_surface_shape
        self.max_local_volume_drift = report.max_local_volume_drift
        self.max_total_volume_drift = report.max_total_volume_drift
        self.max_surface_distance_ratio = report.max_surface_distance_ratio
        self.max_normal_deviation_deg = report.max_normal_deviation_deg
        self.min_triangle_angle_deg = report.min_triangle_angle_deg
        self.max_sampled_surface_distance_ratio = (
            -1.0
            if report.max_sampled_surface_distance_ratio is None
            else report.max_sampled_surface_distance_ratio
        )
        self.max_sampled_normal_deviation_deg = (
            -1.0
            if report.max_sampled_normal_deviation_deg is None
            else report.max_sampled_normal_deviation_deg
        )
        self.achieved_ratio = report.achieved_ratio
        self.accepted_collapses = report.accepted_collapses
        self.accepted_priority_collapses = report.accepted_priority_collapses
        self.accepted_total_collapses = report.accepted_total_collapses
        self.adjacency_deferred_candidates = report.adjacency_deferred_candidates
        self.local_limit_deferred_candidates = report.local_limit_deferred_candidates
        self.region_lock_rejections = report.region_lock_rejections
        self.independent_region_pass_complete = report.independent_region_pass_complete
        self.priority_exceeded_total_limit = report.priority_exceeded_total_limit
        self.final_volume_drift = report.final_volume_drift
        self.final_retained_volume_ratio = report.final_retained_volume_ratio
        self.stop_reason = report.stop_reason
        self.rejected_by_reason_json = json.dumps(report.rejected_by_reason, sort_keys=True)
        self.warnings_json = json.dumps(report.warnings)
        self.has_report = True
