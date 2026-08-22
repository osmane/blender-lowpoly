from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import psutil


ROOT = Path(__file__).resolve().parents[1]
HARD_TIMEOUTS = {
    ("10k", "FUSE"): 60.0,
    ("10k", "BOTH"): 180.0,
    ("20k", "FUSE"): 90.0,
    ("20k", "BOTH"): 300.0,
    ("30k", "FUSE"): 150.0,
    ("30k", "BOTH"): 480.0,
    ("50k", "FUSE"): 180.0,
    ("50k", "BOTH"): 480.0,
}


def _atomic_json(path: Path, payload: dict) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    _replace_with_retry(temporary, path)


def _atomic_text(path: Path, value: str) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(value, encoding="utf-8")
    _replace_with_retry(temporary, path)


def _replace_with_retry(source: Path, destination: Path) -> None:
    deadline = time.perf_counter() + 2.0
    while True:
        try:
            os.replace(source, destination)
            return
        except PermissionError:
            if time.perf_counter() >= deadline:
                raise
            time.sleep(0.05)


def _stop_exact_process(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=5.0)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5.0)


def _empty_output_directory(path: Path) -> None:
    if path.exists():
        if not path.is_dir():
            raise FileExistsError(f"Output is not a directory: {path}")
        if any(path.iterdir()):
            raise FileExistsError(f"Output directory is not empty: {path}")
    else:
        path.mkdir(parents=True)


def run_stage(
    command: list[str],
    output_dir: Path,
    timeout_seconds: float,
    *,
    progress_path: Path | None = None,
    expected_runs: int | None = None,
) -> dict:
    if timeout_seconds <= 0.0:
        raise ValueError("timeout_seconds must be positive")
    output_dir = output_dir.resolve()
    _empty_output_directory(output_dir)
    stdout_path = output_dir / "stdout.log"
    stderr_path = output_dir / "stderr.log"
    runner_result_path = output_dir / "runner-result.json"
    incomplete_path = output_dir / "performance.incomplete.json"
    final_path = output_dir / "performance.json"
    memory_before = psutil.virtual_memory()
    started = time.perf_counter()
    creation_flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    with stdout_path.open("wb") as stdout_handle, stderr_path.open("wb") as stderr_handle:
        process = subprocess.Popen(
            command,
            cwd=ROOT,
            stdout=stdout_handle,
            stderr=stderr_handle,
            creationflags=creation_flags,
        )
        tracked = psutil.Process(process.pid)
        peak_rss = 0
        peak_vms = 0
        baseline_rss = 0
        try:
            baseline = tracked.memory_info()
            baseline_rss = int(baseline.rss)
            peak_rss = baseline_rss
            peak_vms = int(baseline.vms)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
        stage = {
            "status": "RUNNING",
            "command": command,
            "pid": process.pid,
            "timeout_seconds": timeout_seconds,
            "started_available_ram_bytes": int(memory_before.available),
            "baseline_working_set_bytes": baseline_rss,
            "peak_working_set_bytes": peak_rss,
            "incremental_peak_rss_bytes": 0,
            "peak_pagefile_or_vms_bytes": peak_vms,
            "exit_code": None,
            "elapsed_seconds": 0.0,
            "stdout": str(stdout_path),
            "stderr": str(stderr_path),
        }
        timed_out = False
        timeout_scope = None
        startup_deadline = min(timeout_seconds, 30.0)
        overall_deadline = (
            timeout_seconds * expected_runs + 30.0 if expected_runs else timeout_seconds
        )
        try:
            _atomic_json(incomplete_path, stage)
            while process.poll() is None:
                elapsed = time.perf_counter() - started
                timeout_scope = None
                if progress_path is None:
                    if elapsed >= timeout_seconds:
                        timeout_scope = "process"
                elif progress_path.is_file():
                    try:
                        progress = json.loads(progress_path.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        progress = None
                    if progress and progress.get("state") == "running":
                        run_elapsed = time.time() - float(progress["epoch_seconds"])
                        if run_elapsed >= timeout_seconds:
                            timeout_scope = f"{progress.get('kind')}:{progress.get('index')}"
                    if elapsed >= overall_deadline:
                        timeout_scope = timeout_scope or "overall_safety"
                elif elapsed >= startup_deadline:
                    timeout_scope = "startup"
                if timeout_scope is not None:
                    timed_out = True
                    _stop_exact_process(process)
                    break
                try:
                    memory = tracked.memory_info()
                    peak_rss = max(peak_rss, int(memory.rss))
                    peak_vms = max(peak_vms, int(memory.vms))
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
                stage.update(
                    {
                        "peak_working_set_bytes": peak_rss,
                        "incremental_peak_rss_bytes": max(0, peak_rss - baseline_rss),
                        "peak_pagefile_or_vms_bytes": peak_vms,
                        "elapsed_seconds": elapsed,
                    }
                )
                _atomic_json(incomplete_path, stage)
                time.sleep(0.1)
        except BaseException:
            _stop_exact_process(process)
            raise

    elapsed = time.perf_counter() - started
    memory_after = psutil.virtual_memory()
    exit_code = process.returncode
    stage.update(
        {
            "status": "INVALID_TIMEOUT" if timed_out else "PROCESS_EXITED",
            "exit_code": exit_code,
            "elapsed_seconds": elapsed,
            "peak_working_set_bytes": peak_rss,
            "incremental_peak_rss_bytes": max(0, peak_rss - baseline_rss),
            "peak_pagefile_or_vms_bytes": peak_vms,
            "ended_available_ram_bytes": int(memory_after.available),
            "timeout": timed_out,
            "timeout_scope": timeout_scope,
        }
    )
    _atomic_json(incomplete_path, stage)
    if timed_out:
        return stage
    if exit_code != 0:
        stage["status"] = "PROCESS_FAILED"
        _atomic_json(incomplete_path, stage)
        return stage
    if not runner_result_path.is_file():
        stage["status"] = "RUNNER_RESULT_MISSING"
        _atomic_json(incomplete_path, stage)
        return stage
    runner = json.loads(runner_result_path.read_text(encoding="utf-8"))
    if runner.get("status") != "passed":
        stage["status"] = "RUNNER_FAILED"
        stage["runner"] = runner
        _atomic_json(incomplete_path, stage)
        return stage
    runner_baseline = runner.get("environment", {}).get(
        "empty_blender_working_set_bytes"
    )
    if isinstance(runner_baseline, int) and runner_baseline > 0:
        stage["baseline_working_set_bytes"] = runner_baseline
        stage["incremental_peak_rss_bytes"] = max(0, peak_rss - runner_baseline)
    payload = {
        **runner,
        "stage": {**stage, "status": "passed"},
        "status": "passed",
    }
    _atomic_json(output_dir / "environment.json", runner.get("environment", {}))
    configuration = runner.get("configuration", {})
    simplify = runner.get("timings_seconds", {}).get("simplify_seconds", {})
    _atomic_text(
        output_dir / "performance.md",
        "# Phase 9 high-poly performance\n\n"
        f"Status: **passed**; configuration: `{json.dumps(configuration, sort_keys=True)}`.\n\n"
        f"Simplify median: `{simplify.get('median')}` s; peak working set: "
        f"`{peak_rss}` bytes; incremental peak RSS: "
        f"`{stage['incremental_peak_rss_bytes']}` bytes.\n",
    )
    _atomic_json(incomplete_path, payload)
    os.replace(incomplete_path, final_path)
    return payload


def _parser() -> argparse.ArgumentParser:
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
    parser.add_argument("--timeout-seconds", type=float)
    parser.add_argument("--output", required=True)
    parser.add_argument(
        "--blender",
        default=r"C:\Program Files\Blender Foundation\Blender 5.0\blender.exe",
    )
    return parser


def main() -> None:
    args = _parser().parse_args()
    hard_timeout = HARD_TIMEOUTS[(args.lod, args.simplify_primitive)]
    timeout_seconds = args.timeout_seconds or hard_timeout
    if timeout_seconds > hard_timeout:
        raise ValueError(
            f"timeout-seconds {timeout_seconds} exceeds the {hard_timeout} second hard cap"
        )
    output_dir = Path(args.output).resolve()
    result_path = output_dir / "runner-result.json"
    progress_path = output_dir / "progress.json"
    runner_path = ROOT / "metrics" / "run_high_poly_performance.py"
    command = [
        str(Path(args.blender).resolve()),
        "--background",
        "--factory-startup",
        "--python",
        str(runner_path),
        "--",
        "--manifest",
        str(Path(args.manifest).resolve()),
        "--family",
        args.family,
        "--lod",
        args.lod,
        "--mesh-type",
        args.mesh_type,
        "--simplify-primitive",
        args.simplify_primitive,
        "--target-ratio",
        str(args.target_ratio),
        "--boundary-mode",
        args.boundary_mode,
        "--warmups",
        str(args.warmups),
        "--repeats",
        str(args.repeats),
        "--result-file",
        str(result_path),
        "--progress-file",
        str(progress_path),
    ]
    result = run_stage(
        command,
        output_dir,
        timeout_seconds,
        progress_path=progress_path,
        expected_runs=args.warmups + args.repeats,
    )
    print(json.dumps({"status": result["status"], "output": str(output_dir)}, indent=2))
    if result["status"] != "passed":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
