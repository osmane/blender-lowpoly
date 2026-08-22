from __future__ import annotations

import json
import sys
from dataclasses import FrozenInstanceError, asdict
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.contracts import OperationCancelled, SimplifyOptions
from core.simplify import SimplifyStats, simplify, simplify_steps
from core.volume import OpenVolumeState, VolumeState
from spike.phase0a_common import icosahedron, open_cylinder


class PermissiveReference:
    def nearest(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        distances = np.zeros(len(points), dtype=np.float64)
        normals = np.zeros_like(points)
        normals[:, 2] = 1.0
        return distances, normals


def _options(primitive: str, *, open_mesh: bool = False) -> SimplifyOptions:
    return SimplifyOptions(
        target_ratio=0.75,
        max_local_volume_drift=1.0,
        max_total_volume_drift=1.0,
        max_surface_distance_ratio=1.0,
        max_normal_deviation_deg=180.0,
        min_triangle_angle_deg=0.001,
        simplify_primitive=primitive,
        open_mesh_enabled=open_mesh,
        open_goal="TARGET_RATIO",
        max_open_local_displacement_ratio=1.0,
        max_open_total_volume_ratio=1.0,
    )


def _input(open_mesh: bool):
    verts, tris = open_cylinder(10) if open_mesh else icosahedron()
    state = (
        OpenVolumeState.from_mesh(verts, tris)
        if open_mesh
        else VolumeState.from_mesh(verts, tris)
    )
    return verts, tris, state


def _run_sync(primitive: str, open_mesh: bool):
    verts, tris, state = _input(open_mesh)
    stats = SimplifyStats()
    progress = []
    result = simplify(
        verts,
        tris,
        locked=None,
        reference=PermissiveReference(),
        volume_state=state,
        options=_options(primitive, open_mesh=open_mesh),
        stats=stats,
        progress=progress.append,
    )
    return result, stats, progress


def _run_chunked(primitive: str, open_mesh: bool, chunk_pattern: tuple[int, ...]):
    verts, tris, state = _input(open_mesh)
    stats = SimplifyStats()
    steps = simplify_steps(
        verts,
        tris,
        locked=None,
        reference=PermissiveReference(),
        volume_state=state,
        options=_options(primitive, open_mesh=open_mesh),
        stats=stats,
    )
    progress = []
    pattern_index = 0
    while True:
        chunk = chunk_pattern[pattern_index % len(chunk_pattern)]
        pattern_index += 1
        for _ in range(chunk):
            try:
                progress.append(next(steps))
            except StopIteration as completed:
                return completed.value, stats, progress


def _timing_free_stats(stats: SimplifyStats):
    result = asdict(stats)
    result.pop("pass_seconds")
    result.pop("prefix_scan_seconds")
    result.pop("replay_seconds")
    return result


def _assert_same(first, second):
    (first_verts, first_tris), first_report = first
    (second_verts, second_tris), second_report = second
    assert first_verts.tobytes() == second_verts.tobytes()
    assert first_tris.tobytes() == second_tris.tobytes()
    assert first_report == second_report


def _assert_cancel_after_stage(steps, stage: str):
    token = steps[1]
    generator = steps[0]
    while True:
        update = next(generator)
        if update.stage == stage:
            token["cancelled"] = True
            break
    try:
        next(generator)
    except OperationCancelled as exc:
        assert str(exc) == "cancelled_during_compute"
    else:
        raise AssertionError(f"{stage} cancellation was not observed")


def _cancellable_steps(*, recovery: bool = False):
    verts, tris = icosahedron()
    token = {"cancelled": False}
    options = _options("REMOVAL")
    state_type = VolumeState
    if recovery:
        options = SimplifyOptions(
            optimization_mode="VOLUME_LIMIT",
            max_local_volume_drift=1.0,
            max_total_volume_drift=0.20,
            max_surface_distance_ratio=1.0,
            max_normal_deviation_deg=180.0,
            min_triangle_angle_deg=0.001,
        )

        class PassEndOnlyTotalState(VolumeState):
            def evaluate_max_total_volume_drift(self, delta_volume, _limit):
                return super().evaluate_max_total_volume_drift(delta_volume, 1.0)

        state_type = PassEndOnlyTotalState
    base = VolumeState.from_mesh(verts, tris)
    state = state_type(
        base.initial_closed_volume,
        base.current_closed_volume,
        base.denominator,
        base.volume_epsilon,
        base.volume_origin,
    )
    return (
        simplify_steps(
            verts,
            tris,
            locked=None,
            reference=PermissiveReference(),
            volume_state=state,
            options=options,
            is_cancelled=lambda: token["cancelled"],
        ),
        token,
    )


def main() -> None:
    cases = []

    for open_mesh in (False, True):
        for primitive in ("REMOVAL", "FUSE", "BOTH"):
            expected, expected_stats, callback_progress = _run_sync(primitive, open_mesh)
            assert callback_progress[0].stage == "prepare"
            assert callback_progress[-1].stage == "finalize"
            assert all(item.initial_triangles == callback_progress[0].initial_triangles for item in callback_progress)
            for pattern in ((1,), (3,), (1, 4, 2)):
                actual, actual_stats, chunk_progress = _run_chunked(
                    primitive,
                    open_mesh,
                    pattern,
                )
                _assert_same(expected, actual)
                assert _timing_free_stats(expected_stats) == _timing_free_stats(actual_stats)
                assert chunk_progress == callback_progress
            cases.append(f"{'open' if open_mesh else 'closed'}_{primitive.lower()}_chunk_parity")

    frozen = _run_sync("REMOVAL", False)[2][0]
    try:
        frozen.stage = "finalize"
    except FrozenInstanceError:
        pass
    else:
        raise AssertionError("SimplifyProgress must be immutable")
    cases.append("progress_record_is_immutable_and_blender_independent")

    _assert_cancel_after_stage(_cancellable_steps(), "prepare")
    _assert_cancel_after_stage(_cancellable_steps(), "pass_scan")
    _assert_cancel_after_stage(_cancellable_steps(recovery=True), "recovery")
    _assert_cancel_after_stage(_cancellable_steps(), "finalize")
    cases.append("prepare_pass_recovery_finalize_cancellation")

    volume_verts, volume_tris = icosahedron()
    volume_progress = []
    simplify(
        volume_verts,
        volume_tris,
        None,
        None,
        VolumeState.from_mesh(volume_verts, volume_tris),
        SimplifyOptions(
            optimization_mode="VOLUME_LIMIT",
            preserve_surface_shape=False,
            max_local_volume_drift=1.0,
            max_total_volume_drift=1.0,
            min_triangle_angle_deg=0.001,
        ),
        progress=volume_progress.append,
    )
    assert all(item.target_triangles is None for item in volume_progress)
    assert "bpy" not in sys.modules and "mathutils" not in sys.modules
    cases.append("volume_progress_has_no_fake_target_or_blender_dependency")

    print(json.dumps({"status": "passed", "tests": len(cases), "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
