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
    collapse_affected_vertices,
    incident_edges,
)
from core.topology import Topology
from spike.phase0a_common import icosahedron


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
        _cost, source, target, _version = record
        plan, _reason = topo.simulate(source, target)
        if plan is None:
            continue
        affected = collapse_affected_vertices(topo, source, target)
        previous_edges = incident_edges(topo, affected)
        topo.apply(plan)
        merge_vertex_quadrics(quadrics, source, target)
        affected.update(topo.v_neighbors[target])
        queue.refresh_one_ring(topo, quadrics, affected, previous_edges)
        accepted.append((source, target))
    return accepted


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
    old_record = next(record for record in queue.heap if record[1:3] == (0, 1))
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
    assert any(record[1:3] == (0, 1) and record[3] == old_version + 1 for record in popped)
    cases.append("lazy_heap_skips_stale_record")

    retry_queue = DirectionalCandidateHeap.build(topo, quadrics)
    rejected = retry_queue.pop_valid(topo)
    assert rejected is not None
    _cost, source, target, rejected_version = rejected
    retry_queue.refresh_one_ring(topo, quadrics, {source, target})
    retried = []
    while True:
        record = retry_queue.pop_valid(topo)
        if record is None:
            break
        retried.append(record)
    assert any(
        record[1:3] == (source, target) and record[3] > rejected_version
        for record in retried
    )
    cases.append("rejected_candidate_reinserted_after_refresh")

    first = _collapse_sequence(4)
    second = _collapse_sequence(4)
    assert len(first) == 4
    assert first == second
    cases.append("deterministic_collapse_sequence")

    print(json.dumps({"status": "passed", "tests": len(cases), "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
