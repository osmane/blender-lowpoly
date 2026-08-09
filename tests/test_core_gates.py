from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.gates import (
    adaptive_barycentric_samples,
    collapse_normal_flip_reason,
    evaluate_surface_patch,
    normal_flip_reason,
    triangle_quality_reason,
)
from core.topology import Topology
from spike.phase0a_common import triangulated_cube


class PlaneReference:
    def __init__(self, normal=(0.0, 0.0, 1.0)):
        self.normal = np.asarray(normal, dtype=np.float64)

    def nearest(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        distances = np.abs(points[:, 2])
        normals = np.repeat(self.normal[None, :], len(points), axis=0)
        return distances, normals


def _angle_triangle(angle_deg: float) -> tuple[np.ndarray, np.ndarray]:
    angle = np.radians(angle_deg)
    verts = np.asarray(((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (np.cos(angle), np.sin(angle), 0.0)))
    return verts, np.asarray(((0, 1, 2),), dtype=np.int32)


def main() -> None:
    cases = []

    old_verts = np.asarray(((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)))
    old_tris = np.asarray(((0, 1, 2),), dtype=np.int32)
    orthogonal_verts = np.asarray(((0.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)))
    exact_flip = normal_flip_reason(
        np.vstack((old_verts, orthogonal_verts)),
        old_tris,
        np.asarray(((3, 4, 5),)),
    )
    assert exact_flip == "normal_flip"
    tilted = orthogonal_verts.copy()
    tilted[2, 2] = 1.0
    tilted[2, 0] = -1e-8
    combined = np.vstack((old_verts, tilted))
    assert normal_flip_reason(combined, old_tris, np.asarray(((3, 4, 5),))) is None
    tilted[2, 0] = 1e-8
    combined = np.vstack((old_verts, tilted))
    assert normal_flip_reason(combined, old_tris, np.asarray(((3, 4, 5),))) == "normal_flip"
    cube_verts, cube_tris = triangulated_cube()
    cube = Topology(cube_verts, cube_tris)
    plan, reason = cube.simulate(0, 2)
    assert reason is None and plan is not None
    assert collapse_normal_flip_reason(cube.verts, cube.tris, plan) == "normal_flip"
    cases.append("normal_flip_boundaries")

    below_verts, angle_tris = _angle_triangle(5.0 - 1e-6)
    exact_verts, _ = _angle_triangle(5.0)
    above_verts, _ = _angle_triangle(5.0 + 1e-6)
    assert triangle_quality_reason(below_verts, angle_tris, 5.0) == "triangle_quality"
    assert triangle_quality_reason(exact_verts, angle_tris, 5.0) is None
    assert triangle_quality_reason(above_verts, angle_tris, 5.0) is None
    cases.append("minimum_angle_boundaries")

    sample_verts = np.asarray(((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)))
    samples, normals = adaptive_barycentric_samples(sample_verts, angle_tris, 0.25)
    assert len(samples) == 28 and normals.shape == samples.shape
    assert any(np.allclose(point, (1.0 / 3.0, 1.0 / 3.0, 0.0)) for point in samples)
    cases.append("adaptive_barycentric_grid")

    for offset, expected in ((0.1 - 1e-8, None), (0.1, None), (0.1 + 1e-8, "surface_distance")):
        candidate = sample_verts.copy()
        candidate[:, 2] = offset
        result = evaluate_surface_patch(candidate, angle_tris, PlaneReference(), 10.0, 0.01, 25.0)
        assert result.rejection_reason == expected
    zero_result = evaluate_surface_patch(sample_verts, angle_tris, PlaneReference(), 10.0, 0.0, 25.0)
    assert zero_result.rejection_reason == "surface_distance"
    cases.append("surface_distance_boundaries")

    for angle, expected in ((25.0 - 1e-6, None), (25.0, None), (25.0 + 1e-6, "normal_deviation")):
        radians = np.radians(angle)
        reference = PlaneReference((np.sin(radians), 0.0, np.cos(radians)))
        result = evaluate_surface_patch(sample_verts, angle_tris, reference, 10.0, 0.01, 25.0)
        assert result.rejection_reason == expected
    cases.append("normal_deviation_boundaries")

    print(json.dumps({"status": "passed", "tests": len(cases), "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
