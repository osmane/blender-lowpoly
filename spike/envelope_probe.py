from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Callable

import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree


DISTANCE_THRESHOLD = 0.03
NORMAL_THRESHOLD_DEG = 45.0
CANDIDATE = np.asarray([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float64)


@dataclass(frozen=True)
class SurfaceCase:
    key: str
    label: str
    height: Callable[[float, float], float]
    reverse_winding: bool = False
    expected_violation: bool = True


def _gaussian(cx: float, cy: float, amplitude: float, width: float) -> Callable[[float, float], float]:
    def height(x: float, y: float) -> float:
        return amplitude * math.exp(-((x - cx) ** 2 + (y - cy) ** 2) / (2.0 * width**2))

    return height


CASES = (
    SurfaceCase("thin_protrusion", "Thin protrusion", _gaussian(0.23, 0.61, 0.16, 0.025)),
    SurfaceCase("narrow_groove", "Narrow groove", _gaussian(0.62, 0.18, -0.15, 0.028)),
    SurfaceCase(
        "near_reverse_slope",
        "Near but reverse-sloped surface",
        lambda _x, _y: 0.0,
        reverse_winding=True,
    ),
    SurfaceCase("small_detail_under_large_triangle", "Small detail below a large triangle", _gaussian(0.47, 0.24, 0.14, 0.022)),
    SurfaceCase("vertices_near_middle_far", "Vertices near while middle is far", _gaussian(0.28, 0.42, 0.18, 0.075)),
    SurfaceCase("valid_flat_control", "Valid flat control", lambda _x, _y: 0.0, expected_violation=False),
)


def _grid_bvh(case: SurfaceCase, resolution: int = 120) -> BVHTree:
    vertices = []
    for row in range(resolution + 1):
        y = row / resolution
        for column in range(resolution + 1):
            x = column / resolution
            vertices.append((x, y, case.height(x, y)))
    polygons = []
    stride = resolution + 1
    for row in range(resolution):
        for column in range(resolution):
            a = row * stride + column
            b = a + 1
            c = a + stride
            d = c + 1
            pair = [(a, b, d), (a, d, c)]
            if case.reverse_winding:
                pair = [(tri[0], tri[2], tri[1]) for tri in pair]
            polygons.extend(pair)
    return BVHTree.FromPolygons(vertices, polygons, all_triangles=True)


def _barycentric_grid(subdivisions: int) -> np.ndarray:
    points = []
    for i in range(subdivisions + 1):
        for j in range(subdivisions + 1 - i):
            u = i / subdivisions if subdivisions else 0.0
            v = j / subdivisions if subdivisions else 0.0
            points.append(CANDIDATE[0] * (1.0 - u - v) + CANDIDATE[1] * u + CANDIDATE[2] * v)
    return np.asarray(points, dtype=np.float64)


def _sample_patterns() -> dict[str, np.ndarray]:
    a, b, c = CANDIDATE
    vertices_centroid = np.asarray([a, b, c, (a + b + c) / 3.0])
    midpoints = np.asarray([a, b, c, (a + b) / 2.0, (b + c) / 2.0, (c + a) / 2.0, (a + b + c) / 3.0])
    max_edge = max(np.linalg.norm(a - b), np.linalg.norm(b - c), np.linalg.norm(c - a))
    subdivisions = max(1, int(math.ceil(max_edge / DISTANCE_THRESHOLD)))
    return {
        "vertices_centroid": vertices_centroid,
        "vertices_midpoints_centroid": midpoints,
        "adaptive_barycentric_grid": _barycentric_grid(subdivisions),
    }


def _query(bvh: BVHTree, points: np.ndarray) -> dict:
    started = time.perf_counter()
    distances = []
    angles = []
    candidate_normal = np.asarray([0.0, 0.0, 1.0])
    for point in points:
        nearest, normal, _face_index, distance = bvh.find_nearest(Vector(point))
        if nearest is None or normal is None or distance is None:
            raise AssertionError("BVH nearest query returned no result")
        normal_array = np.asarray(normal, dtype=np.float64)
        cosine = float(np.clip(np.dot(candidate_normal, normal_array), -1.0, 1.0))
        distances.append(float(distance))
        angles.append(float(np.degrees(np.arccos(cosine))))
    elapsed = time.perf_counter() - started
    max_distance = max(distances, default=0.0)
    max_normal = max(angles, default=0.0)
    return {
        "query_count": len(points),
        "runtime_seconds": elapsed,
        "max_distance": max_distance,
        "max_normal_deviation_deg": max_normal,
        "violation_detected": max_distance > DISTANCE_THRESHOLD or max_normal > NORMAL_THRESHOLD_DEG,
    }


def run() -> dict:
    patterns = _sample_patterns()
    dense_oracle = _barycentric_grid(180)
    case_results = []
    for case in CASES:
        bvh = _grid_bvh(case)
        oracle = _query(bvh, dense_oracle)
        assert oracle["violation_detected"] == case.expected_violation, (
            case.key,
            oracle,
        )
        measurements = {name: _query(bvh, points) for name, points in patterns.items()}
        case_results.append(
            {
                "case": case.key,
                "label": case.label,
                "expected_violation": case.expected_violation,
                "dense_oracle": oracle,
                "patterns": measurements,
            }
        )

    summaries = {}
    for pattern_name in patterns:
        missed = sum(
            case["expected_violation"] and not case["patterns"][pattern_name]["violation_detected"]
            for case in case_results
        )
        false_rejections = sum(
            not case["expected_violation"] and case["patterns"][pattern_name]["violation_detected"]
            for case in case_results
        )
        summaries[pattern_name] = {
            "samples_per_triangle": len(patterns[pattern_name]),
            "total_queries": sum(case["patterns"][pattern_name]["query_count"] for case in case_results),
            "total_runtime_seconds": sum(case["patterns"][pattern_name]["runtime_seconds"] for case in case_results),
            "missed_known_violations": missed,
            "false_rejections": false_rejections,
        }

    eligible = [name for name, summary in summaries.items() if summary["missed_known_violations"] == 0]
    selected = min(eligible, key=lambda name: summaries[name]["total_queries"]) if eligible else "adaptive_barycentric_grid"
    assert selected == "adaptive_barycentric_grid"
    return {
        "status": "passed",
        "distance_threshold": DISTANCE_THRESHOLD,
        "normal_threshold_deg": NORMAL_THRESHOLD_DEG,
        "reference_grid_resolution": 120,
        "dense_oracle_subdivisions": 180,
        "patterns": summaries,
        "cases": case_results,
        "selected_pattern": selected,
        "selection_rule": "zero known misses, then fewest BVH queries",
        "known_limitation": "Finite sampling is not a continuous Hausdorff or self-intersection guarantee.",
    }


def markdown(result: dict) -> str:
    lines = [
        "# Phase 0A Envelope Sampling Decision",
        "",
        "Blender BVH nearest queries were run against deterministic procedural adversarial surfaces.",
        "The dense grid is an experimental oracle only; it is not a continuous proof.",
        "",
        "| Pattern | Samples/triangle | Missed known violations | False rejections | Total BVH queries | Runtime (s) |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name, summary in result["patterns"].items():
        lines.append(
            f"| `{name}` | {summary['samples_per_triangle']} | {summary['missed_known_violations']} | "
            f"{summary['false_rejections']} | {summary['total_queries']} | {summary['total_runtime_seconds']:.6f} |"
        )
    lines.extend(
        [
            "",
            "## Decision",
            "",
            f"Selected runtime pattern candidate: **`{result['selected_pattern']}`**.",
            "It was selected by the accepted rule: zero known adversarial misses, then the fewest BVH queries.",
            "The adaptive subdivision count is `ceil(longest_triangle_edge / distance_threshold)`.",
            "",
            "This remains sampled evidence, not a continuous Hausdorff or global self-intersection guarantee.",
            "The choice is a Phase 0A candidate and must still be measured in Phase 0B before product defaults are frozen.",
            "",
        ]
    )
    return "\n".join(lines)
