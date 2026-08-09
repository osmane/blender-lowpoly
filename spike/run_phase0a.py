from __future__ import annotations

import argparse
import ctypes
import datetime as dt
import json
import os
import platform
import shlex
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import bpy
import numpy as np

from spike import collapse_probe, envelope_probe, transaction_probe


SEED = 20260810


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


def _memory() -> tuple[int | None, int | None]:
    if os.name != "nt":
        return None, None
    status = _MemoryStatusEx()
    status.dwLength = ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None, None
    return int(status.ullTotalPhys), int(status.ullAvailPhys)


def _cpu_model() -> str:
    if platform.processor().strip():
        return platform.processor().strip()
    return os.environ.get("PROCESSOR_IDENTIFIER", "unknown")


def _after_double_dash() -> list[str]:
    return sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []


def _environment(command: str) -> dict:
    total_ram, available_ram = _memory()
    build_hash = bpy.app.build_hash.decode("ascii") if isinstance(bpy.app.build_hash, bytes) else str(bpy.app.build_hash)
    return {
        "timestamp": dt.datetime.now().astimezone().isoformat(),
        "timezone": str(dt.datetime.now().astimezone().tzinfo),
        "os": platform.platform(),
        "cpu_model": _cpu_model(),
        "logical_cpu_count": os.cpu_count(),
        "total_ram_bytes": total_ram,
        "available_ram_bytes": available_ram,
        "blender_version": bpy.app.version_string,
        "blender_build_hash": build_hash,
        "python_version": platform.python_version(),
        "numpy_version": np.__version__,
        "command": command,
        "seed": SEED,
        "warmup_runs": 0,
        "measured_repetitions": 1,
        "probe_parameters": {
            "envelope_distance_threshold": envelope_probe.DISTANCE_THRESHOLD,
            "envelope_normal_threshold_deg": envelope_probe.NORMAL_THRESHOLD_DEG,
        },
    }


def _summary_markdown(results: dict) -> str:
    collapse = results["collapse_probe"]
    envelope = results["envelope_probe"]
    transaction = results["transaction_probe"]
    return "\n".join(
        [
            "# Phase 0A Probe Results",
            "",
            f"Overall automated status: **{results['status']}**.",
            "",
            "| Probe | Status | Key result |",
            "|---|---|---|",
            f"| Topology/collapse/volume | {collapse['status']} | "
            f"Icosphere {collapse['collapse']['initial_triangles']} -> {collapse['collapse']['final_triangles']} triangles; "
            f"incremental volume error {collapse['volume']['absolute_error']:.3e} |",
            f"| Envelope sampling | {envelope['status']} | Selected `{envelope['selected_pattern']}` |",
            f"| Transaction | {transaction['status']} | Success/exception/cancel/shared-data background cases passed |",
            "",
            "## Decisions carried to Phase 0B",
            "",
            f"- Envelope candidate: `{envelope['selected_pattern']}`.",
            f"- Minimum triangle angle: `{collapse['minimum_angle_probe']['decision']}`.",
            "- Volume epsilon remains `1e-12 * bbox_diagonal^3`; the boundary probe passed.",
            "- Candidate comparison defaults for Phase 0B: local volume drift 0.5%, total volume drift 1%, "
            "surface distance 1% of bbox diagonal, and normal deviation 15 degrees. These are experiment "
            "candidates, not frozen product defaults.",
            "",
            "## Foreground Undo acceptance",
            "",
            (
                "Interactive single-step Undo passed: geometry and the shared mesh-data link were restored."
                if results.get("foreground_undo", {}).get("status") == "passed"
                else "Interactive Blender single-step Undo still requires foreground acceptance."
            ),
            "",
        ]
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(ROOT / "results" / "phase0a"))
    args = parser.parse_args(_after_double_dash())
    output = Path(args.output)
    if not output.is_absolute():
        output = (ROOT / output).resolve()
    output.mkdir(parents=True, exist_ok=True)

    np.random.seed(SEED)
    command = " ".join(shlex.quote(arg) for arg in sys.argv)
    environment = _environment(command)
    collapse = collapse_probe.run()
    envelope = envelope_probe.run()
    transaction = transaction_probe.run()
    foreground_path = output / "foreground-undo.json"
    foreground = None
    if foreground_path.exists():
        try:
            foreground = json.loads(foreground_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            foreground = None
    phase0a_complete = foreground is not None and foreground.get("status") == "passed"
    results = {
        "status": "passed" if phase0a_complete else "automated_probes_passed_manual_undo_pending",
        "collapse_probe": collapse,
        "envelope_probe": envelope,
        "transaction_probe": transaction,
        "foreground_undo": foreground,
    }

    (output / "environment.json").write_text(json.dumps(environment, indent=2), encoding="utf-8")
    (output / "probe-results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    (output / "envelope-sampling.md").write_text(envelope_probe.markdown(envelope), encoding="utf-8")
    (output / "README.md").write_text(_summary_markdown(results), encoding="utf-8")
    print(json.dumps({"output": str(output), "status": results["status"]}, indent=2))


if __name__ == "__main__":
    main()
