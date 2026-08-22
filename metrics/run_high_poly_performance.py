from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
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

from addon.bridge import capture_snapshot, commit_mesh, mesh_arrays
from addon.bvh_ref import BlenderBVHReference
from addon.preflight import preflight
from core.contracts import SimplifyOptions
from core.mesh_validation import boundary_loops, edge_faces, topology_preflight
from core.simplify import SimplifyStats, simplify
from core.volume import OpenVolumeState, VolumeState
from metrics.phase9_assets import AssetValidationError, validate_entry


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
STATS_TIMING_FIELDS = ("pass_seconds", "prefix_scan_seconds", "replay_seconds")


class _ProcessMemoryCounters(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_ulong),
        ("PageFaultCount", ctypes.c_ulong),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def _process_working_set_bytes() -> int | None:
    if not hasattr(ctypes, "windll"):
        return None
    counters = _ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    kernel32 = ctypes.windll.kernel32
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    get_memory = kernel32.K32GetProcessMemoryInfo
    get_memory.argtypes = (
        wintypes.HANDLE,
        ctypes.POINTER(_ProcessMemoryCounters),
        wintypes.DWORD,
    )
    get_memory.restype = wintypes.BOOL
    process = kernel32.GetCurrentProcess()
    ok = get_memory(process, ctypes.byref(counters), counters.cb)
    return int(counters.WorkingSetSize) if ok else None


def _after_double_dash() -> list[str]:
    return sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []


def _progress(path: Path, state: str, kind: str, index: int) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(
            {
                "state": state,
                "kind": kind,
                "index": index,
                "epoch_seconds": time.time(),
            },
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _git(*args: str) -> str | None:
    try:
        result = subprocess.run(
            ("git", *args), cwd=ROOT, check=True, capture_output=True, text=True
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return result.stdout.strip()


def _clear_scene() -> None:
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for mesh in list(bpy.data.meshes):
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)


def _import_single_mesh(path: Path):
    result = bpy.ops.wm.obj_import(filepath=str(path))
    if result != {"FINISHED"}:
        raise RuntimeError(f"OBJ import failed: {path}: {sorted(result)}")
    objects = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
    if len(objects) != 1:
        raise ValueError(f"Expected one mesh in {path}, found {len(objects)}")
    obj = objects[0]
    for candidate in bpy.context.selected_objects:
        candidate.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    return obj


def _fingerprint(verts: np.ndarray, tris: np.ndarray) -> str:
    verts = np.ascontiguousarray(verts, dtype=np.float64)
    tris = np.ascontiguousarray(tris, dtype=np.int32)
    digest = hashlib.sha256()
    digest.update(str((verts.shape, verts.dtype.str)).encode("ascii"))
    digest.update(verts.tobytes())
    digest.update(str((tris.shape, tris.dtype.str)).encode("ascii"))
    digest.update(tris.tobytes())
    return digest.hexdigest().upper()


def _boundary_fingerprint(verts: np.ndarray, tris: np.ndarray) -> str | None:
    loops = boundary_loops(tris)
    if not loops:
        return None
    digest = hashlib.sha256()
    for loop in loops:
        points = np.ascontiguousarray(verts[np.asarray(loop, dtype=np.int32)], dtype=np.float64)
        digest.update(np.asarray([len(loop)], dtype="<i4").tobytes())
        digest.update(points.astype("<f8", copy=False).tobytes())
    return digest.hexdigest().upper()


def _component_count(tris: np.ndarray) -> int:
    vertices = {int(vertex) for tri in tris for vertex in tri}
    neighbors = {vertex: set() for vertex in vertices}
    for tri in tris:
        a, b, c = map(int, tri)
        neighbors[a].update((b, c))
        neighbors[b].update((a, c))
        neighbors[c].update((a, b))
    components = 0
    remaining = set(vertices)
    while remaining:
        components += 1
        stack = [remaining.pop()]
        while stack:
            vertex = stack.pop()
            found = neighbors[vertex] & remaining
            remaining -= found
            stack.extend(found)
    return components


def _topology_summary(verts: np.ndarray, tris: np.ndarray, mesh_type: str) -> dict:
    reason = topology_preflight(tris, allow_boundary=mesh_type == "OPEN")
    if reason is not None:
        raise ValueError(f"OUTPUT_TOPOLOGY_INVALID:{reason}")
    loops = boundary_loops(tris)
    edges = edge_faces(tris)
    return {
        "connected_components": _component_count(tris),
        "boundary_loops": len(loops),
        "boundary_loop_lengths": [len(loop) for loop in loops],
        "boundary_fingerprint": _boundary_fingerprint(verts, tris),
        "boundary_edges": sum(len(faces) == 1 for faces in edges.values()),
        "non_manifold_edges": sum(len(faces) > 2 for faces in edges.values()),
    }


def deterministic_stats(stats: dict) -> dict:
    return {key: value for key, value in stats.items() if key not in STATS_TIMING_FIELDS}


def assert_deterministic(runs: list[dict]) -> None:
    first = runs[0]
    for index, run in enumerate(runs[1:], 2):
        if run["output_fingerprint"] != first["output_fingerprint"]:
            raise ValueError(f"NON_DETERMINISTIC_FINGERPRINT:run={index}")
        if run["report"] != first["report"]:
            raise ValueError(f"NON_DETERMINISTIC_REPORT:run={index}")
        if deterministic_stats(run["stats"]) != deterministic_stats(first["stats"]):
            raise ValueError(f"NON_DETERMINISTIC_COUNTERS:run={index}")
        if run["output_topology"] != first["output_topology"]:
            raise ValueError(f"NON_DETERMINISTIC_TOPOLOGY:run={index}")


def _run_once(path: Path, mesh_type: str, options: SimplifyOptions) -> dict:
    _clear_scene()
    total_started = time.perf_counter()
    started = time.perf_counter()
    obj = _import_single_mesh(path)
    import_seconds = time.perf_counter() - started
    operator_started = time.perf_counter()

    started = time.perf_counter()
    issue = preflight(bpy.context, obj, open_mesh=mesh_type == "OPEN")
    preflight_seconds = time.perf_counter() - started
    if issue is not None:
        raise ValueError(f"PRODUCT_PREFLIGHT_REJECTED:{issue.code}")

    started = time.perf_counter()
    snapshot = capture_snapshot(obj)
    working_verts = snapshot.verts.copy()
    working_tris = snapshot.tris.copy()
    input_topology = _topology_summary(working_verts, working_tris, mesh_type)
    snapshot_seconds = time.perf_counter() - started

    started = time.perf_counter()
    state = (
        OpenVolumeState.from_mesh(working_verts, working_tris)
        if mesh_type == "OPEN"
        else VolumeState.from_mesh(working_verts, working_tris)
    )
    reference = BlenderBVHReference.from_mesh(working_verts, working_tris)
    stats = SimplifyStats()
    setup_seconds = time.perf_counter() - started

    started = time.perf_counter()
    (result_verts, result_tris), report = simplify(
        working_verts,
        working_tris,
        locked=None,
        reference=reference,
        volume_state=state,
        options=options,
        stats=stats,
    )
    simplify_seconds = time.perf_counter() - started
    if report.accepted_removals + report.accepted_fuses != report.committed_removals:
        raise ValueError("COMMITTED_PRIMITIVE_PARTITION_MISMATCH")
    tolerance = 1e-12
    if (
        report.max_sampled_surface_distance_ratio is not None
        and report.max_sampled_surface_distance_ratio
        > options.max_surface_distance_ratio + tolerance
    ):
        raise ValueError("SURFACE_DISTANCE_LIMIT_EXCEEDED")
    if (
        report.max_sampled_normal_deviation_deg is not None
        and report.max_sampled_normal_deviation_deg
        > options.max_normal_deviation_deg + tolerance
    ):
        raise ValueError("NORMAL_DEVIATION_LIMIT_EXCEEDED")
    if mesh_type == "OPEN":
        if report.open_max_local_displacement_ratio > options.max_open_local_displacement_ratio + tolerance:
            raise ValueError("OPEN_LOCAL_DISPLACEMENT_LIMIT_EXCEEDED")
        if report.open_total_displacement_ratio > options.max_open_total_volume_ratio + tolerance:
            raise ValueError("OPEN_TOTAL_DISPLACEMENT_LIMIT_EXCEEDED")

    started = time.perf_counter()
    commit_mesh(obj, result_verts, result_tris)
    committed_verts, committed_tris = mesh_arrays(obj.data)
    commit_seconds = time.perf_counter() - started
    operator_seconds = time.perf_counter() - operator_started
    total_seconds = time.perf_counter() - total_started
    output_topology = _topology_summary(committed_verts, committed_tris, mesh_type)
    if mesh_type == "OPEN" and options.boundary_mode == "PRESERVE":
        if output_topology["boundary_fingerprint"] != input_topology["boundary_fingerprint"]:
            raise ValueError("PRESERVE_BOUNDARY_CHANGED")
    return {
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
        "output_fingerprint": _fingerprint(committed_verts, committed_tris),
        "input_topology": input_topology,
        "output_topology": output_topology,
        "report": asdict(report),
        "stats": stats.as_dict(),
    }


def _aggregate_timings(runs: list[dict]) -> dict:
    result = {}
    for field in TIMING_FIELDS:
        values = [float(run["timings_seconds"][field]) for run in runs]
        result[field] = {
            "median": statistics.median(values),
            "min": min(values),
            "max": max(values),
            "spread": (max(values) - min(values)) / statistics.median(values)
            if statistics.median(values) > 0.0
            else 0.0,
        }
    return result


def _options(args) -> SimplifyOptions:
    return SimplifyOptions(
        optimization_mode="TARGET_RATIO",
        target_ratio=args.target_ratio,
        simplify_primitive=args.simplify_primitive,
        preserve_surface_shape=True,
        max_local_volume_drift=0.005,
        max_total_volume_drift=0.01,
        max_surface_distance_ratio=0.01,
        max_normal_deviation_deg=25.0,
        open_mesh_enabled=args.mesh_type == "OPEN",
        open_goal="TARGET_RATIO",
        max_open_local_displacement_ratio=0.005,
        max_open_total_volume_ratio=0.005,
        boundary_mode=args.boundary_mode,
        temp_hole_fill=False,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--family", required=True)
    parser.add_argument("--lod", required=True, choices=("10k", "20k", "50k"))
    parser.add_argument("--mesh-type", required=True, choices=("CLOSED", "OPEN"))
    parser.add_argument("--simplify-primitive", required=True, choices=("FUSE", "BOTH"))
    parser.add_argument("--target-ratio", type=float, default=0.50)
    parser.add_argument("--boundary-mode", choices=("PRESERVE", "SIMPLIFY"), default="PRESERVE")
    parser.add_argument("--warmups", type=int, default=1)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--result-file", required=True)
    parser.add_argument("--progress-file", required=True)
    args = parser.parse_args(_after_double_dash())
    empty_blender_working_set_bytes = _process_working_set_bytes()
    if args.warmups < 0 or args.repeats < 1:
        raise ValueError("warmups must be >= 0 and repeats must be >= 1")
    if args.target_ratio != 0.50:
        raise ValueError("Phase 9 binding target-ratio is exactly 0.50")
    if args.mesh_type == "CLOSED" and args.boundary_mode != "PRESERVE":
        raise ValueError("Closed runs require boundary-mode PRESERVE")
    result_file = Path(args.result_file).resolve()
    progress_file = Path(args.progress_file).resolve()
    if result_file.exists():
        raise FileExistsError(f"Refusing to overwrite {result_file}")

    manifest_path = Path(args.manifest).resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    family = next((item for item in manifest["families"] if item["id"] == args.family), None)
    if family is None:
        raise AssetValidationError(f"UNKNOWN_FAMILY:{args.family}")
    if family["mesh_type"] != args.mesh_type:
        raise AssetValidationError(
            f"MESH_TYPE_MISMATCH:{args.family}:expected={family['mesh_type']}:actual={args.mesh_type}"
        )
    entry = next(item for item in family["lods"] if item["lod"] == args.lod)
    input_record = validate_entry(manifest_path, family, entry)
    path = Path(input_record["path"])
    options = _options(args)

    git_status = (_git("status", "--porcelain") or "").splitlines()
    allowed_dirty = [line for line in git_status if line == "?? docs/images/"]
    unexpected_dirty = [line for line in git_status if line not in allowed_dirty]
    if unexpected_dirty:
        raise ValueError(f"UNEXPECTED_DIRTY_WORKTREE:{unexpected_dirty}")
    environment = {
        "timestamp": dt.datetime.now().astimezone().isoformat(),
        "timezone": str(dt.datetime.now().astimezone().tzinfo),
        "os": platform.platform(),
        "cpu_model": platform.processor() or os.environ.get("PROCESSOR_IDENTIFIER", "unknown"),
        "logical_cpu_count": os.cpu_count(),
        "blender_version": bpy.app.version_string,
        "python_version": platform.python_version(),
        "numpy_version": np.__version__,
        "git_commit": _git("rev-parse", "HEAD"),
        "git_status": git_status,
        "dirty_allowlist": ["?? docs/images/"],
        "command": " ".join(shlex.quote(value) for value in sys.argv),
        "empty_blender_working_set_bytes": empty_blender_working_set_bytes,
        "options": asdict(options),
    }

    for index in range(args.warmups):
        _progress(progress_file, "running", "warmup", index + 1)
        _run_once(path, args.mesh_type, options)
        _progress(progress_file, "completed", "warmup", index + 1)
    runs = []
    for index in range(args.repeats):
        _progress(progress_file, "running", "measured", index + 1)
        runs.append(_run_once(path, args.mesh_type, options))
        _progress(progress_file, "completed", "measured", index + 1)
    assert_deterministic(runs)
    first = runs[0]
    payload = {
        "status": "passed",
        "configuration": {
            "family": args.family,
            "lod": args.lod,
            "mesh_type": args.mesh_type,
            "simplify_primitive": args.simplify_primitive,
            "boundary_mode": args.boundary_mode,
            "target_ratio": args.target_ratio,
            "warmups": args.warmups,
            "repeats": args.repeats,
        },
        "environment": environment,
        "input": input_record,
        "output_fingerprint": first["output_fingerprint"],
        "output_topology": first["output_topology"],
        "report": first["report"],
        "stats": first["stats"],
        "timings_seconds": _aggregate_timings(runs),
        "runs": runs,
    }
    result_file.parent.mkdir(parents=True, exist_ok=True)
    result_file.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": "passed", "result_file": str(result_file)}, indent=2))


if __name__ == "__main__":
    main()
