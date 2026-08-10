from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.contracts import SimplifyOptions
from core.simplify import CollapseRegionTracker, simplify
from core.topology import Topology
from core.volume import VolumeState, collapse_volume_delta, signed_volume
from spike.phase0a_common import icosahedron, triangulated_cube


class PermissiveReference:
    def __init__(self):
        self.query_count = 0

    def nearest(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        self.query_count += len(points)
        distances = np.zeros(len(points), dtype=np.float64)
        normals = np.zeros_like(points)
        normals[:, 2] = 1.0
        return distances, normals


class DistantReference(PermissiveReference):
    def nearest(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        distances, normals = super().nearest(points)
        distances.fill(1e6)
        return distances, normals


def _first_valid_plan(topo: Topology):
    for a, b in sorted(topo.edge_tris):
        for source, target in ((a, b), (b, a)):
            plan, _reason = topo.simulate(source, target)
            if plan is not None:
                return plan
    raise AssertionError("No valid directed collapse")


def _run(options: SimplifyOptions, reference: PermissiveReference | None = None):
    verts, tris = icosahedron()
    state = VolumeState.from_mesh(verts, tris)
    reference = reference or PermissiveReference()
    result, report = simplify(verts, tris, None, reference, state, options)
    return verts, tris, result, report, state


def _run_mesh(
    verts: np.ndarray,
    tris: np.ndarray,
    options: SimplifyOptions,
    reference: PermissiveReference,
):
    state = VolumeState.from_mesh(verts, tris)
    result, report = simplify(verts, tris, None, reference, state, options)
    return result, report, state


def main() -> None:
    cases = []

    permissive = SimplifyOptions(
        target_ratio=0.60,
        max_local_volume_drift=1.0,
        max_total_volume_drift=1.0,
        max_surface_distance_ratio=1.0,
        max_normal_deviation_deg=180.0,
        min_triangle_angle_deg=0.001,
    )
    _verts, tris, (result_verts, result_tris), report, state = _run(permissive)
    assert report.stop_reason == "target_reached"
    assert report.final_triangles <= int(len(tris) * permissive.target_ratio)
    assert report.accepted_collapses == (len(tris) - report.final_triangles) // 2
    assert report.achieved_ratio == report.final_triangles / len(tris)
    assert len(result_verts) == len(np.unique(result_tris))
    assert int(result_tris.min()) == 0 and int(result_tris.max()) == len(result_verts) - 1
    assert np.isclose(signed_volume(result_verts, result_tris), state.current_closed_volume)
    cases.append("target_reached_compact_result")

    first = _run(permissive)
    second = _run(permissive)
    first_verts, first_tris = first[2]
    second_verts, second_tris = second[2]
    assert first_verts.tobytes() == second_verts.tobytes()
    assert first_tris.tobytes() == second_tris.tobytes()
    assert first[3] == second[3]
    cases.append("byte_deterministic_result")

    strict_distance = SimplifyOptions(
        target_ratio=0.50,
        max_local_volume_drift=1.0,
        max_total_volume_drift=1.0,
        max_surface_distance_ratio=0.0,
        max_normal_deviation_deg=180.0,
        min_triangle_angle_deg=0.001,
    )
    original_verts, original_tris, (blocked_verts, blocked_tris), blocked, blocked_state = _run(strict_distance)
    assert blocked.stop_reason == "quality_budget_exhausted"
    assert blocked.accepted_collapses == 0
    assert blocked.rejected_by_reason.get("surface_distance", 0) > 0
    assert blocked.final_triangles == len(original_tris)
    assert blocked.final_volume_drift == 0.0
    assert blocked_state.current_closed_volume == blocked_state.initial_closed_volume
    assert blocked_verts.tobytes() == np.asarray(original_verts, dtype=np.float64).tobytes()
    assert blocked_tris.tobytes() == np.asarray(original_tris, dtype=np.int32).tobytes()
    cases.append("quality_exhausted_rejection_is_transactional")

    strict_volume = SimplifyOptions(
        target_ratio=0.50,
        max_local_volume_drift=0.0,
        max_total_volume_drift=0.0,
        max_surface_distance_ratio=1.0,
        max_normal_deviation_deg=180.0,
        min_triangle_angle_deg=0.001,
    )
    untouched_reference = PermissiveReference()
    _verts, _tris, _result, volume_blocked, volume_blocked_state = _run(
        strict_volume,
        untouched_reference,
    )
    assert volume_blocked.stop_reason == "quality_budget_exhausted"
    assert volume_blocked.accepted_collapses == 0
    assert volume_blocked.rejected_by_reason.get("local_volume_drift", 0) > 0
    assert untouched_reference.query_count == 0
    assert volume_blocked_state.current_closed_volume == volume_blocked_state.initial_closed_volume
    cases.append("volume_gate_short_circuits_reference")

    no_op = SimplifyOptions(target_ratio=1.0)
    original_verts, original_tris, (same_verts, same_tris), no_op_report, _state = _run(no_op)
    assert no_op_report.stop_reason == "target_reached"
    assert no_op_report.accepted_collapses == 0
    assert no_op_report.rejected_by_reason == {}
    assert same_verts.tobytes() == original_verts.tobytes()
    assert same_tris.tobytes() == original_tris.tobytes()
    cases.append("ratio_one_no_op")

    priority_first = SimplifyOptions(
        optimization_mode="VOLUME_LIMIT",
        max_local_volume_drift=1.0,
        max_total_volume_drift=0.0,
    )
    bypassed_reference = PermissiveReference()
    _verts, priority_tris, _result, priority_report, priority_state = _run(
        priority_first,
        bypassed_reference,
    )
    assert priority_report.accepted_priority_collapses > 0
    assert priority_report.accepted_total_collapses == 0
    assert priority_report.priority_exceeded_total_limit
    assert priority_report.final_volume_drift > priority_first.max_total_volume_drift
    assert priority_report.final_triangles < len(priority_tris)
    assert priority_report.independent_region_pass_complete
    assert priority_report.region_lock_rejections > 0
    assert priority_report.adjacency_deferred_candidates > 0
    assert bypassed_reference.query_count == 0
    assert not priority_report.preserve_surface_shape
    assert np.isclose(
        signed_volume(*_result),
        priority_state.current_closed_volume,
    )
    cases.append("volume_priority_bypasses_total_and_locks_region")

    region_verts, region_tris = icosahedron()
    region_topo = Topology(region_verts, region_tris)
    region_state = VolumeState.from_mesh(region_verts, region_tris)
    region_tracker = CollapseRegionTracker.create()
    priority_plan = _first_valid_plan(region_topo)
    priority_delta = collapse_volume_delta(region_topo.verts, region_topo.tris, priority_plan)
    region_tracker.record(priority_plan, priority=True)
    region_topo.apply(priority_plan)
    region_state.accept(priority_delta)
    locked_before = {
        face_index: region_topo.tris[face_index].copy()
        for face_index in region_tracker.priority_locked_faces
        if region_topo.t_alive[face_index]
    }
    adjacent_plan = None
    for a, b in sorted(region_topo.edge_tris):
        for source, target in ((a, b), (b, a)):
            candidate, _reason = region_topo.simulate(source, target)
            if candidate is None or region_tracker.touches_priority_lock(candidate):
                continue
            if region_tracker.priority_ineligibility(region_topo, candidate) == "region_adjacency":
                adjacent_plan = candidate
                break
        if adjacent_plan is not None:
            break
    assert adjacent_plan is not None
    adjacent_delta = collapse_volume_delta(region_topo.verts, region_topo.tris, adjacent_plan)
    assert region_state.evaluate_max_total_volume_drift(adjacent_delta, 1.0).rejection_reason is None
    region_topo.apply(adjacent_plan)
    region_state.accept(adjacent_delta)
    region_tracker.record(adjacent_plan, priority=False)
    for face_index, tri_before in locked_before.items():
        assert region_topo.t_alive[face_index]
        assert np.array_equal(region_topo.tris[face_index], tri_before)
    cases.append("adjacent_region_is_total_phase_eligible_without_retouch")

    total_fallback = SimplifyOptions(
        optimization_mode="VOLUME_LIMIT",
        minimum_retained_volume_ratio=0.99,
        max_local_volume_drift=0.0,
        max_total_volume_drift=1.0,
    )
    _verts, total_tris, _result, total_report, _state = _run(total_fallback)
    assert total_report.accepted_priority_collapses == 0
    assert total_report.accepted_total_collapses > 0
    assert total_report.local_limit_deferred_candidates > 0
    assert total_report.final_triangles < len(total_tris)
    assert total_report.rejected_by_reason.get("minimum_retained_volume", 0) == 0
    assert total_report.final_retained_volume_ratio < 0.99
    cases.append("volume_total_fallback_ignores_deprecated_retained_floor")

    fully_blocked = SimplifyOptions(
        optimization_mode="VOLUME_LIMIT",
        max_local_volume_drift=0.0,
        max_total_volume_drift=0.0,
    )
    original_verts, original_tris, (blocked_verts, blocked_tris), blocked_report, blocked_state = _run(
        fully_blocked
    )
    assert blocked_report.stop_reason == "total_volume_limit_reached"
    assert blocked_report.accepted_priority_collapses == 0
    assert blocked_report.accepted_total_collapses == 0
    assert blocked_report.local_limit_deferred_candidates > 0
    assert blocked_report.rejected_by_reason.get("total_volume_drift", 0) > 0
    assert blocked_state.current_closed_volume == blocked_state.initial_closed_volume
    assert blocked_verts.tobytes() == np.asarray(original_verts, dtype=np.float64).tobytes()
    assert blocked_tris.tobytes() == np.asarray(original_tris, dtype=np.int32).tobytes()
    cases.append("volume_total_limit_rejection_is_transactional")

    class RecordingVolumeState(VolumeState):
        saw_total_rejection = False
        accepted_after_total_rejection = False

        def evaluate_max_total_volume_drift(self, delta_volume, max_total_volume_drift):
            evaluation = super().evaluate_max_total_volume_drift(
                delta_volume,
                max_total_volume_drift,
            )
            if evaluation.rejection_reason == "total_volume_drift":
                self.saw_total_rejection = True
            return evaluation

        def accept(self, delta_volume):
            if self.saw_total_rejection:
                self.accepted_after_total_rejection = True
            super().accept(delta_volume)

    recovery_verts, recovery_tris = triangulated_cube()
    recovery_base = VolumeState.from_mesh(recovery_verts, recovery_tris)
    recovery_state = RecordingVolumeState(
        recovery_base.initial_closed_volume,
        recovery_base.current_closed_volume,
        recovery_base.denominator,
        recovery_base.volume_epsilon,
    )
    _result, recovery_report = simplify(
        recovery_verts,
        recovery_tris,
        None,
        None,
        recovery_state,
        SimplifyOptions(
            optimization_mode="VOLUME_LIMIT",
            max_local_volume_drift=0.0,
            max_total_volume_drift=0.75,
        ),
    )
    assert recovery_report.accepted_priority_collapses == 0
    assert recovery_report.accepted_total_collapses == 4
    assert recovery_state.saw_total_rejection
    assert recovery_state.accepted_after_total_rejection
    cases.append("total_deferred_candidate_set_is_restored_after_accept")

    surface_protected = SimplifyOptions(
        optimization_mode="VOLUME_LIMIT",
        preserve_surface_shape=True,
        max_local_volume_drift=1.0,
        max_total_volume_drift=1.0,
        max_surface_distance_ratio=0.01,
        max_normal_deviation_deg=180.0,
        min_triangle_angle_deg=0.001,
    )
    distant_reference = DistantReference()
    _verts, surface_tris, _result, surface_report, _state = _run(
        surface_protected,
        distant_reference,
    )
    assert surface_report.stop_reason == "shape_budget_exhausted"
    assert surface_report.accepted_collapses == 0
    assert surface_report.final_triangles == len(surface_tris)
    assert surface_report.rejected_by_reason.get("surface_distance", 0) > 0
    assert distant_reference.query_count > 0
    cases.append("volume_mode_opt_in_surface_distance_gate")

    normal_protected = SimplifyOptions(
        optimization_mode="VOLUME_LIMIT",
        preserve_surface_shape=True,
        max_local_volume_drift=1.0,
        max_total_volume_drift=1.0,
        max_surface_distance_ratio=1.0,
        max_normal_deviation_deg=0.0,
        min_triangle_angle_deg=0.001,
    )
    normal_reference = PermissiveReference()
    _verts, normal_tris, _result, normal_report, _state = _run(
        normal_protected,
        normal_reference,
    )
    assert normal_report.stop_reason == "shape_budget_exhausted"
    assert normal_report.final_triangles == len(normal_tris)
    assert normal_report.rejected_by_reason.get("normal_deviation", 0) > 0
    assert normal_reference.query_count > 0
    cases.append("volume_mode_opt_in_normal_deviation_gate")

    quality_protected = SimplifyOptions(
        optimization_mode="VOLUME_LIMIT",
        preserve_surface_shape=True,
        max_local_volume_drift=1.0,
        max_total_volume_drift=1.0,
        max_surface_distance_ratio=1.0,
        max_normal_deviation_deg=180.0,
        min_triangle_angle_deg=60.0,
    )
    _verts, quality_tris, _result, quality_report, _state = _run(
        quality_protected,
        PermissiveReference(),
    )
    assert quality_report.stop_reason == "shape_budget_exhausted"
    assert quality_report.final_triangles == len(quality_tris)
    assert quality_report.rejected_by_reason.get("triangle_quality", 0) > 0
    cases.append("volume_mode_opt_in_triangle_quality_gate")

    cube_verts, cube_tris = triangulated_cube()
    _result, flip_report, _state = _run_mesh(
        cube_verts,
        cube_tris,
        SimplifyOptions(
            optimization_mode="VOLUME_LIMIT",
            preserve_surface_shape=True,
            max_local_volume_drift=1.0,
            max_total_volume_drift=1.0,
            max_surface_distance_ratio=1.0,
            max_normal_deviation_deg=180.0,
            min_triangle_angle_deg=0.001,
        ),
        DistantReference(),
    )
    assert flip_report.rejected_by_reason.get("normal_flip", 0) > 0
    cases.append("volume_mode_opt_in_normal_flip_gate")

    missing_reference_verts, missing_reference_tris = icosahedron()
    missing_reference_state = VolumeState.from_mesh(
        missing_reference_verts,
        missing_reference_tris,
    )
    try:
        simplify(
            missing_reference_verts,
            missing_reference_tris,
            None,
            None,
            missing_reference_state,
            surface_protected,
        )
    except ValueError as exc:
        assert str(exc) == "enabled surface-shape gates require a reference surface"
    else:
        raise AssertionError("shape protection accepted a missing reference surface")
    cases.append("volume_shape_protection_requires_reference")

    print(json.dumps({"status": "passed", "tests": len(cases), "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
