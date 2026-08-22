from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from core.contracts import OperationCancelled, SimplifyOptions
from core.hole_fill import (
    HoleFillUnavailable,
    fill_boundary_loops,
    simplify_with_temporary_fill,
    simplify_with_temporary_fill_steps,
    strip_virtual_geometry,
)
from core.mesh_validation import boundary_loops, topology_preflight
from core.volume import OpenVolumeState, VolumeState, signed_volume
from open_reference import BruteForceReference
from spike.phase0a_common import (
    flag_grid,
    open_cylinder,
    sphere_with_holes,
    subdivided_icosphere,
)


def _loop_point_set(verts, tris) -> set:
    verts = np.asarray(verts, dtype=np.float64)
    return {
        tuple(np.round(verts[vertex], 9))
        for loop in boundary_loops(tris)
        for vertex in loop
    }


def _fill_options(**overrides) -> SimplifyOptions:
    values = dict(
        open_mesh_enabled=True,
        temp_hole_fill=True,
        open_goal="TARGET_RATIO",
        target_ratio=0.60,
        max_local_volume_drift=0.05,
        max_total_volume_drift=0.10,
        max_surface_distance_ratio=0.03,
        max_normal_deviation_deg=60.0,
        min_triangle_angle_deg=1.0,
        max_fill_loop_edges=64,
    )
    values.update(overrides)
    return SimplifyOptions(**values)


def main() -> None:
    cases = []

    # The cap is wound against the real faces, so the capped mesh is closed and
    # consistently oriented -- which is the entire point of the scaffolding.
    for label, (verts, tris) in (
        ("sphere_one_hole", sphere_with_holes(2, 1)),
        ("sphere_four_holes", sphere_with_holes(2, 4)),
        ("open_cylinder", open_cylinder(16, 4)),
        ("flag_grid", flag_grid()),
    ):
        fill = fill_boundary_loops(verts, tris, 64)
        assert topology_preflight(fill.tris) is None, label
        assert fill.filled_loop_count == len(boundary_loops(tris)), label
        assert fill.virtual_triangle_count == sum(
            len(loop) for loop in boundary_loops(tris)
        ), label
        assert fill.virtual_vertex_count == fill.filled_loop_count, label
        assert len(fill.tris) == len(tris) + fill.virtual_triangle_count, label
        # Every virtual vertex and every real boundary vertex is locked.
        assert fill.locked[fill.real_vertex_count:].all(), label
        expected_locked = _loop_point_set(verts, tris)
        locked_points = {
            tuple(np.round(fill.verts[index], 9))
            for index in np.flatnonzero(fill.locked[: fill.real_vertex_count])
        }
        assert locked_points == expected_locked, label
    cases.append("centroid_fan_closes_every_loop_with_consistent_winding")

    # Capping must not be attempted when it cannot close the mesh.
    try:
        fill_boundary_loops(*subdivided_icosphere(2), 64)
        raise AssertionError("a closed mesh has nothing to fill")
    except HoleFillUnavailable as exc:
        assert exc.reason == "already_closed", exc.reason
    cylinder_verts, cylinder_tris = open_cylinder(40, 3)
    try:
        fill_boundary_loops(cylinder_verts, cylinder_tris, 32)
        raise AssertionError("oversized loops must refuse the fill outright")
    except HoleFillUnavailable as exc:
        assert exc.reason == "fill_loop_too_large", exc.reason
        assert exc.skipped_loop_count == 2, exc.skipped_loop_count
    cases.append("fill_refuses_rather_than_leaving_the_mesh_half_capped")

    # T6: a sheet is exactly the input Mode B must hand back to Mode A.
    flag_verts, flag_tris = flag_grid(8, 6)
    try:
        simplify_with_temporary_fill(
            flag_verts,
            flag_tris,
            BruteForceReference(flag_verts, flag_tris),
            _fill_options(),
        )
        raise AssertionError("a sheet must not run through the closed pipeline")
    except HoleFillUnavailable as exc:
        assert exc.reason == "sheet_like_input", exc.reason
    # And the mesh Mode A then sees is untouched.
    assert topology_preflight(flag_tris, allow_boundary=True) is None
    OpenVolumeState.from_mesh(flag_verts, flag_tris)
    cases.append("sheet_input_is_reported_and_handed_back_to_mode_a")

    # T4: fill -> simplify -> strip leaves an open mesh with its original loops.
    hole_verts, hole_tris = sphere_with_holes(2, 3)
    options = _fill_options(target_ratio=0.60)
    reference = BruteForceReference(hole_verts, hole_tris)
    (result_verts, result_tris), report = simplify_with_temporary_fill(
        hole_verts,
        hole_tris,
        reference,
        options,
    )
    assert topology_preflight(result_tris, allow_boundary=True) is None
    assert topology_preflight(result_tris) == "open_mesh_unsupported"
    assert boundary_loops(result_tris) and len(boundary_loops(result_tris)) == 3
    assert _loop_point_set(result_verts, result_tris) == _loop_point_set(
        hole_verts,
        hole_tris,
    )
    assert len(result_verts) <= len(hole_verts)
    assert report.initial_triangles == len(hole_tris)
    assert report.final_triangles == len(result_tris) < len(hole_tris)
    assert report.requested_ratio == options.target_ratio
    assert report.open_mesh_enabled and report.filled_loop_count == 3
    assert report.virtual_triangle_count == 9
    assert report.skipped_loop_count == 0
    assert report.boundary_removed_count == 0
    assert report.boundary_vertex_count == 9
    assert report.committed_removals > 0
    # No virtual centroid survived into the output.
    fill = fill_boundary_loops(hole_verts, hole_tris, 64)
    virtual_points = {
        tuple(np.round(point, 9))
        for point in fill.verts[fill.real_vertex_count:]
    }
    output_points = {tuple(np.round(point, 9)) for point in result_verts}
    assert not (virtual_points & output_points)
    cases.append("fill_simplify_strip_roundtrip_restores_the_open_mesh")

    cancelled_input = (hole_verts.tobytes(), hole_tris.tobytes())
    cancel_token = {"cancelled": False}
    fill_steps = simplify_with_temporary_fill_steps(
        hole_verts,
        hole_tris,
        BruteForceReference(hole_verts, hole_tris),
        options,
        is_cancelled=lambda: cancel_token["cancelled"],
    )
    while next(fill_steps).stage != "pass_scan":
        pass
    cancel_token["cancelled"] = True
    try:
        next(fill_steps)
        raise AssertionError("temporary fill cancellation was not observed")
    except OperationCancelled as exc:
        assert str(exc) == "cancelled_during_compute"
    assert (hole_verts.tobytes(), hole_tris.tobytes()) == cancelled_input
    cases.append("temporary_fill_compute_cancellation_discards_virtual_geometry")

    # The capped mesh's own volume drift stayed inside the closed-mode budget.
    filled_state = VolumeState.from_mesh(fill.verts, fill.tris)
    refilled = fill_boundary_loops(result_verts, result_tris, 64)
    final_volume = signed_volume(
        refilled.verts,
        refilled.tris,
        filled_state.volume_origin,
    )
    drift = abs(final_volume - filled_state.initial_closed_volume) / filled_state.denominator
    assert drift <= options.max_total_volume_drift + 1e-9, drift
    assert np.isclose(report.final_volume_drift, drift, rtol=1e-6, atol=1e-9)
    cases.append("capped_volume_drift_stays_within_the_closed_budget")

    # Determinism, and the DISPLACEMENT_LIMIT goal maps onto VOLUME_LIMIT.
    repeat_mesh, repeat_report = simplify_with_temporary_fill(
        hole_verts,
        hole_tris,
        BruteForceReference(hole_verts, hole_tris),
        options,
    )
    assert repeat_mesh[0].tobytes() == result_verts.tobytes()
    assert repeat_mesh[1].tobytes() == result_tris.tobytes()
    assert repeat_report.committed_removals == report.committed_removals
    (_limit_verts, limit_tris), limit_report = simplify_with_temporary_fill(
        hole_verts,
        hole_tris,
        BruteForceReference(hole_verts, hole_tris),
        _fill_options(open_goal="DISPLACEMENT_LIMIT", preserve_surface_shape=True),
    )
    assert limit_report.optimization_mode == "VOLUME_LIMIT"
    assert limit_report.stop_reason in (
        "total_volume_limit_reached",
        "no_progress",
    ), limit_report.stop_reason
    assert len(limit_tris) < len(hole_tris)
    cases.append("mode_b_is_deterministic_and_maps_both_goals")

    # Stripping is a guard, not a best-effort cleanup.
    stripped = strip_virtual_geometry(
        np.vstack((hole_verts, np.zeros((1, 3)))),
        np.vstack((hole_tris, np.asarray([[0, 1, len(hole_verts)]], dtype=np.int32))),
        1,
        1,
    )
    assert len(stripped[1]) == len(hole_tris)
    for bad_expected in (0, 2):
        try:
            strip_virtual_geometry(
                np.vstack((hole_verts, np.zeros((1, 3)))),
                np.vstack(
                    (hole_tris, np.asarray([[0, 1, len(hole_verts)]], dtype=np.int32))
                ),
                1,
                bad_expected,
            )
            raise AssertionError("a cap count mismatch must be refused")
        except ValueError as exc:
            assert "plan_mismatch" in str(exc), exc
    cases.append("stripping_rejects_any_disagreement_as_plan_mismatch")

    print(json.dumps({"status": "passed", "tests": len(cases), "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
