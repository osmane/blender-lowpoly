from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.volume import (
    AREA_EPSILON_SCALE,
    OpenVolumeState,
    VolumeState,
    bbox_diagonal,
    patch_area_from_rows,
    patch_volume_delta,
    signed_volume,
    triangle_area_sum,
)
from spike.phase0a_common import (
    bow_tie_vertex,
    flag_grid,
    icosahedron,
    open_cylinder,
    sphere_with_holes,
    triangulated_cube,
)


def _interior_star(tris: np.ndarray, vertex: int) -> tuple[np.ndarray, tuple[int, ...]]:
    """Return the star faces of ``vertex`` plus its ordered one-ring cycle."""

    tris = np.asarray(tris, dtype=np.int32)
    star = [index for index, tri in enumerate(tris) if vertex in set(map(int, tri))]
    successor: dict[int, int] = {}
    for index in star:
        tri = tuple(map(int, tris[index]))
        position = tri.index(vertex)
        successor[tri[(position + 1) % 3]] = tri[(position + 2) % 3]
    start = min(successor)
    cycle = [start]
    while successor[cycle[-1]] != start:
        cycle.append(successor[cycle[-1]])
        assert len(cycle) <= len(successor)
    assert len(cycle) == len(successor)
    return tris[star].copy(), tuple(cycle)


def _fan(cycle: tuple[int, ...]) -> np.ndarray:
    return np.asarray(
        [(cycle[0], cycle[index], cycle[index + 1]) for index in range(1, len(cycle) - 1)],
        dtype=np.int32,
    )


def _rigid(verts: np.ndarray, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    axis = rng.normal(size=3)
    axis /= np.linalg.norm(axis)
    angle = float(rng.uniform(0.0, 2.0 * np.pi))
    cross = np.asarray(
        ((0.0, -axis[2], axis[1]), (axis[2], 0.0, -axis[0]), (-axis[1], axis[0], 0.0))
    )
    rotation = (
        np.eye(3) * np.cos(angle)
        + np.sin(angle) * cross
        + (1.0 - np.cos(angle)) * np.outer(axis, axis)
    )
    translation = rng.uniform(-1e5, 1e5, size=3)
    return np.asarray(verts, dtype=np.float64) @ rotation.T + translation


def main() -> None:
    cases = []

    # Sheets are exactly where the closed contract breaks and the open one holds.
    flag_verts, flag_tris = flag_grid()
    try:
        VolumeState.from_mesh(flag_verts, flag_tris)
        raise AssertionError("a sheet must not build a closed VolumeState")
    except ValueError as exc:
        assert str(exc) == "open_mesh_unsupported", exc
    state = OpenVolumeState.from_mesh(flag_verts, flag_tris)
    assert state.is_open_mesh is True
    assert np.isclose(state.initial_area, triangle_area_sum(flag_verts, flag_tris))
    assert np.isclose(state.diagonal, bbox_diagonal(flag_verts))
    assert np.isclose(state.denominator, state.initial_area * state.diagonal)
    assert state.denominator > 0.0
    assert abs(state.initial_signed_volume) < 1e-9 * state.diagonal**3
    assert state.accumulated_delta == 0.0 and state.total_drift == 0.0
    cases.append("sheet_input_builds_an_open_state_where_the_closed_state_fails")

    # Closed inputs remain legal for the open contract; non-manifold ones do not.
    for label, (verts, tris) in (
        ("cube", triangulated_cube()),
        ("icosahedron", icosahedron()),
        ("cylinder", open_cylinder()),
        ("sphere_holes", sphere_with_holes(2, 3)),
    ):
        closed_state = OpenVolumeState.from_mesh(verts, tris)
        assert closed_state.denominator > 0.0, label
        assert np.isclose(
            closed_state.initial_signed_volume,
            signed_volume(verts, tris, closed_state.volume_origin),
        ), label
    try:
        OpenVolumeState.from_mesh(*bow_tie_vertex())
        raise AssertionError("non-manifold input must be rejected")
    except ValueError as exc:
        assert str(exc) == "non_manifold_vertex", exc
    flat = np.asarray(((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (2.0, 0.0, 0.0)))
    try:
        OpenVolumeState.from_mesh(flat, np.asarray(((0, 1, 2),), dtype=np.int32))
        raise AssertionError("a zero-area patch must be rejected")
    except ValueError as exc:
        assert str(exc) == "initial_area_too_small", exc
    cases.append("open_state_construction_reuses_the_manifold_contract")

    # Local gate: h = |dV| / A_patch compared against ratio * D.
    diagonal = state.diagonal
    area = 0.25
    limit = 0.001
    exact_delta = limit * diagonal * area
    accepted = state.evaluate_local_displacement(exact_delta, area, limit)
    assert accepted.rejection_reason is None
    assert np.isclose(accepted.displacement_height, limit * diagonal)
    assert np.isclose(accepted.displacement_ratio, limit)
    rejected = state.evaluate_local_displacement(exact_delta * 1.0001, area, limit)
    assert rejected.rejection_reason == "open_local_displacement"
    assert state.evaluate_local_displacement(-exact_delta, area, limit).rejection_reason is None
    degenerate = state.evaluate_local_displacement(
        exact_delta,
        AREA_EPSILON_SCALE * diagonal**2,
        limit,
    )
    assert degenerate.rejection_reason == "degenerate_patch_area"
    assert state.evaluate_local_displacement(0.0, area, 0.0).rejection_reason is None
    cases.append("local_displacement_gate_matches_the_normalisation_contract")

    # Total budget: signed, so opposite drifts cancel instead of accumulating.
    budget = 0.005
    step = budget * state.denominator
    assert state.evaluate_max_total_volume_drift(step, budget).rejection_reason is None
    assert (
        state.evaluate_max_total_volume_drift(step * 1.0001, budget).rejection_reason
        == "total_volume_drift"
    )
    state.accept(step)
    assert np.isclose(state.total_drift, budget)
    assert (
        state.evaluate_max_total_volume_drift(step, budget).rejection_reason
        == "total_volume_drift"
    )
    assert state.evaluate_max_total_volume_drift(-step, budget).rejection_reason is None
    state.accept(-2.0 * step)
    assert np.isclose(state.total_drift, budget)
    assert np.isclose(state.current_closed_volume, state.initial_signed_volume - step)
    state.resync(state.initial_signed_volume)
    assert state.accumulated_delta == 0.0 and state.total_drift == 0.0
    assert np.isclose(
        state.full_volume_error(state.initial_signed_volume + step),
        budget,
    )
    assert state.full_volume_within_limit(state.initial_signed_volume + step, budget)
    assert not state.full_volume_within_limit(
        state.initial_signed_volume + step * 1.001,
        budget,
    )
    cases.append("total_displacement_budget_is_signed_and_reconciles_with_full_volume")

    # T1: dV over a shared one-ring cycle is a rigid-motion invariant.
    columns, rows = 8, 6
    grid_verts, grid_tris = flag_grid(columns, rows)
    interior = [
        i * (rows + 1) + j
        for i in range(1, columns)
        for j in range(1, rows)
    ]
    assert interior
    checked = 0
    for vertex in interior:
        old_patch, cycle = _interior_star(grid_tris, vertex)
        new_patch = _fan(cycle)
        assert len(new_patch) == len(cycle) - 2 == len(old_patch) - 2
        delta = patch_volume_delta(grid_verts, old_patch, new_patch)
        # The two patches share one cycle, so old-reversed + new is a closed
        # surface whose signed volume is the delta, from any origin at all.
        closed = np.vstack((new_patch, old_patch[:, ::-1]))
        centroid = grid_verts[np.unique(closed)].mean(axis=0)
        tolerance = 1e-12 * bbox_diagonal(grid_verts) ** 3
        # Origin independence is exact in real arithmetic but cancels badly in
        # doubles once the origin runs away from the patch, which is precisely
        # why patch_volume_delta recenters on the patch itself.  Sample origins
        # within a few diagonals and let the rigid-motion check below carry the
        # far-away case through the recentred entry point.
        for origin in (
            None,
            np.zeros(3),
            centroid,
            centroid + bbox_diagonal(grid_verts),
        ):
            assert np.isclose(
                signed_volume(grid_verts, closed, origin),
                delta,
                rtol=0.0,
                atol=tolerance,
            ), (vertex, origin)
        for seed in (1, 2, 3):
            moved = _rigid(grid_verts, seed)
            moved_delta = patch_volume_delta(moved, old_patch, new_patch)
            assert abs(moved_delta - delta) <= max(tolerance, 1e-9 * abs(delta)), (
                vertex,
                seed,
                delta,
                moved_delta,
            )
        rows_list = [tuple(row) for row in grid_verts.tolist()]
        assert np.isclose(
            patch_area_from_rows(rows_list, tuple(tuple(map(int, t)) for t in old_patch)),
            triangle_area_sum(grid_verts, old_patch),
        )
        checked += 1
    assert checked == len(interior)
    cases.append("patch_volume_delta_is_origin_and_rigid_motion_independent")

    print(json.dumps({"status": "passed", "tests": len(cases), "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
