from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from core.contracts import SimplifyOptions
from core.gates import measure_surface_distance_ratio
from core.mesh_validation import boundary_loops, topology_preflight
from core.simplify import simplify
from core.volume import (
    OpenVolumeState,
    THRESHOLD_TOLERANCE,
    VolumeState,
    bbox_diagonal,
    signed_volume,
    triangle_area_sum,
)
from open_reference import BruteForceReference
from spike.phase0a_common import (
    flag_grid,
    icosahedron,
    open_cylinder,
    sphere_with_holes,
    subdivided_icosphere,
)


class PermissiveReference:
    def nearest(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        distances = np.zeros(len(points), dtype=np.float64)
        normals = np.zeros_like(points)
        normals[:, 2] = 1.0
        return distances, normals


def _fingerprint(mesh) -> str:
    verts, tris = mesh
    return hashlib.sha256(
        np.asarray(verts, dtype="<f8").tobytes()
        + np.asarray(tris, dtype="<i4").tobytes()
    ).hexdigest()


def _point_loops(verts, tris) -> list[tuple[tuple[float, float, float], ...]]:
    """Boundary loops as coordinate cycles, so index compaction cannot hide a change."""

    verts = np.asarray(verts, dtype=np.float64)
    loops = []
    for loop in boundary_loops(tris):
        points = [tuple(np.round(verts[vertex], 12)) for vertex in loop]
        offset = points.index(min(points))
        loops.append(tuple(points[offset:] + points[:offset]))
    loops.sort()
    return loops


def _closed_polyline_distance(point: np.ndarray, loop: np.ndarray) -> float:
    """Distance from ``point`` to the closed polyline through ``loop``."""

    following = np.roll(loop, -1, axis=0)
    segment = following - loop
    lengths = np.einsum("ij,ij->i", segment, segment)
    offsets = point[None, :] - loop
    with np.errstate(divide="ignore", invalid="ignore"):
        parameters = np.where(
            lengths > 0.0,
            np.einsum("ij,ij->i", offsets, segment) / np.where(lengths > 0.0, lengths, 1.0),
            0.0,
        )
    parameters = np.clip(parameters, 0.0, 1.0)
    closest = loop + parameters[:, None] * segment
    return float(np.linalg.norm(closest - point[None, :], axis=1).min())


def _open_options(**overrides) -> SimplifyOptions:
    values = dict(
        open_mesh_enabled=True,
        open_goal="TARGET_RATIO",
        target_ratio=0.50,
        max_open_local_displacement_ratio=0.01,
        max_open_total_volume_ratio=0.05,
        max_surface_distance_ratio=0.02,
        max_normal_deviation_deg=45.0,
        min_triangle_angle_deg=1.0,
    )
    values.update(overrides)
    return SimplifyOptions(**values)


def _run_open(verts, tris, options, reference=None):
    state = OpenVolumeState.from_mesh(verts, tris)
    reference = reference if reference is not None else BruteForceReference(verts, tris)
    mesh, report = simplify(
        verts,
        tris,
        locked=None,
        reference=reference,
        volume_state=state,
        options=options,
    )
    return mesh, report, state


def main() -> None:
    cases = []

    # R1: with open_mesh_enabled False the new options cannot move a single byte.
    closed_verts, closed_tris = icosahedron()

    def _closed(**overrides):
        state = VolumeState.from_mesh(closed_verts, closed_tris)
        options = SimplifyOptions(
            target_ratio=0.60,
            max_local_volume_drift=1.0,
            max_total_volume_drift=1.0,
            max_surface_distance_ratio=1.0,
            max_normal_deviation_deg=180.0,
            min_triangle_angle_deg=0.001,
            **overrides,
        )
        return simplify(
            closed_verts,
            closed_tris,
            locked=None,
            reference=PermissiveReference(),
            volume_state=state,
            options=options,
        )

    baseline_mesh, baseline_report = _closed()
    loaded_mesh, loaded_report = _closed(
        open_goal="DISPLACEMENT_LIMIT",
        max_open_local_displacement_ratio=1.0,
        max_open_total_volume_ratio=1.0,
        max_boundary_distance_ratio=1.0,
        temp_hole_fill=True,
        max_fill_loop_edges=1024,
    )
    assert _fingerprint(baseline_mesh) == _fingerprint(loaded_mesh)
    assert baseline_report.stop_reason == loaded_report.stop_reason
    assert baseline_report.committed_removals == loaded_report.committed_removals
    assert baseline_report.rejected_by_reason == loaded_report.rejected_by_reason
    assert baseline_report.final_volume_drift == loaded_report.final_volume_drift
    assert baseline_report.open_total_displacement_ratio == 0.0
    assert baseline_report.boundary_vertex_count == 0
    cases.append("inert_open_options_leave_the_closed_result_bit_identical")

    # The state and the flag must agree, and SIMPLIFY is not shipped in v1.
    flag_verts, flag_tris = flag_grid(10, 8)
    try:
        simplify(
            flag_verts,
            flag_tris,
            locked=None,
            reference=PermissiveReference(),
            volume_state=OpenVolumeState.from_mesh(flag_verts, flag_tris),
            options=SimplifyOptions(),
        )
        raise AssertionError("an open state with the closed contract must be refused")
    except ValueError as exc:
        assert "open_mesh_enabled must match" in str(exc), exc
    try:
        simplify(
            closed_verts,
            closed_tris,
            locked=None,
            reference=PermissiveReference(),
            volume_state=VolumeState.from_mesh(closed_verts, closed_tris),
            options=_open_options(),
        )
        raise AssertionError("a closed state with the open contract must be refused")
    except ValueError as exc:
        assert "open_mesh_enabled must match" in str(exc), exc
    cases.append("open_contract_selection_is_explicit_and_checked")

    # T2: the flag simplifies inside its interior and never touches its boundary.
    options = _open_options(target_ratio=0.55)
    mesh, report, state = _run_open(flag_verts, flag_tris, options)
    result_verts, result_tris = mesh
    assert topology_preflight(result_tris, allow_boundary=True) is None
    assert report.open_mesh_enabled and report.boundary_mode == "PRESERVE"
    assert report.boundary_vertex_count == report.boundary_locked_count > 0
    assert report.boundary_removed_count == 0
    assert report.committed_removals > 0
    assert report.final_triangles < len(flag_tris)
    assert _point_loops(result_verts, result_tris) == _point_loops(flag_verts, flag_tris)
    assert report.open_max_local_displacement_ratio <= (
        options.max_open_local_displacement_ratio + THRESHOLD_TOLERANCE
    )
    assert report.open_total_displacement_ratio <= (
        options.max_open_total_volume_ratio + THRESHOLD_TOLERANCE
    )
    measured = measure_surface_distance_ratio(
        result_verts,
        result_tris,
        BruteForceReference(flag_verts, flag_tris),
        bbox_diagonal(flag_verts),
        options.max_surface_distance_ratio,
    )
    assert measured <= options.max_surface_distance_ratio + 1e-9, measured
    repeat_mesh, repeat_report, _state = _run_open(flag_verts, flag_tris, options)
    assert _fingerprint(mesh) == _fingerprint(repeat_mesh)
    assert repeat_report.committed_removals == report.committed_removals
    cases.append("flag_sheet_simplifies_its_interior_with_the_boundary_frozen")

    # T5 (PRESERVE half): the full-mesh measurement reconciles with sum dV.
    final_full_volume = signed_volume(result_verts, result_tris, state.volume_origin)
    assert np.isclose(
        final_full_volume - state.initial_signed_volume,
        state.accumulated_delta,
        rtol=0.0,
        atol=1e-9 * state.denominator,
    )
    assert np.isclose(
        report.open_total_displacement_ratio,
        abs(state.accumulated_delta) / state.denominator,
    )
    assert np.isclose(
        state.denominator,
        triangle_area_sum(flag_verts, flag_tris) * bbox_diagonal(flag_verts),
    )
    cases.append("pass_end_full_volume_reconciles_with_the_accumulated_delta")

    # T3: an uncapped cylinder keeps both boundary loops complete.
    cylinder_verts, cylinder_tris = open_cylinder(12, 5)
    cylinder_mesh, cylinder_report, _state = _run_open(
        cylinder_verts,
        cylinder_tris,
        _open_options(target_ratio=0.60),
    )
    assert len(boundary_loops(cylinder_tris)) == 2
    assert _point_loops(*cylinder_mesh) == _point_loops(cylinder_verts, cylinder_tris)
    assert cylinder_report.boundary_removed_count == 0
    assert cylinder_report.boundary_locked_count == 24
    assert cylinder_report.committed_removals > 0
    cases.append("uncapped_cylinder_keeps_both_boundary_loops")

    # A punched sphere is the near-closed case and still runs on Mode A alone.
    hole_verts, hole_tris = sphere_with_holes(2, 4)
    hole_mesh, hole_report, _state = _run_open(
        hole_verts,
        hole_tris,
        _open_options(target_ratio=0.60),
    )
    assert _point_loops(*hole_mesh) == _point_loops(hole_verts, hole_tris)
    assert hole_report.boundary_vertex_count == 12
    assert hole_report.committed_removals > 0
    cases.append("multi_hole_sphere_runs_on_the_local_criterion_alone")

    # Mode A is defined on closed input too: the boundary mask is simply empty.
    sphere_verts, sphere_tris = subdivided_icosphere(2)
    sphere_mesh, sphere_report, _state = _run_open(
        sphere_verts,
        sphere_tris,
        _open_options(target_ratio=0.60),
    )
    assert sphere_report.boundary_vertex_count == 0
    assert sphere_report.boundary_locked_count == 0
    assert topology_preflight(sphere_mesh[1]) is None
    assert sphere_report.committed_removals > 0
    cases.append("mode_a_is_valid_on_closed_input_with_an_empty_boundary_mask")

    # The displacement budget stops the run under its own stop reason.
    budget_mesh, budget_report, _state = _run_open(
        flag_verts,
        flag_tris,
        _open_options(
            open_goal="DISPLACEMENT_LIMIT",
            max_open_total_volume_ratio=0.0,
            max_open_local_displacement_ratio=1.0,
        ),
        reference=PermissiveReference(),
    )
    assert budget_report.stop_reason in (
        "displacement_budget_exhausted",
        "no_progress",
    ), budget_report.stop_reason
    assert budget_report.open_total_displacement_ratio <= THRESHOLD_TOLERANCE
    assert _point_loops(*budget_mesh) == _point_loops(flag_verts, flag_tris)
    cases.append("zero_displacement_budget_stops_under_the_open_stop_reason")

    # The local gate rejects under its own reason code, not the closed one.
    strict_mesh, strict_report, _state = _run_open(
        flag_verts,
        flag_tris,
        _open_options(
            open_goal="DISPLACEMENT_LIMIT",
            max_open_local_displacement_ratio=0.0,
            max_open_total_volume_ratio=1.0,
        ),
        reference=PermissiveReference(),
    )
    assert "open_local_displacement" in strict_report.rejected_by_reason
    assert "local_volume_drift" not in strict_report.rejected_by_reason
    assert strict_report.final_triangles == len(flag_tris)
    assert _fingerprint(strict_mesh) == _fingerprint(
        (flag_verts, np.asarray(flag_tris, dtype=np.int32))
    )
    cases.append("open_local_gate_reports_its_own_rejection_reason")

    # --- v2: boundary simplification -------------------------------------
    simplify_options = _open_options(
        target_ratio=0.45,
        boundary_mode="SIMPLIFY",
        max_boundary_distance_ratio=0.02,
    )
    simplify_mesh, simplify_report, simplify_state = _run_open(
        flag_verts,
        flag_tris,
        simplify_options,
    )
    simplify_verts, simplify_tris = simplify_mesh
    assert topology_preflight(simplify_tris, allow_boundary=True) is None
    assert simplify_report.boundary_mode == "SIMPLIFY"
    assert simplify_report.boundary_locked_count == 0
    assert simplify_report.boundary_vertex_count > 0
    assert simplify_report.boundary_removed_count > 0
    assert simplify_report.final_triangles < len(flag_tris)
    # The loop shortens but stays a single closed loop made only of original
    # boundary points: the chord replaces a vertex, it never invents one.
    original_loops = boundary_loops(flag_tris)
    result_loops = boundary_loops(simplify_tris)
    assert len(result_loops) == len(original_loops) == 1
    assert len(result_loops[0]) < len(original_loops[0])
    assert len(result_loops[0]) == len(original_loops[0]) - simplify_report.boundary_removed_count
    original_boundary_points = {
        tuple(np.round(flag_verts[vertex], 12)) for vertex in original_loops[0]
    }
    result_boundary_points = {
        tuple(np.round(simplify_verts[vertex], 12)) for vertex in result_loops[0]
    }
    assert result_boundary_points <= original_boundary_points
    repeat_mesh, repeat_report, _state = _run_open(
        flag_verts,
        flag_tris,
        simplify_options,
    )
    assert _fingerprint(simplify_mesh) == _fingerprint(repeat_mesh)
    assert repeat_report.boundary_removed_count == simplify_report.boundary_removed_count
    cases.append("boundary_simplify_shortens_the_loop_without_inventing_points")

    # The chord gate measures deviation rather than counting vertices: a zero
    # budget still allows a boundary vertex that lies exactly on its own chord,
    # and blocks every one that does not.  The flag has two straight edges and
    # two sine-curved ones, so both halves of that statement are exercised.
    strict_chord_mesh, strict_chord_report, _state = _run_open(
        flag_verts,
        flag_tris,
        _open_options(
            target_ratio=0.45,
            boundary_mode="SIMPLIFY",
            max_boundary_distance_ratio=0.0,
        ),
    )
    assert "boundary_chord_distance" in strict_chord_report.rejected_by_reason
    strict_loop_points = strict_chord_mesh[0][
        list(boundary_loops(strict_chord_mesh[1])[0])
    ]
    flag_diagonal = bbox_diagonal(flag_verts)
    for vertex in original_loops[0]:
        assert _closed_polyline_distance(flag_verts[vertex], strict_loop_points) <= (
            1e-12 * flag_diagonal
        ), vertex
    cases.append("zero_chord_budget_only_drops_vertices_that_lie_on_their_chord")

    # Nothing on a circular boundary is collinear, so there the same budget
    # freezes the loop outright.
    circle_mesh, circle_report, _state = _run_open(
        cylinder_verts,
        cylinder_tris,
        _open_options(
            target_ratio=0.45,
            boundary_mode="SIMPLIFY",
            max_boundary_distance_ratio=0.0,
        ),
    )
    assert circle_report.boundary_removed_count == 0
    assert "boundary_chord_distance" in circle_report.rejected_by_reason
    assert _point_loops(*circle_mesh) == _point_loops(cylinder_verts, cylinder_tris)
    cases.append("zero_chord_budget_freezes_a_curved_boundary_outright")

    # T5: the pass-end authority differs between the two boundary modes.
    class CountingOpenState(OpenVolumeState):
        full_mesh_volume_calls: int = 0

        def full_mesh_volume(self, verts, tris):
            self.full_mesh_volume_calls += 1
            return super().full_mesh_volume(verts, tris)

    def _counted(boundary_mode: str):
        base = OpenVolumeState.from_mesh(flag_verts, flag_tris)
        state = CountingOpenState(
            initial_area=base.initial_area,
            diagonal=base.diagonal,
            denominator=base.denominator,
            initial_signed_volume=base.initial_signed_volume,
            accumulated_delta=base.accumulated_delta,
            volume_epsilon=base.volume_epsilon,
            area_epsilon=base.area_epsilon,
            volume_origin=base.volume_origin,
        )
        mesh, report = simplify(
            flag_verts,
            flag_tris,
            locked=None,
            reference=BruteForceReference(flag_verts, flag_tris),
            volume_state=state,
            options=_open_options(
                target_ratio=0.45,
                boundary_mode=boundary_mode,
                max_boundary_distance_ratio=0.02,
            ),
        )
        return mesh, report, state

    _preserve_mesh, preserve_report, preserve_state = _counted("PRESERVE")
    _simplify_mesh, simplify_counted_report, simplify_counted_state = _counted("SIMPLIFY")
    assert preserve_report.committed_removals > 0
    assert simplify_counted_report.committed_removals > 0
    # PRESERVE reconciles every accepted pass and the final mesh against a fresh
    # full-mesh measurement; SIMPLIFY may only use it once, to validate the
    # input, because the boundary moves afterwards.
    assert preserve_state.full_mesh_volume_calls > 1, preserve_state.full_mesh_volume_calls
    assert simplify_counted_state.full_mesh_volume_calls == 1, (
        simplify_counted_state.full_mesh_volume_calls
    )
    # And the journal is a faithful authority: the accumulated delta still
    # matches the capped deltas the run committed.
    assert np.isclose(
        simplify_counted_state.accumulated_delta,
        simplify_counted_state.current_closed_volume
        - simplify_counted_state.initial_signed_volume,
    )
    assert simplify_counted_report.open_total_displacement_ratio <= (
        _open_options().max_open_total_volume_ratio + THRESHOLD_TOLERANCE
    )
    cases.append("pass_end_authority_is_the_journal_once_the_boundary_moves")

    # An uncapped cylinder loses boundary vertices from both loops, and both
    # loops survive as loops.
    cylinder_simplified, cylinder_simplify_report, _state = _run_open(
        cylinder_verts,
        cylinder_tris,
        _open_options(
            target_ratio=0.45,
            boundary_mode="SIMPLIFY",
            max_boundary_distance_ratio=0.05,
            max_open_local_displacement_ratio=0.02,
            max_open_total_volume_ratio=0.2,
            max_surface_distance_ratio=0.05,
            max_normal_deviation_deg=60.0,
        ),
    )
    assert topology_preflight(cylinder_simplified[1], allow_boundary=True) is None
    cylinder_result_loops = boundary_loops(cylinder_simplified[1])
    assert len(cylinder_result_loops) == 2
    assert [len(loop) for loop in cylinder_result_loops] == [6, 6]
    assert cylinder_simplify_report.boundary_removed_count == 12
    # The chord gate is what stops the hexagon from collapsing further: the
    # sagitta grows as the ring loses vertices.
    assert "boundary_chord_distance" in cylinder_simplify_report.rejected_by_reason
    cases.append("boundary_simplify_keeps_every_loop_a_loop")

    print(json.dumps({"status": "passed", "tests": len(cases), "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
