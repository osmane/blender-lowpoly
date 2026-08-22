from __future__ import annotations

import heapq
import math
import time
from collections.abc import Callable, Generator, Iterable
from dataclasses import dataclass, field, replace

import numpy as np

from core.contracts import (
    OperationCancelled,
    SimplifyOutcome,
    SimplifyOptions,
    SimplifyProgress,
    SimplifyProvenance,
    SimplifyReport,
)
from core.gates import (
    boundary_chord_reason,
    boundary_point_chord_reason,
    collapse_normal_flip_reason,
    collapse_normal_flip_reason_from_rows,
    collapse_triangle_quality_reason,
    collapse_triangle_quality_reason_from_rows,
    evaluate_collapse_surface,
    evaluate_surface_patch,
    evaluate_vertex_removal_surface,
    minimum_triangle_angle_from_rows,
    triangle_normal_from_rows,
    vertex_removal_triangle_quality_reason,
)
from core.quadric import (
    compute_initial_quadrics,
    directional_endpoint_cost,
    merge_vertex_quadrics,
)
from core.reference import ReferenceSurface
from core.topology import (
    CollapseDelta,
    Topology,
    VertexRemovalPlan,
    VertexRemovalPlanDiagnostics,
)
from core.volume import (
    OpenVolumeState,
    THRESHOLD_TOLERANCE,
    VolumeState,
    bbox_diagonal,
    collapse_volume_delta,
    patch_area_from_rows,
    vertex_removal_volume_delta,
)


#: Phase 6, R3.  The fuse scan hoists the old patch out of the per-target loop
#: on the strength of one invariant: the union of the old and new index sets is
#: the star's own index set, for every target (section 2.5, measured
#: 7716/7716).  Setting this to True re-checks that invariant on every
#: candidate; it is off in shipping code because the check costs more than the
#: hoist saves, and on in ``tests/test_core_fuse_performance.py``.
CHECK_FUSE_HOIST_INVARIANT = False

HeapRecord = tuple[float, int, int, int, int, int]
HEAP_REBUILD_RATIO = 8.0
HEAP_REBUILD_MIN_RECORDS = 4096


def _fuse_patch_signed_volume(
    verts: np.ndarray,
    tris: np.ndarray,
    origin: np.ndarray,
) -> float:
    """Validated-mesh fast path for the E3a fuse scan.

    This is term-for-term the numpy arithmetic of ``signed_volume`` without
    its whole-mesh validation.  ``simplify`` has already validated the mesh,
    while repeating that O(N) finiteness scan for every one-ring target would
    make candidate generation quadratic.  Keeping this fuse-only helper here
    also preserves Phase 6 section 7's contract that ``core/volume.py`` does
    not change.
    """

    points = verts[tris] - origin
    first = points[:, 0]
    second = points[:, 1]
    third = points[:, 2]
    # Expanded ``np.cross`` avoids its axis-normalisation dispatch while
    # preserving the same component arithmetic and result bits.
    cross = np.empty((len(points), 3), dtype=np.float64)
    cross[:, 0] = second[:, 1] * third[:, 2] - second[:, 2] * third[:, 1]
    cross[:, 1] = second[:, 2] * third[:, 0] - second[:, 0] * third[:, 2]
    cross[:, 2] = second[:, 0] * third[:, 1] - second[:, 1] * third[:, 0]
    terms = np.einsum("ij,ij->i", first, cross)
    return float(math.fsum(map(float, terms)) / 6.0)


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
    candidate_plan_builds: int = 0
    triangulation_attempts: int = 0
    max_candidate_valence: int = 0
    # Phase 6, section 3.4.  The surface gate is the only place where the lazy
    # walk of section 3 can be proven to have done what it claims, and B4 says
    # the proof is a counter and never a wall clock.
    surface_gate_queries: int = 0
    surface_gate_first_rank_hits: int = 0
    fuse_targets_scanned: int = 0
    fuse_targets_surviving: int = 0
    accepted_vertex_valence_sum: int = 0
    max_accepted_vertex_valence: int = 0
    pass_seconds: list[float] = field(default_factory=list)
    prefix_scan_seconds: float = 0.0
    replay_seconds: float = 0.0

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

    def record_candidate_plan(self, valence: int, triangulation_attempts: int) -> None:
        self.candidate_plan_builds += 1
        self.triangulation_attempts += int(triangulation_attempts)
        self.max_candidate_valence = max(self.max_candidate_valence, int(valence))

    def record_fuse_scan(self, scanned: int, surviving: int) -> None:
        self.fuse_targets_scanned += int(scanned)
        self.fuse_targets_surviving += int(surviving)

    def record_surface_gate(self, queries: int, *, first_rank_hit: bool) -> None:
        self.surface_gate_queries += int(queries)
        if first_rank_hit:
            self.surface_gate_first_rank_hits += 1

    def record_accepted_vertex_valence(self, valence: int) -> None:
        valence = int(valence)
        self.accepted_valence_samples += 1
        self.accepted_vertex_valence_sum += valence
        self.max_accepted_vertex_valence = max(self.max_accepted_vertex_valence, valence)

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
            "candidate_plan_builds": self.candidate_plan_builds,
            "triangulation_attempts": self.triangulation_attempts,
            "max_candidate_valence": self.max_candidate_valence,
            "surface_gate_queries": self.surface_gate_queries,
            "surface_gate_first_rank_hits": self.surface_gate_first_rank_hits,
            "fuse_targets_scanned": self.fuse_targets_scanned,
            "fuse_targets_surviving": self.fuse_targets_surviving,
            "max_accepted_vertex_valence": self.max_accepted_vertex_valence,
            "average_accepted_vertex_valence": (
                self.accepted_vertex_valence_sum / samples if samples else 0.0
            ),
            "pass_seconds": list(self.pass_seconds),
            "prefix_scan_seconds": self.prefix_scan_seconds,
            "replay_seconds": self.replay_seconds,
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


def fuse_refresh_vertices(topo: Topology, delta: CollapseDelta) -> tuple[int, ...]:
    """The two-ring frontier a merge invalidates.

    ``iter_vertex_removal_plans`` closes its own frontier over the neighbours of
    every adjacency-changed vertex, and Phase 5 needs the same reach for the
    opposite reason: a *fuse* candidate reads the two-ring, because the link
    condition compares the shared neighbours of the source and each target.  A
    merge changes adjacency for the source, the target and the source's ring, so
    closing over their neighbours covers every candidate whose plan can differ.
    """

    changed = {int(vertex) for vertex in delta.adjacency_changed_vertices}
    changed.add(int(delta.source))
    changed.add(int(delta.target))
    refresh = set(changed)
    for vertex in changed:
        refresh.update(map(int, topo.v_neighbors.get(vertex, ())))
    return tuple(sorted(refresh))


@dataclass(frozen=True)
class FusePlan:
    """One evaluated half-edge merge, wearing the vertex-removal plan's surface.

    The pass loop, the journal and the recovery replay only ever read fields the
    two primitives share, so exposing ``signature`` / ``boundary_cycle`` /
    ``triangulation_key`` here is what lets handoff section 7's "journal, prefix
    recovery and the current-pass lock do not change" stay literally true.
    """

    delta: CollapseDelta
    candidate_refresh_vertices: tuple[int, ...]
    local_volume_delta: float = 0.0
    geometric_error: float = 0.0
    sampled_surface_distance_ratio: float = 0.0
    sampled_normal_deviation_deg: float = 0.0
    local_displacement_ratio: float = 0.0

    @property
    def vertex_id(self) -> int:
        return int(self.delta.source)

    @property
    def target(self) -> int:
        return int(self.delta.target)

    @property
    def removed_faces(self) -> tuple[int, ...]:
        return self.delta.removed_faces

    @property
    def adjacency_changed_vertices(self) -> tuple[int, ...]:
        return self.delta.adjacency_changed_vertices

    @property
    def boundary_cycle(self) -> tuple[int, ...]:
        # A merge has no cavity to bound, so the journal's cycle slot carries
        # the directed edge; replay compares it with the same equality test.
        return (int(self.delta.source), int(self.delta.target))

    @property
    def triangulation_key(self) -> tuple[tuple[int, int, int], ...]:
        return tuple(tuple(map(int, tri)) for tri in self.delta.rewired_tris)

    @property
    def signature(self) -> tuple:
        return (
            int(self.delta.source),
            int(self.delta.target),
            self.delta.removed_faces,
            self.delta.rewired_faces,
            self.triangulation_key,
        )


@dataclass(frozen=True)
class SelectedOperation:
    """The primitive a vertex actually contributes this pass."""

    plan: VertexRemovalPlan | FusePlan
    primitive: str
    tie_win: bool = False


def fuse_endpoint_reason(
    source: int,
    target: int,
    real_vertex_count: int | None,
) -> str | None:
    """Reject a temporary-fill collapse touching a virtual cap vertex."""

    if real_vertex_count is None:
        return None
    limit = int(real_vertex_count)
    return (
        "virtual_fuse_endpoint"
        if int(source) >= limit or int(target) >= limit
        else None
    )


def _select_competing_operation(
    removal_plan: VertexRemovalPlan,
    fuse_plan: FusePlan,
    *,
    volume_state: VolumeState | OpenVolumeState,
    total_budget_limit: float,
    open_mode: bool,
    volume_epsilon: float,
) -> SelectedOperation:
    """Choose one admissible primitive using the mode's comparable local key."""

    def fits(plan: VertexRemovalPlan | FusePlan) -> bool:
        return (
            volume_state.evaluate_max_total_volume_drift(
                plan.local_volume_delta,
                total_budget_limit,
            ).rejection_reason
            is None
        )

    removal_fits = fits(removal_plan)
    fuse_fits = fits(fuse_plan)
    if removal_fits != fuse_fits:
        winner = removal_plan if removal_fits else fuse_plan
        primitive = "removal" if removal_fits else "fuse"
        return SelectedOperation(winner, primitive)

    if open_mode:
        removal_bucket = round(
            removal_plan.local_displacement_ratio / THRESHOLD_TOLERANCE
        )
        fuse_bucket = round(
            fuse_plan.local_displacement_ratio / THRESHOLD_TOLERANCE
        )
        if removal_bucket == fuse_bucket:
            return SelectedOperation(fuse_plan, "fuse", True)
        if fuse_bucket < removal_bucket:
            return SelectedOperation(fuse_plan, "fuse")
        return SelectedOperation(removal_plan, "removal")

    removal_drift = abs(removal_plan.local_volume_delta)
    fuse_drift = abs(fuse_plan.local_volume_delta)
    if abs(removal_drift - fuse_drift) <= volume_epsilon:
        return SelectedOperation(fuse_plan, "fuse", True)
    if fuse_drift < removal_drift:
        return SelectedOperation(fuse_plan, "fuse")
    return SelectedOperation(removal_plan, "removal")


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


@dataclass(frozen=True)
class RecoveryJournalEntry:
    stable_vertex_id: int
    boundary_cycle: tuple[int, ...]
    triangulation_key: tuple[tuple[int, int, int], ...]
    plan_signature: tuple
    local_volume_delta: float
    cumulative_volume_delta: float
    current_pass_id: int
    sampled_surface_distance_ratio: float
    sampled_normal_deviation_deg: float
    local_displacement_ratio: float = 0.0
    # Phase 5.  Which primitive produced the entry, whether the section 4.3 tie
    # rule decided it, and the highest valence its patch left behind.  Counting
    # these at commit time -- not at decision time -- is what keeps them exact
    # across a rollback and its replay.
    primitive: str = "removal"
    tie_win: bool = False
    max_patch_valence: int = 0


class _CompensatedAccumulator:
    def __init__(self) -> None:
        self.total = 0.0
        self.correction = 0.0

    def add(self, value: float) -> float:
        value = float(value)
        combined = self.total + value
        if abs(self.total) >= abs(value):
            self.correction += (self.total - combined) + value
        else:
            self.correction += (value - combined) + self.total
        self.total = combined
        return self.total + self.correction


def compensated_prefix_sums(values: Iterable[float]) -> list[float]:
    accumulator = _CompensatedAccumulator()
    return [accumulator.add(value) for value in values]


def recovery_guard_ratio(
    checkpoint_volume: float,
    failed_full_volume: float,
    deltas: Iterable[float],
    original_volume: float,
    denominator: float | None = None,
) -> float:
    values = tuple(map(float, deltas))
    incremental_failed = float(checkpoint_volume) + math.fsum(values)
    mismatch = abs(float(failed_full_volume) - incremental_failed)
    guard_abs = max(
        mismatch,
        32.0
        * np.finfo(np.float64).eps
        * (abs(float(checkpoint_volume)) + math.fsum(abs(value) for value in values)),
    )
    # The closed budget normalises by |V0|, the open one by A0 * D; both arrive
    # as the state's denominator, so passing it explicitly leaves the closed
    # result unchanged.
    scale = abs(float(original_volume)) if denominator is None else float(denominator)
    return guard_abs / scale


def select_longest_valid_prefix(
    checkpoint_volume: float,
    deltas: Iterable[float],
    original_volume: float,
    max_total_volume_drift: float,
    guard_ratio: float,
    denominator: float | None = None,
) -> tuple[int, float | None]:
    original = float(original_volume)
    denominator = abs(original) if denominator is None else float(denominator)
    safe_limit = float(max_total_volume_drift) - float(guard_ratio)
    if denominator == 0.0 or safe_limit < 0.0:
        return 0, None
    selected = 0
    selected_error = None
    for index, cumulative in enumerate(compensated_prefix_sums(deltas), start=1):
        error = abs(float(checkpoint_volume) + cumulative - original) / denominator
        if error <= safe_limit:
            selected = index
            selected_error = error
    return selected, selected_error


def compact_mesh(topo: Topology) -> tuple[np.ndarray, np.ndarray]:
    outcome = compact_mesh_with_provenance(topo)
    return outcome[0], outcome[1]


def compact_mesh_with_provenance(
    topo: Topology,
) -> tuple[np.ndarray, np.ndarray, SimplifyProvenance]:
    live_tris = topo.compact_tris()
    live_face_slots = np.flatnonzero(topo.t_alive).astype(np.int64, copy=False)
    used_vertices = np.unique(live_tris.ravel())
    remap = np.full(len(topo.verts), -1, dtype=np.int32)
    remap[used_vertices] = np.arange(len(used_vertices), dtype=np.int32)
    result_verts = topo.verts[used_vertices].copy()
    result_tris = remap[live_tris]
    arrays = (
        used_vertices.astype(np.int64, copy=False),
        live_face_slots,
        topo.creation_pass_id[live_face_slots].astype(np.int64, copy=True),
    )
    readonly = []
    for array in arrays:
        value = np.ascontiguousarray(array)
        value.setflags(write=False)
        readonly.append(value)
    provenance = SimplifyProvenance(*readonly)
    return result_verts, result_tris, provenance


def _legacy_edge_collapse_simplify(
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


def select_fuse_candidate(
    topo: Topology,
    vertex_id: int,
    *,
    options: SimplifyOptions,
    volume_state: VolumeState | OpenVolumeState,
    quadrics: np.ndarray,
    volume_epsilon: float,
    surface_shape_enabled: bool,
    reference: ReferenceSurface | None,
    initial_bbox_diagonal: float,
    stats: SimplifyStats | None = None,
    fuse_endpoint_limit: int | None = None,
) -> tuple[FusePlan | None, str | None]:
    """Best half-edge merge out of ``vertex_id`` (Phase 5 handoff section 4.2).

    Every one-ring target is gated; the closed winner is the smallest
    ``(bucket(|dV|), QEM directional cost, target)`` and the Open winner uses
    ``bucket(local_displacement_ratio)`` in that same first slot.  Stopping at
    the first
    zero-volume target is forbidden: along a crease several targets are
    bit-for-bit zero, so that rule would make the result depend on adjacency
    iteration order rather than on geometry -- and it measured worse besides
    (sphere: 72.2% of triangles left at 0.00833 deviation, against 67.5% at
    0.00523).  Bucketing by ``volume_epsilon`` turns those exact ties into one
    deterministic tie, which the QEM cost then breaks.

    Phase 6 section 3 splits the scan in two.  Gates 1-5 are cheap and run in
    target order; the surface gate is the expensive one -- with it on, 68-85%
    of a run is reference queries (section 2.1) -- so it runs in *key* order
    and stops at the first target that passes.  That is the same element:
    "smallest key among the targets passing every gate" and "first target
    passing the surface gate while walking in key order" describe one member of
    one set, and the key cannot tie because ``target`` is its last component.
    Measured over 1286 vertices: the same winner every time, 75-83% fewer
    queries, and where a winner exists it is the top-ranked target 100% of the
    time (section 2.4).
    """

    open_mode = bool(getattr(volume_state, "is_open_mesh", False))
    if fuse_endpoint_limit is not None:
        fuse_endpoint_limit = int(fuse_endpoint_limit)
        if not 0 < fuse_endpoint_limit <= len(topo.verts):
            raise ValueError("fuse_endpoint_limit must be within the vertex array")
        endpoint_reason = fuse_endpoint_reason(
            vertex_id,
            vertex_id,
            fuse_endpoint_limit,
        )
        if endpoint_reason is not None:
            return None, endpoint_reason
    targets = sorted(topo.v_neighbors.get(vertex_id, ()))
    surviving: list[
        tuple[tuple[int, float, int], np.ndarray, float, float]
    ] = []
    # Section 3.3, binding: rejection reasons are collected per target so the
    # recorded one can follow target order even though the surface gate walks
    # in key order.
    reasons: dict[int, str] = {}

    # Section 2.5, the E3a premise: a merge replaces the source with a target
    # the star already contains, so the new patch's index set is a subset of
    # the old one's -- for every target.  ``patch_volume_delta`` would rederive
    # the same origin, the same old patch and the same old normals once per
    # target; here they are computed once per vertex, from the same inputs, so
    # every value stays bit-identical (B2) while the valence-squared work
    # disappears.
    rows = topo.vert_rows
    star_faces = tuple(sorted(topo.v_tris.get(vertex_id, ())))
    if not targets or not star_faces:
        # A vertex with no star has no merge and no reason to report one; the
        # single-pass scan reached the same answer by falling out of an empty
        # loop.
        if stats is not None:
            stats.record_candidate_plan(len(targets), 0)
            stats.record_fuse_scan(len(targets), 0)
            stats.record_surface_gate(0, first_rank_hit=False)
        return None, "fuse_targets_exhausted"
    source_boundary = open_mode and topo._is_boundary_vertex(vertex_id)
    if source_boundary and options.boundary_mode != "SIMPLIFY":
        if stats is not None:
            stats.record_candidate_plan(len(targets), 0)
            stats.record_fuse_scan(len(targets), 0)
            stats.record_surface_gate(0, first_rank_hit=False)
        return None, "boundary_target"
    boundary_neighbors = (
        tuple(
            sorted(
                neighbor
                for neighbor in topo.v_neighbors[vertex_id]
                if len(topo.edge_tris[tuple(sorted((vertex_id, neighbor)))]) == 1
            )
        )
        if source_boundary
        else ()
    )
    star_tris = topo.tris[list(star_faces)]
    origin = topo.verts[np.unique(star_tris.ravel())].mean(axis=0, dtype=np.float64)
    old_patch_volume = _fuse_patch_signed_volume(topo.verts, star_tris, origin)
    open_patch_area = (
        patch_area_from_rows(
            topo.vert_rows,
            tuple(tuple(map(int, tri)) for tri in star_tris),
        )
        if open_mode
        else 0.0
    )
    old_normals = {
        face: triangle_normal_from_rows(rows, tuple(map(int, topo.tris[face])))
        for face in star_faces
    }

    for target in targets:
        endpoint_reason = fuse_endpoint_reason(
            vertex_id,
            target,
            fuse_endpoint_limit,
        )
        if endpoint_reason is not None:
            reasons[target] = endpoint_reason
            continue
        # Gates 1 and 2: link condition, then the rewired patch itself.  The
        # scan never needs the edge and adjacency bookkeeping ``simulate``
        # derives on top of that, so it takes the row twin (section 4.3).
        candidate, reason = topo.simulate_rows(vertex_id, target)
        if candidate is None:
            reasons[target] = reason or "fuse_targets_exhausted"
            continue
        if source_boundary:
            if len(boundary_neighbors) != 2 or target not in boundary_neighbors:
                reasons[target] = "boundary_target"
                continue
            chord_reason, _chord_ratio = boundary_point_chord_reason(
                rows,
                vertex_id,
                boundary_neighbors[0],
                boundary_neighbors[1],
                initial_bbox_diagonal,
                options.max_boundary_distance_ratio,
            )
            if chord_reason is not None:
                reasons[target] = chord_reason
                continue
        new_tris = candidate.rewired_tris
        if CHECK_FUSE_HOIST_INVARIANT:
            assert {index for tri in new_tris for index in tri} <= {
                int(index) for index in star_tris.ravel()
            }, (vertex_id, target)
        reason = collapse_normal_flip_reason_from_rows(
            rows,
            [old_normals[face] for face in candidate.rewired_faces],
            new_tris,
        )
        if reason is not None:
            reasons[target] = reason
            continue
        reason = collapse_triangle_quality_reason_from_rows(
            rows,
            new_tris,
            options.min_triangle_angle_deg,
        )
        if reason is not None:
            reasons[target] = reason
            continue
        # E3a, not E3b: the new half of the volume stays in numpy.  Moving it
        # to a row kernel measured 12.4x against 5.3x on the scan, but the last
        # ulp of dV drifts on curved input, and section 5 rules that out.
        new_patch = np.asarray(new_tris, dtype=np.int32).reshape((-1, 3))
        delta_volume = (
            _fuse_patch_signed_volume(topo.verts, new_patch, origin)
            - old_patch_volume
        )
        if open_mode:
            local_evaluation = volume_state.evaluate_local_displacement(
                delta_volume,
                open_patch_area,
                options.max_open_local_displacement_ratio,
            )
            local_displacement_ratio = local_evaluation.displacement_ratio
            primary_bucket = round(
                local_displacement_ratio / THRESHOLD_TOLERANCE
            )
        else:
            local_evaluation = volume_state.evaluate_max_local_volume_drift(
                delta_volume,
                options.max_local_volume_drift,
            )
            local_displacement_ratio = 0.0
            primary_bucket = round(abs(delta_volume) / volume_epsilon)
        if local_evaluation.rejection_reason is not None:
            reasons[target] = local_evaluation.rejection_reason
            continue
        surviving.append(
            (
                (
                    primary_bucket,
                    directional_endpoint_cost(topo.verts, quadrics, vertex_id, target),
                    int(target),
                ),
                new_patch,
                delta_volume,
                local_displacement_ratio,
            )
        )
    surviving.sort(key=lambda candidate: candidate[0])

    winner: tuple[int, float, float, float, float] | None = None
    surface_gate_queries = 0
    first_rank_hit = False
    for rank, (
        key,
        new_patch,
        delta_volume,
        local_displacement_ratio,
    ) in enumerate(surviving):
        if not surface_shape_enabled:
            # Volume-only traversal has no hard shape gate and no geometric
            # priority key, so the smallest key wins outright and the immutable
            # reference is never queried.
            winner = (key[2], delta_volume, 0.0, 0.0, local_displacement_ratio)
            break
        assert reference is not None
        # Section 5 of the Phase 5 handoff, binding: go through the patch
        # evaluator, not straight to reference.nearest().  On a crease the
        # nearest face is a tie between two planes 90 degrees apart, and only
        # evaluate_surface_patch knows to resolve that tie toward the candidate
        # normal when the reference offers the query.  It is the same patch
        # ``evaluate_collapse_surface`` would forward.
        surface_gate_queries += 1
        surface_evaluation = evaluate_surface_patch(
            topo.verts,
            new_patch,
            reference,
            initial_bbox_diagonal,
            options.max_surface_distance_ratio,
            options.max_normal_deviation_deg,
        )
        if surface_evaluation.rejection_reason is not None:
            reasons[key[2]] = surface_evaluation.rejection_reason
            continue
        winner = (
            key[2],
            delta_volume,
            surface_evaluation.max_surface_distance / initial_bbox_diagonal,
            surface_evaluation.max_normal_deviation_deg,
            local_displacement_ratio,
        )
        first_rank_hit = rank == 0
        break

    if stats is not None:
        # A merge runs no cavity enumeration, so it reports zero triangulation
        # attempts.
        stats.record_candidate_plan(len(topo.v_neighbors.get(vertex_id, ())), 0)
        stats.record_fuse_scan(len(targets), len(surviving))
        stats.record_surface_gate(surface_gate_queries, first_rank_hit=first_rank_hit)

    if winner is None:
        # Nothing passed, so every target failed and every reason is in hand --
        # including the surface-gate ones, because a walk that finds no winner
        # is a walk that queried every survivor.  Section 3.3 then picks the
        # same one the single-pass scan used to leave in ``last_reason``: the
        # failure of the largest target id.
        return None, (reasons[max(reasons)] if reasons else "fuse_targets_exhausted")

    (
        target,
        delta_volume,
        distance_ratio,
        sampled_normal_deviation,
        local_displacement_ratio,
    ) = winner
    # Section 4.3: the accept path always goes through ``simulate``, so
    # ``apply`` and ``CollapseDelta`` keep exactly one producer.  That is one
    # full simulation per candidate vertex instead of one per target.
    delta, reason = topo.simulate(vertex_id, target)
    if delta is None:  # pragma: no cover - simulate_rows already admitted it
        raise AssertionError(
            f"simulate rejected the merge simulate_rows accepted: {reason}"
        )
    return (
        FusePlan(
            delta=delta,
            candidate_refresh_vertices=fuse_refresh_vertices(topo, delta),
            local_volume_delta=delta_volume,
            geometric_error=distance_ratio,
            sampled_surface_distance_ratio=distance_ratio,
            sampled_normal_deviation_deg=sampled_normal_deviation,
            local_displacement_ratio=local_displacement_ratio,
        ),
        None,
    )


def simplify_outcome_steps(
    verts: np.ndarray,
    tris: np.ndarray,
    locked: np.ndarray | None,
    reference: ReferenceSurface | None,
    volume_state: VolumeState | OpenVolumeState,
    options: SimplifyOptions,
    stats: SimplifyStats | None = None,
    fuse_endpoint_limit: int | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> Generator[
    SimplifyProgress,
    None,
    SimplifyOutcome,
]:
    """Yield deterministic checkpoints from the pass-based simplifier.

    The open-mesh branch (Phase 4, Mode A) is selected by the volume state, not
    by a flag: an ``OpenVolumeState`` swaps the volume-drift normalisation for
    the displacement budget of handoff section 4.1 and relaxes the topology
    invariants to accept boundary edges.  Everything else -- traversal order,
    pass structure, journal, recovery -- is shared, so the closed path stays
    byte-identical.
    """

    def make_checkpoint(
        stage: str,
        *,
        pass_index: int,
        candidate_index: int,
        candidate_count: int,
        initial_triangles: int,
        current_triangles: int,
        target_triangles: int | None,
        accepted_operations: int,
    ) -> SimplifyProgress:
        if is_cancelled is not None and is_cancelled():
            raise OperationCancelled("cancelled_during_compute")
        return SimplifyProgress(
            stage=stage,
            pass_index=pass_index,
            candidate_index=candidate_index,
            candidate_count=candidate_count,
            initial_triangles=initial_triangles,
            current_triangles=current_triangles,
            target_triangles=target_triangles,
            accepted_operations=accepted_operations,
        )

    open_mode = bool(getattr(volume_state, "is_open_mesh", False))
    if open_mode != bool(options.open_mesh_enabled):
        raise ValueError("open_mesh_enabled must match the supplied volume state")
    boundary_removal = open_mode and options.boundary_mode == "SIMPLIFY"
    goal = options.open_goal if open_mode else options.optimization_mode
    target_goal = goal == "TARGET_RATIO"
    total_budget_limit = (
        options.max_open_total_volume_ratio
        if open_mode
        else options.max_total_volume_drift
    )
    budget_stop_reason = (
        "displacement_budget_exhausted" if open_mode else "total_volume_limit_reached"
    )

    topo = Topology(verts, tris, allow_boundary=open_mode)
    topo.validate_invariants()
    if fuse_endpoint_limit is not None:
        fuse_endpoint_limit = int(fuse_endpoint_limit)
        if not 0 < fuse_endpoint_limit <= len(topo.verts):
            raise ValueError("fuse_endpoint_limit must be within the vertex array")
    report = SimplifyReport.initial(topo.alive_triangle_count, options)
    effective_primitive = options.simplify_primitive
    report.simplify_primitive = effective_primitive
    fuse_enabled = effective_primitive in ("FUSE", "BOTH")
    removal_enabled = effective_primitive in ("REMOVAL", "BOTH")
    # Section 5: the rejection dictionary splits by primitive as soon as more
    # than one can run.  REMOVAL keeps bare keys, which is half of R1.
    prefixed_reasons = effective_primitive != "REMOVAL"
    initial_triangle_count = topo.alive_triangle_count
    initial_live_vertex_count = int(topo.v_alive.sum())
    target_triangles = int(initial_triangle_count * options.target_ratio)
    initial_bbox_diagonal = bbox_diagonal(topo.verts)
    surface_shape_enabled = target_goal or options.preserve_surface_shape
    if surface_shape_enabled and reference is None:
        raise ValueError("surface-shape evaluation requires an original reference surface")
    if fuse_enabled and not surface_shape_enabled:
        # Section 2.5, measured: with the gate off a cube loses 3 of its 8
        # corners without ever touching the volume budget, because cutting a
        # corner is cheap in volume and expensive in shape.
        report.warnings.append(
            "fuse_without_surface_gate: the surface gate is off, so a merge can "
            "cut sharp corners while staying inside the volume budget."
        )
    locked_array = None if locked is None else np.asarray(locked, dtype=bool).copy()
    if locked_array is not None and locked_array.shape != (len(topo.verts),):
        raise ValueError("locked must have shape (N,)")
    boundary_mask = (
        topo.boundary_vertex_mask()
        if open_mode
        else np.zeros(len(topo.verts), dtype=bool)
    )
    if open_mode:
        report.boundary_vertex_count = int(boundary_mask.sum())
        if not boundary_removal:
            # PRESERVE: freezing the boundary keeps every dV anchored to an
            # unchanged one-ring, which is what keeps the pass-end full-mesh
            # reconciliation of section 4.4 valid.
            report.boundary_locked_count = report.boundary_vertex_count
            locked_array = (
                boundary_mask.copy()
                if locked_array is None
                else (locked_array | boundary_mask)
            )
    initial_full_volume = volume_state.full_mesh_volume(topo.verts, topo.compact_tris())
    if not np.isclose(
        initial_full_volume,
        volume_state.initial_closed_volume,
        rtol=1e-12,
        atol=volume_state.volume_epsilon,
    ):
        raise ValueError("volume_state does not describe the input mesh")
    volume_state.resync(initial_full_volume)
    current_pass_id = 0
    stop_reason = "no_progress"

    # Cross-pass memoization: a candidate's plan and stable rejection depend only
    # on its local one-ring and immutable references, so results stay valid until
    # a committed removal touches the candidate's exact refresh frontier.
    plan_cache: dict[int, tuple[VertexRemovalPlan | None, str | None]] = {}
    fuse_cache: dict[int, tuple[FusePlan | None, str | None]] = {}
    # Only the fuse tie-break reads quadrics, so REMOVAL never pays for them.
    # They are snapshotted with the topology: a replay that re-derived its
    # selection from a drifted quadric would report plan_mismatch instead.
    quadrics = (
        compute_initial_quadrics(topo.verts, topo.tris, topo.t_alive)
        if fuse_enabled
        else None
    )
    volume_epsilon = float(volume_state.volume_epsilon)
    if fuse_enabled and not volume_epsilon > 0.0:
        raise ValueError("the fuse primitive requires a positive volume epsilon")

    progress_target = target_triangles if target_goal else None
    progress_accepted_high_watermark = 0

    def progress(
        stage: str,
        candidate_index: int = 0,
        candidate_count: int = initial_live_vertex_count,
        accepted_operations: int | None = None,
    ) -> SimplifyProgress:
        nonlocal progress_accepted_high_watermark
        progress_accepted_high_watermark = max(
            progress_accepted_high_watermark,
            report.committed_removals,
            0 if accepted_operations is None else int(accepted_operations),
        )
        return make_checkpoint(
            stage,
            pass_index=current_pass_id,
            candidate_index=candidate_index,
            candidate_count=candidate_count,
            initial_triangles=initial_triangle_count,
            current_triangles=topo.alive_triangle_count,
            target_triangles=progress_target,
            accepted_operations=progress_accepted_high_watermark,
        )

    yield progress("prepare", candidate_count=initial_live_vertex_count)

    def invalidate_candidates(plan: VertexRemovalPlan | FusePlan) -> None:
        for vertex in plan.candidate_refresh_vertices:
            plan_cache.pop(vertex, None)
            fuse_cache.pop(vertex, None)

    def record_rejection(reason: str | None, primitive: str | None = None) -> None:
        if reason is None:
            return
        report.reject(
            f"{primitive}:{reason}"
            if primitive is not None and prefixed_reasons
            else reason
        )
        if reason == "local_volume_drift":
            report.local_volume_rejections += 1
        elif reason == "current_pass_patch":
            report.current_pass_patch_skips += 1

    def vertex_precheck(vertex_id: int) -> str | None:
        """Primitive-independent reasons a vertex cannot be touched right now."""

        if not topo.v_alive[vertex_id]:
            return "topology_invalid_vertex"
        if any(
            topo.creation_pass_id[face_index] == current_pass_id
            for face_index in topo.v_tris.get(vertex_id, ())
        ):
            return "current_pass_patch"
        return None

    def build_candidate(
        vertex_id: int,
        record_rejections: bool,
    ) -> tuple[VertexRemovalPlan | None, str | None]:
        cached = plan_cache.get(vertex_id)
        if cached is not None:
            cached_plan, cached_reason = cached
            if cached_plan is None and record_rejections:
                record_rejection(cached_reason, "removal")
            return cached_plan, cached_reason

        diagnostics = VertexRemovalPlanDiagnostics()
        plans = topo.iter_vertex_removal_plans(
            vertex_id,
            max_valence=options.max_cavity_valence,
            max_triangulations=options.max_triangulation_attempts,
            diagnostics=diagnostics,
            allow_boundary_removal=boundary_removal,
        )
        last_reason: str | None = None
        # The old patch is attempt-invariant, so its area is computed once.
        patch_area: float | None = None
        for raw_plan in plans:
            quality_reason = vertex_removal_triangle_quality_reason(
                topo.verts,
                raw_plan,
                options.min_triangle_angle_deg,
                topo.vert_rows,
            )
            if quality_reason is not None:
                last_reason = quality_reason
                continue
            if boundary_removal:
                chord_reason, _chord_ratio = boundary_chord_reason(
                    topo.vert_rows,
                    raw_plan,
                    initial_bbox_diagonal,
                    options.max_boundary_distance_ratio,
                )
                if chord_reason is not None:
                    last_reason = chord_reason
                    continue
            delta_volume = vertex_removal_volume_delta(
                topo.verts,
                raw_plan,
                topo.vert_rows,
            )
            local_displacement_ratio = 0.0
            if open_mode:
                if patch_area is None:
                    patch_area = patch_area_from_rows(
                        topo.vert_rows,
                        tuple(tuple(map(int, tri)) for tri in raw_plan.old_tris),
                    )
                local_evaluation = volume_state.evaluate_local_displacement(
                    delta_volume,
                    patch_area,
                    options.max_open_local_displacement_ratio,
                )
                local_displacement_ratio = local_evaluation.displacement_ratio
            else:
                local_evaluation = volume_state.evaluate_max_local_volume_drift(
                    delta_volume,
                    options.max_local_volume_drift,
                )
            if local_evaluation.rejection_reason is not None:
                last_reason = local_evaluation.rejection_reason
                continue

            if surface_shape_enabled:
                assert reference is not None
                if options.max_surface_distance_ratio == 0.0:
                    last_reason = "surface_distance"
                    continue
                surface_evaluation = evaluate_vertex_removal_surface(
                    topo.verts,
                    raw_plan,
                    reference,
                    initial_bbox_diagonal,
                    options.max_surface_distance_ratio,
                    options.max_normal_deviation_deg,
                )
                if surface_evaluation.rejection_reason is not None:
                    last_reason = surface_evaluation.rejection_reason
                    continue
                distance_ratio = (
                    surface_evaluation.max_surface_distance / initial_bbox_diagonal
                )
                sampled_normal_deviation = surface_evaluation.max_normal_deviation_deg
            else:
                # Volume-only traversal has no geometric priority key or hard
                # shape gate, so querying the immutable reference would not
                # affect acceptance or ordering.
                distance_ratio = 0.0
                sampled_normal_deviation = 0.0
            triangle_quality = 60.0 - minimum_triangle_angle_from_rows(
                topo.vert_rows,
                raw_plan.triangulation_key,
            )
            plan = replace(
                raw_plan,
                local_volume_delta=delta_volume,
                geometric_error=distance_ratio,
                triangle_quality=triangle_quality,
                sampled_surface_distance_ratio=distance_ratio,
                sampled_normal_deviation_deg=sampled_normal_deviation,
                local_displacement_ratio=local_displacement_ratio,
            )
            if stats is not None:
                stats.record_candidate_plan(
                    len(topo.v_neighbors.get(vertex_id, ())),
                    diagnostics.attempts,
                )
            plan_cache[vertex_id] = (plan, None)
            return plan, None

        rejection_reason = (
            last_reason
            or diagnostics.rejection_reason
            or "triangulation_exhausted"
        )
        if stats is not None:
            stats.record_candidate_plan(
                len(topo.v_neighbors.get(vertex_id, ())),
                diagnostics.attempts,
            )
        plan_cache[vertex_id] = (None, rejection_reason)
        if record_rejections:
            record_rejection(rejection_reason, "removal")
        return None, rejection_reason

    def build_fuse_candidate(
        vertex_id: int,
        record_rejections: bool,
    ) -> tuple[FusePlan | None, str | None]:
        """Cache and reason-bookkeeping wrapper around ``select_fuse_candidate``."""

        cached = fuse_cache.get(vertex_id)
        if cached is not None:
            cached_plan, cached_reason = cached
            if cached_plan is None and record_rejections:
                record_rejection(cached_reason, "fuse")
            return cached_plan, cached_reason

        assert quadrics is not None
        plan, rejection_reason = select_fuse_candidate(
            topo,
            vertex_id,
            options=options,
            volume_state=volume_state,
            quadrics=quadrics,
            volume_epsilon=volume_epsilon,
            surface_shape_enabled=surface_shape_enabled,
            reference=reference,
            initial_bbox_diagonal=initial_bbox_diagonal,
            stats=stats,
            fuse_endpoint_limit=fuse_endpoint_limit,
        )
        fuse_cache[vertex_id] = (plan, rejection_reason)
        if plan is None and record_rejections:
            record_rejection(rejection_reason, "fuse")
        return plan, rejection_reason

    def build_operation(
        vertex_id: int,
        record_rejections: bool,
    ) -> tuple[SelectedOperation | None, str | None]:
        """Run handoff section 4.3 per-vertex competition between primitives."""

        reason = vertex_precheck(vertex_id)
        if reason is not None:
            if record_rejections:
                record_rejection(reason)
            return None, reason

        removal_plan: VertexRemovalPlan | None = None
        fuse_plan: FusePlan | None = None
        removal_reason: str | None = None
        fuse_reason: str | None = None
        if removal_enabled:
            removal_plan, removal_reason = build_candidate(vertex_id, record_rejections)
        if fuse_enabled:
            fuse_plan, fuse_reason = build_fuse_candidate(vertex_id, record_rejections)

        if removal_plan is None and fuse_plan is None:
            return None, removal_reason or fuse_reason
        if fuse_plan is None:
            return SelectedOperation(removal_plan, "removal"), None
        if removal_plan is None:
            return SelectedOperation(fuse_plan, "fuse"), None

        # Total admissibility remains part of the gate set.  Closed compares
        # raw local dV exactly as before; Open compares the dimensionless local
        # displacement buckets shared by the two primitives.
        return (
            _select_competing_operation(
                removal_plan,
                fuse_plan,
                volume_state=volume_state,
                total_budget_limit=total_budget_limit,
                open_mode=open_mode,
                volume_epsilon=volume_epsilon,
            ),
            None,
        )

    def apply_operation(selection: SelectedOperation, pass_id: int) -> int:
        """Commit one operation and return the highest valence it left behind."""

        plan = selection.plan
        if selection.primitive == "removal":
            topo.apply_vertex_removal(plan, pass_id)
        else:
            delta = plan.delta
            endpoint_reason = fuse_endpoint_reason(
                delta.source,
                delta.target,
                fuse_endpoint_limit,
            )
            if endpoint_reason is not None:  # pragma: no cover - planner invariant
                raise AssertionError(endpoint_reason)
            topo.apply(delta)
            # Section 7: a merge takes the same creation stamp as a removal, so
            # the current-pass patch lock, the journal and the stopping rules
            # keep working without knowing which primitive ran.
            for face_index in delta.removed_faces:
                topo.creation_pass_id[face_index] = -1
            for face_index in delta.rewired_faces:
                topo.creation_pass_id[face_index] = int(pass_id)
            topo.topology_version += 1
            merge_vertex_quadrics(quadrics, delta.source, delta.target)
        return max(
            (
                len(topo.v_neighbors.get(int(vertex), ()))
                for vertex in plan.adjacency_changed_vertices
                if topo.v_alive[int(vertex)]
            ),
            default=0,
        )

    def observe_committed(entries: Iterable[RecoveryJournalEntry]) -> None:
        for entry in entries:
            report.observe_surface(
                entry.sampled_surface_distance_ratio,
                entry.sampled_normal_deviation_deg,
            )
            if entry.primitive == "fuse":
                report.accepted_fuses += 1
                if entry.tie_win:
                    report.fuse_tie_wins += 1
            else:
                report.accepted_removals += 1
            report.max_accepted_valence = max(
                report.max_accepted_valence,
                entry.max_patch_valence,
            )
            if not open_mode:
                continue
            report.open_max_local_displacement_ratio = max(
                report.open_max_local_displacement_ratio,
                entry.local_displacement_ratio,
            )
            if boundary_mask[entry.stable_vertex_id]:
                report.boundary_removed_count += 1

    def restore_checkpoint(
        snapshot,
        checkpoint_volume: float,
        checkpoint_quadrics: np.ndarray | None = None,
    ) -> None:
        topo.restore(snapshot)
        volume_state.resync(checkpoint_volume)
        plan_cache.clear()
        fuse_cache.clear()
        if quadrics is not None and checkpoint_quadrics is not None:
            # Rolling the topology back without the quadrics would let the
            # replay pick a different fuse target and report plan_mismatch.
            quadrics[:] = checkpoint_quadrics

    while report.completed_passes < initial_live_vertex_count:
        if target_goal and topo.alive_triangle_count <= target_triangles:
            stop_reason = "target_reached"
            break

        pass_started = time.perf_counter()
        checkpoint = topo.snapshot()
        checkpoint_volume = volume_state.current_closed_volume
        checkpoint_quadrics = None if quadrics is None else quadrics.copy()
        current_pass_id += 1
        report.current_pass_id = current_pass_id
        journal: list[RecoveryJournalEntry] = []
        cumulative = _CompensatedAccumulator()
        total_volume_rejected = False

        for vertex_id in range(len(topo.v_alive)):
            yield progress("pass_scan", vertex_id + 1)
            if target_goal and topo.alive_triangle_count <= target_triangles:
                break
            if not topo.v_alive[vertex_id]:
                continue
            if locked_array is not None and locked_array[vertex_id]:
                continue
            selection, _candidate_reason = build_operation(vertex_id, True)
            if selection is None:
                continue
            replanned = selection.plan
            total_evaluation = volume_state.evaluate_max_total_volume_drift(
                replanned.local_volume_delta,
                total_budget_limit,
            )
            if total_evaluation.rejection_reason is not None:
                total_volume_rejected = True
                record_rejection(total_evaluation.rejection_reason, selection.primitive)
                continue

            report.attempted_removals += 1
            accepted_valence = len(topo.v_neighbors[vertex_id])
            max_patch_valence = apply_operation(selection, current_pass_id)
            invalidate_candidates(replanned)
            volume_state.accept(replanned.local_volume_delta)
            if stats is not None:
                stats.record_accepted_vertex_valence(accepted_valence)
            entry = RecoveryJournalEntry(
                stable_vertex_id=vertex_id,
                boundary_cycle=replanned.boundary_cycle,
                triangulation_key=replanned.triangulation_key,
                plan_signature=replanned.signature,
                local_volume_delta=replanned.local_volume_delta,
                cumulative_volume_delta=cumulative.add(replanned.local_volume_delta),
                current_pass_id=current_pass_id,
                sampled_surface_distance_ratio=replanned.sampled_surface_distance_ratio,
                sampled_normal_deviation_deg=replanned.sampled_normal_deviation_deg,
                local_displacement_ratio=replanned.local_displacement_ratio,
                primitive=selection.primitive,
                tie_win=selection.tie_win,
                max_patch_valence=max_patch_valence,
            )
            journal.append(entry)
            yield progress(
                "pass_scan",
                vertex_id + 1,
                accepted_operations=report.committed_removals + len(journal),
            )

        report.completed_passes += 1
        report.pass_removed_counts.append(len(journal))
        report.journal_records += len(journal)
        if stats is not None:
            stats.pass_seconds.append(time.perf_counter() - pass_started)

        yield progress(
            "pass_scan",
            len(topo.v_alive),
            accepted_operations=report.committed_removals + len(journal),
        )
        if not journal:
            restore_checkpoint(checkpoint, checkpoint_volume, checkpoint_quadrics)
            stop_reason = (
                budget_stop_reason
                if total_volume_rejected
                else "no_progress"
            )
            break

        yield progress(
            "pass_scan",
            len(topo.v_alive),
            accepted_operations=report.committed_removals + len(journal),
        )
        topo.validate_invariants()
        # Section 4.4 duality: once the boundary itself moves, the full-mesh
        # signed volume stops being origin free, so the journal's capped deltas
        # become the only authority a pass may be reconciled against.
        full_volume = (
            checkpoint_volume + journal[-1].cumulative_volume_delta
            if boundary_removal
            else volume_state.full_mesh_volume(topo.verts, topo.compact_tris())
        )
        full_error = volume_state.full_volume_error(full_volume)
        yield progress(
            "pass_scan",
            len(topo.v_alive),
            accepted_operations=report.committed_removals + len(journal),
        )
        if volume_state.full_volume_within_limit(full_volume, total_budget_limit):
            volume_state.resync(full_volume)
            report.committed_removals += len(journal)
            report.accepted_passes += 1
            observe_committed(journal)
            if target_goal and topo.alive_triangle_count <= target_triangles:
                stop_reason = "target_reached"
                break
            continue

        report.rollback_count += 1
        report.failed_pass_global_error = full_error
        yield progress(
            "recovery",
            0,
            len(journal),
            accepted_operations=report.committed_removals + len(journal),
        )
        scan_started = time.perf_counter()
        guard_ratio = recovery_guard_ratio(
            checkpoint_volume,
            full_volume,
            (entry.local_volume_delta for entry in journal),
            volume_state.initial_closed_volume,
            volume_state.denominator,
        )
        prefix_length, predicted_error = select_longest_valid_prefix(
            checkpoint_volume,
            (entry.local_volume_delta for entry in journal),
            volume_state.initial_closed_volume,
            total_budget_limit,
            guard_ratio,
            volume_state.denominator,
        )
        if stats is not None:
            stats.prefix_scan_seconds += time.perf_counter() - scan_started
        report.prefix_volume_guard = guard_ratio
        report.prefix_predicted_global_error = predicted_error
        report.selected_prefix_length = prefix_length
        restore_checkpoint(checkpoint, checkpoint_volume, checkpoint_quadrics)
        yield progress("recovery", 0, len(journal))

        if prefix_length == 0:
            report.recovery_status = "no_valid_prefix"
            stop_reason = budget_stop_reason
            break

        replay_started = time.perf_counter()
        replayed: list[RecoveryJournalEntry] = []
        replay_failure: str | None = None
        for replay_index, expected in enumerate(journal[:prefix_length], start=1):
            yield progress("recovery", replay_index, prefix_length)
            selection, replay_reason = build_operation(expected.stable_vertex_id, False)
            if selection is None:
                replay_failure = "replay_validation_failed"
                break
            replanned = selection.plan
            if (
                selection.primitive != expected.primitive
                or replanned.signature != expected.plan_signature
                or replanned.boundary_cycle != expected.boundary_cycle
                or replanned.triangulation_key != expected.triangulation_key
            ):
                report.plan_signature_mismatches += 1
                replay_failure = "plan_mismatch"
                break
            try:
                apply_operation(selection, current_pass_id)
                invalidate_candidates(replanned)
                volume_state.accept(replanned.local_volume_delta)
            except (AssertionError, ValueError):
                replay_failure = "replay_validation_failed"
                break
            report.replayed_removals += 1
            replayed.append(expected)
            yield progress(
                "recovery",
                replay_index,
                prefix_length,
                accepted_operations=report.committed_removals + len(replayed),
            )
        if stats is not None:
            stats.replay_seconds += time.perf_counter() - replay_started

        if replay_failure is not None:
            restore_checkpoint(checkpoint, checkpoint_volume, checkpoint_quadrics)
            report.recovery_status = replay_failure
            stop_reason = budget_stop_reason
            break

        try:
            topo.validate_invariants()
            replay_full_volume = (
                checkpoint_volume + replayed[-1].cumulative_volume_delta
                if boundary_removal
                else volume_state.full_mesh_volume(topo.verts, topo.compact_tris())
            )
        except (AssertionError, ValueError):
            restore_checkpoint(checkpoint, checkpoint_volume, checkpoint_quadrics)
            report.recovery_status = "replay_validation_failed"
            stop_reason = budget_stop_reason
            break
        if not volume_state.full_volume_within_limit(
            replay_full_volume,
            total_budget_limit,
        ):
            restore_checkpoint(checkpoint, checkpoint_volume, checkpoint_quadrics)
            report.recovery_status = "full_volume_failed"
            stop_reason = budget_stop_reason
            break

        volume_state.resync(replay_full_volume)
        report.committed_removals += prefix_length
        report.accepted_passes += 1
        report.recovery_status = "salvaged"
        report.salvaged_prefix_length = prefix_length
        observe_committed(replayed)
        stop_reason = budget_stop_reason
        break
    else:
        report.safety_limit_reached = True
        report.warnings.append("Maximum deterministic pass count was reached.")
        stop_reason = "pass_safety_limit"

    yield progress("finalize")
    topo.validate_invariants()
    final_full_volume = (
        volume_state.current_closed_volume
        if boundary_removal
        else volume_state.full_mesh_volume(topo.verts, topo.compact_tris())
    )
    volume_state.resync(final_full_volume)
    final_error = volume_state.full_volume_error(final_full_volume)
    report.final_full_volume_error = final_error
    if open_mode:
        # An open mesh has no meaningful retained-volume ratio; the displacement
        # budget is the reported quantity instead.
        report.open_total_displacement_ratio = final_error
        retained_volume_ratio = 1.0
    else:
        retained_volume_ratio = abs(final_full_volume) / volume_state.denominator
    report.finish(
        topo.alive_triangle_count,
        final_error,
        retained_volume_ratio,
        stop_reason,
    )
    result_verts, result_tris, provenance = compact_mesh_with_provenance(topo)
    yield progress(
        "finalize",
        accepted_operations=report.committed_removals,
    )
    return SimplifyOutcome(result_verts, result_tris, report, provenance)


def simplify_steps(
    verts: np.ndarray,
    tris: np.ndarray,
    locked: np.ndarray | None,
    reference: ReferenceSurface | None,
    volume_state: VolumeState | OpenVolumeState,
    options: SimplifyOptions,
    stats: SimplifyStats | None = None,
    fuse_endpoint_limit: int | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> Generator[
    SimplifyProgress,
    None,
    tuple[tuple[np.ndarray, np.ndarray], SimplifyReport],
]:
    """Compatibility adapter over the provenance-aware resumable engine."""

    outcome = yield from simplify_outcome_steps(
        verts,
        tris,
        locked,
        reference,
        volume_state,
        options,
        stats=stats,
        fuse_endpoint_limit=fuse_endpoint_limit,
        is_cancelled=is_cancelled,
    )
    return (outcome.verts, outcome.tris), outcome.report


def simplify(
    verts: np.ndarray,
    tris: np.ndarray,
    locked: np.ndarray | None,
    reference: ReferenceSurface | None,
    volume_state: VolumeState | OpenVolumeState,
    options: SimplifyOptions,
    stats: SimplifyStats | None = None,
    fuse_endpoint_limit: int | None = None,
    progress: Callable[[SimplifyProgress], None] | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> tuple[tuple[np.ndarray, np.ndarray], SimplifyReport]:
    """Synchronously consume the resumable simplifier compatibility API."""

    steps = simplify_steps(
        verts,
        tris,
        locked,
        reference,
        volume_state,
        options,
        stats=stats,
        fuse_endpoint_limit=fuse_endpoint_limit,
        is_cancelled=is_cancelled,
    )
    while True:
        try:
            update = next(steps)
        except StopIteration as completed:
            return completed.value
        if progress is not None:
            progress(update)
