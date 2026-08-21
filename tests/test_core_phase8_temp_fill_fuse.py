from __future__ import annotations

import json
import sys
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
for entry in (str(ROOT), str(HERE)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from core.contracts import SimplifyOptions
from core.hole_fill import (
    fill_boundary_loops,
    simplify_with_temporary_fill,
    strip_virtual_geometry,
)
from core.mesh_validation import topology_preflight
from core.simplify import fuse_endpoint_reason, simplify
from core.volume import VolumeState
from open_reference import BruteForceReference
from spike.phase0a_common import sphere_with_holes


MAX_TRIANGLES = 10_000


def _fixture(label, mesh):
    verts, tris = mesh
    print(f"FIXTURE {label}: V={len(verts)} T={len(tris)}")
    assert len(tris) <= MAX_TRIANGLES, (label, len(tris))
    return verts, tris


def _options(primitive: str) -> SimplifyOptions:
    return SimplifyOptions(
        open_mesh_enabled=True,
        temp_hole_fill=True,
        open_goal="TARGET_RATIO",
        target_ratio=0.70,
        simplify_primitive=primitive,
        boundary_mode="PRESERVE",
        max_fill_loop_edges=64,
        max_local_volume_drift=0.05,
        max_total_volume_drift=0.10,
        max_surface_distance_ratio=0.05,
        max_normal_deviation_deg=80.0,
        min_triangle_angle_deg=1.0,
    )


def _mesh_bytes(mesh) -> bytes:
    verts, tris = mesh
    return (
        np.asarray(verts, dtype="<f8").tobytes()
        + np.asarray(tris, dtype="<i4").tobytes()
    )


def _face_points(verts, tris):
    rows = np.asarray(verts, dtype=np.float64)
    return tuple(
        tuple(tuple(map(float, rows[vertex])) for vertex in tri)
        for tri in np.asarray(tris, dtype=np.int32)
    )


def main() -> None:
    cases = []
    verts, tris = _fixture(
        "sphere_with_holes(2,2)", sphere_with_holes(2, 2)
    )
    reference = BruteForceReference(verts, tris)

    assert fuse_endpoint_reason(4, 5, 5) == "virtual_fuse_endpoint"
    assert fuse_endpoint_reason(5, 4, 5) == "virtual_fuse_endpoint"
    assert fuse_endpoint_reason(3, 4, 5) is None
    cases.append("virtual_source_and_target_have_one_stable_rejection_reason")

    measured = {}
    for primitive in ("FUSE", "BOTH"):
        options = _options(primitive)
        first_mesh, first_report = simplify_with_temporary_fill(
            verts,
            tris,
            reference,
            options,
        )
        second_mesh, second_report = simplify_with_temporary_fill(
            verts,
            tris,
            reference,
            options,
        )
        assert first_report.simplify_primitive == primitive
        assert first_report.accepted_fuses > 0
        assert first_report.initial_triangles == len(tris)
        assert first_report.final_triangles == len(first_mesh[1])
        assert first_report.virtual_triangle_count == 6
        assert first_report.boundary_removed_count == 0
        assert first_report.boundary_locked_count == first_report.boundary_vertex_count
        assert topology_preflight(first_mesh[1], allow_boundary=True) is None
        fill = fill_boundary_loops(verts, tris, options.max_fill_loop_edges)
        virtual_points = {
            point.tobytes() for point in fill.verts[fill.real_vertex_count :]
        }
        assert not any(
            point.tobytes() in virtual_points
            for point in np.asarray(first_mesh[0], dtype=np.float64)
        )
        assert _mesh_bytes(first_mesh) == _mesh_bytes(second_mesh)
        assert asdict(first_report) == asdict(second_report)
        measured[primitive] = {
            "initial_triangles": len(tris),
            "final_triangles": len(first_mesh[1]),
            "accepted_removals": first_report.accepted_removals,
            "accepted_fuses": first_report.accepted_fuses,
            "fuse_tie_wins": first_report.fuse_tie_wins,
        }
    cases.append("temporary_fill_fuse_and_both_are_real_and_deterministic")
    cases.append("stripped_results_contain_no_virtual_vertex_or_index")

    # Inspect the scaffolded result before stripping.  Face coordinates avoid
    # confusing compacted real IDs with a changed virtual fan.
    options = _options("BOTH")
    fill = fill_boundary_loops(verts, tris, options.max_fill_loop_edges)
    requested_real_triangles = options.target_ratio * fill.real_triangle_count
    filled_ratio = (
        requested_real_triangles + fill.virtual_triangle_count
    ) / len(fill.tris)
    closed_options = replace(
        options,
        open_mesh_enabled=False,
        temp_hole_fill=False,
        optimization_mode="TARGET_RATIO",
        target_ratio=float(min(1.0, max(1e-6, filled_ratio))),
    )
    filled_mesh, _report = simplify(
        fill.verts,
        fill.tris,
        locked=fill.locked,
        reference=reference,
        volume_state=VolumeState.from_mesh(fill.verts, fill.tris),
        options=closed_options,
        fuse_endpoint_limit=fill.real_vertex_count,
    )
    original_virtual_faces = _face_points(
        fill.verts,
        fill.tris[fill.real_triangle_count :],
    )
    virtual_point_rows = {
        tuple(map(float, point))
        for point in fill.verts[fill.real_vertex_count :]
    }
    result_face_points = _face_points(*filled_mesh)
    result_virtual_faces = tuple(
        face
        for face in result_face_points
        if any(point in virtual_point_rows for point in face)
    )
    assert result_virtual_faces == original_virtual_faces
    assert len(result_virtual_faces) == fill.virtual_triangle_count
    stripped = strip_virtual_geometry(
        *filled_mesh,
        fill.virtual_vertex_count,
        fill.virtual_triangle_count,
    )
    assert topology_preflight(stripped[1], allow_boundary=True) is None
    cases.append("virtual_triangle_sequence_and_coordinates_survive_until_strip")

    print(
        json.dumps(
            {"status": "passed", "tests": len(cases), "cases": cases, "measured": measured},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
