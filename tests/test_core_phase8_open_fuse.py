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
from core.mesh_validation import boundary_loops, topology_preflight
from core.quadric import compute_initial_quadrics
from core.simplify import select_fuse_candidate, simplify
from core.topology import Topology
from core.volume import (
    OpenVolumeState,
    THRESHOLD_TOLERANCE,
    bbox_diagonal,
    patch_area_from_rows,
)
from open_reference import BruteForceReference
from spike.phase0a_common import flag_grid, open_cylinder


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
        target_ratio=0.70,
        simplify_primitive="FUSE",
        boundary_mode="PRESERVE",
        max_open_local_displacement_ratio=0.05,
        max_open_total_volume_ratio=0.10,
        max_surface_distance_ratio=0.05,
        max_normal_deviation_deg=80.0,
        min_triangle_angle_deg=1.0,
    )
    values.update(overrides)
    return SimplifyOptions(**values)


def _run(verts, tris, options):
    state = OpenVolumeState.from_mesh(verts, tris)
    return simplify(
        verts,
        tris,
        locked=None,
        reference=BruteForceReference(verts, tris),
        volume_state=state,
        options=options,
    )


def _mesh_bytes(mesh) -> bytes:
    verts, tris = mesh
    return (
        np.asarray(verts, dtype="<f8").tobytes()
        + np.asarray(tris, dtype="<i4").tobytes()
    )


def _point_loops(verts, tris):
    rows = [tuple(map(float, row)) for row in np.asarray(verts, dtype=np.float64)]
    result = []
    for loop in boundary_loops(tris):
        points = tuple(rows[vertex] for vertex in loop)
        offset = points.index(min(points))
        result.append(points[offset:] + points[:offset])
    return tuple(sorted(result))


def main() -> None:
    cases = []
    fixtures = {
        "flag": _fixture("flag_grid(8,6)", flag_grid(8, 6)),
        "cylinder": _fixture("open_cylinder(12,4)", open_cylinder(12, 4)),
    }

    measured = {}
    for label, (verts, tris) in fixtures.items():
        options = _options()
        first_mesh, first_report = _run(verts, tris, options)
        second_mesh, second_report = _run(verts, tris, options)
        assert first_report.simplify_primitive == "FUSE", label
        assert first_report.accepted_fuses > 0, label
        assert first_report.accepted_removals == 0, label
        assert first_report.accepted_fuses == first_report.committed_removals
        assert first_report.boundary_removed_count == 0, label
        assert first_report.boundary_locked_count == first_report.boundary_vertex_count
        assert first_report.open_max_local_displacement_ratio <= (
            options.max_open_local_displacement_ratio + THRESHOLD_TOLERANCE
        )
        assert first_report.open_total_displacement_ratio <= (
            options.max_open_total_volume_ratio + THRESHOLD_TOLERANCE
        )
        assert _point_loops(*first_mesh) == _point_loops(verts, tris), label
        input_points = {row.tobytes() for row in np.asarray(verts, dtype=np.float64)}
        assert all(
            row.tobytes() in input_points
            for row in np.asarray(first_mesh[0], dtype=np.float64)
        ), label
        assert topology_preflight(first_mesh[1], allow_boundary=True) is None
        assert _mesh_bytes(first_mesh) == _mesh_bytes(second_mesh), label
        assert asdict(first_report) == asdict(second_report), label
        measured[label] = {
            "initial_triangles": len(tris),
            "final_triangles": len(first_mesh[1]),
            "accepted_fuses": first_report.accepted_fuses,
            "max_local_ratio": first_report.open_max_local_displacement_ratio,
            "total_ratio": first_report.open_total_displacement_ratio,
        }
    cases.append("open_preserve_fuse_commits_with_frozen_bit_exact_boundaries")
    cases.append("open_preserve_fuse_is_byte_and_report_deterministic")

    # The source's pre-change one-ring area is computed once and is the exact
    # denominator carried by the selected plan into the journal/report.
    verts, tris = fixtures["flag"]
    topo = Topology(verts, tris, allow_boundary=True)
    boundary = topo.boundary_vertex_mask()
    state = OpenVolumeState.from_mesh(verts, tris)
    options = _options(open_goal="DISPLACEMENT_LIMIT", preserve_surface_shape=False)
    quadrics = compute_initial_quadrics(topo.verts, topo.tris, topo.t_alive)
    selected = None
    for source in np.flatnonzero(~boundary):
        plan, _reason = select_fuse_candidate(
            topo,
            int(source),
            options=options,
            volume_state=state,
            quadrics=quadrics,
            volume_epsilon=state.volume_epsilon,
            surface_shape_enabled=False,
            reference=None,
            initial_bbox_diagonal=bbox_diagonal(verts),
        )
        if plan is not None:
            selected = plan
            break
    assert selected is not None
    star_faces = tuple(sorted(topo.v_tris[selected.vertex_id]))
    patch_area = patch_area_from_rows(
        topo.vert_rows,
        tuple(tuple(map(int, tri)) for tri in topo.tris[list(star_faces)]),
    )
    expected_ratio = (
        abs(selected.local_volume_delta) / patch_area / state.diagonal
    )
    assert selected.local_displacement_ratio == expected_ratio
    cases.append("fuse_plan_uses_the_prechange_one_ring_displacement_ratio")

    # Tight local and total budgets remain prospective gates.  Floating-point
    # zero candidates may pass only inside the shared threshold tolerance.
    local_mesh, local_report = _run(
        verts,
        tris,
        _options(max_open_local_displacement_ratio=0.0),
    )
    assert local_report.rejected_by_reason.get("fuse:open_local_displacement", 0) > 0
    assert local_report.open_max_local_displacement_ratio <= THRESHOLD_TOLERANCE
    assert len(local_mesh[1]) <= len(tris)

    total_limit = 1e-5
    total_mesh, total_report = _run(
        verts,
        tris,
        _options(
            max_open_local_displacement_ratio=1.0,
            max_open_total_volume_ratio=total_limit,
        ),
    )
    assert total_report.accepted_fuses > 0
    assert total_report.rejected_by_reason.get("fuse:total_volume_drift", 0) > 0
    assert total_report.open_total_displacement_ratio <= (
        total_limit + THRESHOLD_TOLERANCE
    )
    assert len(total_mesh[1]) > int(len(tris) * 0.70)
    cases.append("open_fuse_local_and_total_budgets_are_enforced_prospectively")

    print(
        json.dumps(
            {"status": "passed", "tests": len(cases), "cases": cases, "measured": measured},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
