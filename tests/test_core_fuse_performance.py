"""Phase 6: the lazy surface gate (E2a) and the row-based fuse kernel (E3a).

The whole phase ships one thing -- speed -- so its acceptance criterion is that
*nothing else moved*.  Section 5 of the handoff states it as B1/B2: the removal
path is untouched, and every ``FUSE``/``BOTH`` fixture keeps its mesh digest and
its complete report byte-identical to a baseline recorded from the pre-Phase-6
core.  Section 9 then adds the behaviour cases (T1-T4) and the two binding
performance cases (P1, P2).

The reference implementation below is the pre-Phase-6 selection, written out
once: numpy gates, ``Topology.simulate`` per target, the surface gate for every
survivor, the winner as the smallest key.  Comparing the shipping path against
it is what makes T1 a proof rather than a re-run -- and because the comparison
covers ``local_volume_delta`` bit for bit, it is also the standing check on the
section 2.3 claim that the E3a row kernels do not move a single ulp of dV.

Performance claims are counted, never timed (B4).  The one wall-clock number
here, P2, is a ratio against the removal scan measured in the same process.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
for entry in (str(ROOT), str(HERE)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import core.simplify as simplify_module

from core.contracts import SimplifyOptions
from core.gates import (
    collapse_normal_flip_reason,
    collapse_normal_flip_reason_from_rows,
    collapse_triangle_quality_reason,
    collapse_triangle_quality_reason_from_rows,
    evaluate_collapse_surface,
    triangle_normal_from_rows,
)
from core.quadric import (
    compute_initial_quadrics,
    directional_endpoint_cost,
    merge_vertex_quadrics,
)
from core.simplify import SimplifyStats, select_fuse_candidate
from core.topology import Topology
from core.volume import (
    VolumeState,
    bbox_diagonal,
    collapse_volume_delta,
    vertex_removal_volume_delta,
)
from fixture_matrix import FUSE_BASELINE_PATH, collect_fuse
from open_reference import BruteForceReference
from spike.phase0a_common import subdivided_cube, subdivided_icosphere


#: Section 2.1 and 2.4 ran on this exact configuration, and P1 reproduces their
#: table, so it is pinned here rather than derived from the fixture matrix.
GATE_OPTIONS = SimplifyOptions(
    optimization_mode="VOLUME_LIMIT",
    preserve_surface_shape=True,
    max_local_volume_drift=0.005,
    max_total_volume_drift=0.05,
    max_surface_distance_ratio=0.02,
    max_normal_deviation_deg=45.0,
    min_triangle_angle_deg=5.0,
)

#: Section 9, P1: the query counter must fall by at least this much.
MINIMUM_QUERY_REDUCTION = 0.70

#: Section 9, P2: the fuse scan must stay within this multiple of the removal
#: scan on the same mesh.  Before Phase 6 it was 7.4-8.8x (section 2.2).
MAXIMUM_SCAN_RATIO = 2.0


def _fixture(name: str):
    builders = {
        "cube4": lambda: subdivided_cube(4),
        "cube8": lambda: subdivided_cube(8),
        "sphere2": lambda: subdivided_icosphere(2),
        "sphere3": lambda: subdivided_icosphere(3),
        "sphere4": lambda: subdivided_icosphere(4),
    }
    verts, tris = builders[name]()
    return np.asarray(verts, dtype=np.float64), np.asarray(tris, dtype=np.int32)


class _Scene:
    """Everything ``select_fuse_candidate`` needs for one fixture."""

    def __init__(self, name: str, *, gate: bool):
        verts, tris = _fixture(name)
        self.name = name
        self.topo = Topology(verts, tris)
        self.volume_state = VolumeState.from_mesh(verts, tris)
        self.quadrics = compute_initial_quadrics(
            self.topo.verts, self.topo.tris, self.topo.t_alive
        )
        self.diagonal = bbox_diagonal(self.topo.verts)
        self.volume_epsilon = float(self.volume_state.volume_epsilon)
        self.gate = gate
        self.reference = BruteForceReference(verts, tris) if gate else None

    def select(self, vertex: int, stats: SimplifyStats | None = None):
        return select_fuse_candidate(
            self.topo,
            vertex,
            options=GATE_OPTIONS,
            volume_state=self.volume_state,
            quadrics=self.quadrics,
            volume_epsilon=self.volume_epsilon,
            surface_shape_enabled=self.gate,
            reference=self.reference,
            initial_bbox_diagonal=self.diagonal,
            stats=stats,
        )

    def vertices(self):
        return [
            vertex
            for vertex in range(len(self.topo.verts))
            if self.topo.v_alive[vertex]
        ]


def warm_start(scene: _Scene, merges: int) -> int:
    """Commit the first ``merges`` accepted merges, in vertex order.

    T1 needs a state where the top-ranked target is refused by the surface gate
    and a lower-ranked one is not.  On an untouched fixture that never happens
    -- section 2.4 measured the top rank passing 100% of the time -- because
    the mesh still *is* its own reference.  A few merges in, the patch has
    moved off the reference and the gate starts refusing; this reproduces the
    mid-run state a real pass reaches, without reaching into the simplifier.
    """

    applied = 0
    for vertex in scene.vertices():
        if applied >= merges:
            break
        plan, _reason = scene.select(vertex)
        if plan is None:
            continue
        scene.topo.apply(plan.delta)
        for face_index in plan.delta.removed_faces:
            scene.topo.creation_pass_id[face_index] = -1
        scene.topo.topology_version += 1
        merge_vertex_quadrics(scene.quadrics, plan.delta.source, plan.delta.target)
        applied += 1
    return applied


def eager_fuse_selection(scene: _Scene, vertex_id: int) -> dict:
    """The pre-Phase-6 selection, kept alive as Phase 6's control.

    Numpy gates against ``Topology.simulate``; the surface gate runs for every
    target that reaches it; the winner is the smallest key among the targets
    that pass everything.  The key is computed for every survivor rather than
    only for the passers -- that costs a quadric evaluation the old code did
    not spend, but it changes no decision and it is what lets T3 talk about
    walk order.
    """

    topo = scene.topo
    survivors: list[tuple[tuple[int, float, int], float, str | None, float, float]] = []
    reasons: dict[int, str] = {}
    queries = 0
    for target in sorted(topo.v_neighbors.get(vertex_id, ())):
        delta, reason = topo.simulate(vertex_id, target)
        if delta is None:
            reasons[target] = reason
            continue
        reason = collapse_normal_flip_reason(topo.verts, topo.tris, delta)
        if reason is not None:
            reasons[target] = reason
            continue
        reason = collapse_triangle_quality_reason(
            topo.verts, delta, GATE_OPTIONS.min_triangle_angle_deg
        )
        if reason is not None:
            reasons[target] = reason
            continue
        delta_volume = collapse_volume_delta(topo.verts, topo.tris, delta)
        evaluation = scene.volume_state.evaluate_max_local_volume_drift(
            delta_volume, GATE_OPTIONS.max_local_volume_drift
        )
        if evaluation.rejection_reason is not None:
            reasons[target] = evaluation.rejection_reason
            continue
        distance_ratio = 0.0
        deviation = 0.0
        surface_reason = None
        if scene.gate:
            queries += 1
            surface = evaluate_collapse_surface(
                topo.verts,
                delta,
                scene.reference,
                scene.diagonal,
                GATE_OPTIONS.max_surface_distance_ratio,
                GATE_OPTIONS.max_normal_deviation_deg,
            )
            surface_reason = surface.rejection_reason
            if surface_reason is not None:
                reasons[target] = surface_reason
            else:
                distance_ratio = surface.max_surface_distance / scene.diagonal
                deviation = surface.max_normal_deviation_deg
        key = (
            round(abs(delta_volume) / scene.volume_epsilon),
            directional_endpoint_cost(topo.verts, scene.quadrics, vertex_id, target),
            int(target),
        )
        survivors.append((key, delta_volume, surface_reason, distance_ratio, deviation))

    passing = sorted(
        (item for item in survivors if item[2] is None), key=lambda item: item[0]
    )
    winner = passing[0] if passing else None
    return {
        "winner": winner,
        "reason": None
        if winner is not None
        else (reasons[max(reasons)] if reasons else "fuse_targets_exhausted"),
        "queries": queries,
        "survivors": survivors,
        "failed_targets": sorted(reasons),
    }


def compare_against_eager(scene: _Scene) -> dict:
    """Every vertex of one fixture, shipping path against the control."""

    stats = SimplifyStats()
    eager_queries = 0
    winners = 0
    exhausted = 0
    reason_rule_bites = 0
    winner_rank_above_zero = 0
    for vertex in scene.vertices():
        plan, reason = scene.select(vertex, stats)
        control = eager_fuse_selection(scene, vertex)
        eager_queries += control["queries"]
        winner = control["winner"]
        if plan is None:
            assert winner is None, (scene.name, vertex, "control found a winner")
            assert reason == control["reason"], (
                scene.name,
                vertex,
                reason,
                control["reason"],
            )
            exhausted += 1
            # Section 3.3: the reason belongs to the largest failing target id,
            # which is not in general the last target the surface walk touched.
            walk_order = [item[0][2] for item in sorted(control["survivors"])]
            if walk_order and control["failed_targets"]:
                if walk_order[-1] != max(control["failed_targets"]):
                    reason_rule_bites += 1
            continue
        assert winner is not None, (scene.name, vertex, "control found nothing")
        key, delta_volume, _surface_reason, distance_ratio, deviation = winner
        assert int(plan.delta.target) == key[2], (scene.name, vertex)
        # Bit-for-bit, not np.isclose: this is the section 2.3 fidelity claim.
        assert plan.local_volume_delta == delta_volume, (
            scene.name,
            vertex,
            plan.local_volume_delta,
            delta_volume,
        )
        assert plan.sampled_surface_distance_ratio == distance_ratio, (scene.name, vertex)
        assert plan.sampled_normal_deviation_deg == deviation, (scene.name, vertex)
        assert plan.geometric_error == distance_ratio, (scene.name, vertex)
        winners += 1
        ordered = sorted(control["survivors"], key=lambda item: item[0])
        if ordered and ordered[0][0][2] != key[2]:
            # The surface gate refused the top-ranked target and the walk went
            # on -- the case E2a exists to handle, and the one a "stop at the
            # smallest key" shortcut would get wrong.
            winner_rank_above_zero += 1

    values = stats.as_dict()
    return {
        "vertices": len(scene.vertices()),
        "winners": winners,
        "exhausted": exhausted,
        "reason_rule_bites": reason_rule_bites,
        "winner_rank_above_zero": winner_rank_above_zero,
        "scanned": values["fuse_targets_scanned"],
        "surviving": values["fuse_targets_surviving"],
        "lazy_queries": values["surface_gate_queries"],
        "eager_queries": eager_queries,
        "first_rank_hits": values["surface_gate_first_rank_hits"],
    }


def lazy_scan(scene: _Scene) -> dict:
    """One scan of the shipping path, counters only."""

    stats = SimplifyStats()
    winners = 0
    for vertex in scene.vertices():
        plan, _reason = scene.select(vertex, stats)
        winners += plan is not None
    values = stats.as_dict()
    return {
        "vertices": len(scene.vertices()),
        "winners": winners,
        "scanned": values["fuse_targets_scanned"],
        "surviving": values["fuse_targets_surviving"],
        "lazy_queries": values["surface_gate_queries"],
        "first_rank_hits": values["surface_gate_first_rank_hits"],
    }


def removal_scan_seconds(scene: _Scene) -> float:
    """Section 2.2's control column: first passing plan plus its dV."""

    topo = scene.topo
    start = time.perf_counter()
    for vertex in scene.vertices():
        for plan in topo.iter_vertex_removal_plans(
            vertex,
            max_valence=GATE_OPTIONS.max_cavity_valence,
            max_triangulations=GATE_OPTIONS.max_triangulation_attempts,
        ):
            vertex_removal_volume_delta(topo.verts, plan, topo.vert_rows)
            break
    return time.perf_counter() - start


def fuse_scan_seconds(scene: _Scene) -> float:
    start = time.perf_counter()
    for vertex in scene.vertices():
        scene.select(vertex)
    return time.perf_counter() - start


def main() -> None:
    cases: list[str] = []
    record: dict = {}

    # ------------------------------------------------------------------ R2 --
    # B2/B3: the digests come from the pre-Phase-6 core, so this compares
    # against history, not against a second run of this build.
    baseline = json.loads(FUSE_BASELINE_PATH.read_text(encoding="utf-8"))
    current = collect_fuse()
    assert len(baseline) == len(current) == 11, (len(baseline), len(current))
    for expected, actual in zip(baseline, current):
        assert expected["name"] == actual["name"], (expected["name"], actual["name"])
        assert expected["mesh_sha256"] == actual["mesh_sha256"], expected["name"]
        assert expected["report"] == actual["report"], expected["name"]
    cases.append("fuse_and_both_modes_stay_byte_identical_to_the_recorded_baseline")

    # ------------------------------------------------------------- T1 + P1 --
    # The two small gate-on fixtures carry the full control comparison; the two
    # large ones carry the counters only, because running the control over them
    # means 2124 and 3840 brute-force surface queries.
    gate_report = {}
    for name in ("cube4", "sphere2"):
        gate_report[name] = compare_against_eager(_Scene(name, gate=True))
    for name in ("cube8", "sphere3"):
        gate_report[name] = lazy_scan(_Scene(name, gate=True))
    record["surface_gate"] = gate_report

    for name in ("cube4", "sphere2"):
        measured = gate_report[name]
        # The control queries once per survivor by construction, so this is the
        # same number the eager scan of section 2.4 reported.
        assert measured["eager_queries"] == measured["surviving"], (name, measured)
    cases.append("the_lazy_walk_picks_the_same_winner_and_the_same_dv_as_the_eager_scan")

    # On an untouched fixture every winner is the top-ranked target, so the
    # interesting half of T1 -- rank 0 refused, rank 1 accepted -- needs the
    # mid-run state ``warm_start`` reproduces.
    for values in gate_report.values():
        assert values.get("winner_rank_above_zero", 0) == 0, values
    warm = _Scene("sphere2", gate=True)
    record["warm_start_merges"] = warm_start(warm, 20)
    warm_report = compare_against_eager(warm)
    record["surface_gate_warm_sphere2"] = warm_report
    assert warm_report["winner_rank_above_zero"] > 0, warm_report
    assert warm_report["lazy_queries"] > warm_report["first_rank_hits"], warm_report
    cases.append("a_refused_top_rank_hands_the_win_to_the_next_key_and_to_the_same_plan")

    # ------------------------------------------------------------------ T3 --
    # The reason rule is not decorative: on the 4x4 cube the surface walk ends
    # on a smaller target id than the largest gate-1..5 failure, so a naive
    # lazy scan would have recorded "surface_distance" where the single-pass
    # scan recorded "local_volume_drift".
    assert gate_report["cube4"]["reason_rule_bites"] > 0, gate_report["cube4"]
    cases.append("the_recorded_rejection_reason_follows_target_order_not_walk_order")

    # ------------------------------------------------------------------ P1 --
    reductions = {}
    for name, values in gate_report.items():
        surviving = values["surviving"]
        assert surviving > 0, name
        reduction = 1.0 - values["lazy_queries"] / surviving
        reductions[name] = round(reduction, 4)
        assert reduction >= MINIMUM_QUERY_REDUCTION, (name, reduction, values)
    record["query_reduction"] = reductions
    cases.append("the_surface_gate_query_counter_falls_by_at_least_seventy_percent")

    # ------------------------------------------------------------ T4 + E3a --
    # Gate off: no query may be made at all, and the winner is the smallest
    # key.  The control runs over every fixture here because without the
    # surface gate it is cheap -- which makes this the wide bit-for-bit check
    # on the row kernels (section 2.3, hybrid variant).
    open_gate_report = {}
    for name in ("cube4", "cube8", "sphere2", "sphere3"):
        measured = compare_against_eager(_Scene(name, gate=False))
        assert measured["lazy_queries"] == 0, (name, measured)
        assert measured["first_rank_hits"] == 0, (name, measured)
        open_gate_report[name] = measured
    record["open_gate"] = open_gate_report
    compared = sum(values["winners"] for values in open_gate_report.values())
    assert compared > 1000, compared
    cases.append("with_the_gate_off_the_row_kernels_reproduce_every_dv_bit_for_bit")

    # ------------------------------------------------------------------ T2 --
    # simulate_rows against simulate: same decision, same rewired triangles,
    # every vertex-target pair of every fixture.
    pairs = 0
    admitted = 0
    for name in ("cube4", "cube8", "sphere2", "sphere3"):
        topo = _Scene(name, gate=False).topo
        for vertex in range(len(topo.verts)):
            if not topo.v_alive[vertex]:
                continue
            for target in sorted(topo.v_neighbors.get(vertex, ())):
                delta, delta_reason = topo.simulate(vertex, target)
                rows, rows_reason = topo.simulate_rows(vertex, target)
                pairs += 1
                assert (delta is None) == (rows is None), (name, vertex, target)
                assert delta_reason == rows_reason, (name, vertex, target)
                if delta is None:
                    continue
                admitted += 1
                assert rows.rewired_faces == delta.rewired_faces, (name, vertex, target)
                assert rows.rewired_tris == tuple(
                    tuple(map(int, tri)) for tri in delta.rewired_tris
                ), (name, vertex, target)
                assert (rows.source, rows.target) == (delta.source, delta.target)
    record["simulate_rows"] = {"pairs": pairs, "admitted": admitted}
    assert admitted > 1000, admitted
    cases.append("simulate_rows_and_simulate_agree_on_every_vertex_target_pair")

    # ------------------------------------------------------------ E3a kernels --
    # Section 2.3's fidelity table, as a standing check: every gate decision and
    # every dV of every admitted merge, row kernels against the numpy helpers
    # they replaced, hoisted origin against the one patch_volume_delta would
    # have rederived per target.  This is the measurement that chose the hybrid
    # variant over the full one, so it is the one that has to keep holding.
    kernel_pairs = 0
    for name in ("cube4", "cube8", "sphere2", "sphere3"):
        topo = _Scene(name, gate=False).topo
        rows = topo.vert_rows
        for vertex in range(len(topo.verts)):
            if not topo.v_alive[vertex]:
                continue
            star_faces = tuple(sorted(topo.v_tris[vertex]))
            star_tris = topo.tris[list(star_faces)]
            origin = topo.verts[np.unique(star_tris.ravel())].mean(
                axis=0, dtype=np.float64
            )
            old_volume = simplify_module._fuse_patch_signed_volume(
                topo.verts, star_tris, origin
            )
            old_normals = {
                face: triangle_normal_from_rows(rows, tuple(map(int, topo.tris[face])))
                for face in star_faces
            }
            for target in sorted(topo.v_neighbors.get(vertex, ())):
                delta, _reason = topo.simulate(vertex, target)
                if delta is None:
                    continue
                new_tris = tuple(tuple(map(int, tri)) for tri in delta.rewired_tris)
                assert collapse_normal_flip_reason_from_rows(
                    rows, [old_normals[face] for face in delta.rewired_faces], new_tris
                ) == collapse_normal_flip_reason(topo.verts, topo.tris, delta), (
                    name,
                    vertex,
                    target,
                )
                assert collapse_triangle_quality_reason_from_rows(
                    rows, new_tris, GATE_OPTIONS.min_triangle_angle_deg
                ) == collapse_triangle_quality_reason(
                    topo.verts, delta, GATE_OPTIONS.min_triangle_angle_deg
                ), (name, vertex, target)
                hoisted = (
                    simplify_module._fuse_patch_signed_volume(
                        topo.verts, delta.rewired_tris, origin
                    )
                    - old_volume
                )
                assert hoisted == collapse_volume_delta(
                    topo.verts, topo.tris, delta
                ), (name, vertex, target, hoisted)
                kernel_pairs += 1
    record["row_kernel_pairs"] = kernel_pairs
    assert kernel_pairs > 7000, kernel_pairs
    cases.append("the_row_kernels_and_the_hoist_reproduce_the_numpy_gates_exactly")

    # -------------------------------------------------------- hoist premise --
    # Section 2.5 measured the invariant the per-vertex hoist rests on as
    # 7716/7716; R3 asks the implementation to be able to re-check it.
    simplify_module.CHECK_FUSE_HOIST_INVARIANT = True
    try:
        checked = 0
        for name in ("cube4", "sphere2"):
            scene = _Scene(name, gate=False)
            for vertex in scene.vertices():
                scene.select(vertex)
                checked += 1
    finally:
        simplify_module.CHECK_FUSE_HOIST_INVARIANT = False
    record["hoist_checked_vertices"] = checked
    cases.append("the_new_patch_never_leaves_the_star_that_the_hoist_measured")

    # ------------------------------------------------------------------ P2 --
    timings = {}
    for name in ("cube4", "cube8", "sphere3", "sphere4"):
        scene = _Scene(name, gate=False)
        # One untimed pass first.  The 4x4 cube scans in ~35 ms, which is short
        # enough for a cold cache to read as a 40% regression.
        removal_scan_seconds(scene)
        fuse_scan_seconds(scene)
        removal_seconds = removal_scan_seconds(scene)
        fuse_seconds = fuse_scan_seconds(scene)
        ratio = fuse_seconds / removal_seconds
        timings[name] = {
            "removal_seconds": round(removal_seconds, 4),
            "fuse_seconds": round(fuse_seconds, 4),
            "ratio": round(ratio, 3),
        }
        assert ratio <= MAXIMUM_SCAN_RATIO, (name, timings[name])
    record["scan_seconds"] = timings
    cases.append("the_fuse_candidate_scan_stays_within_twice_the_removal_scan")

    print(
        json.dumps(
            {"status": "passed", "tests": len(cases), "cases": cases, "measured": record},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
