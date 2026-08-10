from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np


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
