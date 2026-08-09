from __future__ import annotations

import heapq
from collections.abc import Iterable

import numpy as np

from core.quadric import directional_endpoint_cost
from core.topology import Topology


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
    ) -> None:
        """Invalidate and reinsert every direction touching a changed one-ring."""

        self._validate_locked(topo)
        affected = {int(vertex) for vertex in affected_vertices}
        current_edges = {
            edge for edge in topo.edge_tris if edge[0] in affected or edge[1] in affected
        }
        known_edges = {
            tuple(sorted((source, target)))
            for source, target in self.edge_ver
            if source in affected or target in affected
        }
        for a, b in sorted(current_edges | known_edges):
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
