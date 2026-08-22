from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from mathutils import Vector


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from addon.bvh_ref import BlenderBVHReference
from core.gates import evaluate_surface_patch
from core.volume import bbox_diagonal
from spike.phase0a_common import triangulated_cube
from spike.envelope_probe import (
    CANDIDATE,
    CASES,
    DISTANCE_THRESHOLD,
    NORMAL_THRESHOLD_DEG,
    _grid_bvh,
)


class CountingBVH:
    def __init__(self, delegate):
        self.delegate = delegate
        self.nearest_calls = 0
        self.nearest_range_calls = 0

    def find_nearest(self, point):
        self.nearest_calls += 1
        return self.delegate.find_nearest(point)

    def find_nearest_range(self, point, radius):
        self.nearest_range_calls += 1
        return self.delegate.find_nearest_range(point, radius)


def legacy_nearest_matching_normals(bvh, points, candidate_normals, tie_tolerance):
    distances = np.empty(len(points), dtype=np.float64)
    normals = np.empty((len(points), 3), dtype=np.float64)
    float32_epsilon = float(np.finfo(np.float32).eps)
    for index, (point, candidate_normal) in enumerate(zip(points, candidate_normals)):
        nearest, normal, _face_index, distance = bvh.find_nearest(Vector(point))
        assert nearest is not None and normal is not None and distance is not None
        coordinate_scale = max(float(np.max(np.abs(point))), 1e-3)
        numeric_tolerance = 8.0 * float32_epsilon * coordinate_scale
        best_normal = normal
        best_dot = float(np.dot(candidate_normal, normal))
        if best_dot < 1.0 - 1e-12:
            tied = bvh.find_nearest_range(
                Vector(point),
                float(distance) + max(float(tie_tolerance), numeric_tolerance),
            )
            for _position, tied_normal, _tied_face, _tied_distance in tied:
                dot = float(np.dot(candidate_normal, tied_normal))
                if dot > best_dot:
                    best_dot = dot
                    best_normal = tied_normal
        distances[index] = float(distance)
        normals[index] = best_normal
    return distances, normals


def main() -> None:
    tris = np.asarray(((0, 1, 2),), dtype=np.int32)
    cases = []
    original_reference = BlenderBVHReference.from_mesh(CANDIDATE, tris)
    original_result = evaluate_surface_patch(
        CANDIDATE,
        tris,
        original_reference,
        bbox_diagonal=3.0,
        max_surface_distance_ratio=DISTANCE_THRESHOLD / 3.0,
        max_normal_deviation_deg=NORMAL_THRESHOLD_DEG,
    )
    assert original_result.rejection_reason is None
    cases.append("original_mesh_bvh")

    cube_verts, cube_tris = triangulated_cube()
    cube_reference = BlenderBVHReference.from_mesh(cube_verts, cube_tris)
    repeated_points = np.asarray(
        (cube_verts[0], cube_verts[1], cube_verts[0]),
        dtype=np.float64,
    )
    first_distances, first_normals = cube_reference.nearest(repeated_points)
    cache_size = len(cube_reference._nearest_cache)
    second_distances, second_normals = cube_reference.nearest(repeated_points)
    assert cache_size == 2 and len(cube_reference._nearest_cache) == cache_size
    assert np.array_equal(first_distances, second_distances)
    assert np.array_equal(first_normals, second_normals)
    cases.append("exact_nearest_query_cache_preserves_results")

    vertex_id = 0
    incident_normals = []
    for tri in cube_tris:
        if vertex_id not in tri:
            continue
        a, b, c = cube_verts[tri]
        normal = np.cross(b - a, c - a)
        normal /= np.linalg.norm(normal)
        if not any(np.allclose(normal, previous) for previous in incident_normals):
            incident_normals.append(normal)
    assert len(incident_normals) == 3
    tied_points = np.repeat(cube_verts[[vertex_id]], 3, axis=0)
    candidate_normals = np.asarray(incident_normals, dtype=np.float64)
    tie_tolerance = float(8.0 * np.finfo(np.float32).eps * bbox_diagonal(cube_verts))
    raw_reference = BlenderBVHReference.from_mesh(cube_verts, cube_tris)
    expected_distances, expected_normals = legacy_nearest_matching_normals(
        raw_reference._bvh,
        tied_points,
        candidate_normals,
        tie_tolerance,
    )
    counting_bvh = CountingBVH(raw_reference._bvh)
    cached_reference = BlenderBVHReference(counting_bvh)
    actual_distances, actual_normals = cached_reference.nearest_matching_normals(
        tied_points,
        candidate_normals,
        tie_tolerance,
    )
    actual_call_counts = (
        counting_bvh.nearest_calls,
        counting_bvh.nearest_range_calls,
    )
    assert np.array_equal(actual_distances, expected_distances)
    assert np.array_equal(actual_normals, expected_normals)
    assert actual_call_counts == (3, 2), actual_call_counts
    cases.append("matching_normals_preserve_legacy_tie_results")

    candidate_raw_reference = BlenderBVHReference.from_mesh(CANDIDATE, tris)
    cached_bvh = CountingBVH(candidate_raw_reference._bvh)
    triangle_cached_reference = BlenderBVHReference(cached_bvh)
    cached_first = evaluate_surface_patch(
        CANDIDATE,
        tris,
        triangle_cached_reference,
        bbox_diagonal=3.0,
        max_surface_distance_ratio=DISTANCE_THRESHOLD / 3.0,
        max_normal_deviation_deg=NORMAL_THRESHOLD_DEG,
    )
    cached_call_counts = (cached_bvh.nearest_calls, cached_bvh.nearest_range_calls)
    cached_second = evaluate_surface_patch(
        CANDIDATE,
        tris,
        triangle_cached_reference,
        bbox_diagonal=3.0,
        max_surface_distance_ratio=DISTANCE_THRESHOLD / 3.0,
        max_normal_deviation_deg=NORMAL_THRESHOLD_DEG,
    )
    assert cached_first == original_result, (cached_first, original_result)
    assert cached_second == original_result, (cached_second, original_result)
    assert cached_call_counts[0] > 0
    assert (cached_bvh.nearest_calls, cached_bvh.nearest_range_calls) == cached_call_counts
    cases.append("triangle_surface_metrics_cache_preserves_results")
    cube_diagonal = bbox_diagonal(cube_verts)
    for tri in cube_tris:
        sharp_edge_result = evaluate_surface_patch(
            cube_verts,
            np.asarray((tri,), dtype=np.int32),
            cube_reference,
            bbox_diagonal=cube_diagonal,
            max_surface_distance_ratio=0.01,
            max_normal_deviation_deg=25.0,
        )
        assert sharp_edge_result.rejection_reason is None, sharp_edge_result
    cases.append("sharp_edge_normal_ties_match_incident_face")
    for case in CASES:
        reference = BlenderBVHReference(_grid_bvh(case))
        result = evaluate_surface_patch(
            CANDIDATE,
            tris,
            reference,
            bbox_diagonal=3.0,
            max_surface_distance_ratio=DISTANCE_THRESHOLD / 3.0,
            max_normal_deviation_deg=NORMAL_THRESHOLD_DEG,
        )
        assert (result.rejection_reason is not None) == case.expected_violation, (case.key, result)
        cases.append(case.key)
    print(json.dumps({"status": "passed", "tests": len(cases), "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
