from __future__ import annotations

import numpy as np


def edge_faces(tris: np.ndarray) -> dict[tuple[int, int], list[int]]:
    result: dict[tuple[int, int], list[int]] = {}
    for face_index, tri in enumerate(np.asarray(tris, dtype=np.int32)):
        for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
            result.setdefault(tuple(sorted((int(a), int(b)))), []).append(face_index)
    return result


def boundary_directed_edges(tris: np.ndarray) -> dict[int, int]:
    """Map every boundary vertex to its successor along the incident face winding.

    A boundary edge carries exactly one face, so the face fixes a direction
    ``a -> b`` for it.  On an orientable manifold-with-boundary these directed
    edges partition into disjoint cycles, which is what :func:`boundary_loops`
    walks.  The map is also the cheapest witness for the boundary incidence
    rule: a vertex with more than two boundary edges collides in ``successor``
    or ``predecessor``.
    """

    tris = np.asarray(tris, dtype=np.int32)
    successor: dict[int, int] = {}
    predecessor: dict[int, int] = {}
    for edge, faces in edge_faces(tris).items():
        if len(faces) != 1:
            continue
        a, b = edge
        tri = list(map(int, tris[faces[0]]))
        directed = None
        for index in range(3):
            start, end = tri[index], tri[(index + 1) % 3]
            if (start, end) == (a, b) or (start, end) == (b, a):
                directed = (start, end)
                break
        if directed is None:
            raise ValueError("boundary edge is not carried by its incident face")
        start, end = directed
        if start in successor or end in predecessor:
            raise ValueError("boundary_non_manifold")
        successor[start] = end
        predecessor[end] = start
    if set(successor) != set(predecessor):
        raise ValueError("boundary_non_manifold")
    return successor


def boundary_loops(tris: np.ndarray) -> list[tuple[int, ...]]:
    """Return the boundary cycles of ``tris`` in face-winding direction.

    Every loop is rotated to start at its smallest vertex and the loop list is
    sorted, so the result is a deterministic function of the triangle set.
    Complexity is ``O(E)``: one hash-map pass to find single-faced edges and one
    walk over the directed boundary edges.
    """

    successor = boundary_directed_edges(tris)
    loops: list[tuple[int, ...]] = []
    visited: set[int] = set()
    for start in sorted(successor):
        if start in visited:
            continue
        cycle = [start]
        visited.add(start)
        current = successor[start]
        while current != start:
            if current in visited:
                raise ValueError("boundary_non_manifold")
            visited.add(current)
            cycle.append(current)
            current = successor[current]
        offset = cycle.index(min(cycle))
        loops.append(tuple(cycle[offset:] + cycle[:offset]))
    loops.sort()
    return loops


def boundary_vertex_mask(tris: np.ndarray, vertex_count: int) -> np.ndarray:
    """Return a shape-``(vertex_count,)`` bool mask of boundary vertices."""

    vertex_count = int(vertex_count)
    if vertex_count < 0:
        raise ValueError("vertex_count must be non-negative")
    mask = np.zeros(vertex_count, dtype=bool)
    for edge, faces in edge_faces(tris).items():
        if len(faces) != 1:
            continue
        for vertex in edge:
            if not 0 <= vertex < vertex_count:
                raise ValueError("boundary vertex index is out of range")
            mask[vertex] = True
    return mask


def topology_preflight(tris: np.ndarray, allow_boundary: bool = False) -> str | None:
    tris = np.asarray(tris, dtype=np.int32)
    edges = edge_faces(tris)
    if not allow_boundary and any(len(faces) == 1 for faces in edges.values()):
        return "open_mesh_unsupported"
    if allow_boundary:
        if any(len(faces) not in (1, 2) for faces in edges.values()):
            return "non_manifold_edge"
    elif any(len(faces) != 2 for faces in edges.values()):
        return "non_manifold_edge"
    for (a, b), faces in edges.items():
        if len(faces) != 2:
            continue
        directions = []
        for face_index in faces:
            tri = list(map(int, tris[face_index]))
            directions.append(any(tri[index] == a and tri[(index + 1) % 3] == b for index in range(3)))
        if directions[0] == directions[1]:
            return "inconsistent_winding"
    if allow_boundary:
        try:
            boundary_directed_edges(tris)
        except ValueError as exc:
            if str(exc) == "boundary_non_manifold":
                return "boundary_non_manifold"
            raise

    incident: dict[int, set[int]] = {}
    for face_index, tri in enumerate(tris):
        for vertex in tri:
            incident.setdefault(int(vertex), set()).add(face_index)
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
