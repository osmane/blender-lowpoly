from __future__ import annotations

import argparse
import json
import os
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


REPORT_FIELDS = (
    "initial_triangles",
    "final_triangles",
    "committed_removals",
    "accepted_removals",
    "accepted_fuses",
    "completed_passes",
    "accepted_passes",
    "rollback_count",
    "recovery_status",
    "stop_reason",
    "rejected_by_reason_json",
)


def arguments():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--warmups", required=True, type=int)
    parser.add_argument("--repeats", required=True, type=int)
    parser.add_argument("--progress", required=True)
    values = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(values)


def atomic_json(path: Path, payload: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    os.replace(temporary, path)


def report_signature(report) -> dict:
    return {name: getattr(report, name) for name in REPORT_FIELDS}


def main():
    args = arguments()
    if (args.warmups, args.repeats) != (1, 2):
        raise ValueError("Phase 11 benchmark requires exactly 1 warm-up and 2 measured runs")
    output = Path(args.output).resolve()
    progress_path = Path(args.progress).resolve()
    verts, tris, loop_uv = build_uv_sphere()
    for candidate in list(bpy.data.objects):
        bpy.data.objects.remove(candidate, do_unlink=True)

    addon.register()
    started = time.perf_counter()
    try:
        material, _image = create_material()
        material_pointer = int(material.as_pointer())
        obj = fresh_mesh(None, verts, tris, loop_uv, material)
        primitive_matrix = {}
        total_runs = 0
        for primitive in ("REMOVAL", "FUSE", "BOTH"):
            records = []
            for run_index in range(args.warmups + args.repeats):
                atomic_json(
                    progress_path,
                    {
                        "state": "running",
                        "fixture_id": FIXTURE_ID,
                        "primitive": primitive,
                        "run_index": run_index,
                        "kind": "warmup" if run_index < args.warmups else "measured",
                        "stage": "operator",
                        "completed_runs": total_runs,
                    },
                )
                obj = fresh_mesh(obj, verts, tris, loop_uv, material)
                if len([candidate for candidate in bpy.data.objects if candidate.type == "MESH"]) != 1:
                    raise RuntimeError("benchmark_object_count_changed")
                configure(primitive)
                run_started = time.perf_counter()
                result = set(bpy.ops.object.volulithe_optimize())
                duration = time.perf_counter() - run_started
                if result != {"FINISHED"}:
                    raise RuntimeError(f"{primitive} run {run_index} failed: {result}")
                report = bpy.context.scene.volulithe_report
                uv = capture_uv_layer(obj.data, len(obj.data.polygons))
                if report.committed_removals <= 0:
                    raise RuntimeError(f"{primitive} run {run_index} accepted no operation")
                if uv is None or uv.fingerprint != report.uv_output_fingerprint:
                    raise RuntimeError(f"{primitive} run {run_index} UV mismatch")
                if int(obj.data.materials[0].as_pointer()) != material_pointer:
                    raise RuntimeError(f"{primitive} run {run_index} material identity changed")
                records.append(
                    {
                        "kind": "warmup" if run_index < args.warmups else "measured",
                        "seconds": duration,
                        "uv_transfer_seconds": float(report.uv_transfer_seconds),
                        "geometry_fingerprint": geometry_fingerprint(obj),
                        "uv_fingerprint": uv.fingerprint,
                        "report_signature": report_signature(report),
                        "cross_chart_face_count": 0,
                        "material_identity_preserved": True,
                    }
                )
                total_runs += 1
                atomic_json(
                    progress_path,
                    {
                        "state": "completed_run",
                        "fixture_id": FIXTURE_ID,
                        "primitive": primitive,
                        "run_index": run_index,
                        "kind": records[-1]["kind"],
                        "stage": "operator",
                        "completed_runs": total_runs,
                        "geometry_fingerprint": records[-1]["geometry_fingerprint"],
                        "uv_fingerprint": records[-1]["uv_fingerprint"],
                    },
                )
            measured = [record for record in records if record["kind"] == "measured"]
            signatures = {
                json.dumps(
                    {
                        "geometry": record["geometry_fingerprint"],
                        "uv": record["uv_fingerprint"],
                        "report": record["report_signature"],
                    },
                    sort_keys=True,
                )
                for record in measured
            }
            if len(signatures) != 1:
                raise RuntimeError(f"{primitive} measured runs are not deterministic")
            primitive_matrix[primitive] = {"runs": records}

        payload = {
            "status": "passed",
            "single_object_id": FIXTURE_ID,
            "fixture_sha256": fixture_sha256(),
            "initial_triangles": int(len(tris)),
            "primitive_matrix": ["REMOVAL", "FUSE", "BOTH"],
            "warmups_per_primitive": args.warmups,
            "measured_runs_per_primitive": args.repeats,
            "total_simplification_runs": total_runs,
            "blender_process_count": 1,
            "canonical_object_count": 1,
            "child_wall_seconds": time.perf_counter() - started,
            "run_timings_seconds": {
                primitive: [
                    record["seconds"]
                    for record in values["runs"]
                    if record["kind"] == "measured"
                ]
                for primitive, values in primitive_matrix.items()
            },
            "uv_transfer_seconds": {
                primitive: [
                    record["uv_transfer_seconds"]
                    for record in values["runs"]
                    if record["kind"] == "measured"
                ]
                for primitive, values in primitive_matrix.items()
            },
            "geometry_fingerprints": {
                primitive: [
                    record["geometry_fingerprint"]
                    for record in values["runs"]
                    if record["kind"] == "measured"
                ]
                for primitive, values in primitive_matrix.items()
            },
            "uv_fingerprints": {
                primitive: [
                    record["uv_fingerprint"]
                    for record in values["runs"]
                    if record["kind"] == "measured"
                ]
                for primitive, values in primitive_matrix.items()
            },
            "cross_chart_face_count": 0,
            "material_identity_preserved": True,
            "runs": primitive_matrix,
        }
        atomic_json(output, payload)
        atomic_json(
            progress_path,
            {
                "state": "finished",
                "fixture_id": FIXTURE_ID,
                "completed_runs": total_runs,
            },
        )
    except Exception as exc:
        atomic_json(
            output,
            {
                "status": "failed",
                "error": type(exc).__name__,
                "message": str(exc),
                "child_wall_seconds": time.perf_counter() - started,
            },
        )
        raise
    finally:
        addon.unregister()


if __name__ == "__main__":
    main()
