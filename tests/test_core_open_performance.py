from __future__ import annotations

import json
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from core.contracts import SimplifyOptions
from core.mesh_validation import boundary_loops, boundary_vertex_mask
from core.simplify import SimplifyStats, simplify
from core.volume import OpenVolumeState, VolumeState
from spike.phase0a_common import flag_grid, subdivided_icosphere


VOLUME_ONLY = dict(
    preserve_surface_shape=False,
    max_surface_distance_ratio=1.0,
    max_normal_deviation_deg=180.0,
    min_triangle_angle_deg=1.0,
)


def _best_of(callable_, repeats: int = 3) -> float:
    best = float("inf")
    for _repeat in range(repeats):
        started = time.perf_counter()
        callable_()
        best = min(best, time.perf_counter() - started)
    return best


def _open_options(**overrides) -> SimplifyOptions:
    values = dict(
        open_mesh_enabled=True,
        open_goal="DISPLACEMENT_LIMIT",
        max_open_local_displacement_ratio=0.02,
        max_open_total_volume_ratio=0.5,
        **VOLUME_ONLY,
    )
    values.update(overrides)
    return SimplifyOptions(**values)


def _closed_options(**overrides) -> SimplifyOptions:
    values = dict(
        optimization_mode="VOLUME_LIMIT",
        max_local_volume_drift=0.02,
        max_total_volume_drift=0.5,
        **VOLUME_ONLY,
    )
    values.update(overrides)
    return SimplifyOptions(**values)


def _cost_per_removal(verts, tris, options, repeats: int = 3) -> tuple[float, dict]:
    """Best-of-N seconds per committed removal, with the traversal counters."""

    open_mode = options.open_mesh_enabled
    best = float("inf")
    report = None
    stats = None
    for _repeat in range(repeats):
        state = (
            OpenVolumeState.from_mesh(verts, tris)
            if open_mode
            else VolumeState.from_mesh(verts, tris)
        )
        stats = SimplifyStats()
        started = time.perf_counter()
        _mesh, report = simplify(
            verts,
            tris,
            locked=None,
            reference=None,
            volume_state=state,
            options=options,
            stats=stats,
        )
        best = min(best, time.perf_counter() - started)
    assert report is not None and report.committed_removals > 0
    counters = stats.as_dict()
    return best / report.committed_removals, {
        "committed_removals": report.committed_removals,
        "max_candidate_valence": counters["max_candidate_valence"],
        "triangulation_attempts": counters["triangulation_attempts"],
    }


def main() -> None:
    cases = []
    measurements: dict[str, float] = {}

    # T7 (extraction half): boundary extraction is O(E).  Four times the edges
    # must not cost anywhere near sixteen times the work.
    small_verts, small_tris = flag_grid(35, 25)
    large_verts, large_tris = flag_grid(70, 50)
    print(f"FIXTURE open_perf_small: T={len(small_tris)}")
    print(f"FIXTURE open_perf_large: T={len(large_tris)}")
    assert len(small_tris) <= 10_000 and len(large_tris) <= 10_000
    growth = len(large_tris) / len(small_tris)
    assert growth >= 3.9, growth
    small_seconds = _best_of(lambda: boundary_loops(small_tris))
    large_seconds = _best_of(lambda: boundary_loops(large_tris))
    extraction_growth = large_seconds / max(small_seconds, 1e-9)
    measurements["boundary_loops_small_seconds"] = small_seconds
    measurements["boundary_loops_large_seconds"] = large_seconds
    measurements["boundary_extraction_growth"] = extraction_growth
    measurements["boundary_mask_large_seconds"] = _best_of(
        lambda: boundary_vertex_mask(large_tris, len(large_verts))
    )
    assert extraction_growth <= 2.0 * growth, (extraction_growth, growth)
    cases.append("boundary_extraction_growth_tracks_the_edge_count")

    # T7 (contract overhead): the cleanest reading of "the open pipeline costs
    # no more than 1.2x the closed one" runs the *same* mesh down both paths,
    # so the only difference is the gate and the relaxed invariant.
    sphere_verts, sphere_tris = subdivided_icosphere(3)
    closed_cost, closed_counters = _cost_per_removal(
        sphere_verts,
        sphere_tris,
        _closed_options(),
    )
    mode_a_cost, mode_a_counters = _cost_per_removal(
        sphere_verts,
        sphere_tris,
        _open_options(),
    )
    measurements["closed_seconds_per_removal"] = closed_cost
    measurements["mode_a_seconds_per_removal"] = mode_a_cost
    measurements["mode_a_over_closed"] = mode_a_cost / closed_cost
    assert mode_a_counters["committed_removals"] > 0
    assert mode_a_cost <= 1.2 * closed_cost, (mode_a_cost, closed_cost)
    cases.append("open_contract_costs_no_more_than_1_2x_on_the_same_mesh")

    # T7 (fixture half): the flag against an equivalent-density closed fixture.
    # Cavity valence has to be matched for this to measure anything but cavity
    # valence: a sheet keeps accepting removals until the valence cap stops it,
    # while curvature stops the sphere at valence 9.
    flag_verts, flag_tris = flag_grid(30, 20)
    assert 0.5 <= len(sphere_tris) / len(flag_tris) <= 2.0
    matched_valence = 10
    flag_cost, flag_counters = _cost_per_removal(
        flag_verts,
        flag_tris,
        _open_options(max_cavity_valence=matched_valence),
    )
    matched_closed_cost, _matched_counters = _cost_per_removal(
        sphere_verts,
        sphere_tris,
        _closed_options(max_cavity_valence=matched_valence),
    )
    measurements["flag_seconds_per_removal_matched"] = flag_cost
    measurements["closed_seconds_per_removal_matched"] = matched_closed_cost
    measurements["flag_over_closed_matched"] = flag_cost / matched_closed_cost
    assert flag_cost <= 1.2 * matched_closed_cost, (flag_cost, matched_closed_cost)
    cases.append("flag_removal_cost_matches_the_closed_fixture_at_equal_valence")

    # The confound itself, recorded rather than asserted away: at the shipped
    # valence cap the same flag run costs an order of magnitude more per
    # removal for the same 547 removals, because cavity cost grows steeply with
    # valence and only a sheet reaches the cap.  This is an engine property the
    # open mode exposes, not a cost the open contract adds.
    default_flag_cost, default_flag_counters = _cost_per_removal(
        flag_verts,
        flag_tris,
        _open_options(),
        repeats=1,
    )
    measurements["flag_seconds_per_removal_default_cap"] = default_flag_cost
    measurements["flag_default_over_matched"] = default_flag_cost / flag_cost
    committed_gap = abs(
        default_flag_counters["committed_removals"]
        - flag_counters["committed_removals"]
    )
    assert committed_gap <= max(2, 0.01 * flag_counters["committed_removals"]), (
        default_flag_counters,
        flag_counters,
    )
    assert default_flag_counters["max_candidate_valence"] >= matched_valence
    cases.append("high_valence_cavity_cost_is_measured_not_hidden")

    print(
        json.dumps(
            {
                "status": "passed",
                "tests": len(cases),
                "cases": cases,
                "measurements": {
                    name: round(value, 9) for name, value in measurements.items()
                },
                "counters": {
                    "closed": closed_counters,
                    "mode_a": mode_a_counters,
                    "flag_matched_valence": flag_counters,
                    "flag_default_valence": default_flag_counters,
                },
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
