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
HARD_TIMEOUT_SECONDS = 60.0
EXPECTED_FIXTURE_ID = "phase11_uv_checker_sphere_256"


def atomic_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    os.replace(temporary, path)


def stop_process_tree(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    try:
        parent = psutil.Process(process.pid)
        children = parent.children(recursive=True)
    except psutil.Error:
        children = []
        parent = None
    for child in reversed(children):
        try:
            child.terminate()
        except psutil.Error:
            pass
    if parent is not None:
        try:
            parent.terminate()
        except psutil.Error:
            pass
    try:
        process.wait(timeout=3.0)
    except subprocess.TimeoutExpired:
        for child in reversed(children):
            try:
                child.kill()
            except psutil.Error:
                pass
        process.kill()
        process.wait(timeout=3.0)


def parser():
    result = argparse.ArgumentParser()
    result.add_argument("--blender", required=True)
    result.add_argument("--fixture-id", required=True)
    result.add_argument("--warmups", required=True, type=int)
    result.add_argument("--repeats", required=True, type=int)
    result.add_argument("--hard-timeout-seconds", required=True, type=float)
    result.add_argument("--output", required=True)
    return result


def main():
    args = parser().parse_args()
    if args.fixture_id != EXPECTED_FIXTURE_ID:
        raise ValueError("Phase 11 benchmark fixture ID is frozen")
    if (args.warmups, args.repeats) != (1, 2):
        raise ValueError("Phase 11 benchmark matrix is frozen at 1 warm-up + 2 measured")
    if args.hard_timeout_seconds != HARD_TIMEOUT_SECONDS:
        raise ValueError("Phase 11 hard timeout is frozen at 60 seconds")

    output = Path(args.output).resolve()
    incomplete = output.with_name(output.stem + ".incomplete.json")
    runner_result = output.with_name(output.stem + ".runner.json")
    progress_path = output.with_name(output.stem + ".progress.json")
    for stale in (runner_result, progress_path):
        if stale.exists():
            stale.unlink()
    command = [
        str(Path(args.blender).resolve()),
        "--background",
        "--factory-startup",
        "--python",
        str(ROOT / "metrics" / "phase11_uv_benchmark_blender.py"),
        "--",
        "--output",
        str(runner_result),
        "--warmups",
        str(args.warmups),
        "--repeats",
        str(args.repeats),
        "--progress",
        str(progress_path),
    ]
    if any("50k" in item.lower() for item in command):
        raise RuntimeError("forbidden benchmark command")

    started = time.perf_counter()
    creation_flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    process = subprocess.Popen(
        command,
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        creationflags=creation_flags,
    )
    try:
        stdout, stderr = process.communicate(timeout=HARD_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        stop_process_tree(process)
        elapsed = time.perf_counter() - started
        progress = None
        if progress_path.is_file():
            try:
                progress = json.loads(progress_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                pass
        atomic_json(
            incomplete,
            {
                "status": "INVALID_TIMEOUT",
                "single_object_id": EXPECTED_FIXTURE_ID,
                "benchmark_total_wall_seconds": elapsed,
                "hard_timeout_seconds": HARD_TIMEOUT_SECONDS,
                "command": command,
                "pid": process.pid,
                "timeout": True,
                "progress": progress,
            },
        )
        raise SystemExit(2)

    elapsed_before_promotion = time.perf_counter() - started
    if process.returncode != 0 or not runner_result.is_file():
        atomic_json(
            incomplete,
            {
                "status": "PROCESS_FAILED",
                "single_object_id": EXPECTED_FIXTURE_ID,
                "benchmark_total_wall_seconds": elapsed_before_promotion,
                "hard_timeout_seconds": HARD_TIMEOUT_SECONDS,
                "exit_code": process.returncode,
                "stdout_tail": stdout[-4000:],
                "stderr_tail": stderr[-4000:],
                "command": command,
            },
        )
        raise SystemExit(1)

    runner = json.loads(runner_result.read_text(encoding="utf-8"))
    if runner.get("status") != "passed":
        atomic_json(
            incomplete,
            {
                **runner,
                "status": "RUNNER_FAILED",
                "benchmark_total_wall_seconds": elapsed_before_promotion,
                "hard_timeout_seconds": HARD_TIMEOUT_SECONDS,
                "command": command,
            },
        )
        raise SystemExit(1)
    payload = {
        **runner,
        "hard_timeout_seconds": HARD_TIMEOUT_SECONDS,
        "command": command,
        "process_manifest": {
            "blender_pid": process.pid,
            "blender_process_count": 1,
            "canonical_object_count": 1,
            "forbidden_50k_command_count": 0,
        },
    }
    atomic_json(incomplete, payload)
    os.replace(incomplete, output)
    elapsed = time.perf_counter() - started
    if elapsed > HARD_TIMEOUT_SECONDS:
        os.replace(output, incomplete)
        failed = json.loads(incomplete.read_text(encoding="utf-8"))
        failed.update(
            {
                "status": "INVALID_TIMEOUT",
                "benchmark_total_wall_seconds": elapsed,
            }
        )
        atomic_json(incomplete, failed)
        raise SystemExit(2)

    payload["benchmark_total_wall_seconds"] = elapsed
    payload["status"] = "passed"
    atomic_json(output, payload)
    if runner_result.exists():
        runner_result.unlink()
    if progress_path.exists():
        progress_path.unlink()


if __name__ == "__main__":
    main()
