from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.mesh_validation import (
    boundary_directed_edges,
    boundary_loops,
    boundary_vertex_mask,
    edge_faces,
    topology_preflight,
)
from spike.phase0a_common import (
    bow_tie_vertex,
    cube_with_hole,
    flag_grid,
    icosahedron,
    open_cylinder,
    open_plane,
    pinched_boundary,
    sphere_with_holes,
    tetrahedron,
    triangulated_cube,
)


def _directed_face_edges(tris) -> set[tuple[int, int]]:
    directed = set()
    for tri in np.asarray(tris, dtype=np.int32):
        a, b, c = map(int, tri)
        directed.update(((a, b), (b, c), (c, a)))
    return directed


def main() -> None:
    cases = []

    # R1: the closed contract is unchanged when allow_boundary stays at its default.
    for label, (_verts, tris) in (
        ("tetrahedron", tetrahedron()),
        ("cube", triangulated_cube()),
        ("icosahedron", icosahedron()),
    ):
        assert topology_preflight(tris) is None, label
        assert topology_preflight(tris, allow_boundary=True) is None, label
        assert boundary_loops(tris) == []
        assert not boundary_vertex_mask(tris, 64).any()
    assert topology_preflight(open_plane()[1]) == "open_mesh_unsupported"
    assert topology_preflight(cube_with_hole()[1]) == "open_mesh_unsupported"
    assert topology_preflight(bow_tie_vertex()[1]) == "non_manifold_vertex"
    cases.append("closed_preflight_contract_is_unchanged")

    # Open mode accepts every manifold-with-boundary fixture.
    open_fixtures = {
        "open_plane": open_plane(),
        "flag_grid": flag_grid(),
        "open_cylinder": open_cylinder(),
        "sphere_one_hole": sphere_with_holes(2, 1),
        "sphere_four_holes": sphere_with_holes(2, 4),
        "cube_with_hole": cube_with_hole(),
    }
    for label, (_verts, tris) in open_fixtures.items():
        assert topology_preflight(tris, allow_boundary=True) is None, label
    assert [len(loop) for loop in boundary_loops(open_cylinder()[1])] == [16, 16]
    assert [len(loop) for loop in boundary_loops(sphere_with_holes(2, 4)[1])] == [3, 3, 3, 3]
    cases.append("open_mode_accepts_manifold_with_boundary_inputs")

    # Rejections that must survive allow_boundary=True.
    _verts, cube_tris = triangulated_cube()
    three_faced = np.vstack((cube_tris, cube_tris[:1]))
    assert topology_preflight(three_faced, allow_boundary=True) == "non_manifold_edge"
    flipped = cube_tris.copy()
    flipped[0] = flipped[0][::-1]
    assert topology_preflight(flipped, allow_boundary=True) == "inconsistent_winding"
    assert topology_preflight(bow_tie_vertex()[1], allow_boundary=True) == "non_manifold_vertex"
    _pinch_verts, pinch_tris = pinched_boundary()
    assert topology_preflight(pinch_tris, allow_boundary=True) == "boundary_non_manifold"
    assert topology_preflight(pinch_tris) == "open_mesh_unsupported"
    cases.append("open_mode_keeps_non_manifold_and_winding_rejections")

    # Two sheets welded at a single corner share no edge, so only the boundary
    # incidence rule can reject them.
    sheet_verts, sheet_tris = flag_grid(3, 2, 0.0)
    welded_verts = np.vstack((sheet_verts, sheet_verts + np.asarray((1.0, 0.6, 0.0))))
    shifted = np.asarray(sheet_tris) + len(sheet_verts)
    corner = len(sheet_verts) - 1
    shifted[shifted == len(sheet_verts)] = corner
    welded = np.vstack((sheet_tris, shifted))
    assert len(welded_verts) and topology_preflight(welded, allow_boundary=True) == (
        "boundary_non_manifold"
    )
    cases.append("welded_boundary_loops_are_rejected")

    # Loops follow the incident face winding and are canonical under face order.
    for label, (_verts, tris) in open_fixtures.items():
        loops = boundary_loops(tris)
        directed = _directed_face_edges(tris)
        seen: set[int] = set()
        for loop in loops:
            assert loop[0] == min(loop), label
            assert len(set(loop)) == len(loop), label
            assert seen.isdisjoint(loop), label
            seen.update(loop)
            for index, vertex in enumerate(loop):
                following = loop[(index + 1) % len(loop)]
                assert (vertex, following) in directed, (label, vertex, following)
                assert len(edge_faces(tris)[tuple(sorted((vertex, following)))]) == 1
        assert loops == sorted(loops), label
        rng = np.random.default_rng(7)
        permutation = rng.permutation(len(tris))
        assert boundary_loops(np.asarray(tris)[permutation]) == loops, label
        rolled = np.asarray(tris)[:, [1, 2, 0]]
        assert boundary_loops(rolled) == loops, label
    cases.append("boundary_loops_are_deterministic_and_winding_consistent")

    # The mask is exactly the union of the loop vertices.
    for label, (verts, tris) in open_fixtures.items():
        mask = boundary_vertex_mask(tris, len(verts))
        expected = {vertex for loop in boundary_loops(tris) for vertex in loop}
        assert set(np.flatnonzero(mask).tolist()) == expected, label
        assert boundary_directed_edges(tris).keys() == expected, label
    cases.append("boundary_vertex_mask_matches_loop_membership")

    # T7 (partial): boundary extraction stays O(E) as the flag grid grows 4x.
    small = flag_grid(30, 20)[1]
    large = flag_grid(60, 40)[1]
    print(f"FIXTURE boundary_growth_small: T={len(small)}")
    print(f"FIXTURE boundary_growth_large: T={len(large)}")
    assert len(small) <= 10_000 and len(large) <= 10_000
    assert len(large) >= 3.9 * len(small)

    def _timed(tris) -> float:
        best = float("inf")
        for _repeat in range(3):
            started = time.perf_counter()
            boundary_loops(tris)
            best = min(best, time.perf_counter() - started)
        return best

    small_seconds = _timed(small)
    large_seconds = _timed(large)
    assert large_seconds <= max(8.0 * small_seconds, 0.5), (small_seconds, large_seconds)
    cases.append("boundary_extraction_scales_linearly_in_edges")

    print(json.dumps({"status": "passed", "tests": len(cases), "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
