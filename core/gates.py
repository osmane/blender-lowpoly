from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from core.reference import ReferenceSurface
from core.topology import CollapseDelta, VertexRemovalPlan


ANGLE_TOLERANCE_DEG = 1e-10


def _mesh_arrays(verts: np.ndarray, tris: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    verts = np.asarray(verts, dtype=np.float64)
    tris = np.asarray(tris, dtype=np.int32)
    if verts.ndim != 2 or verts.shape[1:] != (3,):
        raise ValueError("verts must have shape (N, 3)")
    if tris.ndim != 2 or tris.shape[1:] != (3,):
        raise ValueError("tris must have shape (M, 3)")
    if not np.all(np.isfinite(verts)):
        raise ValueError("verts must be finite")
    if len(tris) and (int(tris.min()) < 0 or int(tris.max()) >= len(verts)):
        raise ValueError("triangle index is out of range")
    return verts, tris


def triangle_normals(verts: np.ndarray, tris: np.ndarray) -> np.ndarray:
    verts, tris = _mesh_arrays(verts, tris)
    points = verts[tris]
    normals = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])
    lengths = np.linalg.norm(normals, axis=1)
    if np.any(lengths <= 1e-14):
        raise ValueError("triangle is degenerate")
    return normals / lengths[:, None]


def normal_flip_reason(
    verts: np.ndarray,
    old_tris: np.ndarray,
    new_tris: np.ndarray,
) -> str | None:
    old_normals = triangle_normals(verts, old_tris)
    new_normals = triangle_normals(verts, new_tris)
    if old_normals.shape != new_normals.shape:
        raise ValueError("old_tris and new_tris must contain paired triangles")
    dots = np.einsum("ij,ij->i", old_normals, new_normals)
    return "normal_flip" if np.any(dots <= 0.0) else None


def collapse_normal_flip_reason(
    verts: np.ndarray,
    original_tris: np.ndarray,
    plan: CollapseDelta,
) -> str | None:
    faces = list(plan.rewired_faces)
    return normal_flip_reason(verts, np.asarray(original_tris)[faces], plan.rewired_tris)


def triangle_normal_from_rows(
    rows: Sequence[tuple[float, float, float]],
    tri: tuple[int, int, int],
) -> tuple[float, float, float]:
    """Unit normal of one triangle, without numpy dispatch.

    The arithmetic is written to match ``triangle_normals`` term by term --
    the same cross-product expansion, the same left-to-right norm, the same
    componentwise division -- because the fuse gate that reads it is contracted
    to keep its decisions bit-identical (Phase 6, B2).
    """

    a, b, c = tri
    pa = rows[a]
    pb = rows[b]
    pc = rows[c]
    ux, uy, uz = pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2]
    vx, vy, vz = pc[0] - pa[0], pc[1] - pa[1], pc[2] - pa[2]
    nx = uy * vz - uz * vy
    ny = uz * vx - ux * vz
    nz = ux * vy - uy * vx
    length = math.sqrt(nx * nx + ny * ny + nz * nz)
    if length <= 1e-14:
        raise ValueError("triangle is degenerate")
    return (nx / length, ny / length, nz / length)


def collapse_normal_flip_reason_from_rows(
    rows: Sequence[tuple[float, float, float]],
    old_normals: Sequence[tuple[float, float, float]],
    new_tris: Sequence[tuple[int, int, int]],
) -> str | None:
    """Row-kernel twin of ``collapse_normal_flip_reason``.

    ``old_normals`` is the paired normal of each rewired face *before* the
    merge.  A merge never moves a vertex, so those normals are the same for
    every target out of one source and the caller hoists them out of the scan
    (Phase 6, section 2.5).
    """

    if len(old_normals) != len(new_tris):
        raise ValueError("old_normals and new_tris must contain paired triangles")
    for old_normal, tri in zip(old_normals, new_tris):
        nx, ny, nz = triangle_normal_from_rows(rows, tri)
        if old_normal[0] * nx + old_normal[1] * ny + old_normal[2] * nz <= 0.0:
            return "normal_flip"
    return None


def minimum_triangle_angle_deg(verts: np.ndarray, tris: np.ndarray) -> float:
    verts, tris = _mesh_arrays(verts, tris)
    if len(tris) == 0:
        return 180.0
    points = verts[tris]
    minimum = 180.0
    for corner in range(3):
        first = points[:, (corner + 1) % 3] - points[:, corner]
        second = points[:, (corner + 2) % 3] - points[:, corner]
        denominator = np.linalg.norm(first, axis=1) * np.linalg.norm(second, axis=1)
        if np.any(denominator <= 1e-14):
            return 0.0
        cosine = np.einsum("ij,ij->i", first, second) / denominator
        angles = np.degrees(np.arccos(np.clip(cosine, -1.0, 1.0)))
        minimum = min(minimum, float(angles.min()))
    return minimum


def minimum_triangle_angle_from_rows(
    rows: Sequence[tuple[float, float, float]],
    tri_tuples: Sequence[tuple[int, int, int]],
) -> float:
    """Numpy-free equivalent of minimum_triangle_angle_deg for small patches."""

    if len(tri_tuples) == 0:
        return 180.0
    minimum = 180.0
    for a, b, c in tri_tuples:
        pa = rows[a]
        pb = rows[b]
        pc = rows[c]
        for p, q, r in ((pa, pb, pc), (pb, pc, pa), (pc, pa, pb)):
            ux, uy, uz = q[0] - p[0], q[1] - p[1], q[2] - p[2]
            vx, vy, vz = r[0] - p[0], r[1] - p[1], r[2] - p[2]
            denominator = math.sqrt(ux * ux + uy * uy + uz * uz) * math.sqrt(
                vx * vx + vy * vy + vz * vz
            )
            if denominator <= 1e-14:
                return 0.0
            cosine = (ux * vx + uy * vy + uz * vz) / denominator
            if cosine > 1.0:
                cosine = 1.0
            elif cosine < -1.0:
                cosine = -1.0
            angle = math.degrees(math.acos(cosine))
            if angle < minimum:
                minimum = angle
    return minimum


def point_segment_distance_from_rows(
    rows: Sequence[tuple[float, float, float]],
    point_id: int,
    start_id: int,
    end_id: int,
) -> float:
    """Distance from a vertex to the chord its two boundary neighbours span."""

    px, py, pz = rows[point_id]
    ax, ay, az = rows[start_id]
    bx, by, bz = rows[end_id]
    ux, uy, uz = bx - ax, by - ay, bz - az
    length_squared = ux * ux + uy * uy + uz * uz
    if length_squared <= 1e-28:
        dx, dy, dz = px - ax, py - ay, pz - az
        return math.sqrt(dx * dx + dy * dy + dz * dz)
    t = ((px - ax) * ux + (py - ay) * uy + (pz - az) * uz) / length_squared
    if t < 0.0:
        t = 0.0
    elif t > 1.0:
        t = 1.0
    dx = px - (ax + t * ux)
    dy = py - (ay + t * uy)
    dz = pz - (az + t * uz)
    return math.sqrt(dx * dx + dy * dy + dz * dz)


def boundary_chord_reason(
    rows: Sequence[tuple[float, float, float]],
    plan: VertexRemovalPlan,
    bbox_diagonal: float,
    max_boundary_distance_ratio: float,
) -> tuple[str | None, float]:
    """Visvalingam-style curve gate for a boundary-vertex removal.

    Returns the rejection reason and the measured distance ratio.  Interior
    removals carry no chord and are always accepted here.
    """

    if plan.boundary_chord is None:
        return None, 0.0
    cycle = plan.boundary_cycle
    return boundary_point_chord_reason(
        rows,
        int(plan.vertex_id),
        int(cycle[0]),
        int(cycle[-1]),
        bbox_diagonal,
        max_boundary_distance_ratio,
    )


def boundary_point_chord_reason(
    rows: Sequence[tuple[float, float, float]],
    vertex_id: int,
    first_boundary_neighbor: int,
    second_boundary_neighbor: int,
    bbox_diagonal: float,
    max_boundary_distance_ratio: float,
) -> tuple[str | None, float]:
    """Shared boundary-curve gate for removal and endpoint collapse."""

    diagonal = float(bbox_diagonal)
    limit = float(max_boundary_distance_ratio)
    if not np.isfinite(diagonal) or diagonal <= 0.0:
        raise ValueError("bbox_diagonal must be finite and positive")
    if not np.isfinite(limit) or not 0.0 <= limit <= 1.0:
        raise ValueError("max_boundary_distance_ratio must satisfy 0 <= value <= 1")
    distance = point_segment_distance_from_rows(
        rows,
        int(vertex_id),
        int(first_boundary_neighbor),
        int(second_boundary_neighbor),
    )
    ratio = distance / diagonal
    reason = (
        "boundary_chord_distance"
        if ratio > limit + float(np.finfo(np.float64).eps * 8.0)
        else None
    )
    return reason, ratio


def triangle_quality_reason(
    verts: np.ndarray,
    tris: np.ndarray,
    min_triangle_angle_deg: float,
) -> str | None:
    threshold = float(min_triangle_angle_deg)
    if not np.isfinite(threshold) or not 0.0 < threshold <= 60.0:
        raise ValueError("min_triangle_angle_deg must satisfy 0 < value <= 60")
    minimum = minimum_triangle_angle_deg(verts, tris)
    return "triangle_quality" if minimum < threshold - ANGLE_TOLERANCE_DEG else None


def collapse_triangle_quality_reason(
    verts: np.ndarray,
    plan: CollapseDelta,
    min_triangle_angle_deg: float,
) -> str | None:
    return triangle_quality_reason(verts, plan.rewired_tris, min_triangle_angle_deg)


def collapse_triangle_quality_reason_from_rows(
    rows: Sequence[tuple[float, float, float]],
    new_tris: Sequence[tuple[int, int, int]],
    min_triangle_angle_deg: float,
) -> str | None:
    """Row-kernel twin of ``collapse_triangle_quality_reason``.

    ``math.isfinite`` rather than ``np.isfinite`` on purpose: the numpy call
    dispatches on a Python float and this gate runs once per one-ring target.
    """

    threshold = float(min_triangle_angle_deg)
    if not math.isfinite(threshold) or not 0.0 < threshold <= 60.0:
        raise ValueError("min_triangle_angle_deg must satisfy 0 < value <= 60")
    minimum = minimum_triangle_angle_from_rows(rows, new_tris)
    return "triangle_quality" if minimum < threshold - ANGLE_TOLERANCE_DEG else None


def vertex_removal_triangle_quality_reason(
    verts: np.ndarray,
    plan: VertexRemovalPlan,
    min_triangle_angle_deg: float,
    vert_rows: Sequence[tuple[float, float, float]] | None = None,
) -> str | None:
    if vert_rows is not None and plan.triangulation_key:
        threshold = float(min_triangle_angle_deg)
        if not np.isfinite(threshold) or not 0.0 < threshold <= 60.0:
            raise ValueError("min_triangle_angle_deg must satisfy 0 < value <= 60")
        minimum = minimum_triangle_angle_from_rows(vert_rows, plan.triangulation_key)
        return "triangle_quality" if minimum < threshold - ANGLE_TOLERANCE_DEG else None
    return triangle_quality_reason(verts, plan.new_tris, min_triangle_angle_deg)


def adaptive_barycentric_samples(
    verts: np.ndarray,
    tris: np.ndarray,
    distance_threshold: float,
) -> tuple[np.ndarray, np.ndarray]:
    verts, tris = _mesh_arrays(verts, tris)
    threshold = float(distance_threshold)
    if not np.isfinite(threshold) or threshold <= 0.0:
        raise ValueError("distance_threshold must be finite and positive")

    sample_blocks = []
    normal_blocks = []
    normals = triangle_normals(verts, tris)
    for tri, normal in zip(verts[tris], normals):
        edge_lengths = (
            np.linalg.norm(tri[1] - tri[0]),
            np.linalg.norm(tri[2] - tri[1]),
            np.linalg.norm(tri[0] - tri[2]),
        )
        subdivisions = max(1, int(np.ceil(max(edge_lengths) / threshold)))
        barycentric = np.asarray(
            [
                (1.0 - i / subdivisions - j / subdivisions, i / subdivisions, j / subdivisions)
                for i in range(subdivisions + 1)
                for j in range(subdivisions + 1 - i)
            ],
            dtype=np.float64,
        )
        sample_blocks.append(barycentric @ tri)
        normal_blocks.append(np.repeat(normal[None, :], len(barycentric), axis=0))
    if not sample_blocks:
        return np.empty((0, 3), dtype=np.float64), np.empty((0, 3), dtype=np.float64)
    return np.concatenate(sample_blocks), np.concatenate(normal_blocks)


@dataclass(frozen=True)
class SurfaceEvaluation:
    rejection_reason: str | None
    sample_count: int
    max_surface_distance: float
    max_normal_deviation_deg: float


def measure_surface_distance_ratio(
    verts: np.ndarray,
    tris: np.ndarray,
    reference: ReferenceSurface,
    bbox_diagonal: float,
    sampling_distance_ratio: float,
) -> float:
    """Measure deterministic sampled distance without running normal/tie gates."""

    diagonal = float(bbox_diagonal)
    ratio = float(sampling_distance_ratio)
    if not np.isfinite(diagonal) or diagonal <= 0.0:
        raise ValueError("bbox_diagonal must be finite and positive")
    if not np.isfinite(ratio) or ratio <= 0.0:
        raise ValueError("sampling_distance_ratio must be finite and positive")
    points, _normals = adaptive_barycentric_samples(verts, tris, diagonal * ratio)
    distances, _reference_normals = reference.nearest(points)
    distances = np.asarray(distances, dtype=np.float64)
    if distances.shape != (len(points),) or not np.all(np.isfinite(distances)):
        raise ValueError("reference nearest distances have invalid shape or values")
    if np.any(distances < 0.0):
        raise ValueError("reference distances must be non-negative")
    return float(distances.max(initial=0.0) / diagonal)


def evaluate_surface_patch(
    verts: np.ndarray,
    tris: np.ndarray,
    reference: ReferenceSurface,
    bbox_diagonal: float,
    max_surface_distance_ratio: float,
    max_normal_deviation_deg: float,
) -> SurfaceEvaluation:
    diagonal = float(bbox_diagonal)
    distance_ratio = float(max_surface_distance_ratio)
    normal_limit = float(max_normal_deviation_deg)
    if not all(np.isfinite(value) for value in (diagonal, distance_ratio, normal_limit)):
        raise ValueError("surface gate inputs must be finite")
    if diagonal < 0.0 or not 0.0 <= distance_ratio <= 1.0:
        raise ValueError("bbox diagonal must be non-negative and distance ratio must be within [0, 1]")
    if not 0.0 <= normal_limit <= 180.0:
        raise ValueError("max_normal_deviation_deg must satisfy 0 <= value <= 180")
    _verts, tris = _mesh_arrays(verts, tris)
    if len(tris) == 0:
        return SurfaceEvaluation(None, 0, 0.0, 0.0)

    distance_limit = distance_ratio * diagonal
    if distance_limit == 0.0:
        # A finite grid cannot establish exact coincidence over a changed triangle.
        return SurfaceEvaluation("surface_distance", 0, np.inf, 0.0)
    normal_tie_tolerance = float(
        8.0 * np.finfo(np.float32).eps * max(diagonal, 1e-3)
    )
    surface_triangle_metrics = getattr(reference, "surface_triangle_metrics", None)
    if callable(surface_triangle_metrics):
        # Blender's immutable BVH adapter can memoize exact per-triangle sample
        # metrics. Aggregating maxima is equivalent to evaluating the same
        # concatenated sample arrays, while the generic path stays unchanged.
        sample_count = 0
        max_distance = 0.0
        max_normal = 0.0
        for tri in tris:
            count, triangle_distance, triangle_normal = surface_triangle_metrics(
                _verts[tri],
                distance_limit,
                normal_tie_tolerance,
            )
            count = int(count)
            triangle_distance = float(triangle_distance)
            triangle_normal = float(triangle_normal)
            if count < 0 or not np.isfinite(triangle_distance) or triangle_distance < 0.0:
                raise ValueError("surface triangle distance metrics are invalid")
            if not np.isfinite(triangle_normal) or triangle_normal < 0.0:
                raise ValueError("surface triangle normal metrics are invalid")
            sample_count += count
            max_distance = max(max_distance, triangle_distance)
            max_normal = max(max_normal, triangle_normal)
        distance_tolerance = float(np.finfo(np.float64).eps * 8.0 * max(1.0, diagonal))
        if max_distance > distance_limit + distance_tolerance:
            return SurfaceEvaluation("surface_distance", sample_count, max_distance, 0.0)
        reason = (
            "normal_deviation"
            if max_normal > normal_limit + ANGLE_TOLERANCE_DEG
            else None
        )
        return SurfaceEvaluation(reason, sample_count, max_distance, max_normal)

    points, candidate_normals = adaptive_barycentric_samples(verts, tris, distance_limit)
    nearest_matching_normals = getattr(reference, "nearest_matching_normals", None)
    if callable(nearest_matching_normals):
        distances, reference_normals = nearest_matching_normals(
            points,
            candidate_normals,
            normal_tie_tolerance,
        )
    else:
        distances, reference_normals = reference.nearest(points)
    distances = np.asarray(distances, dtype=np.float64)
    reference_normals = np.asarray(reference_normals, dtype=np.float64)
    if distances.shape != (len(points),) or reference_normals.shape != points.shape:
        raise ValueError("reference nearest result has invalid shape")
    if not np.all(np.isfinite(distances)) or not np.all(np.isfinite(reference_normals)):
        raise ValueError("reference nearest result must be finite")
    if np.any(distances < 0.0):
        raise ValueError("reference distances must be non-negative")

    max_distance = float(distances.max(initial=0.0))
    distance_tolerance = float(np.finfo(np.float64).eps * 8.0 * max(1.0, diagonal))
    if max_distance > distance_limit + distance_tolerance:
        return SurfaceEvaluation("surface_distance", len(points), max_distance, 0.0)

    reference_lengths = np.linalg.norm(reference_normals, axis=1)
    if np.any(reference_lengths <= 1e-14):
        raise ValueError("reference normals must be non-zero")
    reference_normals = reference_normals / reference_lengths[:, None]
    cosines = np.einsum("ij,ij->i", candidate_normals, reference_normals)
    angles = np.degrees(np.arccos(np.clip(cosines, -1.0, 1.0)))
    max_normal = float(angles.max(initial=0.0))
    reason = "normal_deviation" if max_normal > normal_limit + ANGLE_TOLERANCE_DEG else None
    return SurfaceEvaluation(reason, len(points), max_distance, max_normal)


def evaluate_collapse_surface(
    verts: np.ndarray,
    plan: CollapseDelta,
    reference: ReferenceSurface,
    bbox_diagonal: float,
    max_surface_distance_ratio: float,
    max_normal_deviation_deg: float,
) -> SurfaceEvaluation:
    return evaluate_surface_patch(
        verts,
        plan.rewired_tris,
        reference,
        bbox_diagonal,
        max_surface_distance_ratio,
        max_normal_deviation_deg,
    )


def evaluate_vertex_removal_surface(
    verts: np.ndarray,
    plan: VertexRemovalPlan,
    reference: ReferenceSurface,
    bbox_diagonal: float,
    max_surface_distance_ratio: float,
    max_normal_deviation_deg: float,
) -> SurfaceEvaluation:
    return evaluate_surface_patch(
        verts,
        plan.new_tris,
        reference,
        bbox_diagonal,
        max_surface_distance_ratio,
        max_normal_deviation_deg,
    )
