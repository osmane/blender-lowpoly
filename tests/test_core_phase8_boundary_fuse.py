from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
for entry in (str(ROOT), str(HERE)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from core.contracts import SimplifyOptions
from core.gates import boundary_point_chord_reason
from core.mesh_validation import boundary_loops, topology_preflight
from core.quadric import compute_initial_quadrics
from core.simplify import select_fuse_candidate, simplify
from core.topology import Topology
from core.volume import OpenVolumeState, bbox_diagonal
from open_reference import BruteForceReference
from spike.phase0a_common import flag_grid, open_cylinder, sphere_with_holes


MAX_TRIANGLES = 10_000


def _fixture(label, mesh):
    verts, tris = mesh
    print(f"FIXTURE {label}: V={len(verts)} T={len(tris)}")
    assert len(tris) <= MAX_TRIANGLES, (label, len(tris))
    return verts, tris


def _options(**overrides) -> SimplifyOptions:
    values = dict(
        open_mesh_enabled=True,
        open_goal="TARGET_RATIO",
        target_ratio=0.50,
        simplify_primitive="FUSE",
        boundary_mode="SIMPLIFY",
        max_boundary_distance_ratio=1.0,
        max_open_local_displacement_ratio=0.10,
        max_open_total_volume_ratio=0.20,
        max_surface_distance_ratio=0.10,
        max_normal_deviation_deg=90.0,
        min_triangle_angle_deg=1.0,
    )
    values.update(overrides)
    return SimplifyOptions(**values)


def _run(verts, tris, options):
    return simplify(
        verts,
        tris,
        locked=None,
        reference=BruteForceReference(verts, tris),
        volume_state=OpenVolumeState.from_mesh(verts, tris),
        options=options,
    )


def _mesh_bytes(mesh) -> bytes:
    verts, tris = mesh
    return (
        np.asarray(verts, dtype="<f8").tobytes()
        + np.asarray(tris, dtype="<i4").tobytes()
    )


def main() -> None:
    cases = []
    fixtures = {
        "flag": _fixture("flag_grid(8,6)", flag_grid(8, 6)),
        "cylinder": _fixture("open_cylinder(12,4)", open_cylinder(12, 4)),
        "three_edge_hole": _fixture(
            "sphere_with_holes(2,1)", sphere_with_holes(2, 1)
        ),
    }

    measured = {}
    for label in ("flag", "cylinder"):
        verts, tris = fixtures[label]
        first_mesh, first_report = _run(verts, tris, _options())
        second_mesh, second_report = _run(verts, tris, _options())
        assert first_report.simplify_primitive == "FUSE"
        assert first_report.boundary_removed_count > 0, label
        assert first_report.accepted_fuses > first_report.boundary_removed_count
        assert len(tris) - len(first_mesh[1]) == (
            2 * first_report.accepted_fuses - first_report.boundary_removed_count
        )
        loops = boundary_loops(first_mesh[1])
        assert len(loops) == len(boundary_loops(tris)), label
        assert all(len(loop) >= 3 for loop in loops), label
        input_points = {row.tobytes() for row in np.asarray(verts, dtype=np.float64)}
        for loop in loops:
            assert all(first_mesh[0][vertex].tobytes() in input_points for vertex in loop)
        assert topology_preflight(first_mesh[1], allow_boundary=True) is None
        assert _mesh_bytes(first_mesh) == _mesh_bytes(second_mesh), label
        assert asdict(first_report) == asdict(second_report), label
        measured[label] = {
            "initial_triangles": len(tris),
            "final_triangles": len(first_mesh[1]),
            "accepted_fuses": first_report.accepted_fuses,
            "boundary_removed": first_report.boundary_removed_count,
        }
    cases.append("flag_and_cylinder_commit_single_triangle_boundary_fuses")
    cases.append("boundary_fuse_preserves_loops_points_and_determinism")

    # The curved circular boundary is frozen at a zero chord budget and opens
    # once the existing distance-ratio gate is relaxed.
    verts, tris = fixtures["cylinder"]
    strict_mesh, strict_report = _run(
        verts,
        tris,
        _options(max_boundary_distance_ratio=0.0),
    )
    relaxed_mesh, relaxed_report = _run(verts, tris, _options())
    assert strict_report.boundary_removed_count == 0
    assert relaxed_report.boundary_removed_count > 0
    assert len(relaxed_mesh[1]) <= len(strict_mesh[1])

    topo = Topology(verts, tris, allow_boundary=True)
    source = int(np.flatnonzero(topo.boundary_vertex_mask())[0])
    neighbors = tuple(
        sorted(
            neighbor
            for neighbor in topo.v_neighbors[source]
            if len(topo.edge_tris[tuple(sorted((source, neighbor)))]) == 1
        )
    )
    strict_reason, strict_ratio = boundary_point_chord_reason(
        topo.vert_rows,
        source,
        neighbors[0],
        neighbors[1],
        bbox_diagonal(verts),
        0.0,
    )
    relaxed_reason, relaxed_ratio = boundary_point_chord_reason(
        topo.vert_rows,
        source,
        neighbors[0],
        neighbors[1],
        bbox_diagonal(verts),
        1.0,
    )
    assert strict_reason == "boundary_chord_distance"
    assert relaxed_reason is None and relaxed_ratio == strict_ratio > 0.0
    cases.append("tight_chord_limit_rejects_and_relaxed_limit_accepts")

    # Every selectable boundary-source plan is directed to one of its two live
    # boundary neighbours; interior targets and boundary bridges never surface.
    state = OpenVolumeState.from_mesh(verts, tris)
    quadrics = compute_initial_quadrics(topo.verts, topo.tris, topo.t_alive)
    direct_options = _options(
        open_goal="DISPLACEMENT_LIMIT",
        preserve_surface_shape=False,
    )
    selected = 0
    for source in np.flatnonzero(topo.boundary_vertex_mask()):
        source = int(source)
        plan, _reason = select_fuse_candidate(
            topo,
            source,
            options=direct_options,
            volume_state=state,
            quadrics=quadrics,
            volume_epsilon=state.volume_epsilon,
            surface_shape_enabled=False,
            reference=None,
            initial_bbox_diagonal=bbox_diagonal(verts),
        )
        if plan is None:
            continue
        boundary_targets = {
            neighbor
            for neighbor in topo.v_neighbors[source]
            if len(topo.edge_tris[tuple(sorted((source, neighbor)))]) == 1
        }
        assert plan.target in boundary_targets
        assert len(plan.removed_faces) == 1
        selected += 1
    assert selected > 0
    cases.append("boundary_sources_select_only_adjacent_boundary_targets")

    # A three-edge hole remains a three-edge hole: only interior fuses can run.
    verts, tris = fixtures["three_edge_hole"]
    hole_mesh, hole_report = _run(verts, tris, _options())
    assert hole_report.accepted_fuses > 0
    assert hole_report.boundary_removed_count == 0
    assert [len(loop) for loop in boundary_loops(hole_mesh[1])] == [3]
    cases.append("three_edge_hole_never_accepts_a_boundary_fuse")

    print(
        json.dumps(
            {"status": "passed", "tests": len(cases), "cases": cases, "measured": measured},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
