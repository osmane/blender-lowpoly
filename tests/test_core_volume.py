from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.volume import (
    VolumeState,
    bbox_diagonal,
    collapse_volume_delta,
    patch_volume_delta,
    signed_volume,
)
from core.topology import Topology
from spike.phase0a_common import icosahedron, open_plane, tetrahedron


def _first_valid(topo: Topology):
    for source, target in sorted(topo.edge_tris):
        for directed in ((source, target), (target, source)):
            plan, _reason = topo.simulate(*directed)
            if plan is not None:
                return plan
    raise AssertionError("No valid directed collapse")


def main() -> None:
    cases = []

    verts, tris = tetrahedron()
    assert np.isclose(signed_volume(verts, tris), 8.0 / 3.0)
    assert np.isclose(signed_volume(verts, tris[:, ::-1]), -8.0 / 3.0)
    cases.append("analytic_signed_volume")

    sphere_verts, sphere_tris = icosahedron()
    topo = Topology(sphere_verts, sphere_tris)
    plan = _first_valid(topo)
    old_faces = tuple(sorted(plan.removed_faces + plan.rewired_faces))
    old_patch = topo.tris[list(old_faces)]
    new_patch = plan.rewired_tris
    delta = patch_volume_delta(topo.verts, old_patch, new_patch)
    translated_delta = patch_volume_delta(
        topo.verts + np.asarray((1e6, -2e6, 3e6)),
        old_patch,
        new_patch,
    )
    tolerance = 1e-12 * bbox_diagonal(topo.verts) ** 3
    assert abs(delta - translated_delta) <= max(tolerance, 1e-8 * abs(delta))
    cases.append("common_origin_translation_invariance")

    state = VolumeState.from_mesh(topo.verts, topo.tris)
    for _step in range(8):
        plan = _first_valid(topo)
        delta = collapse_volume_delta(topo.verts, topo.tris, plan)
        evaluation = state.evaluate(delta, 1.0, 1.0)
        assert evaluation.rejection_reason is None
        topo.apply(plan)
        topo.validate_invariants()
        state.accept(delta)
        full_volume = signed_volume(topo.verts, topo.compact_tris())
        error = abs(state.current_closed_volume - full_volume)
        relative_error = error / abs(full_volume) if full_volume != 0.0 else np.inf
        assert error <= tolerance or relative_error <= 1e-10
    cases.append("incremental_matches_full_volume")

    positive = VolumeState.create(10.0, 2.0).evaluate(1.0, 0.1, 0.2)
    negative = VolumeState.create(10.0, 2.0).evaluate(-1.0, 0.1, 0.2)
    assert positive.rejection_reason is None and negative.rejection_reason is None
    assert positive.local_drift == negative.local_drift
    assert positive.total_drift == negative.total_drift
    assert VolumeState.create(-10.0, 2.0).evaluate(1.0, 0.1, 0.2).rejection_reason is None
    cases.append("positive_negative_absolute_drift")

    boundary = VolumeState.create(10.0, 2.0)
    assert boundary.evaluate(1.0, 0.1, 0.2).rejection_reason is None
    assert boundary.evaluate(1.0 + 1e-10, 0.1, 1.0).rejection_reason == "local_volume_drift"
    boundary.accept(1.5)
    before = boundary.current_closed_volume
    over_total = boundary.evaluate(0.4, 0.1, 0.18)
    assert over_total.rejection_reason == "total_volume_drift"
    assert boundary.current_closed_volume == before
    accepted = boundary.evaluate(-0.2, 0.1, 0.18)
    assert accepted.rejection_reason is None
    boundary.accept(accepted.delta_volume)
    assert boundary.current_closed_volume == before - 0.2
    cases.append("local_total_threshold_boundaries")

    for initial_volume in (10.0, -10.0):
        local_state = VolumeState.create(initial_volume, 2.0)
        for delta in (1.0, -1.0):
            at_limit = local_state.evaluate_max_local_volume_drift(delta, 0.10)
            assert at_limit.rejection_reason is None
            assert np.isclose(at_limit.local_drift, 0.10)
        for delta in (1.0 + 1e-10, -1.0 - 1e-10):
            over_limit = local_state.evaluate_max_local_volume_drift(delta, 0.10)
            assert over_limit.rejection_reason == "local_volume_drift"
    cases.append("standalone_local_volume_boundaries_both_orientations")

    for initial_volume in (10.0, -10.0):
        total_state = VolumeState.create(initial_volume, 2.0)
        for delta in (1.0, -1.0):
            at_limit = total_state.evaluate_max_total_volume_drift(delta, 0.10)
            assert at_limit.rejection_reason is None
            assert np.isclose(at_limit.total_drift, 0.10)
        for delta in (1.0 + 1e-10, -1.0 - 1e-10):
            over_limit = total_state.evaluate_max_total_volume_drift(delta, 0.10)
            assert over_limit.rejection_reason == "total_volume_drift"
    cases.append("standalone_total_volume_boundaries_both_orientations")

    priority_overage = VolumeState.create(10.0, 2.0)
    priority_overage.accept(2.0)
    assert (
        priority_overage.evaluate_max_total_volume_drift(0.1, 0.10).rejection_reason
        == "total_volume_drift"
    )
    recovery = priority_overage.evaluate_max_total_volume_drift(-1.5, 0.10)
    assert recovery.rejection_reason is None
    assert np.isclose(recovery.total_drift, 0.05)
    cases.append("priority_overage_allows_only_total_drift_recovery")

    retained = VolumeState.create(10.0, 2.0)
    at_floor = retained.evaluate_minimum_retained_volume(-1.0, 0.90)
    assert at_floor.rejection_reason is None
    assert np.isclose(at_floor.retained_volume_ratio, 0.90)
    below_floor = retained.evaluate_minimum_retained_volume(-1.0 - 1e-10, 0.90)
    assert below_floor.rejection_reason == "minimum_retained_volume"
    assert retained.evaluate_minimum_retained_volume(5.0, 0.90).rejection_reason is None
    negative_orientation = VolumeState.create(-10.0, 2.0)
    assert negative_orientation.evaluate_minimum_retained_volume(1.0, 0.90).rejection_reason is None
    assert (
        negative_orientation.evaluate_minimum_retained_volume(1.0 + 1e-10, 0.90).rejection_reason
        == "minimum_retained_volume"
    )
    cases.append("one_sided_minimum_retained_volume")

    try:
        VolumeState.create(8e-12, 2.0)
    except ValueError as exc:
        assert str(exc) == "initial_volume_too_small"
    else:
        raise AssertionError("near-zero initial volume was accepted")
    assert VolumeState.create(np.nextafter(8e-12, np.inf), 2.0)
    try:
        plane_verts, plane_tris = open_plane()
        VolumeState.from_mesh(plane_verts, plane_tris)
    except ValueError as exc:
        assert str(exc) == "open_mesh_unsupported"
    else:
        raise AssertionError("open mesh reached volume initialization")
    try:
        VolumeState.from_mesh(np.empty((0, 3)), np.empty((0, 3), dtype=np.int32))
    except ValueError as exc:
        assert str(exc) == "initial_volume_too_small"
    else:
        raise AssertionError("empty mesh volume was accepted")
    cases.append("initial_volume_and_open_mesh_rejections")

    print(json.dumps({"status": "passed", "tests": len(cases), "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
