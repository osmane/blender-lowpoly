from __future__ import annotations

import hashlib
import math

import numpy as np


FIXTURE_ID = "phase11_uv_checker_sphere_256"
SEGMENTS = 16
INTERIOR_RINGS = 8


def build_uv_sphere(
    segments: int = SEGMENTS,
    interior_rings: int = INTERIOR_RINGS,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if segments < 3 or interior_rings < 2:
        raise ValueError("UV sphere requires at least 3 segments and 2 interior rings")
    verts: list[tuple[float, float, float]] = [(0.0, 0.0, 1.0)]
    for ring in range(1, interior_rings + 1):
        latitude = math.pi * ring / (interior_rings + 1)
        radius = math.sin(latitude)
        z = math.cos(latitude)
        for segment in range(segments):
            longitude = 2.0 * math.pi * segment / segments
            verts.append((radius * math.cos(longitude), radius * math.sin(longitude), z))
    south = len(verts)
    verts.append((0.0, 0.0, -1.0))

    def vertex(ring: int, segment: int) -> int:
        return 1 + (ring - 1) * segments + (segment % segments)

    tris: list[tuple[int, int, int]] = []
    for segment in range(segments):
        tris.append((0, vertex(1, segment + 1), vertex(1, segment)))
    for ring in range(1, interior_rings):
        for segment in range(segments):
            current = vertex(ring, segment)
            following = vertex(ring, segment + 1)
            lower = vertex(ring + 1, segment)
            lower_following = vertex(ring + 1, segment + 1)
            tris.append((current, following, lower_following))
            tris.append((current, lower_following, lower))
    for segment in range(segments):
        tris.append(
            (
                vertex(interior_rings, segment),
                vertex(interior_rings, segment + 1),
                south,
            )
        )

    vertices = np.asarray(verts, dtype=np.float64)
    triangles = np.asarray(tris, dtype=np.int32)
    loop_uv = np.empty((len(triangles), 3, 2), dtype=np.float32)

    def ring_segment(vertex_id: int) -> tuple[int | None, int | None]:
        if vertex_id in (0, south):
            return None, None
        value = vertex_id - 1
        return value // segments + 1, value % segments

    for face_id, tri in enumerate(triangles):
        u_values: list[float | None] = []
        v_values: list[float] = []
        for vertex_id in tri:
            ring, segment = ring_segment(int(vertex_id))
            if ring is None:
                u_values.append(None)
                v_values.append(1.0 if int(vertex_id) == 0 else 0.0)
            else:
                u_values.append(float(segment) / segments)
                v_values.append(1.0 - float(ring) / (interior_rings + 1))
        finite_u = [value for value in u_values if value is not None]
        if finite_u and max(finite_u) - min(finite_u) > 0.5:
            u_values = [
                None if value is None else (value + 1.0 if value < 0.5 else value)
                for value in u_values
            ]
            finite_u = [value for value in u_values if value is not None]
        pole_u = sum(finite_u) / len(finite_u)
        for corner in range(3):
            loop_uv[face_id, corner] = (
                pole_u if u_values[corner] is None else u_values[corner],
                v_values[corner],
            )

    assert vertices.shape == (2 + segments * interior_rings, 3)
    assert triangles.shape == (2 * segments * interior_rings, 3)
    return vertices, triangles, loop_uv


def fixture_sha256() -> str:
    verts, tris, loop_uv = build_uv_sphere()
    digest = hashlib.sha256()
    digest.update(FIXTURE_ID.encode("ascii"))
    digest.update(np.ascontiguousarray(verts, dtype="<f8").tobytes())
    digest.update(np.ascontiguousarray(tris, dtype="<i4").tobytes())
    digest.update(np.ascontiguousarray(loop_uv, dtype="<f4").tobytes())
    return digest.hexdigest()


def atlas_rgba() -> np.ndarray:
    width, height = 128, 64
    pixels = np.empty((height, width, 4), dtype=np.float32)
    colors = np.asarray(
        (
            (0.95, 0.08, 0.04, 1.0),
            (0.04, 0.80, 0.12, 1.0),
            (0.05, 0.18, 0.95, 1.0),
            (0.95, 0.75, 0.04, 1.0),
        ),
        dtype=np.float32,
    )
    for y in range(height):
        for x in range(width):
            quadrant = (2 if y >= height // 2 else 0) + (1 if x >= width // 2 else 0)
            color = colors[quadrant].copy()
            if (x - 2 * y) % 19 < 3:
                color[:3] = 1.0 - color[:3] * 0.35
            if x % 29 < 2:
                color[:3] *= 0.45
            pixels[y, x] = color
    return pixels
