from __future__ import annotations

import numpy as np


# Upper-triangular entries of a symmetric 4x4 matrix:
# 00, 01, 02, 03, 11, 12, 13, 22, 23, 33.
QUADRIC_SIZE = 10


def _pack_symmetric(matrix: np.ndarray) -> np.ndarray:
    return np.asarray(
        (
            matrix[0, 0],
            matrix[0, 1],
            matrix[0, 2],
            matrix[0, 3],
            matrix[1, 1],
            matrix[1, 2],
            matrix[1, 3],
            matrix[2, 2],
            matrix[2, 3],
            matrix[3, 3],
        ),
        dtype=np.float64,
    )


def unpack_quadric(quadric: np.ndarray) -> np.ndarray:
    packed = np.asarray(quadric, dtype=np.float64)
    if packed.shape != (QUADRIC_SIZE,):
        raise ValueError("quadric must have shape (10,)")
    matrix = np.empty((4, 4), dtype=np.float64)
    matrix[0] = (packed[0], packed[1], packed[2], packed[3])
    matrix[1] = (packed[1], packed[4], packed[5], packed[6])
    matrix[2] = (packed[2], packed[5], packed[7], packed[8])
    matrix[3] = (packed[3], packed[6], packed[8], packed[9])
    return matrix


def triangle_plane_quadric(points: np.ndarray) -> np.ndarray:
    points = np.asarray(points, dtype=np.float64)
    if points.shape != (3, 3):
        raise ValueError("triangle points must have shape (3, 3)")
    normal = np.cross(points[1] - points[0], points[2] - points[0])
    length = float(np.linalg.norm(normal))
    if not np.isfinite(length) or length <= 1e-14:
        raise ValueError("triangle is degenerate")
    normal /= length
    plane = np.append(normal, -np.dot(normal, points[0]))
    return _pack_symmetric(np.outer(plane, plane))


def compute_initial_quadrics(
    verts: np.ndarray,
    tris: np.ndarray,
    t_alive: np.ndarray | None = None,
) -> np.ndarray:
    verts = np.asarray(verts, dtype=np.float64)
    tris = np.asarray(tris, dtype=np.int32)
    if verts.ndim != 2 or verts.shape[1:] != (3,):
        raise ValueError("verts must have shape (N, 3)")
    if tris.ndim != 2 or tris.shape[1:] != (3,):
        raise ValueError("tris must have shape (M, 3)")
    if len(tris) and (int(tris.min()) < 0 or int(tris.max()) >= len(verts)):
        raise ValueError("triangle index is out of range")
    alive = np.ones(len(tris), dtype=bool) if t_alive is None else np.asarray(t_alive, dtype=bool)
    if alive.shape != (len(tris),):
        raise ValueError("t_alive must have shape (M,)")

    quadrics = np.zeros((len(verts), QUADRIC_SIZE), dtype=np.float64)
    for face_index in np.flatnonzero(alive):
        tri = tris[face_index]
        face_quadric = triangle_plane_quadric(verts[tri])
        for vertex in tri:
            quadrics[int(vertex)] += face_quadric
    return quadrics


def evaluate_quadric(quadric: np.ndarray, point: np.ndarray) -> float:
    point = np.asarray(point, dtype=np.float64)
    if point.shape != (3,):
        raise ValueError("point must have shape (3,)")
    homogeneous = np.append(point, 1.0)
    cost = float(homogeneous @ unpack_quadric(quadric) @ homogeneous)
    if cost < 0.0 and cost > -1e-12:
        return 0.0
    return cost


def directional_endpoint_cost(
    verts: np.ndarray,
    quadrics: np.ndarray,
    source: int,
    target: int,
) -> float:
    verts = np.asarray(verts, dtype=np.float64)
    quadrics = np.asarray(quadrics, dtype=np.float64)
    if quadrics.shape != (len(verts), QUADRIC_SIZE):
        raise ValueError("quadrics must have shape (N, 10)")
    if source == target or not (0 <= source < len(verts)) or not (0 <= target < len(verts)):
        raise ValueError("source and target must be distinct valid vertex indices")
    return evaluate_quadric(quadrics[source] + quadrics[target], verts[target])


def merge_vertex_quadrics(quadrics: np.ndarray, source: int, target: int) -> None:
    if quadrics.ndim != 2 or quadrics.shape[1:] != (QUADRIC_SIZE,):
        raise ValueError("quadrics must have shape (N, 10)")
    if source == target or not (0 <= source < len(quadrics)) or not (0 <= target < len(quadrics)):
        raise ValueError("source and target must be distinct valid vertex indices")
    quadrics[target] += quadrics[source]
