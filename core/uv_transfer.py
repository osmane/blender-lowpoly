from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

import numpy as np

from core.contracts import SimplifyProvenance


def _readonly(array: np.ndarray, *, dtype=None) -> np.ndarray:
    result = np.ascontiguousarray(array, dtype=dtype)
    result.setflags(write=False)
    return result


def uv_comparison_epsilon(loop_uv: np.ndarray) -> float:
    values = np.asarray(loop_uv, dtype=np.float32)
    maximum = 1.0 if values.size == 0 else max(1.0, float(np.max(np.abs(values))))
    return 8.0 * float(np.finfo(np.float32).eps) * maximum


def uv_fingerprint(
    name: str,
    loop_uv: np.ndarray,
    *,
    active: bool,
    active_render: bool,
    active_clone: bool,
) -> str:
    values = np.ascontiguousarray(loop_uv, dtype="<f4")
    digest = hashlib.sha256()
    encoded_name = name.encode("utf-8")
    digest.update(struct.pack("<I", len(encoded_name)))
    digest.update(encoded_name)
    digest.update(bytes((bool(active), bool(active_render), bool(active_clone))))
    digest.update(struct.pack("<I", values.ndim))
    digest.update(struct.pack(f"<{values.ndim}Q", *values.shape))
    digest.update(values.dtype.str.encode("ascii"))
    digest.update(values.tobytes(order="C"))
    return digest.hexdigest()


@dataclass(frozen=True)
class UVLayerSnapshot:
    name: str
    loop_uv: np.ndarray
    active: bool
    active_render: bool
    active_clone: bool
    fingerprint: str

    @classmethod
    def create(
        cls,
        name: str,
        loop_uv: np.ndarray,
        *,
        active: bool = True,
        active_render: bool = True,
        active_clone: bool = False,
    ) -> "UVLayerSnapshot":
        values = np.asarray(loop_uv, dtype=np.float32)
        if values.ndim != 3 or values.shape[1:] != (3, 2):
            raise ValueError("uv_layout_misaligned")
        if not np.isfinite(values).all():
            raise ValueError("uv_non_finite")
        values = _readonly(values, dtype=np.float32)
        return cls(
            str(name),
            values,
            bool(active),
            bool(active_render),
            bool(active_clone),
            uv_fingerprint(
                str(name),
                values,
                active=active,
                active_render=active_render,
                active_clone=active_clone,
            ),
        )


@dataclass(frozen=True)
class UVChartMap:
    face_chart_ids: np.ndarray
    seam_edges: tuple[tuple[int, int], ...]
    guard_vertices: np.ndarray
    vertex_chart_uv: Mapping[tuple[int, int], tuple[float, float]]
    comparison_epsilon: float

    @property
    def chart_count(self) -> int:
        return len(set(int(value) for value in self.face_chart_ids))


@dataclass(frozen=True)
class UVTransferResult:
    loop_uv: np.ndarray
    fingerprint: str
    corner_count: int
    cross_chart_face_count: int


def analyze_uv_charts(tris: np.ndarray, loop_uv: np.ndarray) -> UVChartMap:
    triangles = np.asarray(tris)
    values = np.asarray(loop_uv, dtype=np.float32)
    if triangles.ndim != 2 or triangles.shape[1:] != (3,):
        raise ValueError("triangles must have shape (F, 3)")
    if values.shape != (len(triangles), 3, 2):
        raise ValueError("uv_layout_misaligned")
    if not np.isfinite(values).all():
        raise ValueError("uv_non_finite")

    epsilon = uv_comparison_epsilon(values)
    edge_records: dict[
        tuple[int, int],
        list[tuple[int, tuple[float, float], tuple[float, float]]],
    ] = {}
    for face_id in range(len(triangles)):
        tri = triangles[face_id]
        face_uv = values[face_id]
        for corner in range(3):
            first_corner = corner
            second_corner = (corner + 1) % 3
            first = int(tri[first_corner])
            second = int(tri[second_corner])
            if first < second:
                edge = (first, second)
                first_uv = tuple(float(value) for value in face_uv[first_corner])
                second_uv = tuple(float(value) for value in face_uv[second_corner])
            else:
                edge = (second, first)
                first_uv = tuple(float(value) for value in face_uv[second_corner])
                second_uv = tuple(float(value) for value in face_uv[first_corner])
            edge_records.setdefault(edge, []).append((face_id, first_uv, second_uv))

    adjacency: list[set[int]] = [set() for _ in triangles]
    seam_edges: list[tuple[int, int]] = []
    seam_faces: set[int] = set()
    for edge in sorted(edge_records):
        records = sorted(edge_records[edge], key=lambda item: item[0])
        if len(records) == 1:
            # An open boundary is a chart border, but it does not split a face
            # component or add a second UV value by itself.
            continue
        if len(records) != 2:
            raise ValueError("non_manifold_edge")
        first, second = records
        discontinuous = any(
            abs(first[endpoint][axis] - second[endpoint][axis]) > epsilon
            for endpoint in (1, 2)
            for axis in (0, 1)
        )
        if discontinuous:
            seam_edges.append(edge)
            seam_faces.update((first[0], second[0]))
        else:
            adjacency[first[0]].add(second[0])
            adjacency[second[0]].add(first[0])

    face_chart_ids = np.full(len(triangles), -1, dtype=np.int64)
    for start in range(len(triangles)):
        if face_chart_ids[start] != -1:
            continue
        component: list[int] = []
        pending = [start]
        face_chart_ids[start] = start
        while pending:
            face_id = pending.pop()
            component.append(face_id)
            for neighbor in sorted(adjacency[face_id], reverse=True):
                if face_chart_ids[neighbor] == -1:
                    face_chart_ids[neighbor] = start
                    pending.append(neighbor)
        chart_id = min(component)
        face_chart_ids[component] = chart_id

    guard = np.zeros(
        0 if triangles.size == 0 else int(np.max(triangles)) + 1,
        dtype=bool,
    )
    for edge in seam_edges:
        guard[list(edge)] = True
    for face_id in sorted(seam_faces):
        guard[triangles[face_id]] = True

    vertex_chart_uv: dict[tuple[int, int], tuple[float, float]] = {}
    for face_id in range(len(triangles)):
        chart_id = int(face_chart_ids[face_id])
        for corner in range(3):
            key = (int(triangles[face_id, corner]), chart_id)
            uv = tuple(float(value) for value in values[face_id, corner])
            existing = vertex_chart_uv.get(key)
            if existing is not None and any(
                abs(existing[axis] - uv[axis]) > epsilon for axis in (0, 1)
            ):
                # Pole fans can legitimately carry several corner UVs for one
                # geometric vertex while the surrounding faces remain one
                # chart.  Every such discontinuity vertex and its incident
                # ring are locked above, so it can only occur on untouched
                # faces (whose exact corner values are copied by face slot).
                if not guard[key[0]]:
                    raise ValueError("uv_chart_mapping_ambiguous")
                continue
            vertex_chart_uv[key] = uv

    return UVChartMap(
        _readonly(face_chart_ids, dtype=np.int64),
        tuple(seam_edges),
        _readonly(guard, dtype=bool),
        MappingProxyType(dict(sorted(vertex_chart_uv.items()))),
        epsilon,
    )


def reconstruct_output_uv(
    source_tris: np.ndarray,
    output_tris: np.ndarray,
    snapshot: UVLayerSnapshot,
    chart_map: UVChartMap,
    provenance: SimplifyProvenance,
) -> UVTransferResult:
    triangles = np.asarray(source_tris)
    source_vertex_ids = provenance.source_vertex_ids
    face_slots = provenance.live_face_slots
    creation_ids = provenance.face_creation_pass_ids
    if not (
        len(source_vertex_ids.shape) == 1
        and face_slots.shape == creation_ids.shape
        and face_slots.ndim == 1
    ):
        raise ValueError("uv_layout_misaligned")

    # Provenance exposes compact output indices; translate each output corner
    # back to its stable source vertex before looking up chart UVs.
    compact_tris = np.asarray(output_tris)
    output_source_tris = source_vertex_ids[compact_tris]
    output_uv = np.empty((len(face_slots), 3, 2), dtype=np.float32)
    vertex_charts: dict[int, set[int]] = {}
    for vertex_id, chart_id in chart_map.vertex_chart_uv:
        vertex_charts.setdefault(int(vertex_id), set()).add(int(chart_id))

    for output_face in range(len(face_slots)):
        slot = int(face_slots[output_face])
        source_ids = output_source_tris[output_face]
        if int(creation_ids[output_face]) == -1:
            if not 0 <= slot < len(triangles):
                raise ValueError("uv_layout_misaligned")
            if not np.array_equal(triangles[slot], source_ids):
                raise ValueError("uv_face_orientation_mismatch")
            output_uv[output_face] = snapshot.loop_uv[slot]
            continue

        common = None
        for vertex_id in source_ids:
            charts = vertex_charts.get(int(vertex_id), set())
            common = set(charts) if common is None else common & charts
        if common is None or len(common) != 1:
            raise ValueError("uv_chart_mapping_ambiguous")
        chart_id = next(iter(common))
        for corner, vertex_id in enumerate(source_ids):
            try:
                output_uv[output_face, corner] = chart_map.vertex_chart_uv[
                    (int(vertex_id), chart_id)
                ]
            except KeyError as exc:
                raise ValueError("uv_chart_mapping_ambiguous") from exc

    output_uv = _readonly(output_uv, dtype=np.float32)
    return UVTransferResult(
        output_uv,
        uv_fingerprint(
            snapshot.name,
            output_uv,
            active=snapshot.active,
            active_render=snapshot.active_render,
            active_clone=snapshot.active_clone,
        ),
        int(output_uv.size // 2),
        0,
    )
