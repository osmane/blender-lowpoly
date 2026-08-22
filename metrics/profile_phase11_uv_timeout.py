from __future__ import annotations

import argparse
import cProfile
import io
import json
import os
import pstats
import sys
import time
from pathlib import Path

import bpy


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import addon
from addon.uv_transfer import capture_uv_layer
from metrics.phase11_uv_fixture import FIXTURE_ID, build_uv_sphere, fixture_sha256
from metrics.run_phase11_uv_correctness import (
    configure,
    create_material,
    fresh_mesh,
    geometry_fingerprint,
)


def arguments():
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", required=True)
    parser.add_argument("--text", required=True)
    values = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(values)


def atomic_write(path: Path, value: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(value, encoding="utf-8", newline="\n")
    os.replace(temporary, path)


def main():
    args = arguments()
    verts, tris, loop_uv = build_uv_sphere()
    for candidate in list(bpy.data.objects):
        bpy.data.objects.remove(candidate, do_unlink=True)
    addon.register()
    try:
        material, _image = create_material()
        obj = fresh_mesh(None, verts, tris, loop_uv, material)
        configure("REMOVAL")
        profiler = cProfile.Profile()
        started = time.perf_counter()
        profiler.enable()
        result = set(bpy.ops.object.volulithe_optimize())
        profiler.disable()
        elapsed = time.perf_counter() - started
        if result != {"FINISHED"}:
            raise RuntimeError(f"profile operator failed: {result}")
        stream = io.StringIO()
        pstats.Stats(profiler, stream=stream).strip_dirs().sort_stats("cumulative").print_stats(40)
        text_path = Path(args.text).resolve()
        atomic_write(text_path, stream.getvalue())
        report = bpy.context.scene.volulithe_report
        uv = capture_uv_layer(obj.data, len(obj.data.polygons))
        payload = {
            "status": "diagnostic_only",
            "acceptance": False,
            "trigger": "phase11_benchmark_total_wall_timeout",
            "fixture_id": FIXTURE_ID,
            "fixture_sha256": fixture_sha256(),
            "primitive": "REMOVAL",
            "stage": "full_operator_profile",
            "elapsed_seconds": elapsed,
            "uv_transfer_seconds": float(report.uv_transfer_seconds),
            "accepted_operations": int(report.committed_removals),
            "final_triangles": int(report.final_triangles),
            "geometry_fingerprint": geometry_fingerprint(obj),
            "uv_fingerprint": uv.fingerprint,
            "profile_text": str(text_path),
        }
        atomic_write(
            Path(args.json).resolve(),
            json.dumps(payload, indent=2, sort_keys=True) + "\n",
        )
        print(json.dumps(payload, indent=2, sort_keys=True))
    finally:
        addon.unregister()


if __name__ == "__main__":
    main()
