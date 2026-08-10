from __future__ import annotations

import heapq
from collections.abc import Iterable
from dataclasses import dataclass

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


HeapRecord = tuple[float, int, int, int, int, int]
HEAP_REBUILD_RATIO = 8.0
HEAP_REBUILD_MIN_RECORDS = 4096


@dataclass
class SimplifyStats:
    """Optional hot-path counters used by the performance harness."""

    heap_pushes: int = 0
    heap_pops: int = 0
    stale_heap_pops: int = 0
    heap_rebuilds: int = 0
    heap_rebuild_records: int = 0
    max_heap_size: int = 0
    refresh_calls: int = 0
    refresh_affected_vertices: int = 0
    refresh_degree_scans: int = 0
    accepted_valence_samples: int = 0
    source_valence_sum: int = 0
    target_valence_sum: int = 0
    max_source_valence: int = 0
    max_target_valence: int = 0

    def record_heap_push(self, heap_size: int) -> None:
        self.heap_pushes += 1
        self.max_heap_size = max(self.max_heap_size, int(heap_size))

    def record_heap_pop(self, *, stale: bool) -> None:
        self.heap_pops += 1
        if stale:
            self.stale_heap_pops += 1

    def record_heap_rebuild(self, record_count: int) -> None:
        self.heap_rebuilds += 1
        self.heap_rebuild_records += int(record_count)
        self.max_heap_size = max(self.max_heap_size, int(record_count))

    def record_refresh(self, affected_count: int, degree_scans: int) -> None:
        self.refresh_calls += 1
        self.refresh_affected_vertices += int(affected_count)
        self.refresh_degree_scans += int(degree_scans)

    def record_accepted_valence(self, source_valence: int, target_valence: int) -> None:
        source_valence = int(source_valence)
        target_valence = int(target_valence)
        self.accepted_valence_samples += 1
        self.source_valence_sum += source_valence
        self.target_valence_sum += target_valence
        self.max_source_valence = max(self.max_source_valence, source_valence)
        self.max_target_valence = max(self.max_target_valence, target_valence)

    def as_dict(self) -> dict[str, int | float]:
        samples = self.accepted_valence_samples
        refresh_calls = self.refresh_calls
        return {
            "heap_pushes": self.heap_pushes,
            "heap_pops": self.heap_pops,
            "stale_heap_pops": self.stale_heap_pops,
            "heap_rebuilds": self.heap_rebuilds,
            "heap_rebuild_records": self.heap_rebuild_records,
            "max_heap_size": self.max_heap_size,
            "refresh_calls": refresh_calls,
            "refresh_affected_vertices": self.refresh_affected_vertices,
            "refresh_degree_scans": self.refresh_degree_scans,
            "average_refresh_affected_vertices": (
                self.refresh_affected_vertices / refresh_calls if refresh_calls else 0.0
            ),
            "average_refresh_degree_scans": (
                self.refresh_degree_scans / refresh_calls if refresh_calls else 0.0
            ),
            "accepted_valence_samples": samples,
            "max_source_valence": self.max_source_valence,
            "max_target_valence": self.max_target_valence,
            "average_source_valence": self.source_valence_sum / samples if samples else 0.0,
            "average_target_valence": self.target_valence_sum / samples if samples else 0.0,
        }


def predicted_merged_degree(topo: Topology, source: int, target: int) -> int:
    """Return the exact degree of the surviving endpoint after a collapse."""

    source_neighbors = topo.v_neighbors[source]
    target_neighbors = topo.v_neighbors[target]
    smaller, larger = (
        (source_neighbors, target_neighbors)
        if len(source_neighbors) <= len(target_neighbors)
        else (target_neighbors, source_neighbors)
    )
    common_count = sum(neighbor in larger for neighbor in smaller)
    return len(source_neighbors) + len(target_neighbors) - common_count - 2


class DirectionalCandidateHeap:
    """Versioned min-heap for endpoint-preserving directed collapses."""

    def __init__(
        self,
        locked: np.ndarray | None = None,
        stats: SimplifyStats | None = None,
    ):
        self.heap: list[HeapRecord] = []
        self.edge_ver: dict[tuple[int, int], int] = {}
        self.rejected_ver: dict[tuple[int, int], int] = {}
        self._locked = None if locked is None else np.asarray(locked, dtype=bool).copy()
        self.stats = stats

    @classmethod
    def build(
        cls,
        topo: Topology,
        quadrics: np.ndarray,
        locked: np.ndarray | None = None,
        stats: SimplifyStats | None = None,
    ) -> DirectionalCandidateHeap:
        queue = cls(locked, stats)
        queue._validate_locked(topo)
        for a, b in sorted(topo.edge_tris):
            queue._refresh_edge(topo, quadrics, a, b)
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
        predicted_degree: int | None = None,
    ) -> None:
        version = self._next_version(source, target)
        self.rejected_ver.pop((source, target), None)
        if not self._is_current_edge(topo, source, target):
            return
        if self._locked is not None and self._locked[source]:
            return
        cost = directional_endpoint_cost(topo.verts, quadrics, source, target)
        if not np.isfinite(cost):
            raise ValueError("directional QEM cost must be finite")
        if predicted_degree is None:
            predicted_degree = predicted_merged_degree(topo, source, target)
        valence_excess = max(0, predicted_degree - 6)
        heapq.heappush(
            self.heap,
            (cost, valence_excess, predicted_degree, source, target, version),
        )
        if self.stats is not None:
            self.stats.record_heap_push(len(self.heap))

    def mark_rejected(self, record: HeapRecord) -> None:
        """Remember that a current direction was rejected at this version."""

        _cost, _excess, _degree, source, target, version = record
        if version != self.edge_ver.get((source, target)):
            raise ValueError("cannot reject a stale heap record")
        self.rejected_ver[(source, target)] = version

    def _refresh_edge(
        self,
        topo: Topology,
        quadrics: np.ndarray,
        a: int,
        b: int,
    ) -> None:
        predicted_degree = (
            predicted_merged_degree(topo, a, b)
            if self._is_current_edge(topo, a, b)
            else None
        )
        self._refresh_direction(topo, quadrics, a, b, predicted_degree)
        self._refresh_direction(topo, quadrics, b, a, predicted_degree)

    def refresh_one_ring(
        self,
        topo: Topology,
        quadrics: np.ndarray,
        affected_vertices: Iterable[int],
        previous_edges: Iterable[tuple[int, int]] = (),
        changed_edges: Iterable[tuple[int, int]] = (),
    ) -> None:
        """Invalidate and reinsert directions in an exact changed frontier."""

        self._validate_locked(topo)
        affected = {int(vertex) for vertex in affected_vertices}
        current_edges: set[tuple[int, int]] = set()
        degree_scans = 0
        for vertex in affected:
            neighbors = topo.v_neighbors.get(vertex, ())
            degree_scans += len(neighbors)
            current_edges.update(tuple(sorted((vertex, neighbor))) for neighbor in neighbors)
        old_edges = {tuple(sorted(map(int, edge))) for edge in previous_edges}
        explicit_edges = {tuple(sorted(map(int, edge))) for edge in changed_edges}
        self.refresh_edges(
            topo,
            quadrics,
            current_edges | old_edges | explicit_edges,
            affected_count=len(affected),
            degree_scans=degree_scans,
        )

    def refresh_edges(
        self,
        topo: Topology,
        quadrics: np.ndarray,
        edges: Iterable[tuple[int, int]],
        *,
        affected_count: int = 0,
        degree_scans: int = 0,
    ) -> None:
        """Refresh a precomputed edge frontier without another adjacency scan."""

        self._validate_locked(topo)
        frontier = {tuple(sorted(map(int, edge))) for edge in edges}
        if self.stats is not None:
            self.stats.record_refresh(affected_count, degree_scans)
        for a, b in sorted(frontier):
            self._refresh_edge(topo, quadrics, a, b)

    def current_records(self, topo: Topology) -> dict[tuple[int, int], HeapRecord]:
        """Snapshot the one current queued record for each live direction."""

        records: dict[tuple[int, int], HeapRecord] = {}
        for record in self.heap:
            _cost, _excess, _degree, source, target, version = record
            if version != self.edge_ver.get((source, target)):
                continue
            if not self._is_current_edge(topo, source, target):
                continue
            if self._locked is not None and self._locked[source]:
                continue
            direction = (source, target)
            if direction in records:
                raise AssertionError("multiple current heap records for one direction")
            records[direction] = record
        return records

    def rebuild(self, topo: Topology, quadrics: np.ndarray) -> None:
        """Compact the heap while preserving current rejected versions."""

        self._validate_locked(topo)
        compacted: list[HeapRecord] = []
        for a, b in sorted(topo.edge_tris):
            predicted_degree = predicted_merged_degree(topo, a, b)
            valence_excess = max(0, predicted_degree - 6)
            for source, target in ((a, b), (b, a)):
                version = self.edge_ver.get((source, target))
                if version is None:
                    version = self._next_version(source, target)
                if self.rejected_ver.get((source, target)) == version:
                    continue
                if self._locked is not None and self._locked[source]:
                    continue
                cost = directional_endpoint_cost(
                    topo.verts,
                    quadrics,
                    source,
                    target,
                )
                if not np.isfinite(cost):
                    raise ValueError("directional QEM cost must be finite")
                compacted.append(
                    (
                        cost,
                        valence_excess,
                        predicted_degree,
                        source,
                        target,
                        version,
                    )
                )
        heapq.heapify(compacted)
        self.heap = compacted
        if self.stats is not None:
            self.stats.record_heap_rebuild(len(compacted))

    def maybe_rebuild(
        self,
        topo: Topology,
        quadrics: np.ndarray,
        *,
        ratio_threshold: float = HEAP_REBUILD_RATIO,
        min_records: int = HEAP_REBUILD_MIN_RECORDS,
    ) -> bool:
        """Compact when lazy stale records dominate the live direction set."""

        live_direction_count = 2 * len(topo.edge_tris)
        if len(self.heap) < min_records:
            return False
        if len(self.heap) <= ratio_threshold * max(1, live_direction_count):
            return False
        self.rebuild(topo, quadrics)
        return True

    def pop_valid(self, topo: Topology) -> HeapRecord | None:
        while self.heap:
            record = heapq.heappop(self.heap)
            _cost, _valence_excess, _predicted_degree, source, target, version = record
            if version != self.edge_ver.get((source, target)):
                if self.stats is not None:
                    self.stats.record_heap_pop(stale=True)
                continue
            if not self._is_current_edge(topo, source, target):
                self._next_version(source, target)
                if self.stats is not None:
                    self.stats.record_heap_pop(stale=True)
                continue
            if self._locked is not None and self._locked[source]:
                self._next_version(source, target)
                if self.stats is not None:
                    self.stats.record_heap_pop(stale=True)
                continue
            if self.stats is not None:
                self.stats.record_heap_pop(stale=False)
            return record
        return None

    def restore_records(self, topo: Topology, records: Iterable[HeapRecord]) -> None:
        """Restore still-current records deferred by a global-state gate."""

        for record in records:
            _cost, _excess, _degree, source, target, version = record
            if version != self.edge_ver.get((source, target)):
                continue
            if not self._is_current_edge(topo, source, target):
                continue
            if self._locked is not None and self._locked[source]:
                continue
            heapq.heappush(self.heap, record)
            if self.stats is not None:
                self.stats.record_heap_push(len(self.heap))


def incident_edges(topo: Topology, vertices: Iterable[int]) -> set[tuple[int, int]]:
    """Capture current edges touching vertices without scanning the global edge map."""

    return {
        tuple(sorted((int(vertex), int(neighbor))))
        for vertex in vertices
        for neighbor in topo.v_neighbors.get(int(vertex), ())
    }


def incident_edge_frontier(
    topo: Topology,
    vertices: Iterable[int],
) -> tuple[set[tuple[int, int]], int]:
    """Capture incident edges and the exact adjacency entries scanned."""

    edges: set[tuple[int, int]] = set()
    degree_scans = 0
    for vertex in {int(vertex) for vertex in vertices}:
        neighbors = topo.v_neighbors.get(vertex, ())
        degree_scans += len(neighbors)
        edges.update(tuple(sorted((vertex, neighbor))) for neighbor in neighbors)
    return edges, degree_scans


def collapse_refresh_vertices(plan) -> set[int]:
    """Return vertices whose adjacency or accumulated quadric changed."""

    return set(plan.adjacency_changed_vertices) | set(plan.quadric_changed_vertices)


def _triangle_edges(tri: np.ndarray) -> tuple[tuple[int, int], ...]:
    a, b, c = map(int, tri)
    return tuple(tuple(sorted(edge)) for edge in ((a, b), (b, c), (c, a)))


@dataclass
class CollapseRegionTracker:
    """Track stable face-slot footprints for the two-stage volume policy."""

    all_collapsed_faces: set[int]
    priority_locked_faces: set[int]

    @classmethod
    def create(cls) -> CollapseRegionTracker:
        return cls(set(), set())

    @staticmethod
    def patch_faces(plan) -> frozenset[int]:
        return frozenset(map(int, (*plan.removed_faces, *plan.rewired_faces)))

    def touches_priority_lock(self, plan) -> bool:
        return not self.patch_faces(plan).isdisjoint(self.priority_locked_faces)

    def priority_ineligibility(self, topo: Topology, plan) -> str | None:
        patch = self.patch_faces(plan)
        if not patch.isdisjoint(self.all_collapsed_faces):
            return "region_lock"

        live_history = {
            face_index
            for face_index in self.all_collapsed_faces
            if 0 <= face_index < len(topo.t_alive) and bool(topo.t_alive[face_index])
        }
        if not live_history:
            return None
        for face_index in patch:
            if not topo.t_alive[face_index]:
                continue
            for edge in _triangle_edges(topo.tris[face_index]):
                adjacent_faces = topo.edge_tris.get(edge, set()) - patch
                if not adjacent_faces.isdisjoint(live_history):
                    return "region_adjacency"
        return None

    def record(self, plan, *, priority: bool) -> None:
        patch = self.patch_faces(plan)
        self.all_collapsed_faces.update(patch)
        if priority:
            self.priority_locked_faces.update(patch)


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
    stats: SimplifyStats | None = None,
) -> tuple[tuple[np.ndarray, np.ndarray], SimplifyReport]:
    topo = Topology(verts, tris)
    topo.validate_invariants()
    quadrics = compute_initial_quadrics(topo.verts, topo.tris)
    queue = DirectionalCandidateHeap.build(topo, quadrics, locked, stats)
    report = SimplifyReport.initial(topo.alive_triangle_count, options)
    target_triangles = int(topo.alive_triangle_count * options.target_ratio)
    surface_shape_enabled = (
        options.optimization_mode == "TARGET_RATIO" or options.preserve_surface_shape
    )
    if surface_shape_enabled and reference is None:
        raise ValueError("enabled surface-shape gates require a reference surface")
    initial_bbox_diagonal = (
        bbox_diagonal(topo.verts)
        if surface_shape_enabled
        else 0.0
    )

    region_tracker = CollapseRegionTracker.create()

    def simulate_record(active_queue, record):
        _cost, _valence_excess, _predicted_degree, source, target, _version = record
        topology_reason = topo.link_condition_reason(source, target)
        if topology_reason is not None:
            report.reject(topology_reason)
            active_queue.mark_rejected(record)
            return None
        plan, topology_reason = topo.simulate(source, target)
        if plan is None:
            report.reject(topology_reason or "topology_postcondition")
            active_queue.mark_rejected(record)
            return None
        return plan

    def evaluate_normal_and_quality(active_queue, record, plan) -> bool:
        reason = collapse_normal_flip_reason(topo.verts, topo.tris, plan)
        if reason is not None:
            report.reject(reason)
            active_queue.mark_rejected(record)
            return False
        reason = collapse_triangle_quality_reason(
            topo.verts,
            plan,
            options.min_triangle_angle_deg,
        )
        if reason is not None:
            report.reject(reason)
            active_queue.mark_rejected(record)
            return False
        return True

    def evaluate_surface(active_queue, record, plan):
        assert reference is not None
        evaluation = evaluate_collapse_surface(
            topo.verts,
            plan,
            reference,
            initial_bbox_diagonal,
            options.max_surface_distance_ratio,
            options.max_normal_deviation_deg,
        )
        if evaluation.rejection_reason is not None:
            report.reject(evaluation.rejection_reason)
            active_queue.mark_rejected(record)
            return None
        return evaluation

    def accept_plan(
        active_queue,
        record,
        plan,
        delta_volume,
        *,
        volume_phase=None,
        surface_evaluation=None,
    ) -> None:
        _cost, _valence_excess, _predicted_degree, source, target, _version = record
        affected = collapse_refresh_vertices(plan)
        previous_edges, degree_scans = incident_edge_frontier(topo, affected)
        if stats is not None:
            stats.record_accepted_valence(
                len(topo.v_neighbors[source]),
                len(topo.v_neighbors[target]),
            )
        if volume_phase is not None:
            region_tracker.record(plan, priority=volume_phase == "priority")
        topo.apply(plan)
        volume_state.accept(delta_volume)
        merge_vertex_quadrics(quadrics, source, target)
        active_queue.refresh_edges(
            topo,
            quadrics,
            previous_edges | set(plan.removed_edges) | set(plan.added_edges),
            affected_count=len(affected),
            degree_scans=degree_scans,
        )
        active_queue.maybe_rebuild(topo, quadrics)
        if surface_evaluation is not None:
            report.observe_surface(
                surface_evaluation.max_surface_distance / initial_bbox_diagonal,
                surface_evaluation.max_normal_deviation_deg,
            )
        report.accept(volume_phase)

    if options.optimization_mode == "VOLUME_LIMIT":
        # Phase A: exhaust all untouched, non-adjacent patches that satisfy the
        # mandatory per-region volume limit. These accepts intentionally bypass
        # the accumulated total-drift limit.
        while True:
            record = queue.pop_valid(topo)
            if record is None:
                break
            plan = simulate_record(queue, record)
            if plan is None:
                continue

            region_reason = region_tracker.priority_ineligibility(topo, plan)
            if region_reason == "region_lock":
                report.reject_region_lock()
                queue.mark_rejected(record)
                continue
            if region_reason == "region_adjacency":
                report.defer_adjacency()
                continue

            surface_evaluation = None
            if options.preserve_surface_shape:
                if not evaluate_normal_and_quality(queue, record, plan):
                    continue
                surface_evaluation = evaluate_surface(queue, record, plan)
                if surface_evaluation is None:
                    continue

            delta_volume = collapse_volume_delta(topo.verts, topo.tris, plan)
            local_evaluation = volume_state.evaluate_max_local_volume_drift(
                delta_volume,
                options.max_local_volume_drift,
            )
            if local_evaluation.rejection_reason is not None:
                report.defer_local_limit()
                continue

            accept_plan(
                queue,
                record,
                plan,
                delta_volume,
                volume_phase="priority",
                surface_evaluation=surface_evaluation,
            )
            if volume_state.evaluate_max_total_volume_drift(
                0.0,
                options.max_total_volume_drift,
            ).rejection_reason is not None:
                report.priority_exceeded_total_limit = True

        report.independent_region_pass_complete = True

        # Phase B starts from a fresh view of every live direction. Candidates
        # deferred by Phase A must not be lost through rejected-version state.
        queue = DirectionalCandidateHeap.build(topo, quadrics, locked, stats)
        total_deferred: list[HeapRecord] = []
        while True:
            record = queue.pop_valid(topo)
            if record is None:
                break
            plan = simulate_record(queue, record)
            if plan is None:
                continue
            if region_tracker.touches_priority_lock(plan):
                report.reject_region_lock()
                queue.mark_rejected(record)
                continue

            surface_evaluation = None
            if options.preserve_surface_shape:
                if not evaluate_normal_and_quality(queue, record, plan):
                    continue
                surface_evaluation = evaluate_surface(queue, record, plan)
                if surface_evaluation is None:
                    continue

            delta_volume = collapse_volume_delta(topo.verts, topo.tris, plan)
            total_evaluation = volume_state.evaluate_max_total_volume_drift(
                delta_volume,
                options.max_total_volume_drift,
            )
            if total_evaluation.rejection_reason is not None:
                report.reject(total_evaluation.rejection_reason)
                total_deferred.append(record)
                continue

            # Restore global-drift deferrals before refresh/rebuild. A rebuild
            # scans every live direction, so restoring afterwards could create
            # duplicate current records for the same direction.
            queue.restore_records(topo, total_deferred)
            total_deferred.clear()
            accept_plan(
                queue,
                record,
                plan,
                delta_volume,
                volume_phase="total",
                surface_evaluation=surface_evaluation,
            )

        shape_reasons = (
            "normal_flip",
            "triangle_quality",
            "surface_distance",
            "normal_deviation",
        )
        shape_rejections = sum(
            report.rejected_by_reason.get(reason, 0) for reason in shape_reasons
        )
        if total_deferred:
            stop_reason = "total_volume_limit_reached"
        elif report.region_lock_rejections > 0:
            stop_reason = "region_lock_exhausted"
        elif shape_rejections > 0:
            stop_reason = "shape_budget_exhausted"
        else:
            stop_reason = "quality_budget_exhausted"
    else:
        while topo.alive_triangle_count > target_triangles:
            record = queue.pop_valid(topo)
            if record is None:
                break
            plan = simulate_record(queue, record)
            if plan is None:
                continue
            if not evaluate_normal_and_quality(queue, record, plan):
                continue

            delta_volume = collapse_volume_delta(topo.verts, topo.tris, plan)
            volume_evaluation = volume_state.evaluate(
                delta_volume,
                options.max_local_volume_drift,
                options.max_total_volume_drift,
            )
            if volume_evaluation.rejection_reason is not None:
                report.reject(volume_evaluation.rejection_reason)
                queue.mark_rejected(record)
                continue

            surface_evaluation = evaluate_surface(queue, record, plan)
            if surface_evaluation is None:
                continue
            accept_plan(
                queue,
                record,
                plan,
                delta_volume,
                surface_evaluation=surface_evaluation,
            )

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
