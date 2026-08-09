from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from core.mesh_validation import topology_preflight


@dataclass(frozen=True)
class CollapsePlan:
    source: int
    target: int
    tris: np.ndarray
    t_alive: np.ndarray
    removed_faces: tuple[int, ...]
    rewired_faces: tuple[int, ...]


class Topology:
    def __init__(self, verts: np.ndarray, tris: np.ndarray):
        self.verts = np.asarray(verts, dtype=np.float64).copy()
        self.tris = np.asarray(tris, dtype=np.int32).copy()
        self.v_alive = np.ones(len(self.verts), dtype=bool)
        self.t_alive = np.ones(len(self.tris), dtype=bool)
        self.v_tris: dict[int, set[int]] = {}
        self.v_neighbors: dict[int, set[int]] = {}
        self.edge_tris: dict[tuple[int, int], set[int]] = {}
        self._rebuild_adjacency()

    @property
    def alive_triangle_count(self) -> int:
        return int(self.t_alive.sum())

    def compact_tris(self, tris=None, t_alive=None) -> np.ndarray:
        tris = self.tris if tris is None else tris
        t_alive = self.t_alive if t_alive is None else t_alive
        return np.asarray(tris, dtype=np.int32)[np.asarray(t_alive, dtype=bool)].copy()

    def _rebuild_adjacency(self) -> None:
        self.v_tris = {index: set() for index, alive in enumerate(self.v_alive) if alive}
        self.v_neighbors = {index: set() for index, alive in enumerate(self.v_alive) if alive}
        self.edge_tris = {}
        for face_index, tri in enumerate(self.tris):
            if not self.t_alive[face_index]:
                continue
            for vertex in tri:
                self.v_tris.setdefault(int(vertex), set()).add(face_index)
            for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
                a, b = int(a), int(b)
                self.v_neighbors.setdefault(a, set()).add(b)
                self.v_neighbors.setdefault(b, set()).add(a)
                self.edge_tris.setdefault(tuple(sorted((a, b))), set()).add(face_index)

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

    def simulate(self, source: int, target: int) -> tuple[CollapsePlan | None, str | None]:
        reason = self.link_condition_reason(source, target)
        if reason is not None:
            return None, reason
        candidate_tris = self.tris.copy()
        candidate_alive = self.t_alive.copy()
        removed, rewired = [], []
        old_normals, new_normals = [], []
        for face_index in sorted(self.v_tris[source]):
            tri = candidate_tris[face_index]
            if target in tri:
                candidate_alive[face_index] = False
                removed.append(face_index)
                continue
            original = tri.copy()
            tri[tri == source] = target
            candidate_tris[face_index] = tri
            rewired.append(face_index)
            old_points = self.verts[original]
            new_points = self.verts[tri]
            old_normals.append(np.cross(old_points[1] - old_points[0], old_points[2] - old_points[0]))
            new_normals.append(np.cross(new_points[1] - new_points[0], new_points[2] - new_points[0]))

        live = candidate_tris[candidate_alive]
        if any(len(set(map(int, tri))) != 3 for tri in live):
            return None, "duplicate_or_degenerate"
        points = self.verts[live]
        if np.any(np.linalg.norm(np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0]), axis=1) <= 1e-14):
            return None, "duplicate_or_degenerate"
        keys = [tuple(sorted(map(int, tri))) for tri in live]
        if len(keys) != len(set(keys)):
            return None, "duplicate_or_degenerate"
        if old_normals:
            old_array = np.asarray(old_normals)
            new_array = np.asarray(new_normals)
            if np.any(np.einsum("ij,ij->i", old_array, new_array) <= 0.0):
                return None, "normal_flip"
        topology_reason = topology_preflight(live)
        if topology_reason is not None:
            return None, "topology_postcondition"
        return CollapsePlan(source, target, candidate_tris, candidate_alive, tuple(removed), tuple(rewired)), None

    def apply(self, plan: CollapsePlan) -> None:
        if not self.v_alive[plan.source]:
            raise ValueError("collapse source is already dead")
        self.tris = plan.tris.copy()
        self.t_alive = plan.t_alive.copy()
        self.v_alive[plan.source] = False
        self._rebuild_adjacency()
        self.validate_invariants()

    def validate_invariants(self) -> None:
        live = self.compact_tris()
        if topology_preflight(live) is not None:
            raise AssertionError("live topology is not a closed oriented 2-manifold")
        for vertex, neighbors in self.v_neighbors.items():
            if not self.v_alive[vertex]:
                raise AssertionError("dead vertex has adjacency")
            for neighbor in neighbors:
                if vertex not in self.v_neighbors.get(neighbor, set()):
                    raise AssertionError("asymmetric vertex adjacency")
        if any(len(faces) != 2 for faces in self.edge_tris.values()):
            raise AssertionError("live edge incidence is not two")
