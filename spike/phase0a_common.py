from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import numpy as np


ArrayF = np.ndarray
ArrayI = np.ndarray


def _triangles_array(tris: Iterable[Iterable[int]]) -> ArrayI:
    return np.asarray(list(tris), dtype=np.int32).reshape((-1, 3))


def orient_outward(verts: ArrayF, tris: ArrayI) -> ArrayI:
    """Orient a convex procedural mesh away from its centroid."""
    result = np.asarray(tris, dtype=np.int32).copy()
    center = np.asarray(verts, dtype=np.float64).mean(axis=0)
    for index, tri in enumerate(result):
        a, b, c = np.asarray(verts, dtype=np.float64)[tri]
        if np.dot(np.cross(b - a, c - a), (a + b + c) / 3.0 - center) < 0.0:
            result[index, 1], result[index, 2] = result[index, 2], result[index, 1]
    return result


def tetrahedron(offset=(0.0, 0.0, 0.0)) -> tuple[ArrayF, ArrayI]:
    verts = np.asarray(
        [[1.0, 1.0, 1.0], [-1.0, -1.0, 1.0], [-1.0, 1.0, -1.0], [1.0, -1.0, -1.0]],
        dtype=np.float64,
    )
    verts += np.asarray(offset, dtype=np.float64)
    tris = _triangles_array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
    return verts, orient_outward(verts, tris)


def triangulated_cube() -> tuple[ArrayF, ArrayI]:
    verts = np.asarray(
        [
            [-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1],
            [-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1],
        ],
        dtype=np.float64,
    )
    quads = [
        (0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
        (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7),
    ]
    tris = _triangles_array((q[0], q[1], q[2]) for q in quads)
    tris = np.vstack((tris, _triangles_array((q[0], q[2], q[3]) for q in quads)))
    return verts, orient_outward(verts, tris)


def icosahedron() -> tuple[ArrayF, ArrayI]:
    phi = (1.0 + 5.0**0.5) / 2.0
    verts = np.asarray(
        [
            (-1, phi, 0), (1, phi, 0), (-1, -phi, 0), (1, -phi, 0),
            (0, -1, phi), (0, 1, phi), (0, -1, -phi), (0, 1, -phi),
            (phi, 0, -1), (phi, 0, 1), (-phi, 0, -1), (-phi, 0, 1),
        ],
        dtype=np.float64,
    )
    verts /= np.linalg.norm(verts, axis=1)[:, None]
    tris = _triangles_array(
        [
            (0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11),
            (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
            (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9),
            (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1),
        ]
    )
    return verts, orient_outward(verts, tris)


def open_plane() -> tuple[ArrayF, ArrayI]:
    verts = np.asarray([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], dtype=np.float64)
    return verts, _triangles_array([(0, 1, 2), (0, 2, 3)])


def cube_with_hole() -> tuple[ArrayF, ArrayI]:
    verts, tris = triangulated_cube()
    return verts, tris[1:].copy()


def bow_tie_vertex() -> tuple[ArrayF, ArrayI]:
    verts_a, tris_a = tetrahedron()
    verts_b, tris_b = tetrahedron(offset=(4.0, 0.0, 0.0))
    verts_b[0] = verts_a[0]
    # Share exactly one vertex. Every edge still has two incident faces, but the
    # shared vertex has two disconnected fans.
    verts = np.vstack((verts_a, verts_b[1:]))
    remap = np.asarray([0, 4, 5, 6], dtype=np.int32)
    tris = np.vstack((tris_a, remap[tris_b]))
    return verts, tris


def link_condition_counterexample() -> tuple[ArrayF, ArrayI]:
    verts = np.asarray(
        [[0, 0, 0], [1, 0, 0], [0.5, 1, 0], [0.5, -1, 0], [0.5, 0, 1], [1.5, 1, 0]],
        dtype=np.float64,
    )
    # Edge 0-1 has opposite vertices 2 and 3, while vertex 4 is an additional
    # common neighbour. This is the canonical link-condition failure shape.
    tris = _triangles_array([(0, 1, 2), (1, 0, 3), (0, 2, 4), (1, 4, 5)])
    return verts, tris


def edge_faces(tris: ArrayI) -> dict[tuple[int, int], list[int]]:
    result: dict[tuple[int, int], list[int]] = {}
    for face_index, tri in enumerate(np.asarray(tris, dtype=np.int32)):
        for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
            result.setdefault(tuple(sorted((int(a), int(b)))), []).append(face_index)
    return result


def vertex_faces(tris: ArrayI) -> dict[int, set[int]]:
    result: dict[int, set[int]] = {}
    for face_index, tri in enumerate(np.asarray(tris, dtype=np.int32)):
        for vertex in tri:
            result.setdefault(int(vertex), set()).add(face_index)
    return result


def vertex_neighbors(tris: ArrayI) -> dict[int, set[int]]:
    result: dict[int, set[int]] = {}
    for tri in np.asarray(tris, dtype=np.int32):
        for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
            result.setdefault(int(a), set()).add(int(b))
            result.setdefault(int(b), set()).add(int(a))
    return result


def preflight_topology(tris: ArrayI) -> str | None:
    edges = edge_faces(tris)
    if any(len(faces) == 1 for faces in edges.values()):
        return "open_mesh_unsupported"
    if any(len(faces) != 2 for faces in edges.values()):
        return "non_manifold_edge"

    for edge, faces in edges.items():
        a, b = edge
        directions = []
        for face_index in faces:
            tri = list(map(int, tris[face_index]))
            directions.append(any(tri[i] == a and tri[(i + 1) % 3] == b for i in range(3)))
        if directions[0] == directions[1]:
            return "inconsistent_winding"

    incident = vertex_faces(tris)
    for vertex, face_ids in incident.items():
        remaining = set(face_ids)
        stack = [remaining.pop()]
        while stack:
            face_index = stack.pop()
            tri = set(map(int, tris[face_index]))
            connected = {
                other for other in remaining
                if len((tri & set(map(int, tris[other]))) - {vertex}) == 1
            }
            remaining -= connected
            stack.extend(connected)
        if remaining:
            return "non_manifold_vertex"
    return None


def link_condition_reason(tris: ArrayI, source: int, target: int) -> str | None:
    edge = tuple(sorted((source, target)))
    faces = edge_faces(tris).get(edge, [])
    if len(faces) != 2:
        return "topology_edge_incidence"
    neighbors = vertex_neighbors(tris)
    common = neighbors.get(source, set()) & neighbors.get(target, set())
    opposite = {
        int(vertex)
        for face_index in faces
        for vertex in tris[face_index]
        if int(vertex) not in (source, target)
    }
    return None if common == opposite else "topology_link_condition"


@dataclass(frozen=True)
class CollapseSimulation:
    tris: ArrayI
    removed_faces: tuple[int, ...]
    changed_old: ArrayI
    changed_new: ArrayI


def triangle_normals(verts: ArrayF, tris: ArrayI) -> ArrayF:
    points = np.asarray(verts, dtype=np.float64)[np.asarray(tris, dtype=np.int32)]
    normals = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])
    lengths = np.linalg.norm(normals, axis=1)
    normals[lengths > 0.0] /= lengths[lengths > 0.0, None]
    return normals


def simulate_collapse(verts: ArrayF, tris: ArrayI, source: int, target: int) -> tuple[CollapseSimulation | None, str | None]:
    reason = link_condition_reason(tris, source, target)
    if reason is not None:
        return None, reason

    kept: list[list[int]] = []
    removed: list[int] = []
    changed_old: list[list[int]] = []
    changed_new: list[list[int]] = []
    rewired_old: list[list[int]] = []
    for face_index, original in enumerate(np.asarray(tris, dtype=np.int32)):
        tri = list(map(int, original))
        if source in tri and target in tri:
            removed.append(face_index)
            changed_old.append(tri)
            continue
        updated = [target if vertex == source else vertex for vertex in tri]
        if source in tri:
            changed_old.append(tri)
            changed_new.append(updated)
            rewired_old.append(tri)
        if len(set(updated)) != 3:
            return None, "duplicate_or_degenerate"
        kept.append(updated)

    keys = [tuple(sorted(tri)) for tri in kept]
    if len(keys) != len(set(keys)):
        return None, "duplicate_or_degenerate"

    if changed_new:
        old_normals = triangle_normals(verts, _triangles_array(rewired_old))
        new_normals = triangle_normals(verts, _triangles_array(changed_new))
        if np.any(np.linalg.norm(new_normals, axis=1) <= 1e-14):
            return None, "duplicate_or_degenerate"
        if np.any(np.einsum("ij,ij->i", old_normals, new_normals) <= 0.0):
            return None, "normal_flip"

    return CollapseSimulation(
        tris=_triangles_array(kept),
        removed_faces=tuple(removed),
        changed_old=_triangles_array(changed_old),
        changed_new=_triangles_array(changed_new),
    ), None


def signed_volume(verts: ArrayF, tris: ArrayI, origin: ArrayF | None = None) -> float:
    points = np.asarray(verts, dtype=np.float64)[np.asarray(tris, dtype=np.int32)]
    if origin is not None:
        points = points - np.asarray(origin, dtype=np.float64)
    return float(np.einsum("ij,ij->i", points[:, 0], np.cross(points[:, 1], points[:, 2])).sum() / 6.0)


def bbox_diagonal(verts: ArrayF) -> float:
    verts = np.asarray(verts, dtype=np.float64)
    return float(np.linalg.norm(verts.max(axis=0) - verts.min(axis=0)))


def euler_characteristic(vertex_count: int, tris: ArrayI) -> int:
    used = len(set(map(int, np.asarray(tris).ravel())))
    return used - len(edge_faces(tris)) + len(tris)


def minimum_triangle_angle_deg(verts: ArrayF, tris: ArrayI) -> float:
    points = np.asarray(verts, dtype=np.float64)[np.asarray(tris, dtype=np.int32)]
    minimum = 180.0
    for tri in points:
        for index in range(3):
            u = tri[(index + 1) % 3] - tri[index]
            v = tri[(index + 2) % 3] - tri[index]
            cosine = np.dot(u, v) / (np.linalg.norm(u) * np.linalg.norm(v))
            minimum = min(minimum, float(np.degrees(np.arccos(np.clip(cosine, -1.0, 1.0)))))
    return minimum


@dataclass
class VolumeState:
    initial: float
    current: float
    denominator: float

    @classmethod
    def create(cls, initial: float, diagonal: float) -> "VolumeState":
        epsilon = 1e-12 * diagonal**3
        if abs(initial) <= epsilon:
            raise ValueError("initial_volume_too_small")
        return cls(initial=initial, current=initial, denominator=abs(initial))

    def evaluate(self, delta: float, local_limit: float, total_limit: float) -> tuple[str | None, float, float]:
        local = abs(delta) / self.denominator
        total = abs(self.current + delta - self.initial) / self.denominator
        tolerance = np.finfo(np.float64).eps * 8.0
        if local > local_limit + tolerance:
            return "local_volume_drift", local, total
        if total > total_limit + tolerance:
            return "total_volume_drift", local, total
        return None, local, total

    def accept(self, delta: float) -> None:
        self.current += delta


def subdivided_icosphere(level: int) -> tuple[ArrayF, ArrayI]:
    """Numpy-only midpoint-subdivided icosphere used by the open-mesh fixtures."""

    verts, tris = icosahedron()
    vertices = [vertex.copy() for vertex in verts]
    faces = [tuple(map(int, tri)) for tri in tris]
    for _ in range(int(level)):
        cache: dict[tuple[int, int], int] = {}

        def midpoint(a: int, b: int) -> int:
            edge = tuple(sorted((a, b)))
            if edge not in cache:
                point = (vertices[edge[0]] + vertices[edge[1]]) * 0.5
                point /= np.linalg.norm(point)
                cache[edge] = len(vertices)
                vertices.append(point)
            return cache[edge]

        subdivided = []
        for a, b, c in faces:
            ab, bc, ca = midpoint(a, b), midpoint(b, c), midpoint(c, a)
            subdivided.extend(((a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)))
        faces = subdivided
    return np.asarray(vertices, dtype=np.float64), _triangles_array(faces)


def subdivided_cube(divisions: int = 4) -> tuple[ArrayF, ArrayI]:
    """A cube whose faces are split into ``divisions`` x ``divisions`` quads.

    The canonical hard-surface fixture: every vertex is either a corner, a
    crease vertex sitting on a 90-degree edge, or a flat face vertex.  Corner
    and crease vertices are exactly the ones one-ring retriangulation cannot
    remove, because their ring folds onto itself in any planar projection.
    """

    divisions = int(divisions)
    if divisions < 1:
        raise ValueError("subdivided_cube needs at least one division per axis")

    steps = np.linspace(-1.0, 1.0, divisions + 1)
    points: list[tuple[float, float, float]] = []
    index_of: dict[tuple[float, float, float], int] = {}

    def vertex(point) -> int:
        key = tuple(round(float(value), 12) + 0.0 for value in point)
        if key not in index_of:
            index_of[key] = len(points)
            points.append(key)
        return index_of[key]

    # (fixed axis, fixed value, first spanned axis, second spanned axis).
    faces = []
    for axis in range(3):
        first, second = (axis + 1) % 3, (axis + 2) % 3
        for value in (-1.0, 1.0):
            for i in range(divisions):
                for j in range(divisions):
                    corners = []
                    for u, v in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)):
                        point = [0.0, 0.0, 0.0]
                        point[axis] = value
                        point[first] = float(steps[u])
                        point[second] = float(steps[v])
                        corners.append(vertex(point))
                    a, b, c, d = corners
                    faces.append((a, b, c))
                    faces.append((a, c, d))

    verts = np.asarray(points, dtype=np.float64)
    return verts, orient_outward(verts, _triangles_array(faces))


def flag_grid(columns: int = 8, rows: int = 6, amplitude: float = 0.25) -> tuple[ArrayF, ArrayI]:
    """A sine-displaced open sheet: the canonical 'no meaningful volume' input."""

    columns = int(columns)
    rows = int(rows)
    if columns < 1 or rows < 1:
        raise ValueError("flag_grid needs at least one cell per axis")
    xs = np.linspace(0.0, 1.0, columns + 1)
    ys = np.linspace(0.0, 0.6, rows + 1)
    grid_x, grid_y = np.meshgrid(xs, ys, indexing="ij")
    grid_z = float(amplitude) * np.sin(2.0 * np.pi * grid_x) * np.cos(np.pi * grid_y)
    verts = np.stack((grid_x, grid_y, grid_z), axis=-1).reshape((-1, 3)).astype(np.float64)

    def index(i: int, j: int) -> int:
        return i * (rows + 1) + j

    faces = []
    for i in range(columns):
        for j in range(rows):
            a, b, c, d = index(i, j), index(i + 1, j), index(i + 1, j + 1), index(i, j + 1)
            faces.extend(((a, b, c), (a, c, d)))
    return verts, _triangles_array(faces)


def open_cylinder(segments: int = 16, rings: int = 6, radius: float = 0.5, height: float = 2.0) -> tuple[ArrayF, ArrayI]:
    """An uncapped tube: two boundary loops, meaningful volume once capped."""

    segments = int(segments)
    rings = int(rings)
    if segments < 3 or rings < 1:
        raise ValueError("open_cylinder needs at least 3 segments and 1 ring")
    angles = np.linspace(0.0, 2.0 * np.pi, segments, endpoint=False)
    levels = np.linspace(-0.5 * height, 0.5 * height, rings + 1)
    verts = np.asarray(
        [
            (radius * np.cos(angle), radius * np.sin(angle), level)
            for level in levels
            for angle in angles
        ],
        dtype=np.float64,
    )

    def index(ring: int, segment: int) -> int:
        return ring * segments + (segment % segments)

    faces = []
    for ring in range(rings):
        for segment in range(segments):
            a = index(ring, segment)
            b = index(ring, segment + 1)
            c = index(ring + 1, segment + 1)
            d = index(ring + 1, segment)
            faces.extend(((a, b, c), (a, c, d)))
    return verts, _triangles_array(faces)


def sphere_with_holes(level: int = 2, hole_count: int = 1) -> tuple[ArrayF, ArrayI]:
    """A closed icosphere with ``hole_count`` well-separated faces punched out."""

    verts, tris = subdivided_icosphere(level)
    hole_count = int(hole_count)
    if hole_count < 1 or hole_count > len(tris) // 8:
        raise ValueError("hole_count must be positive and leave the sphere mostly intact")
    stride = len(tris) // hole_count
    removed: set[int] = set()
    blocked: set[int] = set()
    face_vertices = [set(map(int, tri)) for tri in tris]
    for slot in range(hole_count):
        for offset in range(stride):
            candidate = (slot * stride + offset) % len(tris)
            if candidate in blocked:
                continue
            removed.add(candidate)
            for other, vertices in enumerate(face_vertices):
                if vertices & face_vertices[candidate]:
                    blocked.add(other)
            break
        else:
            raise ValueError("could not place disjoint holes on this sphere")
    keep = [index for index in range(len(tris)) if index not in removed]
    return verts, tris[keep].copy()


def pinched_boundary() -> tuple[ArrayF, ArrayI]:
    """Two open triangles meeting at one vertex: four boundary edges on vertex 0."""

    verts = np.asarray(
        [[0, 0, 0], [1, 0, 0], [0, 1, 0], [-1, 0, 0], [0, -1, 0]],
        dtype=np.float64,
    )
    return verts, _triangles_array([(0, 1, 2), (0, 3, 4)])
