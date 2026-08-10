from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


OptimizationMode = Literal["TARGET_RATIO", "VOLUME_LIMIT"]
StopReason = Literal[
    "target_reached",
    "total_volume_limit_reached",
    "region_lock_exhausted",
    "shape_budget_exhausted",
    "quality_budget_exhausted",
]


@dataclass(frozen=True)
class SimplifyOptions:
    optimization_mode: OptimizationMode = "TARGET_RATIO"
    target_ratio: float = 0.50
    minimum_retained_volume_ratio: float = 0.90
    limit_volume_change_per_collapse: bool = False
    preserve_surface_shape: bool = False
    max_local_volume_drift: float = 0.005
    max_total_volume_drift: float = 0.01
    max_surface_distance_ratio: float = 0.01
    max_normal_deviation_deg: float = 25.0
    min_triangle_angle_deg: float = 5.0

    def __post_init__(self) -> None:
        if self.optimization_mode not in ("TARGET_RATIO", "VOLUME_LIMIT"):
            raise ValueError("optimization_mode must be TARGET_RATIO or VOLUME_LIMIT")
        if not 0.0 < self.target_ratio <= 1.0:
            raise ValueError("target_ratio must satisfy 0 < value <= 1")
        if not 0.0 <= self.minimum_retained_volume_ratio <= 1.0:
            raise ValueError("minimum_retained_volume_ratio must satisfy 0 <= value <= 1")
        for name in ("limit_volume_change_per_collapse", "preserve_surface_shape"):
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
    accepted_collapses: int = 0
    accepted_priority_collapses: int = 0
    accepted_total_collapses: int = 0
    adjacency_deferred_candidates: int = 0
    local_limit_deferred_candidates: int = 0
    region_lock_rejections: int = 0
    independent_region_pass_complete: bool = False
    priority_exceeded_total_limit: bool = False
    rejected_by_reason: dict[str, int] = field(default_factory=dict)
    max_sampled_surface_distance_ratio: float | None = None
    max_sampled_normal_deviation_deg: float | None = None
    final_volume_drift: float = 0.0
    final_retained_volume_ratio: float = 1.0
    stop_reason: StopReason = "target_reached"
    warnings: list[str] = field(default_factory=list)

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
        )

    def reject(self, reason: str) -> None:
        self.rejected_by_reason[reason] = self.rejected_by_reason.get(reason, 0) + 1

    def accept(self, volume_phase: Literal["priority", "total"] | None = None) -> None:
        self.accepted_collapses += 1
        if volume_phase == "priority":
            self.accepted_priority_collapses += 1
        elif volume_phase == "total":
            self.accepted_total_collapses += 1
        elif volume_phase is not None:
            raise ValueError(f"unknown volume phase: {volume_phase}")

    def defer_adjacency(self) -> None:
        self.adjacency_deferred_candidates += 1

    def defer_local_limit(self) -> None:
        self.local_limit_deferred_candidates += 1

    def reject_region_lock(self) -> None:
        self.region_lock_rejections += 1
        self.reject("region_lock")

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


@dataclass(frozen=True)
class PreflightIssue:
    code: str
    message: str
    action: str


class OperationCancelled(RuntimeError):
    pass
