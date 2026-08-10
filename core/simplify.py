from __future__ import annotations

import heapq
from collections.abc import Iterable

import numpy as np

from core.contracts import SimplifyOptions, SimplifyReport
from core.gates import (
    collapse_normal_flip_reason,
    collapse_triangle_quality_reason,
    evaluate_collapse_surface,
)
from core.quadric import (
    compute_initial_quadrics,
    directional_endpoint_cost,
    merge_vertex_quadrics,
)
from core.reference import ReferenceSurface
from core.topology import Topology
from core.volume import VolumeState, bbox_diagonal, collapse_volume_delta


HeapRecord = tuple[float, int, int, int]


class DirectionalCandidateHeap:
    """Versioned min-heap for endpoint-preserving directed collapses."""

    def __init__(self, locked: np.ndarray | None = None):
        self.heap: list[HeapRecord] = []
        self.edge_ver: dict[tuple[int, int], int] = {}
        self._locked = None if locked is None else np.asarray(locked, dtype=bool).copy()

    @classmethod
    def build(
        cls,
        topo: Topology,
        quadrics: np.ndarray,
        locked: np.ndarray | None = None,
    ) -> DirectionalCandidateHeap:
        queue = cls(locked)
        queue._validate_locked(topo)
        for a, b in sorted(topo.edge_tris):
            queue._refresh_direction(topo, quadrics, a, b)
            queue._refresh_direction(topo, quadrics, b, a)
        return queue

    def __len__(self) -> int:
        return len(self.heap)

    def _validate_locked(self, topo: Topology) -> None:
        if self._locked is not None and self._locked.shape != (len(topo.verts),):
            raise ValueError("locked must have shape (N,)")

    def _next_version(self, source: int, target: int) -> int:
        key = (source, target)
        version = self.edge_ver.get(key, 0) + 1
        self.edge_ver[key] = version
        return version

    def _is_current_edge(self, topo: Topology, source: int, target: int) -> bool:
        return (
            source != target
            and 0 <= source < len(topo.v_alive)
            and 0 <= target < len(topo.v_alive)
            and bool(topo.v_alive[source])
            and bool(topo.v_alive[target])
            and tuple(sorted((source, target))) in topo.edge_tris
        )

    def _refresh_direction(
        self,
        topo: Topology,
        quadrics: np.ndarray,
        source: int,
        target: int,
    ) -> None:
        version = self._next_version(source, target)
        if not self._is_current_edge(topo, source, target):
            return
        if self._locked is not None and self._locked[source]:
            return
        cost = directional_endpoint_cost(topo.verts, quadrics, source, target)
        if not np.isfinite(cost):
            raise ValueError("directional QEM cost must be finite")
        heapq.heappush(self.heap, (cost, source, target, version))

    def refresh_one_ring(
        self,
        topo: Topology,
        quadrics: np.ndarray,
        affected_vertices: Iterable[int],
        previous_edges: Iterable[tuple[int, int]] = (),
    ) -> None:
        """Invalidate and reinsert every direction touching a changed one-ring."""

        self._validate_locked(topo)
        affected = {int(vertex) for vertex in affected_vertices}
        current_edges = {
            tuple(sorted((vertex, neighbor)))
            for vertex in affected
            for neighbor in topo.v_neighbors.get(vertex, ())
        }
        old_edges = {tuple(sorted(map(int, edge))) for edge in previous_edges}
        for a, b in sorted(current_edges | old_edges):
            self._refresh_direction(topo, quadrics, a, b)
            self._refresh_direction(topo, quadrics, b, a)

    def pop_valid(self, topo: Topology) -> HeapRecord | None:
        while self.heap:
            record = heapq.heappop(self.heap)
            _cost, source, target, version = record
            if version != self.edge_ver.get((source, target)):
                continue
            if not self._is_current_edge(topo, source, target):
                self._next_version(source, target)
                continue
            if self._locked is not None and self._locked[source]:
                self._next_version(source, target)
                continue
            return record
        return None


def collapse_affected_vertices(topo: Topology, source: int, target: int) -> set[int]:
    """Capture the one-ring that must be refreshed before applying a collapse."""

    affected = {source, target}
    affected.update(topo.v_neighbors.get(source, set()))
    affected.update(topo.v_neighbors.get(target, set()))
    return affected


def incident_edges(topo: Topology, vertices: Iterable[int]) -> set[tuple[int, int]]:
    """Capture current edges touching vertices without scanning the global edge map."""

    return {
        tuple(sorted((int(vertex), int(neighbor))))
        for vertex in vertices
        for neighbor in topo.v_neighbors.get(int(vertex), ())
    }


def compact_mesh(topo: Topology) -> tuple[np.ndarray, np.ndarray]:
    live_tris = topo.compact_tris()
    used_vertices = np.unique(live_tris.ravel())
    remap = np.full(len(topo.verts), -1, dtype=np.int32)
    remap[used_vertices] = np.arange(len(used_vertices), dtype=np.int32)
    return topo.verts[used_vertices].copy(), remap[live_tris]


def simplify(
    verts: np.ndarray,
    tris: np.ndarray,
    locked: np.ndarray | None,
    reference: ReferenceSurface | None,
    volume_state: VolumeState,
    options: SimplifyOptions,
) -> tuple[tuple[np.ndarray, np.ndarray], SimplifyReport]:
    topo = Topology(verts, tris)
    topo.validate_invariants()
    quadrics = compute_initial_quadrics(topo.verts, topo.tris)
    queue = DirectionalCandidateHeap.build(topo, quadrics, locked)
    report = SimplifyReport.initial(topo.alive_triangle_count, options)
    target_triangles = int(topo.alive_triangle_count * options.target_ratio)
    if options.optimization_mode == "TARGET_RATIO" and reference is None:
        raise ValueError("target-ratio mode requires a reference surface")
    initial_bbox_diagonal = (
        bbox_diagonal(topo.verts)
        if options.optimization_mode == "TARGET_RATIO"
        else 0.0
    )

    def should_continue() -> bool:
        return (
            options.optimization_mode == "VOLUME_LIMIT"
            or topo.alive_triangle_count > target_triangles
        )

    while should_continue():
        record = queue.pop_valid(topo)
        if record is None:
            break
        _cost, source, target, _version = record

        topology_reason = topo.link_condition_reason(source, target)
        if topology_reason is not None:
            report.reject(topology_reason)
            continue
        plan, topology_reason = topo.simulate(source, target)
        if plan is None:
            report.reject(topology_reason or "topology_postcondition")
            continue

        if options.optimization_mode == "TARGET_RATIO":
            reason = collapse_normal_flip_reason(topo.verts, topo.tris, plan)
            if reason is not None:
                report.reject(reason)
                continue
            reason = collapse_triangle_quality_reason(
                topo.verts,
                plan,
                options.min_triangle_angle_deg,
            )
            if reason is not None:
                report.reject(reason)
                continue

        delta_volume = collapse_volume_delta(topo.verts, topo.tris, plan)
        if options.optimization_mode == "VOLUME_LIMIT":
            volume_evaluation = volume_state.evaluate_minimum_retained_volume(
                delta_volume,
                options.minimum_retained_volume_ratio,
            )
        else:
            volume_evaluation = volume_state.evaluate(
                delta_volume,
                options.max_local_volume_drift,
                options.max_total_volume_drift,
            )
        if volume_evaluation.rejection_reason is not None:
            report.reject(volume_evaluation.rejection_reason)
            continue

        if options.optimization_mode == "TARGET_RATIO":
            assert reference is not None
            surface_evaluation = evaluate_collapse_surface(
                topo.verts,
                plan,
                reference,
                initial_bbox_diagonal,
                options.max_surface_distance_ratio,
                options.max_normal_deviation_deg,
            )
            if surface_evaluation.rejection_reason is not None:
                report.reject(surface_evaluation.rejection_reason)
                continue

        affected = collapse_affected_vertices(topo, source, target)
        previous_edges = incident_edges(topo, affected)
        topo.apply(plan)
        volume_state.accept(delta_volume)
        merge_vertex_quadrics(quadrics, source, target)
        affected.update(topo.v_neighbors[target])
        queue.refresh_one_ring(
            topo,
            quadrics,
            affected,
            previous_edges=previous_edges,
        )
        report.accept()

    if options.optimization_mode == "VOLUME_LIMIT":
        stop_reason = (
            "volume_limit_reached"
            if report.rejected_by_reason.get("minimum_retained_volume", 0) > 0
            else "quality_budget_exhausted"
        )
    else:
        stop_reason = (
            "target_reached"
            if topo.alive_triangle_count <= target_triangles
            else "quality_budget_exhausted"
        )
    report.finish(
        topo.alive_triangle_count,
        volume_state.total_drift,
        volume_state.retained_volume_ratio,
        stop_reason,
    )
    return compact_mesh(topo), report
