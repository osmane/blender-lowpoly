from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.topology import Topology
from spike.phase0a_common import (
    euler_characteristic,
    icosahedron,
    link_condition_counterexample,
    tetrahedron,
    triangulated_cube,
)


def _first_valid(topo: Topology):
    for source, target in sorted(topo.edge_tris):
        for directed in ((source, target), (target, source)):
            plan, reason = topo.simulate(*directed)
            if plan is not None:
                return directed, plan
    raise AssertionError("No valid directed collapse")


def main() -> None:
    cases = []
    verts, tris = link_condition_counterexample()
    counter = Topology(verts, tris)
    assert counter.link_condition_reason(0, 1) == "topology_link_condition"
    cases.append("link_condition_rejection")

    verts, tris = tetrahedron()
    tetra = Topology(verts, tris)
    plan, reason = tetra.simulate(0, 1)
    assert plan is None and reason == "duplicate_or_degenerate"
    cases.append("tetra_duplicate_rejection")

    verts, tris = triangulated_cube()
    cube = Topology(verts, tris)
    (_source, _target), cube_plan = _first_valid(cube)
    before = cube.compact_tris()
    before_edges = set(cube.edge_tris)
    before_neighbors = {
        vertex: set(neighbors) for vertex, neighbors in cube.v_neighbors.items()
    }
    tris_identity = id(cube.tris)
    alive_identity = id(cube.t_alive)
    cube.apply(cube_plan)
    after_edges = set(cube.edge_tris)
    changed_neighbors = {
        vertex
        for vertex in set(before_neighbors) | set(cube.v_neighbors)
        if before_neighbors.get(vertex, set()) != cube.v_neighbors.get(vertex, set())
    }
    assert set(cube_plan.removed_edges) == before_edges - after_edges
    assert set(cube_plan.added_edges) == after_edges - before_edges
    assert set(cube_plan.adjacency_changed_vertices) == changed_neighbors
    assert cube_plan.quadric_changed_vertices == (cube_plan.target,)
    assert id(cube.tris) == tris_identity and id(cube.t_alive) == alive_identity
    assert cube.alive_triangle_count == len(before) - 2
    cube.validate_invariants()
    assert euler_characteristic(int(cube.v_alive.sum()), cube.compact_tris()) == 2
    cases.append("cube_local_delta_apply_invariants_and_exact_frontier")

    verts, tris = icosahedron()
    sphere = Topology(verts, tris)
    (source, target), plan = _first_valid(sphere)
    original_tris = sphere.tris.copy()
    original_alive = sphere.t_alive.copy()
    assert sphere.v_alive[source] and sphere.v_alive[target]
    assert len(plan.removed_faces) == 2
    assert not hasattr(plan, "tris") and not hasattr(plan, "t_alive")
    assert len(plan.rewired_tris) == len(plan.rewired_faces)
    assert len(plan.removed_faces) + len(plan.rewired_faces) == len(sphere.v_tris[source])
    # Simulation is transactional and cannot mutate the live topology.
    assert np.array_equal(sphere.tris, original_tris)
    assert np.array_equal(sphere.t_alive, original_alive)
    sphere.apply(plan)
    sphere.validate_invariants()
    assert not sphere.v_alive[source] and sphere.v_alive[target]
    assert source not in set(map(int, sphere.compact_tris().ravel()))
    assert sphere.alive_triangle_count == len(tris) - 2
    assert euler_characteristic(int(sphere.v_alive.sum()), sphere.compact_tris()) == 2
    cases.append("icosphere_transactional_apply")

    print(json.dumps({"status": "passed", "tests": len(cases), "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
