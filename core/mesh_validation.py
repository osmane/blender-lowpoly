from __future__ import annotations

import numpy as np


def edge_faces(tris: np.ndarray) -> dict[tuple[int, int], list[int]]:
    result: dict[tuple[int, int], list[int]] = {}
    for face_index, tri in enumerate(np.asarray(tris, dtype=np.int32)):
        for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
            result.setdefault(tuple(sorted((int(a), int(b)))), []).append(face_index)
    return result


def topology_preflight(tris: np.ndarray) -> str | None:
    tris = np.asarray(tris, dtype=np.int32)
    edges = edge_faces(tris)
    if any(len(faces) == 1 for faces in edges.values()):
        return "open_mesh_unsupported"
    if any(len(faces) != 2 for faces in edges.values()):
        return "non_manifold_edge"
    for (a, b), faces in edges.items():
        directions = []
        for face_index in faces:
            tri = list(map(int, tris[face_index]))
            directions.append(any(tri[index] == a and tri[(index + 1) % 3] == b for index in range(3)))
        if directions[0] == directions[1]:
            return "inconsistent_winding"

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
