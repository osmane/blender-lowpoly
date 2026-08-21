from __future__ import annotations

import argparse
import ctypes
import datetime as dt
import hashlib
import json
import os
import platform
import shlex
import statistics
import subprocess
import sys
import time
from dataclasses import asdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import bpy
import numpy as np

from addon.bridge import capture_snapshot, commit_mesh
from addon.bvh_ref import BlenderBVHReference
from addon.preflight import preflight
from core.contracts import SimplifyOptions
from core.mesh_validation import topology_preflight
from core.simplify import SimplifyStats, simplify
from core.volume import VolumeState


TIMING_FIELDS = (
    "import_seconds",
    "preflight_seconds",
    "snapshot_seconds",
    "setup_seconds",
    "simplify_seconds",
    "commit_seconds",
    "operator_seconds",
    "total_seconds",
)

# Optional surface-shape profiles. The two volume limits are independent CLI
# inputs because both are mandatory parts of Volume Limit mode.
SHAPE_PROFILES = {
    "shape-off": {
        "preserve_surface_shape": False,
        "max_surface_distance_ratio": 0.01,
        "max_normal_deviation_deg": 25.0,
    },
    "organic-balanced": {
        "preserve_surface_shape": True,
        "max_surface_distance_ratio": 0.005,
        "max_normal_deviation_deg": 20.0,
    },
    "organic-conservative": {
        "preserve_surface_shape": True,
        "max_surface_distance_ratio": 0.002,
        "max_normal_deviation_deg": 12.0,
    },
}


class _MemoryStatusEx(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def _after_double_dash() -> list[str]:
    return sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []


def _memory_status() -> tuple[int | None, int | None]:
    if not hasattr(ctypes, "windll"):
        return None, None
    status = _MemoryStatusEx()
    status.dwLength = ctypes.sizeof(status)
    ok = ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return (int(status.ullTotalPhys), int(status.ullAvailPhys)) if ok else (None, None)


def _git(*args: str) -> str | None:
    try:
        completed = subprocess.run(
            ("git", *args),
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return completed.stdout.strip()


def _environment(args, options: SimplifyOptions) -> dict:
    total_ram, available_ram = _memory_status()
    status = _git("status", "--porcelain")
    build_hash = bpy.app.build_hash
    if isinstance(build_hash, bytes):
        build_hash = build_hash.decode("ascii")
    return {
        "timestamp": dt.datetime.now().astimezone().isoformat(),
        "timezone": str(dt.datetime.now().astimezone().tzinfo),
        "os": platform.platform(),
        "cpu_model": platform.processor()
        or os.environ.get("PROCESSOR_IDENTIFIER", "unknown"),
        "logical_cpu_count": os.cpu_count(),
        "total_ram_bytes": total_ram,
        "available_ram_bytes": available_ram,
        "blender_version": bpy.app.version_string,
        "blender_build_hash": str(build_hash),
        "python_version": platform.python_version(),
        "numpy_version": np.__version__,
        "git_commit": _git("rev-parse", "HEAD"),
        "git_dirty": bool(status),
        "git_status": status.splitlines() if status else [],
        "command": " ".join(shlex.quote(item) for item in sys.argv),
        "warmup_runs": args.warmups,
        "measured_repetitions": args.repeats,
        "max_local_volume_drift": args.max_local_volume_drift,
        "max_total_volume_drift": args.max_total_volume_drift,
        "shape_profile": args.shape_profile,
        "simplify_options": asdict(options),
    }


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _mesh_fingerprint(verts: np.ndarray, tris: np.ndarray) -> str:
    verts = np.ascontiguousarray(verts, dtype=np.float64)
    tris = np.ascontiguousarray(tris, dtype=np.int32)
    digest = hashlib.sha256()
    digest.update(str((verts.shape, verts.dtype.str)).encode("ascii"))
    digest.update(verts.tobytes())
    digest.update(str((tris.shape, tris.dtype.str)).encode("ascii"))
    digest.update(tris.tobytes())
    return digest.hexdigest()


def _clear_scene() -> None:
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for mesh in list(bpy.data.meshes):
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)


def _import_single_mesh(path: Path):
    result = bpy.ops.wm.obj_import(filepath=str(path))
    if result != {"FINISHED"}:
        raise RuntimeError(f"OBJ import failed for {path}: {sorted(result)}")
    objects = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
    if len(objects) != 1:
        raise ValueError(f"Expected one imported mesh in {path}, found {len(objects)}")
    obj = objects[0]
    for candidate in bpy.context.selected_objects:
        candidate.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    return obj


def _run_once(path: Path, options: SimplifyOptions) -> dict:
    _clear_scene()
    total_started = time.perf_counter()

    started = time.perf_counter()
    obj = _import_single_mesh(path)
    import_seconds = time.perf_counter() - started
    operator_started = time.perf_counter()

    started = time.perf_counter()
    issue = preflight(bpy.context, obj)
    preflight_seconds = time.perf_counter() - started
    if issue is not None:
        raise ValueError(f"{path.name}: preflight rejected input with {issue.code}")

    started = time.perf_counter()
    snapshot = capture_snapshot(obj)
    working_verts = snapshot.verts.copy()
    working_tris = snapshot.tris.copy()
    snapshot_seconds = time.perf_counter() - started

    started = time.perf_counter()
    volume_state = VolumeState.from_mesh(working_verts, working_tris)
    surface_shape_enabled = (
        options.optimization_mode == "TARGET_RATIO"
        or options.preserve_surface_shape
    )
    reference = (
        BlenderBVHReference.from_mesh(working_verts, working_tris)
        if surface_shape_enabled
        else None
    )
    stats = SimplifyStats()
    setup_seconds = time.perf_counter() - started

    started = time.perf_counter()
    (result_verts, result_tris), report = simplify(
        working_verts,
        working_tris,
        locked=None,
        reference=reference,
        volume_state=volume_state,
        options=options,
        stats=stats,
    )
    simplify_seconds = time.perf_counter() - started

    started = time.perf_counter()
    commit = commit_mesh(obj, result_verts, result_tris)
    commit_seconds = time.perf_counter() - started
    operator_seconds = time.perf_counter() - operator_started
    total_seconds = time.perf_counter() - total_started

    topology_reason = topology_preflight(result_tris)
    if topology_reason is not None:
        raise AssertionError(f"Simplifier produced invalid topology: {topology_reason}")
    fingerprint = _mesh_fingerprint(result_verts, result_tris)

    return {
        "input_vertices": int(len(snapshot.verts)),
        "input_triangles": int(len(snapshot.tris)),
        "final_vertices": int(len(result_verts)),
        "final_triangles": int(len(result_tris)),
        "output_fingerprint": fingerprint,
        "report": asdict(report),
        "performance": stats.as_dict(),
        "shared_data_split": commit.shared_data_split,
        "timings_seconds": {
            "import_seconds": import_seconds,
            "preflight_seconds": preflight_seconds,
            "snapshot_seconds": snapshot_seconds,
            "setup_seconds": setup_seconds,
            "simplify_seconds": simplify_seconds,
            "commit_seconds": commit_seconds,
            "operator_seconds": operator_seconds,
            "total_seconds": total_seconds,
        },
    }


def _summary(values: list[float]) -> dict[str, float]:
    return {
        "median": statistics.median(values),
        "min": min(values),
        "max": max(values),
    }


def _assert_deterministic(path: Path, runs: list[dict]) -> None:
    stable_fields = (
        "input_vertices",
        "input_triangles",
        "final_vertices",
        "final_triangles",
        "output_fingerprint",
        "report",
    )
    expected = {field: runs[0][field] for field in stable_fields}
    timing_keys = {"pass_seconds", "prefix_scan_seconds", "replay_seconds"}
    expected_performance = {
        key: value
        for key, value in runs[0]["performance"].items()
        if key not in timing_keys
    }
    for index, run in enumerate(runs[1:], start=2):
        actual = {field: run[field] for field in stable_fields}
        actual_performance = {
            key: value
            for key, value in run["performance"].items()
            if key not in timing_keys
        }
        if actual != expected or actual_performance != expected_performance:
            raise AssertionError(f"{path.name}: measured run {index} was not deterministic")


def _aggregate(path: Path, runs: list[dict], args) -> dict:
    _assert_deterministic(path, runs)
    first = runs[0]
    return {
        "input": str(path),
        "input_name": path.name,
        "input_sha256": _sha256_file(path),
        "input_bytes": path.stat().st_size,
        "input_vertices": first["input_vertices"],
        "input_triangles": first["input_triangles"],
        "max_local_volume_drift": args.max_local_volume_drift,
        "max_total_volume_drift": args.max_total_volume_drift,
        "shape_profile": args.shape_profile,
        "warmup_runs": args.warmups,
        "measured_repetitions": args.repeats,
        "timings_seconds": {
            field: _summary([run["timings_seconds"][field] for run in runs])
            for field in TIMING_FIELDS
        },
        "final_vertices": first["final_vertices"],
        "final_triangles": first["final_triangles"],
        "output_fingerprint": first["output_fingerprint"],
        "report": first["report"],
        "performance": first["performance"],
        "runs": runs,
    }


def _scaling_exponent(rows: list[dict]) -> float | None:
    points = sorted(
        (
            row["input_triangles"],
            row["timings_seconds"]["simplify_seconds"]["median"],
        )
        for row in rows
        if row["input_triangles"] > 0
        and row["timings_seconds"]["simplify_seconds"]["median"] > 0.0
    )
    if len(points) < 2 or len({triangles for triangles, _seconds in points}) < 2:
        return None
    triangles = np.log(np.asarray([point[0] for point in points], dtype=np.float64))
    seconds = np.log(np.asarray([point[1] for point in points], dtype=np.float64))
    return float(np.polyfit(triangles, seconds, 1)[0])


def _markdown(payload: dict) -> str:
    environment = payload["environment"]
    lines = [
        "# Volume-limit performance benchmark",
        "",
        f"Commit: `{environment['git_commit']}`; dirty: `{environment['git_dirty']}`; "
        f"Blender: `{environment['blender_version']}`.",
        "",
        f"Warm-ups: {environment['warmup_runs']}; measured repetitions: "
        f"{environment['measured_repetitions']}; local-removal limit: "
        f"{environment['max_local_volume_drift']:.4%}; total-drift limit: "
        f"{environment['max_total_volume_drift']:.4%}.",
        "",
        f"Shape profile: **{environment['shape_profile']}**.",
        "",
        "| Input | Triangles | Final | Drift | Attempted/committed | Passes accepted/completed | Recovery | Core median [min-max] s | Operator median s | Heap push/pop/stale | Rebuilds | Peak heap | Max removal valence | Refresh degree scans | Fingerprint |",
        "|---|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload["rows"]:
        core = row["timings_seconds"]["simplify_seconds"]
        operator = row["timings_seconds"]["operator_seconds"]
        report = row["report"]
        performance = row["performance"]
        lines.append(
            f"| {row['input_name']} | {row['input_triangles']:,} | "
            f"{row['final_triangles']:,} | {report['final_volume_drift']:.4%} | "
            f"{report['attempted_removals']:,}/{report['committed_removals']:,} | "
            f"{report['accepted_passes']:,}/{report['completed_passes']:,} | "
            f"{report['recovery_status']} | "
            f"{core['median']:.6f} [{core['min']:.6f}-{core['max']:.6f}] | "
            f"{operator['median']:.6f} | {performance['heap_pushes']:,}/"
            f"{performance['heap_pops']:,}/{performance['stale_heap_pops']:,} | "
            f"{performance.get('heap_rebuilds', 0):,} | "
            f"{performance['max_heap_size']:,} | "
            f"{performance['max_accepted_vertex_valence']:,} | "
            f"{performance['refresh_degree_scans']:,} | "
            f"`{row['output_fingerprint'][:12]}` |"
        )
    exponent = payload["empirical_scaling_exponent"]
    if exponent is not None:
        lines.extend(("", f"Empirical core-time scaling exponent: **{exponent:.3f}**."))
    lines.extend(
        (
            "",
            "The JSON artifact contains every measured run, phase timing, rejection count, "
            "heap/refresh counter, full input hash, and full output fingerprint.",
            "",
        )
    )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--warmups", type=int, default=1)
    parser.add_argument("--max-local-volume-drift", type=float, default=0.005)
    parser.add_argument("--max-total-volume-drift", type=float, default=0.01)
    parser.add_argument(
        "--simplify-primitive",
        choices=("REMOVAL", "FUSE", "BOTH"),
        default="REMOVAL",
        help="Candidate primitive used by the core simplifier",
    )
    parser.add_argument(
        "--shape-profile",
        choices=tuple(SHAPE_PROFILES),
        default="shape-off",
        help="Optional surface-shape protection profile",
    )
    parser.add_argument("--inputs", nargs="+", required=True)
    parser.add_argument("--output", default=None, help="Output directory")
    args = parser.parse_args(_after_double_dash())
    if args.repeats < 1:
        raise ValueError("repeats must be at least one")
    if args.warmups < 0:
        raise ValueError("warmups must be non-negative")
    if not 0.0 <= args.max_local_volume_drift <= 1.0:
        raise ValueError("max-local-volume-drift must satisfy 0 <= value <= 1")
    if not 0.0 <= args.max_total_volume_drift <= 1.0:
        raise ValueError("max-total-volume-drift must satisfy 0 <= value <= 1")

    inputs = []
    for raw_path in args.inputs:
        path = Path(raw_path)
        if not path.is_absolute():
            path = (ROOT / path).resolve()
        if not path.is_file():
            raise FileNotFoundError(path)
        inputs.append(path)

    if args.output:
        output_dir = Path(args.output)
        if not output_dir.is_absolute():
            output_dir = (ROOT / output_dir).resolve()
    else:
        timestamp = dt.datetime.now().astimezone().strftime("%Y%m%dT%H%M%S%z")
        output_dir = ROOT / "results" / "performance" / timestamp
    if output_dir.exists():
        if any(output_dir.iterdir()):
            raise FileExistsError(f"Output directory is not empty: {output_dir}")
    else:
        output_dir.mkdir(parents=True)

    options = SimplifyOptions(
        optimization_mode="VOLUME_LIMIT",
        simplify_primitive=args.simplify_primitive,
        max_local_volume_drift=args.max_local_volume_drift,
        max_total_volume_drift=args.max_total_volume_drift,
        **SHAPE_PROFILES[args.shape_profile],
    )
    environment = _environment(args, options)
    rows = []
    benchmark_started = time.perf_counter()
    for path in inputs:
        print(f"Warming up {path.name} ({args.warmups} run(s))", flush=True)
        for _index in range(args.warmups):
            _run_once(path, options)
        runs = []
        for index in range(args.repeats):
            print(f"Measuring {path.name} ({index + 1}/{args.repeats})", flush=True)
            runs.append(_run_once(path, options))
        rows.append(_aggregate(path, runs, args))

    payload = {
        "status": "passed",
        "runtime_seconds": time.perf_counter() - benchmark_started,
        "environment": environment,
        "empirical_scaling_exponent": _scaling_exponent(rows),
        "rows": rows,
    }
    json_path = output_dir / "performance.json"
    markdown_path = output_dir / "performance.md"
    environment_path = output_dir / "environment.json"
    json_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    markdown_path.write_text(_markdown(payload), encoding="utf-8")
    environment_path.write_text(
        json.dumps(environment, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "status": payload["status"],
                "rows": len(rows),
                "output": str(output_dir),
                "empirical_scaling_exponent": payload["empirical_scaling_exponent"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
