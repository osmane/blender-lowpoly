from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from core.mesh_validation import topology_preflight


FaceKey = tuple[int, int, int]
EdgeKey = tuple[int, int]


def _face_key(tri: np.ndarray) -> FaceKey:
    return tuple(sorted(map(int, tri)))


def _triangle_edges(tri: np.ndarray) -> tuple[tuple[int, int], ...]:
    a, b, c = map(int, tri)
    return tuple(tuple(sorted(edge)) for edge in ((a, b), (b, c), (c, a)))


@dataclass(frozen=True)
class CollapseDelta:
    """A local, non-mutating description of one directed edge collapse."""

    source: int
    target: int
    removed_faces: tuple[int, ...]
    rewired_faces: tuple[int, ...]
    rewired_tris: np.ndarray
    removed_edges: tuple[EdgeKey, ...]
    added_edges: tuple[EdgeKey, ...]
    adjacency_changed_vertices: tuple[int, ...]
    quadric_changed_vertices: tuple[int, ...]


class Topology:
    def __init__(self, verts: np.ndarray, tris: np.ndarray):
        self.verts = np.asarray(verts, dtype=np.float64).copy()
        self.tris = np.asarray(tris, dtype=np.int32).copy()
        self.v_alive = np.ones(len(self.verts), dtype=bool)
        self.t_alive = np.ones(len(self.tris), dtype=bool)
        self._alive_triangle_count = len(self.tris)
        self.v_tris: dict[int, set[int]] = {}
        self.v_neighbors: dict[int, set[int]] = {}
        self.edge_tris: dict[tuple[int, int], set[int]] = {}
        self._face_tris: dict[FaceKey, set[int]] = {}
        self._rebuild_adjacency()

    @property
    def alive_triangle_count(self) -> int:
        return self._alive_triangle_count

    def compact_tris(self, tris=None, t_alive=None) -> np.ndarray:
        tris = self.tris if tris is None else tris
        t_alive = self.t_alive if t_alive is None else t_alive
        return np.asarray(tris, dtype=np.int32)[np.asarray(t_alive, dtype=bool)].copy()

    def _rebuild_adjacency(self) -> None:
        self.v_tris = {index: set() for index, alive in enumerate(self.v_alive) if alive}
        self.v_neighbors = {index: set() for index, alive in enumerate(self.v_alive) if alive}
        self.edge_tris = {}
        self._face_tris = {}
        for face_index, tri in enumerate(self.tris):
            if not self.t_alive[face_index]:
                continue
            self._attach_face(face_index, tri)

    def _attach_face(self, face_index: int, tri: np.ndarray) -> None:
        for vertex in map(int, tri):
            self.v_tris.setdefault(vertex, set()).add(face_index)
            self.v_neighbors.setdefault(vertex, set())
        for a, b in _triangle_edges(tri):
            self.edge_tris.setdefault((a, b), set()).add(face_index)
            self.v_neighbors[a].add(b)
            self.v_neighbors[b].add(a)
        self._face_tris.setdefault(_face_key(tri), set()).add(face_index)

    def _detach_face(self, face_index: int, tri: np.ndarray) -> None:
        for vertex in map(int, tri):
            self.v_tris[vertex].remove(face_index)
        for edge in _triangle_edges(tri):
            faces = self.edge_tris[edge]
            faces.remove(face_index)
            if not faces:
                del self.edge_tris[edge]
                a, b = edge
                self.v_neighbors[a].discard(b)
                self.v_neighbors[b].discard(a)
        key = _face_key(tri)
        keyed_faces = self._face_tris[key]
        keyed_faces.remove(face_index)
        if not keyed_faces:
            del self._face_tris[key]

    def link_condition_reason(self, source: int, target: int) -> str | None:
        if source == target or not (0 <= source < len(self.v_alive)) or not (0 <= target < len(self.v_alive)):
            return "topology_invalid_vertex"
        if not self.v_alive[source] or not self.v_alive[target]:
            return "topology_invalid_vertex"
        edge_faces = self.edge_tris.get(tuple(sorted((source, target))), set())
        if len(edge_faces) != 2:
            return "topology_edge_incidence"
        common = self.v_neighbors[source] & self.v_neighbors[target]
        opposite = {
            int(vertex)
            for face_index in edge_faces
            for vertex in self.tris[face_index]
            if int(vertex) not in (source, target)
        }
        return None if common == opposite else "topology_link_condition"

    def simulate(self, source: int, target: int) -> tuple[CollapseDelta | None, str | None]:
        reason = self.link_condition_reason(source, target)
        if reason is not None:
            return None, reason

        removed: list[int] = []
        rewired: list[int] = []
        new_tris: list[np.ndarray] = []
        for face_index in sorted(self.v_tris[source]):
            tri = self.tris[face_index]
            if target in tri:
                removed.append(face_index)
                continue
            candidate = tri.copy()
            candidate[candidate == source] = target
            rewired.append(face_index)
            new_tris.append(candidate)

        # For a valid closed oriented 2-manifold, the link condition makes the
        # edge contraction topologically local.  Only failure modes introduced
        # by these rewritten faces need to be checked here; normal orientation
        # and quality remain later simplifier gates.
        rewired_tris = np.asarray(new_tris, dtype=np.int32).reshape((-1, 3))
        if len(rewired_tris):
            if any(len(set(map(int, tri))) != 3 for tri in rewired_tris):
                return None, "duplicate_or_degenerate"
            points = self.verts[rewired_tris]
            doubled_areas = np.linalg.norm(
                np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0]),
                axis=1,
            )
            if np.any(doubled_areas <= 1e-14):
                return None, "duplicate_or_degenerate"

        changed_faces = set(removed) | set(rewired)
        new_keys: set[FaceKey] = set()
        for tri in rewired_tris:
            key = _face_key(tri)
            if key in new_keys:
                return None, "duplicate_or_degenerate"
            if any(face_index not in changed_faces for face_index in self._face_tris.get(key, ())):
                return None, "duplicate_or_degenerate"
            new_keys.add(key)

        rewired_tris.setflags(write=False)
        source_neighbors = self.v_neighbors[source]
        removed_edges = sorted(
            tuple(sorted((source, neighbor))) for neighbor in source_neighbors
        )
        added_edges = sorted(
            tuple(sorted((target, neighbor)))
            for neighbor in source_neighbors - {target}
            if tuple(sorted((target, neighbor))) not in self.edge_tris
        )

        adjacency_changed = {
            vertex
            for edge in (*removed_edges, *added_edges)
            for vertex in edge
        }
        return CollapseDelta(
            source,
            target,
            tuple(removed),
            tuple(rewired),
            rewired_tris,
            tuple(removed_edges),
            tuple(added_edges),
            tuple(sorted(adjacency_changed)),
            (target,),
        ), None

    def apply(self, delta: CollapseDelta) -> None:
        if not self.v_alive[delta.source]:
            raise ValueError("collapse source is already dead")
        if not self.v_alive[delta.target]:
            raise ValueError("collapse target is already dead")
        changed_faces = set(delta.removed_faces) | set(delta.rewired_faces)
        if changed_faces != self.v_tris[delta.source]:
            raise ValueError("collapse delta is stale")
        if len(delta.rewired_faces) != len(delta.rewired_tris):
            raise ValueError("collapse delta has mismatched rewired faces")

        old_tris = {face_index: self.tris[face_index].copy() for face_index in changed_faces}
        affected_vertices = {
            int(vertex)
            for tri in old_tris.values()
            for vertex in tri
        }
        affected_edges = {
            edge
            for tri in old_tris.values()
            for edge in _triangle_edges(tri)
        }
        for face_index, tri in old_tris.items():
            self._detach_face(face_index, tri)

        for face_index in delta.removed_faces:
            self.t_alive[face_index] = False
        for face_index, tri in zip(delta.rewired_faces, delta.rewired_tris):
            self.tris[face_index] = tri
            self.t_alive[face_index] = True
            affected_vertices.update(map(int, tri))
            affected_edges.update(_triangle_edges(tri))

        self.v_alive[delta.source] = False
        self.v_tris.pop(delta.source, None)
        self.v_neighbors.pop(delta.source, None)
        for face_index, tri in zip(delta.rewired_faces, delta.rewired_tris):
            self._attach_face(face_index, tri)
        self._alive_triangle_count -= len(delta.removed_faces)

        if any(len(self.edge_tris[edge]) != 2 for edge in affected_edges if edge in self.edge_tris):
            raise AssertionError("collapse broke local edge incidence")
        for vertex in affected_vertices:
            if not self.v_alive[vertex]:
                continue
            if any(vertex not in self.v_neighbors.get(neighbor, set()) for neighbor in self.v_neighbors[vertex]):
                raise AssertionError("collapse broke local neighbor symmetry")

    def validate_invariants(self) -> None:
        live = self.compact_tris()
        if len(live) != self._alive_triangle_count:
            raise AssertionError("alive triangle counter does not match mask")
        if topology_preflight(live) is not None:
            raise AssertionError("live topology is not a closed oriented 2-manifold")

        expected_v_tris = {index: set() for index, alive in enumerate(self.v_alive) if alive}
        expected_neighbors = {index: set() for index, alive in enumerate(self.v_alive) if alive}
        expected_edge_tris: dict[tuple[int, int], set[int]] = {}
        expected_face_tris: dict[FaceKey, set[int]] = {}
        for face_index, tri in enumerate(self.tris):
            if not self.t_alive[face_index]:
                continue
            for vertex in map(int, tri):
                expected_v_tris.setdefault(vertex, set()).add(face_index)
            for a, b in _triangle_edges(tri):
                expected_edge_tris.setdefault((a, b), set()).add(face_index)
                expected_neighbors.setdefault(a, set()).add(b)
                expected_neighbors.setdefault(b, set()).add(a)
            expected_face_tris.setdefault(_face_key(tri), set()).add(face_index)

        if self.v_tris != expected_v_tris:
            raise AssertionError("vertex-face adjacency is stale")
        if self.v_neighbors != expected_neighbors:
            raise AssertionError("vertex-neighbor adjacency is stale")
        if self.edge_tris != expected_edge_tris:
            raise AssertionError("edge-face adjacency is stale")
        if self._face_tris != expected_face_tris:
            raise AssertionError("face-key index is stale")
        if any(len(faces) != 2 for faces in self.edge_tris.values()):
            raise AssertionError("live edge incidence is not two")
