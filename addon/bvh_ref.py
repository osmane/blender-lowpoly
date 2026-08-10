from __future__ import annotations

import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree


class BlenderBVHReference:
    _NEAREST_CACHE_MAX_ENTRIES = 262_144

    def __init__(self, bvh: BVHTree):
        self._bvh = bvh
        self._nearest_cache: dict[
            tuple[float, float, float],
            tuple[float, tuple[float, float, float]],
        ] = {}

    @classmethod
    def from_mesh(cls, verts: np.ndarray, tris: np.ndarray) -> BlenderBVHReference:
        verts = np.asarray(verts, dtype=np.float64)
        tris = np.asarray(tris, dtype=np.int32)
        bvh = BVHTree.FromPolygons(
            [Vector(point) for point in verts],
            tris.tolist(),
            all_triangles=True,
        )
        return cls(bvh)

    def nearest(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        points = np.asarray(points, dtype=np.float64)
        if points.ndim != 2 or points.shape[1:] != (3,):
            raise ValueError("points must have shape (N, 3)")
        distances = np.empty(len(points), dtype=np.float64)
        normals = np.empty((len(points), 3), dtype=np.float64)
        for index, point in enumerate(points):
            key = tuple(map(float, point))
            cached = self._nearest_cache.get(key)
            if cached is not None:
                distances[index], normals[index] = cached
                continue
            nearest, normal, _face_index, distance = self._bvh.find_nearest(Vector(point))
            if nearest is None or normal is None or distance is None:
                raise ValueError("reference BVH nearest query returned no result")
            cached_distance = float(distance)
            cached_normal = tuple(map(float, normal))
            distances[index] = cached_distance
            normals[index] = cached_normal
            if len(self._nearest_cache) >= self._NEAREST_CACHE_MAX_ENTRIES:
                self._nearest_cache.clear()
            self._nearest_cache[key] = (cached_distance, cached_normal)
        return distances, normals

    def nearest_matching_normals(
        self,
        points: np.ndarray,
        candidate_normals: np.ndarray,
        tie_tolerance: float,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Resolve sharp-edge nearest-face ties toward the candidate face normal."""

        points = np.asarray(points, dtype=np.float64)
        candidate_normals = np.asarray(candidate_normals, dtype=np.float64)
        tolerance = float(tie_tolerance)
        if points.ndim != 2 or points.shape[1:] != (3,):
            raise ValueError("points must have shape (N, 3)")
        if candidate_normals.shape != points.shape:
            raise ValueError("candidate_normals must match points")
        if not np.isfinite(tolerance) or tolerance < 0.0:
            raise ValueError("tie_tolerance must be finite and non-negative")

        distances = np.empty(len(points), dtype=np.float64)
        normals = np.empty((len(points), 3), dtype=np.float64)
        float32_epsilon = float(np.finfo(np.float32).eps)
        for index, (point, candidate_normal) in enumerate(zip(points, candidate_normals)):
            nearest, normal, _face_index, distance = self._bvh.find_nearest(Vector(point))
            if nearest is None or normal is None or distance is None:
                raise ValueError("reference BVH nearest query returned no result")

            coordinate_scale = max(float(np.max(np.abs(point))), 1e-3)
            numeric_tolerance = 8.0 * float32_epsilon * coordinate_scale
            best_normal = normal
            best_dot = float(np.dot(candidate_normal, normal))
            if best_dot < 1.0 - 1e-12:
                tied = self._bvh.find_nearest_range(
                    Vector(point),
                    float(distance) + max(tolerance, numeric_tolerance),
                )
                for _position, tied_normal, _tied_face, _tied_distance in tied:
                    dot = float(np.dot(candidate_normal, tied_normal))
                    if dot > best_dot:
                        best_dot = dot
                        best_normal = tied_normal
            distances[index] = float(distance)
            normals[index] = best_normal
        return distances, normals
