from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.uv_transfer import UVLayerSnapshot, analyze_uv_charts, uv_comparison_epsilon
from metrics.phase11_uv_fixture import build_uv_sphere


TRIS = np.array(((0, 1, 2), (0, 2, 3)), dtype=np.int32)
CONTINUOUS = np.array(
    (
        ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0)),
        ((0.0, 0.0), (1.0, 1.0), (0.0, 1.0)),
    ),
    dtype=np.float32,
)


def main() -> None:
    cases = []

    snapshot = UVLayerSnapshot.create("UVMap", CONTINUOUS)
    assert snapshot.loop_uv.dtype == np.float32
    assert snapshot.loop_uv.flags.c_contiguous and not snapshot.loop_uv.flags.writeable
    assert snapshot.fingerprint == UVLayerSnapshot.create("UVMap", CONTINUOUS).fingerprint
    cases.append("immutable_deterministic_snapshot")

    continuous = analyze_uv_charts(TRIS, CONTINUOUS)
    assert continuous.seam_edges == ()
    assert continuous.chart_count == 1
    assert not continuous.guard_vertices.any()
    assert tuple(continuous.face_chart_ids) == (0, 0)
    cases.append("continuous_reversed_shared_edge_has_one_chart")

    split = CONTINUOUS.copy()
    split[1, 0] = (-1.0, 0.0)
    split[1, 1] = (0.0, 1.0)
    first = analyze_uv_charts(TRIS, split)
    second = analyze_uv_charts(TRIS, split.copy())
    assert first.seam_edges == ((0, 2),)
    assert tuple(first.face_chart_ids) == (0, 1)
    assert first.guard_vertices.tolist() == [True, True, True, True]
    assert first.seam_edges == second.seam_edges
    assert first.vertex_chart_uv == second.vertex_chart_uv
    cases.append("split_quad_seam_chart_and_guard_are_deterministic")

    tiled = CONTINUOUS * np.float32(32.0) - np.float32(8.0)
    epsilon = uv_comparison_epsilon(tiled)
    within = tiled.copy()
    within[1, 0, 0] += np.float32(epsilon * 0.25)
    assert analyze_uv_charts(TRIS, within).seam_edges == ()
    outside = tiled.copy()
    outside[1, 0, 0] += np.float32(epsilon * 2.0)
    assert analyze_uv_charts(TRIS, outside).seam_edges == ((0, 2),)
    cases.append("scaled_tiled_negative_uv_uses_float32_epsilon")

    non_finite = CONTINUOUS.copy()
    non_finite[0, 0, 0] = np.nan
    try:
        UVLayerSnapshot.create("UVMap", non_finite)
    except ValueError as exc:
        assert str(exc) == "uv_non_finite"
    else:
        raise AssertionError("non-finite UV input must be rejected")
    cases.append("non_finite_rejected")

    sphere_verts, sphere_tris, sphere_uv = build_uv_sphere()
    pole_fan = analyze_uv_charts(sphere_tris, sphere_uv)
    assert len(sphere_verts) == 130 and len(sphere_tris) == 256
    assert pole_fan.chart_count == 1
    assert len(pole_fan.seam_edges) == 39
    assert int(pole_fan.guard_vertices.sum()) == 52
    cases.append("pole_fan_corner_discontinuities_are_guarded")

    print(json.dumps({"status": "passed", "tests": len(cases), "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
