from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.mesh_validation import boundary_loops, boundary_vertex_mask, edge_faces
from core.topology import Topology
from core.volume import (
    bbox_diagonal,
    patch_volume_delta,
    signed_volume,
    vertex_removal_volume_delta,
)
from spike.phase0a_common import (
    flag_grid,
    icosahedron,
    open_cylinder,
    sphere_with_holes,
    triangulated_cube,
)


def _boundary_edge_set(tris) -> set[tuple[int, int]]:
    return {edge for edge, faces in edge_faces(tris).items() if len(faces) == 1}


def main() -> None:
    cases = []

    fixtures = {
        "flag_grid": flag_grid(),
        "open_cylinder": open_cylinder(),
        "sphere_one_hole": sphere_with_holes(2, 1),
        "sphere_four_holes": sphere_with_holes(2, 4),
    }

    # The relaxed invariant only relaxes edge incidence; everything else holds.
    for label, (verts, tris) in fixtures.items():
        topo = Topology(verts, tris, allow_boundary=True)
        topo.validate_invariants()
        expected_mask = boundary_vertex_mask(tris, len(verts))
        assert np.array_equal(topo.boundary_vertex_mask(), expected_mask), label
        assert set(topo.boundary_edges()) == _boundary_edge_set(tris), label
        assert len(topo.boundary_edges()) == sum(
            len(loop) for loop in boundary_loops(tris)
        ), label
    cases.append("open_topology_exposes_the_boundary_it_was_built_from")

    # A boundary mesh must still be refused by the closed constructor's checks.
    verts, tris = flag_grid(4, 3)
    closed_topo = Topology(verts, tris)
    try:
        closed_topo.validate_invariants()
        raise AssertionError("closed invariants must reject a sheet")
    except AssertionError as exc:
        assert "oriented 2-manifold" in str(exc) or "edge incidence" in str(exc), exc
    cases.append("closed_invariants_still_reject_boundary_edges")

    # Interior vertices plan exactly as they do on a closed mesh; boundary
    # vertices are structurally unplannable, which is what makes PRESERVE safe.
    for label, (verts, tris) in fixtures.items():
        topo = Topology(verts, tris, allow_boundary=True)
        mask = topo.boundary_vertex_mask()
        interior_plans = 0
        for vertex_id, alive in enumerate(topo.v_alive):
            if not alive:
                continue
            plan, reason = topo.simulate_vertex_removal(vertex_id)
            if mask[vertex_id]:
                assert plan is None and reason == "cavity_invalid", (label, vertex_id)
            else:
                assert plan is not None, (label, vertex_id, reason)
                assert len(plan.new_tris) == len(plan.removed_faces) - 2, label
                interior_plans += 1
        assert interior_plans == int((~mask).sum()), label
    cases.append("interior_vertices_plan_and_boundary_vertices_do_not")

    # Removing every interior vertex that touches the boundary ring keeps the
    # boundary loops byte-identical and the surface a valid manifold.
    for label, (verts, tris) in fixtures.items():
        topo = Topology(verts, tris, allow_boundary=True)
        original_loops = boundary_loops(tris)
        mask = topo.boundary_vertex_mask()
        applied = 0
        for vertex_id, alive in enumerate(list(topo.v_alive)):
            if not alive or mask[vertex_id] or not topo.v_alive[vertex_id]:
                continue
            plan, _reason = topo.simulate_vertex_removal(vertex_id)
            if plan is None:
                continue
            topo.apply_vertex_removal(plan, 1)
            topo.validate_invariants()
            applied += 1
        assert applied > 0, label
        live = topo.compact_tris()
        assert boundary_loops(live) == original_loops, label
        assert np.array_equal(topo.boundary_vertex_mask(), mask), label
        assert topo.alive_triangle_count == len(tris) - 2 * applied, label
    cases.append("interior_removal_preserves_every_boundary_loop")

    # A one-ring whose ring edges are themselves boundary edges is the case the
    # closed edge-incidence rule used to reject outright.
    fan_verts = np.asarray(
        [(0.0, 0.0, 0.0)]
        + [
            (float(np.cos(angle)), float(np.sin(angle)), 0.2 * float(np.sin(3.0 * angle)))
            for angle in np.linspace(0.0, 2.0 * np.pi, 6, endpoint=False)
        ],
        dtype=np.float64,
    )
    fan_tris = np.asarray(
        [(0, index, index % 6 + 1) for index in range(1, 7)],
        dtype=np.int32,
    )
    open_fan = Topology(fan_verts, fan_tris, allow_boundary=True)
    open_fan.validate_invariants()
    plan, reason = open_fan.simulate_vertex_removal(0)
    assert plan is not None, reason
    open_fan.apply_vertex_removal(plan, 1)
    open_fan.validate_invariants()
    assert open_fan.alive_triangle_count == 4
    assert boundary_loops(open_fan.compact_tris()) == [(1, 2, 3, 4, 5, 6)]
    closed_fan = Topology(fan_verts, fan_tris)
    assert closed_fan.simulate_vertex_removal(0) == (None, "topology_edge_incidence")
    cases.append("disk_centre_removal_needs_the_relaxed_edge_incidence_rule")

    # A retriangulation may not invent a boundary edge of its own.
    hole_verts, hole_tris = sphere_with_holes(2, 1)
    hole_topo = Topology(hole_verts, hole_tris, allow_boundary=True)
    hole_loop = boundary_loops(hole_tris)[0]
    for vertex_id in hole_loop:
        plan, reason = hole_topo.simulate_vertex_removal(vertex_id)
        assert plan is None and reason == "cavity_invalid", vertex_id
    cases.append("boundary_loop_vertices_never_yield_a_plan")

    # R1: closed fixtures produce byte-identical plans in both constructors.
    for label, (verts, tris) in (
        ("cube", triangulated_cube()),
        ("icosahedron", icosahedron()),
    ):
        strict = Topology(verts, tris)
        relaxed = Topology(verts, tris, allow_boundary=True)
        strict.validate_invariants()
        relaxed.validate_invariants()
        for vertex_id, alive in enumerate(strict.v_alive):
            if not alive:
                continue
            strict_plan, strict_reason = strict.simulate_vertex_removal(vertex_id)
            relaxed_plan, relaxed_reason = relaxed.simulate_vertex_removal(vertex_id)
            assert strict_reason == relaxed_reason, (label, vertex_id)
            if strict_plan is None:
                assert relaxed_plan is None, (label, vertex_id)
                continue
            assert strict_plan.signature == relaxed_plan.signature, (label, vertex_id)
        assert not relaxed.boundary_vertex_mask().any(), label
    cases.append("closed_inputs_plan_identically_under_both_constructors")

    # --- v2: boundary-vertex removal -------------------------------------
    for label, (verts, tris) in fixtures.items():
        topo = Topology(verts, tris, allow_boundary=True)
        mask = topo.boundary_vertex_mask()
        boundary_edges = set(topo.boundary_edges())
        planned = 0
        for vertex_id in np.flatnonzero(mask):
            vertex_id = int(vertex_id)
            path, reason = topo.ordered_boundary_path(vertex_id)
            if path is None:
                assert reason == "cavity_invalid", (label, vertex_id, reason)
                continue
            # p0 and pk are exactly the two boundary neighbours, and every
            # consecutive pair spans a face of the star.
            assert len(path) == len(topo.v_neighbors[vertex_id]), label
            assert len(set(path)) == len(path), label
            ends = {path[0], path[-1]}
            assert {
                tuple(sorted((vertex_id, end))) for end in ends
            } <= boundary_edges, (label, vertex_id)
            interior_neighbours = set(path[1:-1])
            assert not any(
                tuple(sorted((vertex_id, neighbour))) in boundary_edges
                for neighbour in interior_neighbours
            ), (label, vertex_id)

            plan, plan_reason = topo.simulate_vertex_removal(
                vertex_id,
                allow_boundary_removal=True,
            )
            if plan is None:
                assert plan_reason is not None, (label, vertex_id)
                continue
            planned += 1
            assert plan.boundary_cycle == path, (label, vertex_id)
            assert plan.cap_triangle == (path[0], vertex_id, path[-1]), label
            assert plan.boundary_chord == (
                min(path[0], path[-1]),
                max(path[0], path[-1]),
            ), label
            assert plan.boundary_chord not in topo.edge_tris, label
            # A boundary removal drops exactly one triangle.
            assert len(plan.new_tris) == len(plan.removed_faces) - 1, label
        # A triangular hole offers no plannable boundary vertex at all: the
        # chord its removal needs is already an edge of the loop.
        expected = any(len(loop) > 3 for loop in boundary_loops(tris))
        assert (planned > 0) == expected, (label, planned)
        # An interior vertex has no boundary path at all.
        interior = int(np.flatnonzero(~mask)[0]) if (~mask).any() else None
        if interior is not None:
            assert topo.ordered_boundary_path(interior) == (None, "cavity_invalid")
    cases.append("boundary_paths_and_plans_match_the_half_disk_contract")

    # dV for a boundary removal is origin free only because of the cap.
    verts, tris = flag_grid(6, 5)
    topo = Topology(verts, tris, allow_boundary=True)
    diagonal = bbox_diagonal(verts)
    tolerance = 1e-12 * diagonal**3
    checked = 0
    curved = 0
    for vertex_id in np.flatnonzero(topo.boundary_vertex_mask()):
        plan, _reason = topo.simulate_vertex_removal(
            int(vertex_id),
            allow_boundary_removal=True,
        )
        if plan is None:
            continue
        checked += 1
        capped_old = np.vstack(
            (plan.old_tris, np.asarray((plan.cap_triangle,), dtype=np.int32))
        )
        delta = vertex_removal_volume_delta(topo.verts, plan)
        assert np.isclose(
            delta,
            vertex_removal_volume_delta(topo.verts, plan, topo.vert_rows),
            rtol=0.0,
            atol=tolerance,
        )
        for offset in ((0.0, 0.0, 0.0), (13.0, -7.0, 3.0), (1e4, -3e4, 7e4)):
            moved = topo.verts + np.asarray(offset, dtype=np.float64)
            assert abs(
                patch_volume_delta(moved, capped_old, plan.new_tris) - delta
            ) <= max(tolerance, 1e-9 * abs(delta)), (vertex_id, offset)
        # Measured against two different fixed origins, the capped difference
        # is invariant and the uncapped one is not: the half disk and the new
        # patch do not span the same cycle until the cap closes it.
        centre = topo.verts.mean(axis=0)
        origins = (centre, centre + diagonal)

        def _difference(old_patch, origin):
            return signed_volume(topo.verts, plan.new_tris, origin) - signed_volume(
                topo.verts,
                old_patch,
                origin,
            )

        capped_values = [_difference(capped_old, origin) for origin in origins]
        uncapped_values = [_difference(plan.old_tris, origin) for origin in origins]
        assert abs(capped_values[0] - capped_values[1]) <= tolerance, vertex_id
        assert np.isclose(capped_values[0], delta, rtol=0.0, atol=tolerance), vertex_id
        # The origin sensitivity the cap removes is exactly its own area
        # vector, so a collinear boundary vertex has nothing to fix.
        first, middle, last = (
            topo.verts[plan.cap_triangle[0]],
            topo.verts[plan.cap_triangle[1]],
            topo.verts[plan.cap_triangle[2]],
        )
        cap_area = 0.5 * float(
            np.linalg.norm(np.cross(first - middle, last - middle))
        )
        if cap_area > 1e-9 * diagonal**2:
            assert abs(uncapped_values[0] - uncapped_values[1]) > tolerance, vertex_id
            curved += 1
        else:
            assert abs(uncapped_values[0] - uncapped_values[1]) <= tolerance, vertex_id
    assert checked > 0 and curved > 0
    cases.append("capped_delta_is_origin_free_where_the_uncapped_one_is_not")

    # A chord that already exists would weld the boundary instead of shortening
    # it, so a triangular hole cannot be simplified away.
    hole_verts, hole_tris = sphere_with_holes(2, 1)
    hole_topo = Topology(hole_verts, hole_tris, allow_boundary=True)
    triangular_loop = boundary_loops(hole_tris)[0]
    assert len(triangular_loop) == 3
    for vertex_id in triangular_loop:
        plan, reason = hole_topo.simulate_vertex_removal(
            vertex_id,
            allow_boundary_removal=True,
        )
        assert plan is None and reason == "topology_edge_incidence", (vertex_id, reason)
    cases.append("an_existing_chord_blocks_closing_a_triangular_hole")

    # R1: allow_boundary_removal cannot change a closed mesh, which has no
    # boundary vertices to offer it.
    for label, (verts, tris) in (
        ("cube", triangulated_cube()),
        ("icosahedron", icosahedron()),
    ):
        topo = Topology(verts, tris, allow_boundary=True)
        for vertex_id, alive in enumerate(topo.v_alive):
            if not alive:
                continue
            plain = topo.simulate_vertex_removal(vertex_id)
            relaxed = topo.simulate_vertex_removal(
                vertex_id,
                allow_boundary_removal=True,
            )
            assert (plain[0] is None) == (relaxed[0] is None), (label, vertex_id)
            assert plain[1] == relaxed[1], (label, vertex_id)
            if plain[0] is not None:
                assert plain[0].signature == relaxed[0].signature, (label, vertex_id)
                assert relaxed[0].cap_triangle is None, (label, vertex_id)
    cases.append("boundary_removal_is_inert_on_closed_input")

    print(json.dumps({"status": "passed", "tests": len(cases), "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
