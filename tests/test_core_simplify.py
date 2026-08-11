from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import core.simplify as simplify_module
from core.contracts import SimplifyOptions
from core.mesh_validation import topology_preflight
from core.simplify import (
    recovery_guard_ratio,
    select_longest_valid_prefix,
    simplify,
)
from core.topology import Topology
from core.volume import VolumeState, signed_volume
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


def _options(**overrides) -> SimplifyOptions:
    values = dict(
        target_ratio=0.60,
        max_local_volume_drift=1.0,
        max_total_volume_drift=1.0,
        max_surface_distance_ratio=1.0,
        max_normal_deviation_deg=180.0,
        min_triangle_angle_deg=0.001,
    )
    values.update(overrides)
    return SimplifyOptions(**values)


def _run(
    options: SimplifyOptions,
    reference=None,
    mesh=icosahedron,
    state_type=VolumeState,
):
    verts, tris = mesh()
    base_state = VolumeState.from_mesh(verts, tris)
    state = (
        base_state
        if state_type is VolumeState
        else state_type(
            base_state.initial_closed_volume,
            base_state.current_closed_volume,
            base_state.denominator,
            base_state.volume_epsilon,
            base_state.volume_origin,
        )
    )
    reference = reference or PermissiveReference()
    result, report = simplify(verts, tris, None, reference, state, options)
    return verts, tris, result, report, state, reference


def _mesh_fingerprint(mesh: tuple[np.ndarray, np.ndarray]) -> str:
    verts = np.ascontiguousarray(mesh[0], dtype=np.float64)
    tris = np.ascontiguousarray(mesh[1], dtype=np.int32)
    digest = hashlib.sha256()
    digest.update(str((verts.shape, verts.dtype.str)).encode("ascii"))
    digest.update(verts.tobytes())
    digest.update(str((tris.shape, tris.dtype.str)).encode("ascii"))
    digest.update(tris.tobytes())
    return digest.hexdigest()


def main() -> None:
    cases = []

    # The Phase 3 main loop must not call either legacy edge-collapse primitive.
    original_simulate = Topology.simulate
    original_apply = Topology.apply
    Topology.simulate = lambda *_args, **_kwargs: (_ for _ in ()).throw(
        AssertionError("legacy edge-collapse simulation entered Phase 3")
    )
    Topology.apply = lambda *_args, **_kwargs: (_ for _ in ()).throw(
        AssertionError("legacy edge-collapse apply entered Phase 3")
    )
    try:
        verts, tris, (result_verts, result_tris), report, state, _reference = _run(_options())
    finally:
        Topology.simulate = original_simulate
        Topology.apply = original_apply
    assert report.stop_reason == "target_reached"
    assert report.final_triangles <= int(len(tris) * report.requested_ratio)
    assert report.committed_removals == (len(tris) - report.final_triangles) // 2
    assert report.attempted_removals == report.committed_removals
    assert topology_preflight(result_tris) is None
    assert len(result_verts) == len(np.unique(result_tris))
    assert np.isclose(signed_volume(result_verts, result_tris, state.volume_origin), state.current_closed_volume)
    assert _mesh_fingerprint((result_verts, result_tris)) == (
        "8fd9e8810581b670a8cc78fa5e1e85ffbc8acab74728adb71bf026995fbcae11"
    )
    cases.append("target_mode_uses_vertex_removal_and_compacts_result")

    first = _run(_options())
    second = _run(_options())
    assert first[2][0].tobytes() == second[2][0].tobytes()
    assert first[2][1].tobytes() == second[2][1].tobytes()
    assert first[3] == second[3]
    cases.append("byte_deterministic_mesh_and_report")

    strict_reference = PermissiveReference()
    original_verts, original_tris, blocked_mesh, blocked, blocked_state, _ = _run(
        _options(max_local_volume_drift=0.0, max_total_volume_drift=0.0),
        strict_reference,
    )
    assert blocked.stop_reason == "no_progress"
    assert blocked.committed_removals == 0
    assert blocked.local_volume_rejections > 0
    assert blocked.rejected_by_reason.get("local_volume_drift", 0) > 0
    assert strict_reference.query_count == 0
    assert blocked_mesh[0].tobytes() == original_verts.tobytes()
    assert blocked_mesh[1].tobytes() == original_tris.tobytes()
    assert blocked_state.current_closed_volume == blocked_state.initial_closed_volume
    cases.append("local_volume_gate_is_transactional_and_precedes_surface_queries")

    distant = DistantReference()
    _verts, distance_tris, distance_mesh, distance_report, _state, _ = _run(
        _options(max_surface_distance_ratio=0.01),
        distant,
    )
    assert distance_report.stop_reason == "no_progress"
    assert distance_report.committed_removals == 0
    assert distance_report.rejected_by_reason.get("surface_distance", 0) > 0
    assert len(distance_mesh[1]) == len(distance_tris) and distant.query_count > 0
    cases.append("target_surface_gate_rejects_without_mutation")

    volume_options = _options(optimization_mode="VOLUME_LIMIT")
    _verts, volume_tris, volume_mesh, volume_report, volume_state, _ = _run(volume_options)
    assert volume_report.stop_reason == "no_progress"
    assert volume_report.completed_passes > 1
    assert volume_report.accepted_passes == volume_report.completed_passes - 1
    assert volume_report.current_pass_patch_skips > 0
    assert volume_report.committed_removals == (len(volume_tris) - len(volume_mesh[1])) // 2
    assert np.isclose(
        signed_volume(*volume_mesh, volume_state.volume_origin),
        volume_state.current_closed_volume,
    )
    cases.append("volume_mode_unlocks_previous_pass_patches_and_stops_on_no_progress")

    # Stable-ID traversal evaluates accumulated total drift before every apply.
    class RecordingCandidateGlobalState(VolumeState):
        candidate_total_calls = 0

        def evaluate_max_total_volume_drift(self, *args, **kwargs):
            self.candidate_total_calls += 1
            return super().evaluate_max_total_volume_drift(*args, **kwargs)

    global_verts, global_tris = icosahedron()
    base = VolumeState.from_mesh(global_verts, global_tris)
    global_state = RecordingCandidateGlobalState(
        base.initial_closed_volume,
        base.current_closed_volume,
        base.denominator,
        base.volume_epsilon,
        base.volume_origin,
    )
    _global_mesh, global_report = simplify(
        global_verts,
        global_tris,
        None,
        PermissiveReference(),
        global_state,
        _options(),
    )
    assert global_report.committed_removals > 0
    assert global_state.candidate_total_calls > 0
    cases.append("candidate_total_volume_gate_runs_before_each_apply")

    original_topology_type = simplify_module.Topology
    traversal_events = []

    class RecordingSequentialTopology(original_topology_type):
        def iter_vertex_removal_plans(self, vertex_id, *args, **kwargs):
            traversal_events.append(("plan", int(vertex_id), self.topology_version))
            yield from super().iter_vertex_removal_plans(vertex_id, *args, **kwargs)

        def apply_vertex_removal(self, plan, current_pass_id):
            traversal_events.append(
                (
                    "apply",
                    int(plan.vertex_id),
                    int(current_pass_id),
                    tuple(plan.boundary_cycle),
                )
            )
            return super().apply_vertex_removal(plan, current_pass_id)

    simplify_module.Topology = RecordingSequentialTopology
    try:
        sequential_verts, _tris, _mesh, _report, _state, _reference = _run(
            _options(target_ratio=0.90)
        )
    finally:
        simplify_module.Topology = original_topology_type
    first_apply_index = next(
        index for index, event in enumerate(traversal_events) if event[0] == "apply"
    )
    planned_before_apply = sum(
        event[0] == "plan" for event in traversal_events[:first_apply_index]
    )
    assert planned_before_apply < len(sequential_verts)
    protected_by_pass = {}
    for event in traversal_events:
        if event[0] != "apply":
            continue
        _kind, vertex_id, pass_id, boundary_cycle = event
        protected = protected_by_pass.setdefault(pass_id, set())
        assert vertex_id not in protected
        protected.update(boundary_cycle)
    cases.append("on_demand_traversal_applies_before_full_scan_and_locks_cavity_boundary")

    # Signed drift is non-monotonic: scan every prefix and choose the largest valid one.
    deltas = (6.0, -4.0, 7.0, -8.0)
    selected, predicted = select_longest_valid_prefix(100.0, deltas, 100.0, 0.05, 0.0)
    assert selected == 4 and np.isclose(predicted, 0.01)
    guarded, guarded_error = select_longest_valid_prefix(100.0, deltas, 100.0, 0.02, 0.015)
    assert guarded == 0 and guarded_error is None
    guard = recovery_guard_ratio(100.0, 101.0, deltas, 100.0)
    assert guard >= 0.0
    cases.append("non_monotonic_prefix_scan_and_scale_aware_guard")

    salvage_options = _options(
        optimization_mode="VOLUME_LIMIT",
        max_total_volume_drift=0.20,
    )

    class PassEndOnlyTotalState(VolumeState):
        """Force the recovery path while normal runs use candidate total gating."""

        def evaluate_max_total_volume_drift(self, delta_volume, _limit):
            return super().evaluate_max_total_volume_drift(delta_volume, 1.0)

    salvage_verts, salvage_tris, salvage_mesh, salvaged, salvage_state, _ = _run(
        salvage_options,
        state_type=PassEndOnlyTotalState,
    )
    assert salvaged.stop_reason == "total_volume_limit_reached"
    assert salvaged.recovery_status == "salvaged"
    assert salvaged.attempted_removals == 3
    assert salvaged.committed_removals == 1
    assert salvaged.replayed_removals == 1
    assert salvaged.selected_prefix_length == 1
    assert salvaged.salvaged_prefix_length == 1
    assert salvaged.final_triangles == len(salvage_tris) - 2
    assert salvaged.final_full_volume_error <= salvage_options.max_total_volume_drift
    assert topology_preflight(salvage_mesh[1]) is None
    assert np.isclose(
        signed_volume(*salvage_mesh, salvage_state.volume_origin),
        salvage_state.current_closed_volume,
    )
    assert _mesh_fingerprint(salvage_mesh) == (
        "87b82db0bd70160c38c6dc509b331292d5ee4ed5589aafe8c9f445196b3cd38d"
    )
    cases.append("failed_pass_salvages_longest_guarded_prefix_with_one_direct_replay")

    # A replay plan mismatch must skip nothing and restore the byte-equivalent checkpoint.
    original_topology_type = simplify_module.Topology

    class MismatchAfterRestoreTopology(original_topology_type):
        restored_for_replay = False

        def restore(self, snapshot):
            super().restore(snapshot)
            self.restored_for_replay = True

        def iter_vertex_removal_plans(self, *args, **kwargs):
            for index, plan in enumerate(
                super().iter_vertex_removal_plans(*args, **kwargs)
            ):
                if self.restored_for_replay and index == 0:
                    yield replace(
                        plan,
                        triangulation_key=plan.triangulation_key + ((-1, -1, -1),),
                    )
                else:
                    yield plan

    simplify_module.Topology = MismatchAfterRestoreTopology
    try:
        mismatch_verts, mismatch_tris, mismatch_mesh, mismatch, mismatch_state, _ = _run(
            salvage_options,
            state_type=PassEndOnlyTotalState,
        )
    finally:
        simplify_module.Topology = original_topology_type
    assert mismatch.recovery_status == "plan_mismatch"
    assert mismatch.plan_signature_mismatches == 1
    assert mismatch.committed_removals == 0
    assert mismatch.selected_prefix_length == 1
    assert mismatch.salvaged_prefix_length == 0
    assert mismatch_mesh[0].tobytes() == mismatch_verts.tobytes()
    assert mismatch_mesh[1].tobytes() == mismatch_tris.tobytes()
    assert mismatch_state.current_closed_volume == mismatch_state.initial_closed_volume
    cases.append("replay_plan_mismatch_restores_checkpoint_without_skipping_entries")

    target_recovery = _options(target_ratio=0.50, max_total_volume_drift=0.20)
    _verts, _tris, _mesh, target_recovery_report, _state, _ = _run(target_recovery)
    assert target_recovery_report.recovery_status == "not_needed"
    assert target_recovery_report.stop_reason == "total_volume_limit_reached"
    assert target_recovery_report.achieved_ratio > target_recovery.target_ratio
    cases.append("target_candidate_total_gate_reports_volume_stop_before_target")

    print(json.dumps({"status": "passed", "tests": len(cases), "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
