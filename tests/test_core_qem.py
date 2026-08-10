from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.quadric import (
    compute_initial_quadrics,
    directional_endpoint_cost,
    evaluate_quadric,
    merge_vertex_quadrics,
    triangle_plane_quadric,
)
from core.simplify import (
    DirectionalCandidateHeap,
    SimplifyStats,
    collapse_refresh_vertices,
    incident_edge_frontier,
    incident_edges,
    predicted_merged_degree,
)
from core.topology import Topology
from spike.phase0a_common import icosahedron, triangulated_cube


def _collapse_sequence(limit: int) -> list[tuple[int, int]]:
    verts, tris = icosahedron()
    topo = Topology(verts, tris)
    quadrics = compute_initial_quadrics(topo.verts, topo.tris)
    queue = DirectionalCandidateHeap.build(topo, quadrics)
    accepted = []
    while len(accepted) < limit:
        record = queue.pop_valid(topo)
        if record is None:
            break
        _cost, _valence_excess, _predicted_degree, source, target, _version = record
        plan, _reason = topo.simulate(source, target)
        if plan is None:
            continue
        affected = collapse_refresh_vertices(plan)
        previous_edges, degree_scans = incident_edge_frontier(topo, affected)
        topo.apply(plan)
        merge_vertex_quadrics(quadrics, source, target)
        queue.refresh_edges(
            topo,
            quadrics,
            previous_edges | set(plan.removed_edges) | set(plan.added_edges),
            affected_count=len(affected),
            degree_scans=degree_scans,
        )
        accepted.append((source, target))
    return accepted


def _random_closed_icosahedron(seed: int) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    verts, tris = icosahedron()
    verts = verts * (1.0 + rng.normal(0.0, 0.08, size=(len(verts), 1)))
    order = rng.permutation(len(verts))
    inverse = np.empty(len(order), dtype=np.int32)
    inverse[order] = np.arange(len(order), dtype=np.int32)
    verts = verts[order]
    tris = inverse[tris]
    tris = tris[rng.permutation(len(tris))]
    return verts, tris


def _priority_snapshot(queue: DirectionalCandidateHeap, topo: Topology):
    return {
        direction: record[:5]
        for direction, record in queue.current_records(topo).items()
    }


def _assert_incremental_matches_rebuild(seed: int, collapse_limit: int) -> None:
    verts, tris = _random_closed_icosahedron(seed)
    topo = Topology(verts, tris)
    quadrics = compute_initial_quadrics(topo.verts, topo.tris)
    queue = DirectionalCandidateHeap.build(topo, quadrics)

    for _collapse_index in range(collapse_limit):
        rebuilt = DirectionalCandidateHeap.build(topo, quadrics)
        assert _priority_snapshot(queue, topo) == _priority_snapshot(rebuilt, topo)
        incremental_record = queue.pop_valid(topo)
        rebuild_record = rebuilt.pop_valid(topo)
        assert incremental_record is not None and rebuild_record is not None
        assert incremental_record[:5] == rebuild_record[:5]
        _cost, _excess, _degree, source, target, _version = incremental_record
        plan, reason = topo.simulate(source, target)
        assert plan is not None, reason

        refresh_vertices = collapse_refresh_vertices(plan)
        previous_edges, degree_scans = incident_edge_frontier(topo, refresh_vertices)
        topo.apply(plan)
        merge_vertex_quadrics(quadrics, source, target)
        queue.refresh_edges(
            topo,
            quadrics,
            previous_edges | set(plan.removed_edges) | set(plan.added_edges),
            affected_count=len(refresh_vertices),
            degree_scans=degree_scans,
        )

    rebuilt = DirectionalCandidateHeap.build(topo, quadrics)
    assert _priority_snapshot(queue, topo) == _priority_snapshot(rebuilt, topo)


def main() -> None:
    cases = []

    plane = triangle_plane_quadric(
        np.asarray(((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)))
    )
    assert np.isclose(evaluate_quadric(plane, np.asarray((0.25, 0.25, 0.0))), 0.0)
    assert np.isclose(evaluate_quadric(plane, np.asarray((0.25, 0.25, 2.0))), 4.0)
    cases.append("analytic_plane_distance")

    verts = np.asarray(
        (
            (0.0, 0.0, 0.0),
            (1.0, 0.0, 0.0),
            (0.0, 1.0, 0.0),
            (0.0, 0.0, 1.0),
        ),
        dtype=np.float64,
    )
    tris = np.asarray(((0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)), dtype=np.int32)
    quadrics = compute_initial_quadrics(verts, tris)
    cost_0_to_1 = directional_endpoint_cost(verts, quadrics, 0, 1)
    cost_1_to_0 = directional_endpoint_cost(verts, quadrics, 1, 0)
    assert np.isclose(cost_0_to_1, 1.0)
    assert np.isclose(cost_1_to_0, 1.0 / 3.0)
    assert cost_1_to_0 < cost_0_to_1
    cases.append("directional_corner_order")

    topo = Topology(verts, tris)
    queue = DirectionalCandidateHeap.build(topo, quadrics)
    old_version = queue.edge_ver[(0, 1)]
    old_record = next(record for record in queue.heap if record[3:5] == (0, 1))
    quadrics[0] *= 2.0
    queue.refresh_one_ring(topo, quadrics, {0})
    assert queue.edge_ver[(0, 1)] == old_version + 1
    assert old_record in queue.heap
    popped = []
    while True:
        record = queue.pop_valid(topo)
        if record is None:
            break
        popped.append(record)
    assert old_record not in popped
    assert any(record[3:5] == (0, 1) and record[5] == old_version + 1 for record in popped)
    cases.append("lazy_heap_skips_stale_record")

    retry_queue = DirectionalCandidateHeap.build(topo, quadrics)
    rejected = retry_queue.pop_valid(topo)
    assert rejected is not None
    _cost, _valence_excess, _predicted_degree, source, target, rejected_version = rejected
    retry_queue.mark_rejected(rejected)
    assert (source, target) not in retry_queue.current_records(topo)
    retry_queue.refresh_one_ring(topo, quadrics, {source, target})
    retried = []
    while True:
        record = retry_queue.pop_valid(topo)
        if record is None:
            break
        retried.append(record)
    assert any(
        record[3:5] == (source, target) and record[5] > rejected_version
        for record in retried
    )
    cases.append("rejected_candidate_reinserted_after_refresh")

    rebuild_stats = SimplifyStats()
    rebuild_queue = DirectionalCandidateHeap.build(
        topo,
        quadrics,
        stats=rebuild_stats,
    )
    rebuild_rejected = rebuild_queue.pop_valid(topo)
    assert rebuild_rejected is not None
    rejected_direction = rebuild_rejected[3:5]
    rebuild_queue.mark_rejected(rebuild_rejected)
    refresh_vertex = next(
        vertex for vertex in topo.v_neighbors if vertex not in rejected_direction
    )
    for _index in range(6):
        rebuild_queue.refresh_one_ring(topo, quadrics, {refresh_vertex})
    before_rebuild = _priority_snapshot(rebuild_queue, topo)
    assert rejected_direction not in before_rebuild
    assert len(rebuild_queue.heap) > len(before_rebuild)
    assert rebuild_queue.maybe_rebuild(
        topo,
        quadrics,
        ratio_threshold=1.0,
        min_records=0,
    )
    assert len(rebuild_queue.heap) == len(before_rebuild)
    assert _priority_snapshot(rebuild_queue, topo) == before_rebuild
    assert rejected_direction not in rebuild_queue.current_records(topo)
    assert rebuild_stats.heap_rebuilds == 1
    assert rebuild_stats.heap_rebuild_records == len(before_rebuild)
    cases.append("heap_rebuild_compacts_and_preserves_rejected_version")

    cube_verts, cube_tris = triangulated_cube()
    cube = Topology(cube_verts, cube_tris)
    zero_quadrics = np.zeros((len(cube_verts), 10), dtype=np.float64)
    balanced = DirectionalCandidateHeap.build(cube, zero_quadrics)
    first_balanced = balanced.pop_valid(cube)
    assert first_balanced is not None
    assert first_balanced[0] == 0.0
    assert first_balanced[2] == 4
    assert first_balanced[3:5] == (1, 5)
    assert predicted_merged_degree(cube, 0, 1) == 5
    assert predicted_merged_degree(cube, 1, 5) == 4
    cases.append("equal_qem_cost_prefers_lower_merged_valence")

    stats = SimplifyStats()
    measured_queue = DirectionalCandidateHeap.build(topo, quadrics, stats=stats)
    assert stats.heap_pushes == 2 * len(topo.edge_tris)
    assert stats.max_heap_size == stats.heap_pushes
    measured_record = measured_queue.pop_valid(topo)
    assert measured_record is not None
    assert stats.heap_pops == 1 and stats.stale_heap_pops == 0
    measured_queue.refresh_one_ring(topo, quadrics, {0})
    assert stats.refresh_calls == 1
    assert stats.refresh_affected_vertices == 1
    assert stats.refresh_degree_scans == len(topo.v_neighbors[0])
    cases.append("performance_stats_track_heap_and_refresh")

    for seed in range(10):
        _assert_incremental_matches_rebuild(seed, collapse_limit=5)
    cases.append("random_closed_mesh_incremental_queue_matches_full_rebuild")

    first = _collapse_sequence(4)
    second = _collapse_sequence(4)
    assert len(first) == 4
    assert first == second
    cases.append("deterministic_collapse_sequence")

    print(json.dumps({"status": "passed", "tests": len(cases), "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
