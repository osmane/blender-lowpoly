from __future__ import annotations

import json

import bpy

from core.contracts import SimplifyOptions, SimplifyReport


class VOLULITHE_PG_settings(bpy.types.PropertyGroup):
    optimization_mode: bpy.props.EnumProperty(
        name="Optimization Goal",
        description="Choose a triangle target or pass-based volume-limited vertex removal",
        items=(
            ("TARGET_RATIO", "Triangle Target", "Stop at the requested triangle ratio"),
            (
                "VOLUME_LIMIT",
                "Volume Limit",
                "Run removal passes until progress or the total volume limit stops them",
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
    max_total_volume_drift: bpy.props.FloatProperty(
        name="Max Total Volume Drift",
        description="Maximum accumulated absolute volume drift from the original mesh",
        default=0.01,
        min=0.0,
        max=1.0,
        subtype="FACTOR",
    )
    show_advanced: bpy.props.BoolProperty(name="Advanced", default=False)
    preserve_surface_shape: bpy.props.BoolProperty(
        name="Preserve Surface Shape",
        description=(
            "Enable sampled surface-distance and normal-deviation gates in Volume Limit mode"
        ),
        default=False,
    )
    max_local_volume_drift: bpy.props.FloatProperty(
        name="Max Local Volume Drift",
        description=(
            "Maximum absolute volume change for one vertex removal as a fraction "
            "of the original absolute volume"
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
            preserve_surface_shape=bool(self.preserve_surface_shape),
            max_local_volume_drift=round(float(self.max_local_volume_drift), 6),
            max_total_volume_drift=round(float(self.max_total_volume_drift), 6),
            max_surface_distance_ratio=round(float(self.max_surface_distance_ratio), 6),
            max_normal_deviation_deg=round(float(self.max_normal_deviation_deg), 6),
        )


class VOLULITHE_PG_report(bpy.types.PropertyGroup):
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
    attempted_removals: bpy.props.IntProperty(
        default=0,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    committed_removals: bpy.props.IntProperty(
        default=0,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    replayed_removals: bpy.props.IntProperty(
        default=0,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    salvaged_prefix_length: bpy.props.IntProperty(
        default=0,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    completed_passes: bpy.props.IntProperty(
        default=0,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    accepted_passes: bpy.props.IntProperty(
        default=0,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    rollback_count: bpy.props.IntProperty(
        default=0,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    recovery_status: bpy.props.StringProperty(default="", options={"HIDDEN", "SKIP_SAVE"})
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
        self.attempted_removals = report.attempted_removals
        self.committed_removals = report.committed_removals
        self.replayed_removals = report.replayed_removals
        self.salvaged_prefix_length = report.salvaged_prefix_length
        self.completed_passes = report.completed_passes
        self.accepted_passes = report.accepted_passes
        self.rollback_count = report.rollback_count
        self.recovery_status = report.recovery_status
        self.final_volume_drift = report.final_volume_drift
        self.final_retained_volume_ratio = report.final_retained_volume_ratio
        self.stop_reason = report.stop_reason
        self.rejected_by_reason_json = json.dumps(report.rejected_by_reason, sort_keys=True)
        self.warnings_json = json.dumps(report.warnings)
        self.has_report = True
