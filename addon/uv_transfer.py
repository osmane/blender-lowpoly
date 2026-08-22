from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from core.uv_transfer import UVLayerSnapshot, UVTransferResult


@dataclass(frozen=True)
class UVTransferStats:
    layer_name: str
    chart_count: int
    seam_edge_count: int
    guard_vertex_count: int
    transfer_corner_count: int
    transfer_seconds: float
    output_fingerprint: str


def capture_uv_layer(mesh, triangle_count: int) -> UVLayerSnapshot | None:
    if len(mesh.uv_layers) == 0:
        return None
    if len(mesh.uv_layers) != 1:
        raise ValueError("multiple_uv_layers_unsupported")
    layer = mesh.uv_layers[0]
    if len(mesh.polygons) != triangle_count or len(mesh.loops) != triangle_count * 3:
        raise ValueError("uv_layout_misaligned")

    flat = np.empty(len(mesh.loops) * 2, dtype=np.float32)
    layer.uv.foreach_get("vector", flat)
    loop_values = flat.reshape((-1, 2))
    aligned = np.empty((triangle_count, 3, 2), dtype=np.float32)
    for face_id, polygon in enumerate(mesh.polygons):
        if len(polygon.loop_indices) != 3:
            raise ValueError("uv_layout_misaligned")
        aligned[face_id] = loop_values[list(polygon.loop_indices)]
    return UVLayerSnapshot.create(
        layer.name,
        aligned,
        active=layer.active,
        active_render=layer.active_render,
        active_clone=layer.active_clone,
    )


def apply_uv_transfer(mesh, snapshot: UVLayerSnapshot, transfer: UVTransferResult) -> None:
    if len(mesh.polygons) != len(transfer.loop_uv) or len(mesh.loops) != transfer.corner_count:
        raise ValueError("uv_layout_misaligned")
    layer = mesh.uv_layers.new(name=snapshot.name)
    loop_values = np.empty((len(mesh.loops), 2), dtype=np.float32)
    for face_id, polygon in enumerate(mesh.polygons):
        if len(polygon.loop_indices) != 3:
            raise ValueError("uv_layout_misaligned")
        loop_values[list(polygon.loop_indices)] = transfer.loop_uv[face_id]
    layer.uv.foreach_set("vector", loop_values.reshape(-1))
    layer.active = snapshot.active
    layer.active_render = snapshot.active_render
    layer.active_clone = snapshot.active_clone


def validate_uv_transfer(mesh, expected: UVTransferResult) -> None:
    actual = capture_uv_layer(mesh, len(mesh.polygons))
    if actual is None or actual.fingerprint != expected.fingerprint:
        raise ValueError("uv_transfer_fingerprint_mismatch")
