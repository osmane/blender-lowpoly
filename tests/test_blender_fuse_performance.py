"""Phase 6 P3: Blender-BVH end-to-end fuse measurements.

Run with Blender, not the system Python::

    blender --background --factory-startup \
      --python tests/test_blender_fuse_performance.py -- \
      --output <result.json>

The script deliberately depends only on the Phase 5 public engine surface so
the same file can be copied into a pre-Phase-6 index export for a true
before/after measurement.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys
import time


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np

from addon.bvh_ref import BlenderBVHReference
from core.contracts import SimplifyOptions
from core.simplify import simplify
from core.volume import VolumeState
from spike.phase0a_common import subdivided_cube, subdivided_icosphere


def _after_double_dash() -> list[str]:
    return sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []


def _fixture(name: str) -> tuple[np.ndarray, np.ndarray]:
    builders = {
        "cube4": lambda: subdivided_cube(4),
        "cube8": lambda: subdivided_cube(8),
        "sphere2": lambda: subdivided_icosphere(2),
        "sphere3": lambda: subdivided_icosphere(3),
    }
    verts, tris = builders[name]()
    return np.asarray(verts, dtype=np.float64), np.asarray(tris, dtype=np.int32)


def _mesh_sha256(mesh: tuple[np.ndarray, np.ndarray]) -> str:
    verts, tris = mesh
    return hashlib.sha256(
        np.asarray(verts, dtype="<f8").tobytes()
        + np.asarray(tris, dtype="<i4").tobytes()
    ).hexdigest()


class CountingReference:
    """Count surface-gate batches, points and Blender BVH wall time."""

    def __init__(self, verts: np.ndarray, tris: np.ndarray):
        self.delegate = BlenderBVHReference.from_mesh(verts, tris)
        self.queries = 0
        self.sampled_points = 0
        self.seconds = 0.0

    def nearest(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        self.queries += 1
        self.sampled_points += len(points)
        started = time.perf_counter()
        try:
            return self.delegate.nearest(points)
        finally:
            self.seconds += time.perf_counter() - started

    def nearest_matching_normals(
        self,
        points: np.ndarray,
        candidate_normals: np.ndarray,
        tie_tolerance: float,
    ) -> tuple[np.ndarray, np.ndarray]:
        self.queries += 1
        self.sampled_points += len(points)
        started = time.perf_counter()
        try:
            return self.delegate.nearest_matching_normals(
                points, candidate_normals, tie_tolerance
            )
        finally:
            self.seconds += time.perf_counter() - started


def _run(name: str, primitive: str) -> dict:
    verts, tris = _fixture(name)
    reference = CountingReference(verts, tris)
    options = SimplifyOptions(
        optimization_mode="VOLUME_LIMIT",
        simplify_primitive=primitive,
        preserve_surface_shape=True,
        max_local_volume_drift=0.005,
        max_total_volume_drift=0.05,
        max_surface_distance_ratio=0.02,
        max_normal_deviation_deg=45.0,
        min_triangle_angle_deg=5.0,
    )
    started = time.perf_counter()
    mesh, report = simplify(
        verts,
        tris,
        locked=None,
        reference=reference,
        volume_state=VolumeState.from_mesh(verts, tris),
        options=options,
    )
    seconds = time.perf_counter() - started
    return {
        "fixture": name,
        "primitive": primitive,
        "input_triangles": len(tris),
        "output_triangles": len(mesh[1]),
        "seconds": seconds,
        "bvh_seconds": reference.seconds,
        "bvh_fraction": reference.seconds / seconds if seconds else 0.0,
        "surface_gate_queries": reference.queries,
        "sampled_points": reference.sampled_points,
        "mesh_sha256": _mesh_sha256(mesh),
        "report": asdict(report),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--fixtures",
        nargs="+",
        choices=("cube4", "cube8", "sphere2", "sphere3"),
        default=("cube4", "sphere2", "sphere3"),
    )
    parser.add_argument(
        "--primitives",
        nargs="+",
        choices=("REMOVAL", "FUSE", "BOTH"),
        default=("REMOVAL", "FUSE", "BOTH"),
    )
    parser.add_argument("--output", required=True)
    args = parser.parse_args(_after_double_dash())

    records = []
    for fixture in args.fixtures:
        for primitive in args.primitives:
            print(f"Measuring {fixture}/{primitive}", flush=True)
            records.append(_run(fixture, primitive))

    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = {"status": "passed", "records": records}
    output.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": "passed", "output": str(output)}, indent=2))


if __name__ == "__main__":
    main()
