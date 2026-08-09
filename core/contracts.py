from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SimplifyOptions:
    target_ratio: float = 0.50
    max_local_volume_drift: float = 0.005
    max_total_volume_drift: float = 0.01
    max_surface_distance_ratio: float = 0.01
    max_normal_deviation_deg: float = 25.0
    min_triangle_angle_deg: float = 5.0

    def __post_init__(self) -> None:
        if not 0.0 < self.target_ratio <= 1.0:
            raise ValueError("target_ratio must satisfy 0 < value <= 1")
        for name in ("max_local_volume_drift", "max_total_volume_drift", "max_surface_distance_ratio"):
            value = getattr(self, name)
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must satisfy 0 <= value <= 1")
        if not 0.0 <= self.max_normal_deviation_deg <= 180.0:
            raise ValueError("max_normal_deviation_deg must satisfy 0 <= value <= 180")
        if not 0.0 < self.min_triangle_angle_deg <= 60.0:
            raise ValueError("min_triangle_angle_deg must satisfy 0 < value <= 60")


@dataclass(frozen=True)
class PreflightIssue:
    code: str
    message: str
    action: str


class OperationCancelled(RuntimeError):
    pass
