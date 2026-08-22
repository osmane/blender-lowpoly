from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


OptimizationMode = Literal["TARGET_RATIO", "VOLUME_LIMIT"]
#: Which local operator the pass loop may apply.  ``REMOVAL`` is the Phase 3/4
#: vertex removal with one-ring cavity retriangulation, ``FUSE`` the Phase 5
#: half-edge merge, and ``BOTH`` lets the two compete per vertex on local
#: volume change (Phase 5 handoff section 4.3).
SimplifyPrimitive = Literal["REMOVAL", "FUSE", "BOTH"]
OpenGoal = Literal["TARGET_RATIO", "DISPLACEMENT_LIMIT"]
BoundaryMode = Literal["PRESERVE", "SIMPLIFY"]
ProgressStage = Literal["prepare", "pass_scan", "recovery", "finalize", "texture_transfer"]
StopReason = Literal[
    "target_reached",
    "total_volume_limit_reached",
    "displacement_budget_exhausted",
    "shape_budget_exhausted",
    "quality_budget_exhausted",
    "no_progress",
    "pass_safety_limit",
]
RecoveryStatus = Literal[
    "not_needed",
    "salvaged",
    "no_valid_prefix",
    "plan_mismatch",
    "replay_validation_failed",
    "full_volume_failed",
]


@dataclass(frozen=True)
class SimplifyOptions:
    optimization_mode: OptimizationMode = "TARGET_RATIO"
    target_ratio: float = 0.50
    preserve_surface_shape: bool = False
    max_local_volume_drift: float = 0.005
    max_total_volume_drift: float = 0.01
    max_surface_distance_ratio: float = 0.01
    max_normal_deviation_deg: float = 25.0
    min_triangle_angle_deg: float = 5.0
    max_cavity_valence: int = 24
    max_triangulation_attempts: int = 32
    # Phase 5.  REMOVAL is binding as the default: it is what keeps the
    # existing fixture matrix byte-identical (handoff section 9, R1).
    simplify_primitive: SimplifyPrimitive = "REMOVAL"

    # Open Mesh (Phase 4).  Every field below is inert while
    # ``open_mesh_enabled`` is False, which is what keeps the closed contract
    # bit-identical.
    open_mesh_enabled: bool = False
    open_goal: OpenGoal = "TARGET_RATIO"
    max_open_local_displacement_ratio: float = 0.005
    max_open_total_volume_ratio: float = 0.005
    boundary_mode: BoundaryMode = "PRESERVE"
    max_boundary_distance_ratio: float = 0.005
    temp_hole_fill: bool = False
    max_fill_loop_edges: int = 64

    def __post_init__(self) -> None:
        if self.optimization_mode not in ("TARGET_RATIO", "VOLUME_LIMIT"):
            raise ValueError("optimization_mode must be TARGET_RATIO or VOLUME_LIMIT")
        if not 0.0 < self.target_ratio <= 1.0:
            raise ValueError("target_ratio must satisfy 0 < value <= 1")
        for name in ("preserve_surface_shape",):
            if not isinstance(getattr(self, name), bool):
                raise ValueError(f"{name} must be a bool")
        for name in ("max_local_volume_drift", "max_total_volume_drift", "max_surface_distance_ratio"):
            value = getattr(self, name)
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must satisfy 0 <= value <= 1")
        if not 0.0 <= self.max_normal_deviation_deg <= 180.0:
            raise ValueError("max_normal_deviation_deg must satisfy 0 <= value <= 180")
        if not 0.0 < self.min_triangle_angle_deg <= 60.0:
            raise ValueError("min_triangle_angle_deg must satisfy 0 < value <= 60")
        if not isinstance(self.max_cavity_valence, int) or self.max_cavity_valence < 3:
            raise ValueError("max_cavity_valence must be an integer >= 3")
        if not isinstance(self.max_triangulation_attempts, int) or self.max_triangulation_attempts < 1:
            raise ValueError("max_triangulation_attempts must be a positive integer")
        if self.simplify_primitive not in ("REMOVAL", "FUSE", "BOTH"):
            raise ValueError("simplify_primitive must be REMOVAL, FUSE or BOTH")
        if self.open_goal not in ("TARGET_RATIO", "DISPLACEMENT_LIMIT"):
            raise ValueError("open_goal must be TARGET_RATIO or DISPLACEMENT_LIMIT")
        if self.boundary_mode not in ("PRESERVE", "SIMPLIFY"):
            raise ValueError("boundary_mode must be PRESERVE or SIMPLIFY")
        for name in ("open_mesh_enabled", "temp_hole_fill"):
            if not isinstance(getattr(self, name), bool):
                raise ValueError(f"{name} must be a bool")
        for name in (
            "max_open_local_displacement_ratio",
            "max_open_total_volume_ratio",
            "max_boundary_distance_ratio",
        ):
            value = getattr(self, name)
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must satisfy 0 <= value <= 1")
        if not isinstance(self.max_fill_loop_edges, int) or not 3 <= self.max_fill_loop_edges <= 1024:
            raise ValueError("max_fill_loop_edges must be an integer within [3, 1024]")


@dataclass
class SimplifyReport:
    initial_triangles: int
    final_triangles: int
    optimization_mode: OptimizationMode
    requested_ratio: float
    preserve_surface_shape: bool
    max_local_volume_drift: float
    max_total_volume_drift: float
    max_surface_distance_ratio: float
    max_normal_deviation_deg: float
    min_triangle_angle_deg: float
    achieved_ratio: float
    attempted_removals: int = 0
    committed_removals: int = 0
    replayed_removals: int = 0
    selected_prefix_length: int = 0
    salvaged_prefix_length: int = 0
    current_pass_id: int = 0
    completed_passes: int = 0
    accepted_passes: int = 0
    pass_removed_counts: list[int] = field(default_factory=list)
    current_pass_patch_skips: int = 0
    local_volume_rejections: int = 0
    rollback_count: int = 0
    journal_records: int = 0
    plan_signature_mismatches: int = 0
    failed_pass_global_error: float | None = None
    prefix_predicted_global_error: float | None = None
    prefix_volume_guard: float = 0.0
    final_full_volume_error: float = 0.0
    recovery_status: RecoveryStatus = "not_needed"
    safety_limit_reached: bool = False
    rejected_by_reason: dict[str, int] = field(default_factory=dict)
    max_sampled_surface_distance_ratio: float | None = None
    max_sampled_normal_deviation_deg: float | None = None
    final_volume_drift: float = 0.0
    final_retained_volume_ratio: float = 1.0
    stop_reason: StopReason = "target_reached"
    warnings: list[str] = field(default_factory=list)
    # Open Mesh (Phase 4).
    open_mesh_enabled: bool = False
    open_goal: OpenGoal = "TARGET_RATIO"
    boundary_mode: BoundaryMode = "PRESERVE"
    max_open_local_displacement_ratio: float = 0.0
    max_open_total_volume_ratio: float = 0.0
    max_boundary_distance_ratio: float = 0.0
    boundary_vertex_count: int = 0
    boundary_locked_count: int = 0
    boundary_removed_count: int = 0
    filled_loop_count: int = 0
    skipped_loop_count: int = 0
    virtual_triangle_count: int = 0
    open_total_displacement_ratio: float = 0.0
    open_max_local_displacement_ratio: float = 0.0
    # ``simplify_primitive`` is the effective requested engine primitive.  The
    # two accepted counters partition ``committed_removals``.
    simplify_primitive: SimplifyPrimitive = "REMOVAL"
    accepted_removals: int = 0
    accepted_fuses: int = 0
    fuse_tie_wins: int = 0
    #: Highest vertex valence seen in an accepted patch, the section 2.4 sliver
    #: watch: fuse trades one valence step for better-shaped triangles.
    max_accepted_valence: int = 0

    @classmethod
    def initial(cls, initial_triangles: int, options: SimplifyOptions) -> SimplifyReport:
        if initial_triangles <= 0:
            raise ValueError("initial_triangles must be positive")
        return cls(
            initial_triangles=initial_triangles,
            final_triangles=initial_triangles,
            optimization_mode=options.optimization_mode,
            requested_ratio=options.target_ratio,
            preserve_surface_shape=options.preserve_surface_shape,
            max_local_volume_drift=options.max_local_volume_drift,
            max_total_volume_drift=options.max_total_volume_drift,
            max_surface_distance_ratio=options.max_surface_distance_ratio,
            max_normal_deviation_deg=options.max_normal_deviation_deg,
            min_triangle_angle_deg=options.min_triangle_angle_deg,
            achieved_ratio=1.0,
            open_mesh_enabled=options.open_mesh_enabled,
            open_goal=options.open_goal,
            boundary_mode=options.boundary_mode,
            max_open_local_displacement_ratio=options.max_open_local_displacement_ratio,
            max_open_total_volume_ratio=options.max_open_total_volume_ratio,
            max_boundary_distance_ratio=options.max_boundary_distance_ratio,
            simplify_primitive=options.simplify_primitive,
        )

    def reject(self, reason: str) -> None:
        self.rejected_by_reason[reason] = self.rejected_by_reason.get(reason, 0) + 1

    def observe_surface(
        self,
        sampled_surface_distance_ratio: float,
        sampled_normal_deviation_deg: float,
    ) -> None:
        distance = float(sampled_surface_distance_ratio)
        normal = float(sampled_normal_deviation_deg)
        self.max_sampled_surface_distance_ratio = max(
            self.max_sampled_surface_distance_ratio or 0.0,
            distance,
        )
        self.max_sampled_normal_deviation_deg = max(
            self.max_sampled_normal_deviation_deg or 0.0,
            normal,
        )

    def finish(
        self,
        final_triangles: int,
        final_volume_drift: float,
        final_retained_volume_ratio: float,
        stop_reason: StopReason,
    ) -> None:
        self.final_triangles = int(final_triangles)
        self.achieved_ratio = self.final_triangles / self.initial_triangles
        self.final_volume_drift = float(final_volume_drift)
        self.final_retained_volume_ratio = float(final_retained_volume_ratio)
        self.stop_reason = stop_reason

    @property
    def accepted_collapses(self) -> int:
        """Compatibility alias for integrations that have not renamed the field yet."""

        return self.committed_removals


@dataclass(frozen=True)
class PreflightIssue:
    code: str
    message: str
    action: str


class OperationCancelled(RuntimeError):
    pass


@dataclass(frozen=True)
class SimplifyProvenance:
    """Stable source identities aligned with one compact simplification result."""

    source_vertex_ids: object
    live_face_slots: object
    face_creation_pass_ids: object


@dataclass(frozen=True)
class SimplifyOutcome:
    verts: object
    tris: object
    report: SimplifyReport
    provenance: SimplifyProvenance


@dataclass(frozen=True)
class SimplifyProgress:
    """Immutable, Blender-independent observation of simplifier progress."""

    stage: ProgressStage
    pass_index: int
    candidate_index: int
    candidate_count: int
    initial_triangles: int
    current_triangles: int
    target_triangles: int | None
    accepted_operations: int
