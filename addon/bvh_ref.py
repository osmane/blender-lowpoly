from __future__ import annotations

import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree


class BlenderBVHReference:
    def __init__(self, bvh: BVHTree):
        self._bvh = bvh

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
            nearest, normal, _face_index, distance = self._bvh.find_nearest(Vector(point))
            if nearest is None or normal is None or distance is None:
                raise ValueError("reference BVH nearest query returned no result")
            distances[index] = float(distance)
            normals[index] = normal
        return distances, normals
