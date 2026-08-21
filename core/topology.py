from __future__ import annotations

import math
from dataclasses import dataclass
from collections.abc import Iterator, Sequence

import numpy as np

from core.mesh_validation import topology_preflight


FaceKey = tuple[int, int, int]
EdgeKey = tuple[int, int]


DEFAULT_MAX_CAVITY_VALENCE = 24
DEFAULT_MAX_TRIANGULATION_ATTEMPTS = 32
GEOMETRY_EPSILON = 1e-14


def _face_key(tri: np.ndarray) -> FaceKey:
    return tuple(sorted(map(int, tri)))


def _triangle_edges(tri: np.ndarray) -> tuple[tuple[int, int], ...]:
    a, b, c = map(int, tri)
    return tuple(tuple(sorted(edge)) for edge in ((a, b), (b, c), (c, a)))


def _canonical_oriented_triangle(tri: tuple[int, int, int]) -> tuple[int, int, int]:
    rotations = (tri, (tri[1], tri[2], tri[0]), (tri[2], tri[0], tri[1]))
    return min(rotations)


def _canonical_cycle(cycle: tuple[int, ...]) -> tuple[int, ...]:
    if not cycle:
        return cycle
    return min(cycle[index:] + cycle[:index] for index in range(len(cycle)))


Point2D = tuple[float, float]


def _orient2d(a: Point2D, b: Point2D, c: Point2D) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _point_in_or_on_triangle(
    point: Point2D,
    a: Point2D,
    b: Point2D,
    c: Point2D,
    orientation: float,
    epsilon: float,
) -> bool:
    tests = (
        orientation * _orient2d(a, b, point),
        orientation * _orient2d(b, c, point),
        orientation * _orient2d(c, a, point),
    )
    return min(tests) >= -epsilon


def _segments_intersect(
    a: Point2D,
    b: Point2D,
    c: Point2D,
    d: Point2D,
    epsilon: float,
) -> bool:
    ab_c = _orient2d(a, b, c)
    ab_d = _orient2d(a, b, d)
    cd_a = _orient2d(c, d, a)
    cd_b = _orient2d(c, d, b)
    return (
        ((ab_c > epsilon and ab_d < -epsilon) or (ab_c < -epsilon and ab_d > epsilon))
        and ((cd_a > epsilon and cd_b < -epsilon) or (cd_a < -epsilon and cd_b > epsilon))
    )


def _project_cycle(
    verts: np.ndarray,
    cycle: tuple[int, ...],
) -> tuple[tuple[Point2D, ...] | None, float, float, str | None]:
    """Project once per cavity; returns (points2d, epsilon, orientation, reason)."""

    points = np.asarray(verts, dtype=np.float64)[list(cycle)]
    normal = np.sum(np.cross(points, np.roll(points, -1, axis=0)), axis=0)
    if float(np.linalg.norm(normal)) <= GEOMETRY_EPSILON:
        return None, 0.0, 0.0, "cavity_invalid"
    drop_axis = int(np.argmax(np.abs(normal)))
    projected = np.delete(points, drop_axis, axis=1)
    scale = max(1.0, float(np.ptp(projected, axis=0).max(initial=0.0)))
    epsilon = GEOMETRY_EPSILON * scale * scale
    points2d: tuple[Point2D, ...] = tuple(
        (float(x), float(y)) for x, y in projected.tolist()
    )
    count = len(points2d)
    zero: Point2D = (0.0, 0.0)
    signed_area_twice = sum(
        _orient2d(points2d[index], points2d[(index + 1) % count], zero)
        for index in range(count)
    )
    if abs(signed_area_twice) <= epsilon:
        return None, 0.0, 0.0, "cavity_invalid"
    for first in range(count):
        first_next = (first + 1) % count
        for second in range(first + 1, count):
            second_next = (second + 1) % count
            if first in (second, second_next) or first_next in (second, second_next):
                continue
            if _segments_intersect(
                points2d[first],
                points2d[first_next],
                points2d[second],
                points2d[second_next],
                epsilon,
            ):
                return None, 0.0, 0.0, "cavity_invalid"
    area_twice = sum(
        points2d[index][0] * points2d[(index + 1) % count][1]
        - points2d[(index + 1) % count][0] * points2d[index][1]
        for index in range(count)
    )
    orientation = 1.0 if area_twice > 0.0 else -1.0
    return points2d, epsilon, orientation, None


def _bounded_triangulations(
    cycle: tuple[int, ...],
    points2d: tuple[Point2D, ...],
    epsilon: float,
    orientation: float,
    max_attempts: int,
) -> Iterator[tuple[tuple[int, int, int], ...]]:
    projected = points2d
    yielded: set[tuple[tuple[int, int, int], ...]] = set()

    def visit(
        polygon: tuple[int, ...],
        triangles: tuple[tuple[int, int, int], ...],
    ) -> Iterator[tuple[tuple[int, int, int], ...]]:
        if len(yielded) >= max_attempts:
            return
        if len(polygon) == 3:
            final = triangles + ((cycle[polygon[0]], cycle[polygon[1]], cycle[polygon[2]]),)
            canonical = tuple(sorted(_canonical_oriented_triangle(tri) for tri in final))
            if canonical not in yielded:
                yielded.add(canonical)
                yield canonical
            return

        ears = []
        for position, current in enumerate(polygon):
            previous = polygon[position - 1]
            following = polygon[(position + 1) % len(polygon)]
            if orientation * _orient2d(
                projected[previous], projected[current], projected[following]
            ) <= epsilon:
                continue
            if any(
                _point_in_or_on_triangle(
                    projected[other],
                    projected[previous],
                    projected[current],
                    projected[following],
                    orientation,
                    epsilon,
                )
                for other in polygon
                if other not in (previous, current, following)
            ):
                continue
            ears.append((cycle[current], position, previous, current, following))

        for _vertex_id, position, previous, current, following in sorted(ears):
            triangle = (cycle[previous], cycle[current], cycle[following])
            remaining = polygon[:position] + polygon[position + 1 :]
            yield from visit(remaining, triangles + (triangle,))
            if len(yielded) >= max_attempts:
                return

    yield from visit(tuple(range(len(cycle))), ())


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


@dataclass(frozen=True)
class CollapseRows:
    """The gate-relevant half of a collapse, without the numpy patch.

    ``simulate`` also derives the edge, adjacency and quadric bookkeeping that
    ``apply`` needs.  A candidate scan reads none of it -- it only gates the
    rewritten triangles -- so ``simulate_rows`` stops here and the accepted
    candidate is realised once, through ``simulate`` (Phase 6, section 4.3).
    """

    source: int
    target: int
    rewired_faces: tuple[int, ...]
    rewired_tris: tuple[tuple[int, int, int], ...]


@dataclass(frozen=True)
class VertexRemovalPlan:
    """A deterministic, non-mutating vertex-removal and cavity patch plan."""

    vertex_id: int
    boundary_cycle: tuple[int, ...]
    removed_faces: tuple[int, ...]
    old_tris: np.ndarray
    new_face_slots: tuple[int, ...]
    new_tris: np.ndarray
    removed_edges: tuple[EdgeKey, ...]
    added_edges: tuple[EdgeKey, ...]
    adjacency_changed_vertices: tuple[int, ...]
    candidate_refresh_vertices: tuple[int, ...]
    local_volume_delta: float = 0.0
    geometric_error: float = 0.0
    triangle_quality: float = 0.0
    sampled_surface_distance_ratio: float = 0.0
    sampled_normal_deviation_deg: float = 0.0
    local_displacement_ratio: float = 0.0
    triangulation_key: tuple[tuple[int, int, int], ...] = ()
    #: Set only for a boundary-vertex removal: the single new boundary edge the
    #: retriangulation is allowed to create, and the virtual cap triangle that
    #: makes the old patch share that same closed boundary with the new one.
    boundary_chord: EdgeKey | None = None
    cap_triangle: tuple[int, int, int] | None = None

    @property
    def signature(self) -> tuple:
        return (
            self.vertex_id,
            self.boundary_cycle,
            self.removed_faces,
            self.new_face_slots,
            tuple(tuple(map(int, tri)) for tri in self.new_tris),
        )


@dataclass(frozen=True)
class _CavityContext:
    """Attempt-invariant cavity data computed once per candidate vertex."""

    points2d: tuple[Point2D, ...]
    epsilon2d: float
    orientation2d: float
    patch_normal: tuple[float, float, float]
    orientation_epsilon: float
    old_edges: frozenset[EdgeKey]
    removed_face_set: frozenset[int]


@dataclass(frozen=True)
class TopologySnapshot:
    tris: np.ndarray
    v_alive: np.ndarray
    t_alive: np.ndarray
    creation_pass_id: np.ndarray
    alive_triangle_count: int
    topology_version: int


@dataclass
class VertexRemovalPlanDiagnostics:
    attempts: int = 0
    rejection_reason: str | None = None


class Topology:
    def __init__(
        self,
        verts: np.ndarray,
        tris: np.ndarray,
        allow_boundary: bool = False,
    ):
        # ``allow_boundary`` relaxes exactly one invariant: an edge may carry a
        # single face.  Everything else -- orientation, fan connectivity, the
        # cavity plan machinery -- is identical, because an interior vertex of
        # an open mesh has the same closed one-ring star as any closed-mesh
        # vertex.  Boundary vertices are simply never plannable: their star is a
        # half disk, so ordered_one_ring cannot close a cycle and reports
        # cavity_invalid.
        self.allow_boundary = bool(allow_boundary)
        self.verts = np.asarray(verts, dtype=np.float64).copy()
        # Vertex positions never change during simplification; plain float rows
        # let the per-candidate geometry kernels avoid numpy dispatch overhead.
        self.vert_rows: list[tuple[float, float, float]] = [
            tuple(row) for row in self.verts.tolist()
        ]
        self.tris = np.asarray(tris, dtype=np.int32).copy()
        self.v_alive = np.ones(len(self.verts), dtype=bool)
        self.t_alive = np.ones(len(self.tris), dtype=bool)
        self.creation_pass_id = np.full(len(self.tris), -1, dtype=np.int64)
        self._alive_triangle_count = len(self.tris)
        self.topology_version = 0
        self.v_tris: dict[int, set[int]] = {}
        self.v_neighbors: dict[int, set[int]] = {}
        self.edge_tris: dict[tuple[int, int], set[int]] = {}
        self._face_tris: dict[FaceKey, set[int]] = {}
        self._rebuild_adjacency()

    @property
    def alive_triangle_count(self) -> int:
        return self._alive_triangle_count

    def boundary_edges(self) -> tuple[EdgeKey, ...]:
        return tuple(sorted(edge for edge, faces in self.edge_tris.items() if len(faces) == 1))

    def boundary_vertex_mask(self) -> np.ndarray:
        mask = np.zeros(len(self.verts), dtype=bool)
        for a, b in self.boundary_edges():
            mask[a] = True
            mask[b] = True
        return mask

    def _is_boundary_vertex(self, vertex_id: int) -> bool:
        return any(
            len(self.edge_tris[tuple(sorted((vertex_id, neighbor)))]) == 1
            for neighbor in self.v_neighbors[vertex_id]
        )

    def compact_tris(self, tris=None, t_alive=None) -> np.ndarray:
        tris = self.tris if tris is None else tris
        t_alive = self.t_alive if t_alive is None else t_alive
        return np.asarray(tris, dtype=np.int32)[np.asarray(t_alive, dtype=bool)].copy()

    def snapshot(self) -> TopologySnapshot:
        return TopologySnapshot(
            self.tris.copy(),
            self.v_alive.copy(),
            self.t_alive.copy(),
            self.creation_pass_id.copy(),
            self._alive_triangle_count,
            self.topology_version,
        )

    def restore(self, snapshot: TopologySnapshot) -> None:
        if snapshot.tris.shape != self.tris.shape:
            raise ValueError("topology snapshot has incompatible triangle capacity")
        self.tris[...] = snapshot.tris
        self.v_alive[...] = snapshot.v_alive
        self.t_alive[...] = snapshot.t_alive
        self.creation_pass_id[...] = snapshot.creation_pass_id
        self._alive_triangle_count = int(snapshot.alive_triangle_count)
        self.topology_version = int(snapshot.topology_version)
        self._rebuild_adjacency()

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
        if len(edge_faces) != 2 and not (self.allow_boundary and len(edge_faces) == 1):
            return "topology_edge_incidence"
        common = self.v_neighbors[source] & self.v_neighbors[target]
        opposite = {
            int(vertex)
            for face_index in edge_faces
            for vertex in self.tris[face_index]
            if int(vertex) not in (source, target)
        }
        if common != opposite:
            return "topology_link_condition"
        if not self.allow_boundary:
            return None

        source_boundary = self._is_boundary_vertex(source)
        target_boundary = self._is_boundary_vertex(target)
        if len(edge_faces) == 1:
            return None if source_boundary and target_boundary else "boundary_target"
        if source_boundary and target_boundary:
            return "topology_boundary_bridge"
        if source_boundary:
            return "boundary_target"
        return None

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

    def simulate_rows(self, source: int, target: int) -> tuple[CollapseRows | None, str | None]:
        """Row-kernel twin of ``simulate`` for the candidate scan.

        The same gates in the same order -- link condition, duplicate or
        degenerate rewires, duplicate faces -- decided on plain float rows
        instead of numpy patches, and returning only what a gate reads.  The
        two are held to the same decision by an equivalence test over every
        vertex-target pair of every fixture (Phase 6, section 9, T2), and this
        one is never on the accept path: a winner is always realised through
        ``simulate`` so that ``apply`` keeps its single contract.
        """

        reason = self.link_condition_reason(source, target)
        if reason is not None:
            return None, reason

        rows = self.vert_rows
        removed: list[int] = []
        rewired: list[int] = []
        new_tris: list[tuple[int, int, int]] = []
        for face_index in sorted(self.v_tris[source]):
            tri = self.tris[face_index]
            a, b, c = int(tri[0]), int(tri[1]), int(tri[2])
            if a == target or b == target or c == target:
                removed.append(face_index)
                continue
            rewired.append(face_index)
            new_tris.append(
                (
                    target if a == source else a,
                    target if b == source else b,
                    target if c == source else c,
                )
            )

        for a, b, c in new_tris:
            if a == b or b == c or a == c:
                return None, "duplicate_or_degenerate"
            pa = rows[a]
            pb = rows[b]
            pc = rows[c]
            ux, uy, uz = pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2]
            vx, vy, vz = pc[0] - pa[0], pc[1] - pa[1], pc[2] - pa[2]
            nx = uy * vz - uz * vy
            ny = uz * vx - ux * vz
            nz = ux * vy - uy * vx
            if math.sqrt(nx * nx + ny * ny + nz * nz) <= GEOMETRY_EPSILON:
                return None, "duplicate_or_degenerate"

        changed_faces = set(removed) | set(rewired)
        new_keys: set[FaceKey] = set()
        for tri in new_tris:
            key: FaceKey = tuple(sorted(tri))
            if key in new_keys:
                return None, "duplicate_or_degenerate"
            if any(
                face_index not in changed_faces
                for face_index in self._face_tris.get(key, ())
            ):
                return None, "duplicate_or_degenerate"
            new_keys.add(key)

        return (
            CollapseRows(int(source), int(target), tuple(rewired), tuple(new_tris)),
            None,
        )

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

        legal_incidence = (1, 2) if self.allow_boundary else (2,)
        if any(
            len(self.edge_tris[edge]) not in legal_incidence
            for edge in affected_edges
            if edge in self.edge_tris
        ):
            raise AssertionError("collapse broke local edge incidence")
        for vertex in affected_vertices:
            if not self.v_alive[vertex]:
                continue
            if any(vertex not in self.v_neighbors.get(neighbor, set()) for neighbor in self.v_neighbors[vertex]):
                raise AssertionError("collapse broke local neighbor symmetry")

    def ordered_one_ring(self, vertex_id: int) -> tuple[tuple[int, ...] | None, str | None]:
        vertex_id = int(vertex_id)
        if not 0 <= vertex_id < len(self.v_alive) or not self.v_alive[vertex_id]:
            return None, "topology_invalid_vertex"
        incident_faces = tuple(sorted(self.v_tris.get(vertex_id, ())))
        if len(incident_faces) < 3:
            return None, "cavity_invalid"

        successor: dict[int, int] = {}
        predecessor: dict[int, int] = {}
        for face_index in incident_faces:
            tri = tuple(map(int, self.tris[face_index]))
            positions = [index for index, value in enumerate(tri) if value == vertex_id]
            if len(positions) != 1:
                return None, "cavity_invalid"
            position = positions[0]
            start = tri[(position + 1) % 3]
            end = tri[(position + 2) % 3]
            if start == end or start in successor or end in predecessor:
                return None, "cavity_invalid"
            successor[start] = end
            predecessor[end] = start

        neighbors = set(self.v_neighbors.get(vertex_id, ()))
        if set(successor) != neighbors or set(predecessor) != neighbors:
            return None, "cavity_invalid"
        start = min(neighbors)
        cycle = [start]
        while len(cycle) < len(neighbors):
            following = successor.get(cycle[-1])
            if following is None or following in cycle:
                return None, "cavity_invalid"
            cycle.append(following)
        if successor.get(cycle[-1]) != start:
            return None, "cavity_invalid"
        result = _canonical_cycle(tuple(cycle))
        return result, None

    def ordered_boundary_path(
        self,
        vertex_id: int,
    ) -> tuple[tuple[int, ...] | None, str | None]:
        """Return p0..pk for a boundary vertex, in incident-face winding order.

        The half-disk star of a boundary vertex fixes ``successor[p_i] = p_(i+1)``
        exactly as ``ordered_one_ring`` does, but the chain does not close: p0 is
        the only neighbour that is never a successor and pk the only one that is
        never a predecessor.  Those two are the boundary neighbours, and the
        chord ``pk -> p0`` is what replaces the vertex on the boundary loop.
        """

        vertex_id = int(vertex_id)
        if not 0 <= vertex_id < len(self.v_alive) or not self.v_alive[vertex_id]:
            return None, "topology_invalid_vertex"
        incident_faces = tuple(sorted(self.v_tris.get(vertex_id, ())))
        if len(incident_faces) < 2:
            # One face would leave a zero-triangle cavity, which is a deletion
            # rather than a simplification.
            return None, "cavity_invalid"

        successor: dict[int, int] = {}
        predecessor: dict[int, int] = {}
        for face_index in incident_faces:
            tri = tuple(map(int, self.tris[face_index]))
            positions = [index for index, value in enumerate(tri) if value == vertex_id]
            if len(positions) != 1:
                return None, "cavity_invalid"
            position = positions[0]
            start = tri[(position + 1) % 3]
            end = tri[(position + 2) % 3]
            if start == end or start in successor or end in predecessor:
                return None, "cavity_invalid"
            successor[start] = end
            predecessor[end] = start

        neighbors = set(self.v_neighbors.get(vertex_id, ()))
        if set(successor) | set(predecessor) != neighbors:
            return None, "cavity_invalid"
        starts = tuple(sorted(set(successor) - set(predecessor)))
        ends = tuple(sorted(set(predecessor) - set(successor)))
        if len(starts) != 1 or len(ends) != 1:
            return None, "cavity_invalid"
        path = [starts[0]]
        while path[-1] in successor:
            following = successor[path[-1]]
            if following in path:
                return None, "cavity_invalid"
            path.append(following)
        if path[-1] != ends[0] or len(path) != len(neighbors) or len(path) < 3:
            return None, "cavity_invalid"
        return tuple(path), None

    def _build_cavity_context(
        self,
        boundary_cycle: tuple[int, ...],
        removed_faces: tuple[int, ...],
    ) -> tuple[_CavityContext | None, str | None]:
        points2d, epsilon2d, orientation2d, reason = _project_cycle(
            self.verts,
            boundary_cycle,
        )
        if points2d is None:
            return None, reason or "cavity_invalid"
        polygon_points = self.verts[list(boundary_cycle)]
        patch_normal = np.sum(
            np.cross(polygon_points, np.roll(polygon_points, -1, axis=0)),
            axis=0,
        )
        orientation_scale = max(1.0, float(np.linalg.norm(patch_normal)))
        normal_x, normal_y, normal_z = patch_normal.tolist()
        old_edges = frozenset(
            edge
            for face_index in removed_faces
            for edge in _triangle_edges(self.tris[face_index])
        )
        return _CavityContext(
            points2d=points2d,
            epsilon2d=epsilon2d,
            orientation2d=orientation2d,
            patch_normal=(float(normal_x), float(normal_y), float(normal_z)),
            orientation_epsilon=GEOMETRY_EPSILON * orientation_scale,
            old_edges=old_edges,
            removed_face_set=frozenset(removed_faces),
        ), None

    def _removal_patch_reason(
        self,
        vertex_id: int,
        removed_faces: tuple[int, ...],
        boundary_cycle: tuple[int, ...],
        new_tris: np.ndarray | Sequence[tuple[int, int, int]],
        context: _CavityContext | None = None,
        boundary_chord: EdgeKey | None = None,
    ) -> str | None:
        if isinstance(new_tris, np.ndarray):
            tri_tuples = tuple(tuple(map(int, tri)) for tri in new_tris)
        else:
            tri_tuples = tuple(new_tris)
        if len(tri_tuples) != len(boundary_cycle) - 2:
            return "cavity_invalid"
        if len(tri_tuples) == 0 or any(len(set(tri)) != 3 for tri in tri_tuples):
            return "duplicate_or_degenerate"

        rows = self.vert_rows
        crosses: list[tuple[float, float, float]] = []
        degenerate = False
        for a, b, c in tri_tuples:
            pa = rows[a]
            pb = rows[b]
            pc = rows[c]
            ux, uy, uz = pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2]
            vx, vy, vz = pc[0] - pa[0], pc[1] - pa[1], pc[2] - pa[2]
            cross_x = uy * vz - uz * vy
            cross_y = uz * vx - ux * vz
            cross_z = ux * vy - uy * vx
            crosses.append((cross_x, cross_y, cross_z))
            if (
                math.sqrt(cross_x * cross_x + cross_y * cross_y + cross_z * cross_z)
                <= GEOMETRY_EPSILON
            ):
                degenerate = True
        if degenerate:
            return "duplicate_or_degenerate"

        if context is None:
            context, projection_reason = self._build_cavity_context(
                boundary_cycle,
                removed_faces,
            )
            if context is None:
                return projection_reason or "cavity_invalid"
        normal_x, normal_y, normal_z = context.patch_normal
        threshold = context.orientation_epsilon
        for cross_x, cross_y, cross_z in crosses:
            if cross_x * normal_x + cross_y * normal_y + cross_z * normal_z <= threshold:
                return "patch_orientation"

        changed_faces = context.removed_face_set
        keys: set[FaceKey] = set()
        for tri in tri_tuples:
            key = tuple(sorted(tri))
            if key in keys:
                return "duplicate_or_degenerate"
            if any(face_index not in changed_faces for face_index in self._face_tris.get(key, ())):
                return "duplicate_or_degenerate"
            keys.add(key)

        new_edges: set[EdgeKey] = set()
        directed_new: dict[EdgeKey, list[EdgeKey]] = {}
        for a, b, c in tri_tuples:
            for start, end in ((a, b), (b, c), (c, a)):
                key = (start, end) if start < end else (end, start)
                new_edges.add(key)
                directed_new.setdefault(key, []).append((start, end))
        for edge in context.old_edges | new_edges:
            directed: list[EdgeKey] = []
            remaining_faces = self.edge_tris.get(edge)
            if remaining_faces:
                for face_index in sorted(remaining_faces - changed_faces):
                    tri = self.tris[face_index]
                    a, b, c = int(tri[0]), int(tri[1]), int(tri[2])
                    for candidate in ((a, b), (b, c), (c, a)):
                        if candidate == edge or candidate[::-1] == edge:
                            directed.append(candidate)
            directed.extend(directed_new.get(edge, ()))
            if not directed:
                continue
            if len(directed) == 1:
                # A cavity ring edge that already had a single face keeps it:
                # the removal rebuilds the interior of the star and never
                # touches the boundary.  A boundary-vertex removal may also
                # create exactly one brand-new boundary edge, the chord that
                # replaces the removed vertex on its loop.  Anything else would
                # be a boundary the retriangulation invented, so it stays
                # illegal.
                existing = self.edge_tris.get(edge)
                if not self.allow_boundary:
                    return "topology_edge_incidence"
                if existing is not None and len(existing) == 1:
                    continue
                if existing is None and edge == boundary_chord:
                    continue
                return "topology_edge_incidence"
            if len(directed) != 2 or directed[0] != directed[1][::-1]:
                return "topology_edge_incidence"
        return None

    def iter_vertex_removal_plans(
        self,
        vertex_id: int,
        *,
        max_valence: int = DEFAULT_MAX_CAVITY_VALENCE,
        max_triangulations: int = DEFAULT_MAX_TRIANGULATION_ATTEMPTS,
        diagnostics: VertexRemovalPlanDiagnostics | None = None,
        allow_boundary_removal: bool = False,
    ) -> Iterator[VertexRemovalPlan]:
        vertex_id = int(vertex_id)
        diagnostics = diagnostics or VertexRemovalPlanDiagnostics()
        diagnostics.attempts = 0
        diagnostics.rejection_reason = None
        if max_valence < 3 or max_triangulations < 1:
            raise ValueError("vertex-removal budgets must be positive and max_valence >= 3")
        boundary_chord: EdgeKey | None = None
        cap_triangle: tuple[int, int, int] | None = None
        boundary_cycle, reason = self.ordered_one_ring(vertex_id)
        if boundary_cycle is None and allow_boundary_removal and self.allow_boundary:
            path, path_reason = self.ordered_boundary_path(vertex_id)
            if path is not None:
                chord = (min(path[0], path[-1]), max(path[0], path[-1]))
                if chord in self.edge_tris:
                    # Creating an edge that already exists would weld two parts
                    # of the boundary together instead of shortening one loop.
                    path, path_reason = None, "topology_edge_incidence"
                else:
                    boundary_cycle = path
                    boundary_chord = chord
                    # (p0, v, pk) closes the old half disk onto the same cycle
                    # the new patch spans, which is what makes dV origin free.
                    cap_triangle = (path[0], vertex_id, path[-1])
            if path is None:
                reason = path_reason or reason
        if boundary_cycle is None:
            diagnostics.rejection_reason = reason or "cavity_invalid"
            return
        if len(boundary_cycle) > max_valence:
            diagnostics.rejection_reason = "cavity_valence_limit"
            return
        removed_faces = tuple(sorted(self.v_tris[vertex_id]))
        context, projection_reason = self._build_cavity_context(
            boundary_cycle,
            removed_faces,
        )
        if context is None:
            diagnostics.rejection_reason = projection_reason or "cavity_invalid"
            return

        removed_face_set = context.removed_face_set
        old_tris = self.tris[list(removed_faces)].copy()
        old_tris.setflags(write=False)
        new_face_slots = removed_faces[: len(boundary_cycle) - 2]
        old_patch_edges = context.old_edges
        yielded = False
        last_reason: str | None = None
        for triangulation in _bounded_triangulations(
            boundary_cycle,
            context.points2d,
            context.epsilon2d,
            context.orientation2d,
            max_triangulations,
        ):
            diagnostics.attempts += 1
            patch_reason = self._removal_patch_reason(
                vertex_id,
                removed_faces,
                boundary_cycle,
                triangulation,
                context,
                boundary_chord,
            )
            if patch_reason is not None:
                last_reason = patch_reason
                continue

            new_tris = np.asarray(triangulation, dtype=np.int32).reshape((-1, 3))
            new_edge_set = {
                edge for tri in triangulation for edge in _triangle_edges(tri)
            }
            removed_edge_set = {
                edge
                for edge in old_patch_edges
                if not (self.edge_tris.get(edge, set()) - removed_face_set)
                and edge not in new_edge_set
            }
            added_edge_set = {
                edge for edge in new_edge_set if edge not in self.edge_tris
            }
            adjacency_changed = {
                endpoint
                for edge in removed_edge_set | added_edge_set
                for endpoint in edge
            }
            adjacency_changed.add(vertex_id)
            refresh_vertices = set(adjacency_changed)
            for changed_vertex in tuple(adjacency_changed):
                refresh_vertices.update(self.v_neighbors.get(changed_vertex, ()))
            new_tris.setflags(write=False)
            yielded = True
            diagnostics.rejection_reason = None
            yield VertexRemovalPlan(
                vertex_id=vertex_id,
                boundary_cycle=boundary_cycle,
                removed_faces=removed_faces,
                old_tris=old_tris,
                new_face_slots=new_face_slots,
                new_tris=new_tris,
                removed_edges=tuple(sorted(removed_edge_set)),
                added_edges=tuple(sorted(added_edge_set)),
                adjacency_changed_vertices=tuple(sorted(adjacency_changed)),
                candidate_refresh_vertices=tuple(sorted(refresh_vertices)),
                triangulation_key=tuple(tuple(map(int, tri)) for tri in new_tris),
                boundary_chord=boundary_chord,
                cap_triangle=cap_triangle,
            )
        if not yielded:
            diagnostics.rejection_reason = (
                "triangulation_exhausted"
                if diagnostics.attempts >= max_triangulations
                else last_reason or "triangulation_exhausted"
            )

    def vertex_removal_plans(
        self,
        vertex_id: int,
        *,
        max_valence: int = DEFAULT_MAX_CAVITY_VALENCE,
        max_triangulations: int = DEFAULT_MAX_TRIANGULATION_ATTEMPTS,
        allow_boundary_removal: bool = False,
    ) -> tuple[tuple[VertexRemovalPlan, ...], str | None, int]:
        diagnostics = VertexRemovalPlanDiagnostics()
        plans = tuple(
            self.iter_vertex_removal_plans(
                vertex_id,
                max_valence=max_valence,
                max_triangulations=max_triangulations,
                diagnostics=diagnostics,
                allow_boundary_removal=allow_boundary_removal,
            )
        )
        return plans, diagnostics.rejection_reason, diagnostics.attempts

    def simulate_vertex_removal(
        self,
        vertex_id: int,
        *,
        alternative_index: int = 0,
        max_valence: int = DEFAULT_MAX_CAVITY_VALENCE,
        max_triangulations: int = DEFAULT_MAX_TRIANGULATION_ATTEMPTS,
        allow_boundary_removal: bool = False,
    ) -> tuple[VertexRemovalPlan | None, str | None]:
        diagnostics = VertexRemovalPlanDiagnostics()
        for index, plan in enumerate(
            self.iter_vertex_removal_plans(
                vertex_id,
                max_valence=max_valence,
                max_triangulations=max_triangulations,
                diagnostics=diagnostics,
                allow_boundary_removal=allow_boundary_removal,
            )
        ):
            if index == alternative_index:
                return plan, None
        return None, diagnostics.rejection_reason or "triangulation_exhausted"

    def apply_vertex_removal(self, plan: VertexRemovalPlan, current_pass_id: int) -> None:
        vertex_id = int(plan.vertex_id)
        if not 0 <= vertex_id < len(self.v_alive) or not self.v_alive[vertex_id]:
            raise ValueError("removal vertex is already dead")
        if tuple(sorted(self.v_tris.get(vertex_id, ()))) != plan.removed_faces:
            raise ValueError("vertex-removal plan is stale")
        if not np.array_equal(self.tris[list(plan.removed_faces)], plan.old_tris):
            raise ValueError("vertex-removal plan face contents are stale")
        if plan.new_face_slots != plan.removed_faces[: len(plan.new_tris)]:
            raise ValueError("vertex-removal plan violates fixed face-slot policy")
        reason = self._removal_patch_reason(
            vertex_id,
            plan.removed_faces,
            plan.boundary_cycle,
            plan.new_tris,
            None,
            plan.boundary_chord,
        )
        if reason is not None:
            raise ValueError(f"vertex-removal plan failed pre-apply validation: {reason}")

        old_tris = {
            face_index: self.tris[face_index].copy()
            for face_index in plan.removed_faces
        }
        for face_index, tri in old_tris.items():
            self._detach_face(face_index, tri)
            self.t_alive[face_index] = False
            self.creation_pass_id[face_index] = -1

        for face_index, tri in zip(plan.new_face_slots, plan.new_tris):
            self.tris[face_index] = tri
            self.t_alive[face_index] = True
            self.creation_pass_id[face_index] = int(current_pass_id)

        self.v_alive[vertex_id] = False
        self.v_tris.pop(vertex_id, None)
        self.v_neighbors.pop(vertex_id, None)
        for face_index, tri in zip(plan.new_face_slots, plan.new_tris):
            self._attach_face(face_index, tri)
        self._alive_triangle_count -= len(plan.removed_faces) - len(plan.new_tris)
        self.topology_version += 1

        minimum_faces = 1 if self.allow_boundary else 4
        if self._alive_triangle_count < minimum_faces:
            raise AssertionError("vertex removal produced too few faces for the surface")
        legal_incidence = (1, 2) if self.allow_boundary else (2,)
        for edge in set(plan.removed_edges) | set(plan.added_edges) | {
            edge for tri in plan.new_tris for edge in _triangle_edges(tri)
        }:
            if edge in self.edge_tris and len(self.edge_tris[edge]) not in legal_incidence:
                raise AssertionError("vertex removal broke local edge incidence")
        for changed_vertex in plan.adjacency_changed_vertices:
            if not 0 <= changed_vertex < len(self.v_alive) or not self.v_alive[changed_vertex]:
                continue
            if any(
                changed_vertex not in self.v_neighbors.get(neighbor, set())
                for neighbor in self.v_neighbors.get(changed_vertex, ())
            ):
                raise AssertionError("vertex removal broke local neighbor symmetry")

    def validate_invariants(self) -> None:
        live = self.compact_tris()
        if len(live) != self._alive_triangle_count:
            raise AssertionError("alive triangle counter does not match mask")
        if topology_preflight(live, allow_boundary=self.allow_boundary) is not None:
            raise AssertionError("live topology is not an oriented 2-manifold")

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
        legal_incidence = (1, 2) if self.allow_boundary else (2,)
        if any(len(faces) not in legal_incidence for faces in self.edge_tris.values()):
            raise AssertionError("live edge incidence violates the surface contract")
