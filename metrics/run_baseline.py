from __future__ import annotations

import argparse
import ctypes
import csv
import datetime as dt
import json
import os
import platform
import shlex
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import bpy
import numpy as np

from metrics.decimate_baseline import collapse, planar
from metrics.geometry_metrics import geometric_metrics, peak_memory_bytes, render_difference, render_signature
from metrics.procedural_models import build_cases
from spike.phase0a_common import preflight_topology


DEFAULT_RATIOS = (0.75, 0.50, 0.25, 0.10)
DEFAULT_SEED = 20260810


class _MemoryStatusEx(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def _memory_status() -> tuple[int | None, int | None]:
    if not hasattr(ctypes, "windll"):
        return None, None
    status = _MemoryStatusEx()
    status.dwLength = ctypes.sizeof(status)
    ok = ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return (int(status.ullTotalPhys), int(status.ullAvailPhys)) if ok else (None, None)


def _after_double_dash() -> list[str]:
    return sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []


def _environment(command: str, args) -> dict:
    total_ram, available_ram = _memory_status()
    return {
        "timestamp": dt.datetime.now().astimezone().isoformat(),
        "timezone": str(dt.datetime.now().astimezone().tzinfo),
        "os": platform.platform(),
        "cpu_model": platform.processor() or os.environ.get("PROCESSOR_IDENTIFIER", "unknown"),
        "logical_cpu_count": os.cpu_count(),
        "total_ram_bytes": total_ram,
        "available_ram_bytes": available_ram,
        "blender_version": bpy.app.version_string,
        "blender_build_hash": bpy.app.build_hash.decode("ascii") if isinstance(bpy.app.build_hash, bytes) else str(bpy.app.build_hash),
        "python_version": platform.python_version(),
        "numpy_version": np.__version__,
        "command": command,
        "profile": args.profile,
        "models": args.models,
        "methods": args.methods,
        "ratios": args.ratios,
        "sample_count_override": args.sample_count,
        "seed": args.seed,
        "warmup_runs": 0,
        "measured_repetitions": 1,
        "render": {
            "engine": "BLENDER_EEVEE",
            "views": 8,
            "resolution": args.render_resolution,
            "projection": "ORTHOGRAPHIC",
            "camera_views": "8 azimuths at elevation vector z=0.35",
            "framing": "bbox diagonal * 1.15 orthographic scale",
            "light": "SUN",
            "color": [0.8, 0.8, 0.8],
            "sun_energy": 2.0,
            "world_color": [0.08, 0.08, 0.08],
            "film_transparent": False,
            "view_transform": "Standard",
        },
    }


def _sample_count(profile: str, triangle_count: int, override: int | None) -> int:
    if override is not None:
        return override
    if profile == "smoke":
        return 3_000
    return min(1_000_000, max(100_000, 10 * triangle_count))


def _markdown(payload: dict) -> str:
    rows = payload["rows"]
    lines = [
        "# Phase 0B Blender Decimate Baseline",
        "",
        f"Profile: **{payload['environment']['profile']}**. Overall status: **{payload['status']}**.",
        "",
        "| Model | Method | Requested ratio | Triangles | Achieved ratio | Fwd sampled max | Bwd sampled max | Volume drift | Runtime (s) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        if row["status"] != "ok":
            lines.append(f"| {row['model']} | preflight | — | — | — | — | — | — | — |")
            continue
        lines.append(
            f"| {row['model']} | {row['method']} | {row['requested_ratio']:.2f} | {row['tri_count']} | "
            f"{row['achieved_ratio']:.4f} | {row['sampled_hausdorff_fwd']:.6g} | "
            f"{row['sampled_hausdorff_bwd']:.6g} | {row['volume_drift']:.6g} | {row['runtime_seconds']:.6f} |"
        )
    profile_note = (
        "Smoke-profile results validate the harness only and are not product benchmark claims."
        if payload["environment"]["profile"] == "smoke"
        else "Full-profile measurements are baseline evidence; they do not establish that a future method is better."
    )
    lines.extend(
        [
            "",
            "Distances are deterministic sampled measurements, not continuous Hausdorff guarantees.",
            profile_note,
            "",
        ]
    )
    return "\n".join(lines)


def _csv_value(value):
    if isinstance(value, (dict, list)):
        return json.dumps(value, separators=(",", ":"))
    return value


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(ROOT / "results" / "baseline.csv"))
    parser.add_argument("--profile", choices=("smoke", "full"), default="full")
    parser.add_argument("--models", default=None, help="Comma-separated model keys")
    parser.add_argument("--methods", default="collapse,planar")
    parser.add_argument("--ratios", default=None, help="Comma-separated ratios")
    parser.add_argument("--sample-count", type=int, default=None)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--render-resolution", type=int, default=None)
    args = parser.parse_args(_after_double_dash())
    args.models = args.models or ("icosphere,box_with_hole" if args.profile == "smoke" else None)
    args.methods = [item.strip() for item in args.methods.split(",") if item.strip()]
    args.ratios = [float(item) for item in args.ratios.split(",")] if args.ratios else ([0.5] if args.profile == "smoke" else list(DEFAULT_RATIOS))
    args.render_resolution = args.render_resolution or (48 if args.profile == "smoke" else 96)
    if any(method not in ("collapse", "planar") for method in args.methods):
        raise ValueError("methods must be collapse and/or planar")
    if any(not 0.0 < ratio <= 1.0 for ratio in args.ratios):
        raise ValueError("ratios must satisfy 0 < ratio <= 1")

    # The harness owns a factory-startup process. Remove the default cube,
    # camera and light so render metrics contain only the measured mesh.
    for scene_object in list(bpy.data.objects):
        bpy.data.objects.remove(scene_object, do_unlink=True)

    output_csv = Path(args.output)
    if not output_csv.is_absolute():
        output_csv = (ROOT / output_csv).resolve()
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    output_json = output_csv.with_suffix(".json")
    output_md = output_csv.with_suffix(".md")
    environment_path = output_csv.parent / "environment.json"
    selected_models = set(args.models.split(",")) if args.models else None
    cases = [case for case in build_cases(args.profile) if selected_models is None or case.key in selected_models]
    if not cases:
        raise ValueError("No models selected")

    command = " ".join(shlex.quote(item) for item in sys.argv)
    environment = _environment(command, args)
    rows = []
    started_all = time.perf_counter()
    for case in cases:
        preflight = preflight_topology(case.tris)
        if preflight is not None:
            if preflight != case.expected_preflight:
                raise AssertionError(f"{case.key}: expected {case.expected_preflight}, got {preflight}")
            rows.append(
                {
                    "status": "unsupported_input",
                    "model": case.key,
                    "model_label": case.label,
                    "preflight_result": preflight,
                    "provenance": case.provenance,
                }
            )
            continue
        if not case.supported:
            raise AssertionError(f"{case.key}: unsupported case unexpectedly passed preflight")

        reference_render = render_signature(case.verts, case.tris, args.render_resolution)
        samples = _sample_count(args.profile, len(case.tris), args.sample_count)
        for method in args.methods:
            for ratio in args.ratios:
                memory_before = peak_memory_bytes()
                baseline = collapse(case.verts, case.tris, ratio) if method == "collapse" else planar(case.verts, case.tris, ratio)
                metrics = geometric_metrics(case.verts, case.tris, baseline.verts, baseline.tris, samples, args.seed)
                metrics["render_diff"] = render_difference(reference_render, baseline.verts, baseline.tris, args.render_resolution)
                row = {
                    "status": "ok",
                    "model": case.key,
                    "model_label": case.label,
                    "method": method,
                    "requested_ratio": ratio,
                    "initial_triangles": int(len(case.tris)),
                    "achieved_ratio": len(baseline.tris) / len(case.tris),
                    "runtime_seconds": baseline.runtime_seconds,
                    "peak_memory_bytes": max(memory_before, peak_memory_bytes()),
                    "parameter": baseline.parameter,
                    "parameter_units": "ratio" if method == "collapse" else "radians",
                    "search_mode": baseline.search_mode,
                    "search_trace": baseline.search_trace,
                    "provenance": case.provenance,
                    **metrics,
                }
                rows.append(row)

    payload = {
        "status": "passed",
        "profile": args.profile,
        "runtime_seconds": time.perf_counter() - started_all,
        "environment": environment,
        "rows": rows,
    }
    all_fields = sorted({key for row in rows for key in row})
    with output_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=all_fields)
        writer.writeheader()
        writer.writerows({key: _csv_value(row.get(key)) for key in all_fields} for row in rows)
    output_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    output_md.write_text(_markdown(payload), encoding="utf-8")
    environment_path.write_text(json.dumps(environment, indent=2), encoding="utf-8")
    print(json.dumps({"status": payload["status"], "profile": args.profile, "rows": len(rows), "output": str(output_csv)}, indent=2))


if __name__ == "__main__":
    main()
