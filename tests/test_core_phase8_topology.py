from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.mesh_validation import boundary_loops, topology_preflight
from core.topology import Topology
from spike.phase0a_common import flag_grid, open_cylinder, sphere_with_holes


MAX_TRIANGLES = 10_000


def _fixture(label, mesh):
    verts, tris = mesh
    print(f"FIXTURE {label}: V={len(verts)} T={len(tris)}")
    assert len(tris) <= MAX_TRIANGLES, (label, len(tris))
    return verts, tris


def _directed_edges(topo: Topology):
    for edge in sorted(topo.edge_tris):
        yield edge
        yield edge[::-1]


def _first(topo: Topology, reason: str | None, incidence: int):
    for source, target in _directed_edges(topo):
        edge = tuple(sorted((source, target)))
        if len(topo.edge_tris[edge]) != incidence:
            continue
        if topo.link_condition_reason(source, target) == reason:
            return source, target
    raise AssertionError((reason, incidence))


def main() -> None:
    cases = []
    fixtures = {
        "flag": _fixture("flag_grid(8,6)", flag_grid(8, 6)),
        "cylinder": _fixture("open_cylinder(12,4)", open_cylinder(12, 4)),
        "hole": _fixture("sphere_with_holes(2,1)", sphere_with_holes(2, 1)),
    }

    # The binding probe freezes both the new accepted set and the stable
    # rejection categories before the simplifier starts using these plans.
    expected = {
        "flag": (210, 56, 4, 46),
        "cylinder": (216, 48, 0, 48),
        "hole": (943, 0, 0, 11),
    }
    measured = {}
    for label, (verts, tris) in fixtures.items():
        topo = Topology(verts, tris, allow_boundary=True)
        counts = {
            "interior": 0,
            "boundary": 0,
            "topology_boundary_bridge": 0,
            "boundary_target": 0,
        }
        for source, target in _directed_edges(topo):
            incidence = len(topo.edge_tris[tuple(sorted((source, target)))])
            reason = topo.link_condition_reason(source, target)
            if reason is None:
                counts["boundary" if incidence == 1 else "interior"] += 1
                delta, simulate_reason = topo.simulate(source, target)
                assert simulate_reason is None and delta is not None
                assert len(delta.removed_faces) == incidence
            elif reason in counts:
                counts[reason] += 1
        actual = (
            counts["interior"],
            counts["boundary"],
            counts["topology_boundary_bridge"],
            counts["boundary_target"],
        )
        assert actual == expected[label], (label, actual)
        measured[label] = counts
    cases.append("boundary_aware_link_condition_matches_the_measured_table")

    flag_topo = Topology(*fixtures["flag"], allow_boundary=True)
    bridge_source, bridge_target = _first(
        flag_topo, "topology_boundary_bridge", 2
    )
    assert flag_topo.simulate(bridge_source, bridge_target) == (
        None,
        "topology_boundary_bridge",
    )
    boundary_source, interior_target = _first(flag_topo, "boundary_target", 2)
    assert flag_topo._is_boundary_vertex(boundary_source)
    assert not flag_topo._is_boundary_vertex(interior_target)
    reverse, reverse_reason = flag_topo.simulate(interior_target, boundary_source)
    assert reverse_reason is None and reverse is not None
    assert len(reverse.removed_faces) == 2
    cases.append("directed_boundary_policy_rejects_bridges_and_boundary_to_interior")

    # Every newly admitted boundary direction has identical row/full decisions
    # and rewrites, and removes exactly its single incident triangle.
    checked = 0
    for label, (verts, tris) in fixtures.items():
        topo = Topology(verts, tris, allow_boundary=True)
        for source, target in _directed_edges(topo):
            edge = tuple(sorted((source, target)))
            if len(topo.edge_tris[edge]) != 1:
                continue
            delta, reason = topo.simulate(source, target)
            rows, rows_reason = topo.simulate_rows(source, target)
            assert reason == rows_reason, (label, source, target)
            assert (delta is None) == (rows is None), (label, source, target)
            if delta is None:
                continue
            assert len(delta.removed_faces) == 1, (label, source, target)
            assert tuple(delta.rewired_faces) == rows.rewired_faces
            assert tuple(map(tuple, delta.rewired_tris.tolist())) == rows.rewired_tris
            checked += 1
    assert checked == 104, checked
    cases.append("boundary_simulate_and_row_kernel_are_equivalent")

    # Every boundary direction is independently safe to apply, not merely to
    # simulate: no loop can split, merge, or fall below three vertices.
    applied = 0
    for label, (verts, tris) in fixtures.items():
        original = Topology(verts, tris, allow_boundary=True)
        original_loop_count = len(boundary_loops(tris))
        accepted = [
            (source, target)
            for source, target in _directed_edges(original)
            if len(original.edge_tris[tuple(sorted((source, target)))]) == 1
            and original.link_condition_reason(source, target) is None
        ]
        for source, target in accepted:
            topo = Topology(verts, tris, allow_boundary=True)
            delta, reason = topo.simulate(source, target)
            assert reason is None and delta is not None, (label, source, target)
            topo.apply(delta)
            topo.validate_invariants()
            loops = boundary_loops(topo.compact_tris())
            assert len(loops) == original_loop_count, (label, source, target)
            assert all(len(loop) >= 3 for loop in loops), (label, source, target)
            assert topo.alive_triangle_count == len(tris) - 1
            applied += 1
    assert applied == checked
    cases.append("every_boundary_direction_preserves_manifold_loop_invariants")

    # A boundary collapse shortens one loop by one vertex without changing the
    # loop count; restore returns every journal-owned array byte-for-byte.
    topo = Topology(*fixtures["cylinder"], allow_boundary=True)
    original = topo.snapshot()
    original_loops = boundary_loops(topo.compact_tris())
    source, target = _first(topo, None, 1)
    delta, reason = topo.simulate(source, target)
    assert reason is None and delta is not None
    topo.apply(delta)
    topo.validate_invariants()
    result_loops = boundary_loops(topo.compact_tris())
    assert len(result_loops) == len(original_loops) == 2
    assert sorted(map(len, result_loops)) == [11, 12]
    assert topo.alive_triangle_count == len(fixtures["cylinder"][1]) - 1
    topo.restore(original)
    topo.validate_invariants()
    restored = topo.snapshot()
    assert restored.tris.tobytes() == original.tris.tobytes()
    assert restored.v_alive.tobytes() == original.v_alive.tobytes()
    assert restored.t_alive.tobytes() == original.t_alive.tobytes()
    assert restored.creation_pass_id.tobytes() == original.creation_pass_id.tobytes()
    cases.append("boundary_apply_preserves_loops_and_snapshot_restore_is_exact")

    # The three-edge hole cannot collapse to an invalid two-edge loop.
    hole_topo = Topology(*fixtures["hole"], allow_boundary=True)
    triangular_loop = boundary_loops(fixtures["hole"][1])[0]
    assert len(triangular_loop) == 3
    for source in triangular_loop:
        for target in triangular_loop:
            if tuple(sorted((source, target))) in hole_topo.edge_tris:
                assert hole_topo.link_condition_reason(source, target) == (
                    "topology_link_condition"
                )
    cases.append("three_edge_boundary_loop_cannot_collapse")

    # Geometry and manifold adversaries keep their existing stable failures.
    degenerate_verts = np.asarray(
        [(0, 1, 0), (0, 0, 0), (-1, 0.5, 0), (1, 0, 0), (2, 0, 0)],
        dtype=np.float64,
    )
    degenerate_tris = np.asarray(
        ((0, 1, 2), (0, 2, 3), (0, 3, 4)), dtype=np.int32
    )
    degenerate = Topology(degenerate_verts, degenerate_tris, allow_boundary=True)
    delta, reason = degenerate.simulate(0, 1)
    assert delta is None and reason == "duplicate_or_degenerate"

    nonmanifold_tris = np.asarray(
        ((0, 1, 2), (1, 0, 3), (0, 1, 4)), dtype=np.int32
    )
    nonmanifold_verts = np.asarray(
        ((0, 0, 0), (1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1)),
        dtype=np.float64,
    )
    assert topology_preflight(nonmanifold_tris, allow_boundary=True) == (
        "non_manifold_edge"
    )
    nonmanifold = Topology(nonmanifold_verts, nonmanifold_tris, allow_boundary=True)
    assert nonmanifold.link_condition_reason(0, 1) == "topology_edge_incidence"

    duplicate_tris = np.asarray(((0, 1, 2), (0, 1, 2)), dtype=np.int32)
    assert topology_preflight(duplicate_tris, allow_boundary=True) is not None
    cases.append("degenerate_duplicate_and_nonmanifold_adversaries_are_rejected")

    print(
        json.dumps(
            {"status": "passed", "tests": len(cases), "cases": cases, "measured": measured},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
