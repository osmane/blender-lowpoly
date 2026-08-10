from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.contracts import SimplifyOptions
from core.simplify import simplify
from core.volume import VolumeState, signed_volume
from spike.phase0a_common import icosahedron


class PermissiveReference:
    def __init__(self):
        self.query_count = 0

    def nearest(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        self.query_count += len(points)
        distances = np.zeros(len(points), dtype=np.float64)
        normals = np.zeros_like(points)
        normals[:, 2] = 1.0
        return distances, normals


def _run(options: SimplifyOptions, reference: PermissiveReference | None = None):
    verts, tris = icosahedron()
    state = VolumeState.from_mesh(verts, tris)
    reference = reference or PermissiveReference()
    result, report = simplify(verts, tris, None, reference, state, options)
    return verts, tris, result, report, state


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

    volume_mode = SimplifyOptions(
        optimization_mode="VOLUME_LIMIT",
        target_ratio=1.0,
        minimum_retained_volume_ratio=0.0,
        max_local_volume_drift=0.0,
        max_total_volume_drift=0.0,
        max_surface_distance_ratio=0.0,
        max_normal_deviation_deg=0.0,
        min_triangle_angle_deg=60.0,
    )
    bypassed_reference = PermissiveReference()
    _verts, volume_tris, _result, volume_report, _state = _run(
        volume_mode,
        bypassed_reference,
    )
    assert volume_report.accepted_collapses > 0
    assert volume_report.final_triangles < len(volume_tris)
    assert volume_report.rejected_by_reason.get("local_volume_drift", 0) == 0
    assert volume_report.rejected_by_reason.get("total_volume_drift", 0) == 0
    assert bypassed_reference.query_count == 0
    cases.append("volume_mode_uses_only_topology_and_volume_floor")

    strict_floor = SimplifyOptions(
        optimization_mode="VOLUME_LIMIT",
        target_ratio=1.0,
        minimum_retained_volume_ratio=0.99,
        max_surface_distance_ratio=1.0,
        max_normal_deviation_deg=180.0,
        min_triangle_angle_deg=0.001,
    )
    _verts, floor_tris, _result, floor_report, floor_state = _run(strict_floor)
    assert floor_report.stop_reason == "volume_limit_reached"
    assert floor_report.final_triangles == len(floor_tris)
    assert floor_report.rejected_by_reason.get("minimum_retained_volume", 0) > 0
    assert floor_report.final_retained_volume_ratio >= strict_floor.minimum_retained_volume_ratio
    assert floor_state.current_closed_volume == floor_state.initial_closed_volume
    cases.append("volume_floor_blocks_below_minimum")

    print(json.dumps({"status": "passed", "tests": len(cases), "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
