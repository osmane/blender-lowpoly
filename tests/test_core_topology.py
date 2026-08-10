from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.topology import Topology, VertexRemovalPlanDiagnostics
from spike.phase0a_common import (
    euler_characteristic,
    icosahedron,
    tetrahedron,
    triangulated_cube,
)


def _first_valid(topo: Topology):
    for vertex_id, alive in enumerate(topo.v_alive):
        if alive:
            plan, reason = topo.simulate_vertex_removal(vertex_id)
            if plan is not None:
                return vertex_id, plan
    raise AssertionError("No valid vertex removal")


def main() -> None:
    cases = []
    verts, tris = tetrahedron()
    tetra = Topology(verts, tris)
    before = tetra.snapshot()
    plan, reason = tetra.simulate_vertex_removal(0)
    assert plan is None and reason == "duplicate_or_degenerate"
    assert tetra.snapshot().tris.tobytes() == before.tris.tobytes()
    cases.append("tetra_duplicate_opposite_face_rejection_is_transactional")

    verts, tris = triangulated_cube()
    cube = Topology(verts, tris)
    vertex_id, cube_plan = _first_valid(cube)
    before = cube.compact_tris()
    before_edges = set(cube.edge_tris)
    before_neighbors = {
        vertex: set(neighbors) for vertex, neighbors in cube.v_neighbors.items()
    }
    tris_identity = id(cube.tris)
    alive_identity = id(cube.t_alive)
    assert cube_plan.vertex_id == vertex_id
    assert cube_plan.new_face_slots == cube_plan.removed_faces[:-2]
    assert len(cube_plan.new_tris) == len(cube_plan.boundary_cycle) - 2
    cube.apply_vertex_removal(cube_plan, current_pass_id=7)
    after_edges = set(cube.edge_tris)
    changed_neighbors = {
        vertex
        for vertex in set(before_neighbors) | set(cube.v_neighbors)
        if before_neighbors.get(vertex, set()) != cube.v_neighbors.get(vertex, set())
    }
    assert set(cube_plan.removed_edges) == before_edges - after_edges
    assert set(cube_plan.added_edges) == after_edges - before_edges
    assert set(cube_plan.adjacency_changed_vertices) == changed_neighbors
    assert id(cube.tris) == tris_identity and id(cube.t_alive) == alive_identity
    assert cube.alive_triangle_count == len(before) - 2
    assert all(cube.creation_pass_id[slot] == 7 for slot in cube_plan.new_face_slots)
    assert all(not cube.t_alive[slot] for slot in cube_plan.removed_faces[-2:])
    cube.validate_invariants()
    assert euler_characteristic(int(cube.v_alive.sum()), cube.compact_tris()) == 2
    cases.append("cube_fixed_slot_apply_invariants_and_exact_frontier")

    cube.restore(cube.snapshot())

    verts, tris = icosahedron()
    sphere = Topology(verts, tris)
    source, plan = _first_valid(sphere)
    original_tris = sphere.tris.copy()
    original_alive = sphere.t_alive.copy()
    original_snapshot = sphere.snapshot()
    assert sphere.v_alive[source]
    assert len(plan.removed_faces) == len(plan.boundary_cycle)
    assert len(plan.new_tris) == len(plan.removed_faces) - 2
    # Simulation is transactional and cannot mutate the live topology.
    assert np.array_equal(sphere.tris, original_tris)
    assert np.array_equal(sphere.t_alive, original_alive)
    repeated, repeated_reason = sphere.simulate_vertex_removal(source)
    assert repeated_reason is None and repeated is not None
    assert repeated.boundary_cycle == plan.boundary_cycle
    assert repeated.triangulation_key == plan.triangulation_key
    assert repeated.signature == plan.signature
    sphere.apply_vertex_removal(plan, current_pass_id=1)
    sphere.validate_invariants()
    assert not sphere.v_alive[source]
    assert source not in set(map(int, sphere.compact_tris().ravel()))
    assert sphere.alive_triangle_count == len(tris) - 2
    assert euler_characteristic(int(sphere.v_alive.sum()), sphere.compact_tris()) == 2
    sphere.restore(original_snapshot)
    sphere.validate_invariants()
    assert sphere.snapshot().tris.tobytes() == original_snapshot.tris.tobytes()
    assert sphere.snapshot().creation_pass_id.tobytes() == original_snapshot.creation_pass_id.tobytes()
    cases.append("icosphere_canonical_plan_apply_and_byte_checkpoint_restore")

    lazy = Topology(verts, tris)
    diagnostics = VertexRemovalPlanDiagnostics()
    first_lazy = next(lazy.iter_vertex_removal_plans(0, diagnostics=diagnostics))
    eager_plans, eager_reason, eager_attempts = lazy.vertex_removal_plans(0)
    assert diagnostics.attempts == 1
    assert eager_reason is None and eager_attempts == 5
    assert first_lazy.signature == eager_plans[0].signature
    cases.append("lazy_triangulation_preserves_order_and_stops_after_first_plan")

    class NoGlobalEdgeIteration(dict):
        def __iter__(self):
            raise AssertionError("vertex planning iterated the global edge map")

    no_global_copy = Topology(verts, tris)
    no_global_copy.edge_tris = NoGlobalEdgeIteration(no_global_copy.edge_tris)
    no_copy_plan, no_copy_reason = no_global_copy.simulate_vertex_removal(0)
    assert no_copy_reason is None and no_copy_plan is not None
    cases.append("vertex_planning_does_not_scan_or_copy_global_edge_map")

    limited = Topology(verts, tris)
    plans, reason, attempts = limited.vertex_removal_plans(0, max_valence=4)
    assert not plans and reason == "cavity_valence_limit" and attempts == 0
    assert limited.alive_triangle_count == len(tris)
    cases.append("high_valence_budget_exhausts_without_mutation")

    print(json.dumps({"status": "passed", "tests": len(cases), "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
