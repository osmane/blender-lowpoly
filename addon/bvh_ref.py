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
        self._surface_triangle_cache: dict[bytes, tuple[int, float, float]] = {}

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
            distances[index], normals[index] = self._nearest_one(point, key)
        return distances, normals

    def _nearest_one(
        self,
        point: np.ndarray,
        key: tuple[float, float, float],
    ) -> tuple[float, tuple[float, float, float]]:
        cached = self._nearest_cache.get(key)
        if cached is not None:
            return cached
        nearest, normal, _face_index, distance = self._bvh.find_nearest(Vector(point))
        if nearest is None or normal is None or distance is None:
            raise ValueError("reference BVH nearest query returned no result")
        result = (float(distance), tuple(map(float, normal)))
        if len(self._nearest_cache) >= self._NEAREST_CACHE_MAX_ENTRIES:
            self._nearest_cache.clear()
        self._nearest_cache[key] = result
        return result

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
        numeric_tolerances = (
            8.0
            * float32_epsilon
            * np.maximum(np.max(np.abs(points), axis=1), 1e-3)
        )
        find_nearest = self._bvh.find_nearest
        find_nearest_range = self._bvh.find_nearest_range
        for index, (point, candidate_normal) in enumerate(zip(points, candidate_normals)):
            point_vector = Vector(point)
            nearest, normal, _face_index, distance = find_nearest(point_vector)
            if nearest is None or normal is None or distance is None:
                raise ValueError("reference BVH nearest query returned no result")
            best_normal = normal
            best_dot = float(np.dot(candidate_normal, normal))
            if best_dot < 1.0 - 1e-12:
                tied = find_nearest_range(
                    point_vector,
                    float(distance) + max(tolerance, float(numeric_tolerances[index])),
                )
                for _position, tied_normal, _tied_face, _tied_distance in tied:
                    dot = float(np.dot(candidate_normal, tied_normal))
                    if dot > best_dot:
                        best_dot = dot
                        best_normal = tied_normal
            distances[index] = float(distance)
            normals[index] = best_normal
        return distances, normals

    def surface_triangle_metrics(
        self,
        triangle_verts: np.ndarray,
        sampling_distance: float,
        tie_tolerance: float,
    ) -> tuple[int, float, float]:
        """Return exact sampled metrics, cached by one oriented triangle."""

        triangle = np.asarray(triangle_verts, dtype=np.float64)
        sampling_distance = float(sampling_distance)
        tie_tolerance = float(tie_tolerance)
        if triangle.shape != (3, 3):
            raise ValueError("triangle_verts must have shape (3, 3)")
        key = (
            np.asarray(triangle, dtype="<f8").tobytes()
            + np.asarray((sampling_distance, tie_tolerance), dtype="<f8").tobytes()
        )
        cached = self._surface_triangle_cache.get(key)
        if cached is not None:
            return cached

        from core.gates import adaptive_barycentric_samples

        local_tris = np.asarray(((0, 1, 2),), dtype=np.int32)
        points, candidate_normals = adaptive_barycentric_samples(
            triangle,
            local_tris,
            sampling_distance,
        )
        distances, reference_normals = self.nearest_matching_normals(
            points,
            candidate_normals,
            tie_tolerance,
        )
        if distances.shape != (len(points),) or reference_normals.shape != points.shape:
            raise ValueError("reference nearest result has invalid shape")
        if not np.all(np.isfinite(distances)) or not np.all(np.isfinite(reference_normals)):
            raise ValueError("reference nearest result must be finite")
        if np.any(distances < 0.0):
            raise ValueError("reference distances must be non-negative")
        reference_lengths = np.linalg.norm(reference_normals, axis=1)
        if np.any(reference_lengths <= 1e-14):
            raise ValueError("reference normals must be non-zero")
        normalized_reference = reference_normals / reference_lengths[:, None]
        cosines = np.einsum("ij,ij->i", candidate_normals, normalized_reference)
        angles = np.degrees(np.arccos(np.clip(cosines, -1.0, 1.0)))
        result = (
            len(points),
            float(distances.max(initial=0.0)),
            float(angles.max(initial=0.0)),
        )
        if len(self._surface_triangle_cache) >= self._NEAREST_CACHE_MAX_ENTRIES:
            self._surface_triangle_cache.clear()
        self._surface_triangle_cache[key] = result
        return result
