"""Exact brute-force nearest-surface reference for Blender-free open-mesh tests."""

from __future__ import annotations

import numpy as np


class BruteForceReference:
    """Point-to-triangle nearest queries over an immutable triangle soup.

    Ericson's region test, vectorised over (points x triangles).  Slow but
    exact, which is what the surface gate needs when there is no BVH available.
    """

    def __init__(self, verts: np.ndarray, tris: np.ndarray):
        verts = np.asarray(verts, dtype=np.float64)
        tris = np.asarray(tris, dtype=np.int32)
        self.points = verts[tris].copy()
        normals = np.cross(
            self.points[:, 1] - self.points[:, 0],
            self.points[:, 2] - self.points[:, 0],
        )
        lengths = np.linalg.norm(normals, axis=1)
        if np.any(lengths <= 1e-14):
            raise ValueError("reference mesh has a degenerate triangle")
        self.normals = normals / lengths[:, None]
        self.query_count = 0

    def _closest(self, query: np.ndarray) -> np.ndarray:
        a = self.points[None, :, 0]
        b = self.points[None, :, 1]
        c = self.points[None, :, 2]
        ab = b - a
        ac = c - a
        p = np.asarray(query, dtype=np.float64)[:, None, :]
        ap = p - a

        d1 = np.einsum("ptk,ptk->pt", ab, ap)
        d2 = np.einsum("ptk,ptk->pt", ac, ap)
        bp = p - b
        d3 = np.einsum("ptk,ptk->pt", ab, bp)
        d4 = np.einsum("ptk,ptk->pt", ac, bp)
        cp = p - c
        d5 = np.einsum("ptk,ptk->pt", ab, cp)
        d6 = np.einsum("ptk,ptk->pt", ac, cp)

        vc = d1 * d4 - d3 * d2
        vb = d5 * d2 - d1 * d6
        va = d3 * d6 - d5 * d4
        denominator = va + vb + vc
        with np.errstate(divide="ignore", invalid="ignore"):
            v_face = np.where(denominator != 0.0, vb / denominator, 0.0)
            w_face = np.where(denominator != 0.0, vc / denominator, 0.0)
            v_ab = np.where(d1 != d3, d1 / (d1 - d3), 0.0)
            w_ac = np.where(d2 != d6, d2 / (d2 - d6), 0.0)
            bc_denominator = (d4 - d3) + (d5 - d6)
            w_bc = np.where(bc_denominator != 0.0, (d4 - d3) / bc_denominator, 0.0)

        closest = a + v_face[..., None] * ab + w_face[..., None] * ac
        closest = np.where(
            ((vc <= 0.0) & (d1 >= 0.0) & (d3 <= 0.0))[..., None],
            a + np.clip(v_ab, 0.0, 1.0)[..., None] * ab,
            closest,
        )
        closest = np.where(
            ((vb <= 0.0) & (d2 >= 0.0) & (d6 <= 0.0))[..., None],
            a + np.clip(w_ac, 0.0, 1.0)[..., None] * ac,
            closest,
        )
        closest = np.where(
            ((va <= 0.0) & ((d4 - d3) >= 0.0) & ((d5 - d6) <= 0.0))[..., None],
            b + np.clip(w_bc, 0.0, 1.0)[..., None] * (c - b),
            closest,
        )
        closest = np.where(((d1 <= 0.0) & (d2 <= 0.0))[..., None], a, closest)
        closest = np.where(((d3 >= 0.0) & (d4 <= d3))[..., None], b, closest)
        closest = np.where(((d6 >= 0.0) & (d5 <= d6))[..., None], c, closest)
        return closest

    def nearest_matching_normals(
        self,
        points: np.ndarray,
        candidate_normals: np.ndarray,
        tie_tolerance: float,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Resolve sharp-edge nearest-face ties toward the candidate normal.

        Mirrors :meth:`addon.bvh_ref.BlenderBVHReference.nearest_matching_normals`.
        Without it every merge along a 90-degree crease samples a point that is
        equidistant from two planes, draws whichever plane the query happens to
        return, and gets rejected at ``normal_deviation = 90``.
        """

        points = np.asarray(points, dtype=np.float64)
        candidate_normals = np.asarray(candidate_normals, dtype=np.float64)
        tolerance = float(tie_tolerance)
        if candidate_normals.shape != points.shape:
            raise ValueError("candidate_normals must match points")
        if not np.isfinite(tolerance) or tolerance < 0.0:
            raise ValueError("tie_tolerance must be finite and non-negative")
        if len(points) == 0:
            return np.empty(0, dtype=np.float64), np.empty((0, 3), dtype=np.float64)

        self.query_count += len(points)
        closest = self._closest(points)
        distances = np.linalg.norm(closest - points[:, None, :], axis=2)
        best = distances.min(axis=1)
        scale = np.maximum(np.abs(points).max(axis=1), 1e-3)
        numeric_tolerance = 8.0 * float(np.finfo(np.float32).eps) * scale
        limit = best + np.maximum(tolerance, numeric_tolerance)
        alignment = candidate_normals @ self.normals.T
        winner = np.argmax(
            np.where(distances <= limit[:, None], alignment, -np.inf),
            axis=1,
        )
        return best.copy(), self.normals[winner].copy()

    def nearest(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        points = np.asarray(points, dtype=np.float64)
        if len(points) == 0:
            return np.empty(0, dtype=np.float64), np.empty((0, 3), dtype=np.float64)
        self.query_count += len(points)
        closest = self._closest(points)
        distances = np.linalg.norm(closest - points[:, None, :], axis=2)
        winner = np.argmin(distances, axis=1)
        rows = np.arange(len(points))
        return distances[rows, winner].copy(), self.normals[winner].copy()
