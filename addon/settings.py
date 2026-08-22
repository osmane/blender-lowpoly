from __future__ import annotations

import json

import bpy

from core.contracts import SimplifyOptions, SimplifyReport


def _primitive_changed(self, context) -> None:
    """Handoff section 6.2: leaving vertex removal switches shape protection on.

    Measured on the 4x4 cube: with the gate off a merge takes three of the eight
    corners off without ever reaching the volume budget, because cutting a
    corner is cheap in volume and expensive in shape.  The user may still turn
    it back off; the report then carries the fuse_without_surface_gate warning.
    """

    if self.simplify_primitive != "REMOVAL":
        self.preserve_surface_shape = True


def _get_mesh_type(self) -> int:
    """Expose the legacy bool as a two-mode enum without storing new state."""

    return 1 if self.open_mesh_enabled else 0


def _set_mesh_type(self, value: int) -> None:
    self.open_mesh_enabled = int(value) == 1


class VOLULITHE_PG_settings(bpy.types.PropertyGroup):
    mesh_type: bpy.props.EnumProperty(
        name="Mesh Type",
        description="Choose the topology class of the input mesh",
        items=(
            (
                "CLOSED",
                "Closed Mesh",
                "Optimize a watertight mesh with volume-aware constraints",
                0,
                0,
            ),
            (
                "OPEN",
                "Open Mesh",
                "Optimize a manifold mesh that has boundary edges",
                0,
                1,
            ),
        ),
        get=_get_mesh_type,
        set=_set_mesh_type,
    )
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
    simplify_primitive: bpy.props.EnumProperty(
        name="Method",
        description="Which local operation is applied to each vertex",
        items=(
            (
                "REMOVAL",
                "Remove Vertex",
                "Drop the vertex and retriangulate the hole it leaves",
            ),
            (
                "FUSE",
                "Fuse",
                "Weld the vertex onto its best matching neighbour; every "
                "surviving vertex stays on the original surface",
            ),
            (
                "BOTH",
                "Automatic",
                "Per vertex, apply the admissible operation with lower local error",
            ),
        ),
        default="REMOVAL",
        update=_primitive_changed,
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

    # --- Open Mesh (Phase 4) ------------------------------------------------
    open_mesh_enabled: bpy.props.BoolProperty(
        name="Open Mesh Mode",
        description=(
            "Simplify meshes that have boundary edges using the local "
            "displacement criterion instead of the closed volume budget"
        ),
        default=False,
    )
    open_goal: bpy.props.EnumProperty(
        name="Open Mesh Goal",
        description="Choose a triangle target or run until the displacement budget stops",
        items=(
            ("TARGET_RATIO", "Triangle Target", "Stop at the requested triangle ratio"),
            (
                "DISPLACEMENT_LIMIT",
                "Displacement Limit",
                "Run removal passes until progress or the displacement budget stops them",
            ),
        ),
        default="TARGET_RATIO",
    )
    max_open_local_displacement_ratio: bpy.props.FloatProperty(
        name="Max Local Displacement",
        description=(
            "Maximum mean displacement height of one vertex removal "
            "(patch volume change divided by patch area) as a fraction of the "
            "bounding-box diagonal"
        ),
        default=0.005,
        min=0.0,
        max=1.0,
        soft_max=0.05,
        precision=5,
        subtype="FACTOR",
    )
    max_open_total_volume_ratio: bpy.props.FloatProperty(
        name="Max Total Displacement",
        description=(
            "Maximum accumulated signed volume change divided by "
            "(initial surface area x bounding-box diagonal)"
        ),
        default=0.005,
        min=0.0,
        max=1.0,
        soft_max=0.1,
        precision=5,
        subtype="FACTOR",
    )
    boundary_mode: bpy.props.EnumProperty(
        name="Boundary",
        description="How boundary vertices are treated",
        items=(
            ("PRESERVE", "Preserve", "Boundary vertices are never removed"),
            (
                "SIMPLIFY",
                "Simplify",
                "Boundary vertices may be removed while their loop stays closed",
            ),
        ),
        default="PRESERVE",
    )
    max_boundary_distance_ratio: bpy.props.FloatProperty(
        name="Max Boundary Distance",
        description=(
            "Maximum distance from a removed boundary vertex to the chord of "
            "its neighbours, as a fraction of the bounding-box diagonal"
        ),
        default=0.005,
        min=0.0,
        max=1.0,
        soft_max=0.05,
        precision=5,
        subtype="FACTOR",
    )
    temp_hole_fill: bpy.props.BoolProperty(
        name="Temporary Hole Fill",
        description=(
            "Cap small boundary loops with virtual geometry, run the closed "
            "pipeline, then strip the caps again"
        ),
        default=False,
    )
    max_fill_loop_edges: bpy.props.IntProperty(
        name="Max Fill Loop Edges",
        description="Boundary loops longer than this are left open",
        default=64,
        min=3,
        max=1024,
    )
    show_open_advanced: bpy.props.BoolProperty(name="Advanced", default=False)

    def to_options(self) -> SimplifyOptions:
        open_mesh = bool(self.open_mesh_enabled)
        return SimplifyOptions(
            optimization_mode=str(self.optimization_mode),
            target_ratio=round(float(self.target_ratio), 6),
            preserve_surface_shape=bool(self.preserve_surface_shape),
            max_local_volume_drift=round(float(self.max_local_volume_drift), 6),
            max_total_volume_drift=round(float(self.max_total_volume_drift), 6),
            max_surface_distance_ratio=round(float(self.max_surface_distance_ratio), 6),
            max_normal_deviation_deg=round(float(self.max_normal_deviation_deg), 6),
            simplify_primitive=str(self.simplify_primitive),
            open_mesh_enabled=open_mesh,
            open_goal=str(self.open_goal),
            max_open_local_displacement_ratio=round(
                float(self.max_open_local_displacement_ratio), 6
            ),
            max_open_total_volume_ratio=round(float(self.max_open_total_volume_ratio), 6),
            boundary_mode=str(self.boundary_mode),
            max_boundary_distance_ratio=round(float(self.max_boundary_distance_ratio), 6),
            temp_hole_fill=bool(self.temp_hole_fill),
            max_fill_loop_edges=int(self.max_fill_loop_edges),
        )


class VOLULITHE_PG_report(bpy.types.PropertyGroup):
    is_running: bpy.props.BoolProperty(default=False, options={"HIDDEN", "SKIP_SAVE"})
    progress_factor: bpy.props.FloatProperty(
        default=0.0,
        min=0.0,
        max=1.0,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    progress_text: bpy.props.StringProperty(default="", options={"HIDDEN", "SKIP_SAVE"})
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
    open_mesh_enabled: bpy.props.BoolProperty(default=False, options={"HIDDEN", "SKIP_SAVE"})
    open_goal: bpy.props.StringProperty(default="", options={"HIDDEN", "SKIP_SAVE"})
    boundary_mode: bpy.props.StringProperty(default="", options={"HIDDEN", "SKIP_SAVE"})
    max_open_local_displacement_ratio: bpy.props.FloatProperty(
        default=0.0,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    max_open_total_volume_ratio: bpy.props.FloatProperty(
        default=0.0,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    max_boundary_distance_ratio: bpy.props.FloatProperty(
        default=0.0,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    boundary_vertex_count: bpy.props.IntProperty(default=0, options={"HIDDEN", "SKIP_SAVE"})
    boundary_locked_count: bpy.props.IntProperty(default=0, options={"HIDDEN", "SKIP_SAVE"})
    boundary_removed_count: bpy.props.IntProperty(default=0, options={"HIDDEN", "SKIP_SAVE"})
    filled_loop_count: bpy.props.IntProperty(default=0, options={"HIDDEN", "SKIP_SAVE"})
    skipped_loop_count: bpy.props.IntProperty(default=0, options={"HIDDEN", "SKIP_SAVE"})
    virtual_triangle_count: bpy.props.IntProperty(default=0, options={"HIDDEN", "SKIP_SAVE"})
    open_total_displacement_ratio: bpy.props.FloatProperty(
        default=0.0,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    open_max_local_displacement_ratio: bpy.props.FloatProperty(
        default=0.0,
        options={"HIDDEN", "SKIP_SAVE"},
    )
    simplify_primitive: bpy.props.StringProperty(default="", options={"HIDDEN", "SKIP_SAVE"})
    accepted_removals: bpy.props.IntProperty(default=0, options={"HIDDEN", "SKIP_SAVE"})
    accepted_fuses: bpy.props.IntProperty(default=0, options={"HIDDEN", "SKIP_SAVE"})
    fuse_tie_wins: bpy.props.IntProperty(default=0, options={"HIDDEN", "SKIP_SAVE"})
    max_accepted_valence: bpy.props.IntProperty(default=0, options={"HIDDEN", "SKIP_SAVE"})
    uv_layer_preserved: bpy.props.BoolProperty(default=False, options={"HIDDEN", "SKIP_SAVE"})
    uv_layer_name: bpy.props.StringProperty(default="", options={"HIDDEN", "SKIP_SAVE"})
    uv_chart_count: bpy.props.IntProperty(default=0, options={"HIDDEN", "SKIP_SAVE"})
    uv_seam_edge_count: bpy.props.IntProperty(default=0, options={"HIDDEN", "SKIP_SAVE"})
    uv_guard_vertex_count: bpy.props.IntProperty(default=0, options={"HIDDEN", "SKIP_SAVE"})
    uv_transfer_corner_count: bpy.props.IntProperty(default=0, options={"HIDDEN", "SKIP_SAVE"})
    uv_transfer_seconds: bpy.props.FloatProperty(default=0.0, options={"HIDDEN", "SKIP_SAVE"})
    uv_output_fingerprint: bpy.props.StringProperty(default="", options={"HIDDEN", "SKIP_SAVE"})
    rejected_by_reason_json: bpy.props.StringProperty(default="{}", options={"HIDDEN", "SKIP_SAVE"})
    warnings_json: bpy.props.StringProperty(default="[]", options={"HIDDEN", "SKIP_SAVE"})

    def clear(self) -> None:
        self.has_report = False
        self.end_progress()

    def begin_progress(self, text: str) -> None:
        self.is_running = True
        self.progress_factor = 0.0
        self.progress_text = text

    def update_progress(self, factor: float, text: str) -> None:
        self.is_running = True
        self.progress_factor = max(0.0, min(1.0, float(factor)))
        self.progress_text = text

    def end_progress(self) -> None:
        self.is_running = False
        self.progress_factor = 0.0
        self.progress_text = ""

    def set_report(self, report: SimplifyReport) -> None:
        self.uv_layer_preserved = False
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
        self.open_mesh_enabled = report.open_mesh_enabled
        self.open_goal = report.open_goal
        self.boundary_mode = report.boundary_mode
        self.max_open_local_displacement_ratio = report.max_open_local_displacement_ratio
        self.max_open_total_volume_ratio = report.max_open_total_volume_ratio
        self.max_boundary_distance_ratio = report.max_boundary_distance_ratio
        self.boundary_vertex_count = report.boundary_vertex_count
        self.boundary_locked_count = report.boundary_locked_count
        self.boundary_removed_count = report.boundary_removed_count
        self.filled_loop_count = report.filled_loop_count
        self.skipped_loop_count = report.skipped_loop_count
        self.virtual_triangle_count = report.virtual_triangle_count
        self.open_total_displacement_ratio = report.open_total_displacement_ratio
        self.open_max_local_displacement_ratio = report.open_max_local_displacement_ratio
        self.simplify_primitive = report.simplify_primitive
        self.accepted_removals = report.accepted_removals
        self.accepted_fuses = report.accepted_fuses
        self.fuse_tie_wins = report.fuse_tie_wins
        self.max_accepted_valence = report.max_accepted_valence
        self.rejected_by_reason_json = json.dumps(report.rejected_by_reason, sort_keys=True)
        self.warnings_json = json.dumps(report.warnings)
        self.has_report = True

    def set_uv_transfer(self, transfer) -> None:
        self.uv_layer_preserved = True
        self.uv_layer_name = transfer.layer_name
        self.uv_chart_count = transfer.chart_count
        self.uv_seam_edge_count = transfer.seam_edge_count
        self.uv_guard_vertex_count = transfer.guard_vertex_count
        self.uv_transfer_corner_count = transfer.transfer_corner_count
        self.uv_transfer_seconds = transfer.transfer_seconds
        self.uv_output_fingerprint = transfer.output_fingerprint
