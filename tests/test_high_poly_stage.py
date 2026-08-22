from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import metrics.run_high_poly_stage as stage_module
from metrics.run_high_poly_stage import HARD_TIMEOUTS, run_stage


def _worker(result_path: Path, mode: str, progress_path: Path | None = None) -> list[str]:
    code = (
        "import json,sys,time; from pathlib import Path; "
        "mode=sys.argv[2]; "
        "progress=sys.argv[3]; "
        "Path(progress).write_text(json.dumps({'state':'running','kind':'measured','index':1,'epoch_seconds':time.time()})) "
        "if progress!='-' else None; "
        "time.sleep(2.0) if mode=='sleep' else None; "
        "Path(sys.argv[1]).write_text(json.dumps({'status':'passed','report':{'ok':True}})) "
        "if mode=='success' else None; "
        "raise SystemExit(3 if mode=='fail' else 0)"
    )
    return [sys.executable, "-c", code, str(result_path), mode, str(progress_path) if progress_path else "-"]


def main() -> None:
    cases = []
    assert HARD_TIMEOUTS[("10k", "FUSE")] == 60.0
    assert HARD_TIMEOUTS[("20k", "BOTH")] == 300.0
    assert HARD_TIMEOUTS[("50k", "FUSE")] == 180.0
    assert HARD_TIMEOUTS[("50k", "BOTH")] == 480.0
    cases.append("binding_lod_and_primitive_hard_timeouts_are_frozen")
    with tempfile.TemporaryDirectory(prefix="phase9-stage-") as raw_temp:
        temp = Path(raw_temp)

        retry_source = temp / "retry.tmp"
        retry_destination = temp / "retry.json"
        retry_source.write_text("ok", encoding="utf-8")
        original_replace = stage_module.os.replace
        calls = 0

        def flaky_replace(source, destination):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise PermissionError("simulated transient reader lock")
            return original_replace(source, destination)

        stage_module.os.replace = flaky_replace
        try:
            stage_module._replace_with_retry(retry_source, retry_destination)
        finally:
            stage_module.os.replace = original_replace
        assert calls == 2 and retry_destination.read_text(encoding="utf-8") == "ok"
        cases.append("atomic_replace_retries_transient_windows_reader_locks")

        success_dir = temp / "success"
        success = run_stage(
            _worker(success_dir / "runner-result.json", "success"),
            success_dir,
            timeout_seconds=5.0,
        )
        assert success["status"] == "passed"
        assert (success_dir / "performance.json").is_file()
        assert (success_dir / "performance.md").is_file()
        assert (success_dir / "environment.json").is_file()
        assert not (success_dir / "performance.incomplete.json").exists()
        saved = json.loads((success_dir / "performance.json").read_text(encoding="utf-8"))
        assert saved["stage"]["peak_working_set_bytes"] > 0
        assert saved["stage"]["incremental_peak_rss_bytes"] >= 0
        assert saved["stage"]["started_available_ram_bytes"] > 0
        assert saved["stage"]["ended_available_ram_bytes"] > 0
        cases.append("success_atomically_promotes_final_artifact_with_peak_memory")

        try:
            run_stage(
                _worker(success_dir / "runner-result.json", "success"),
                success_dir,
                timeout_seconds=5.0,
            )
        except FileExistsError as exc:
            assert "not empty" in str(exc)
        else:
            raise AssertionError("Expected non-empty output rejection")
        cases.append("non_empty_output_directory_is_rejected")

        timeout_dir = temp / "timeout"
        progress_path = timeout_dir / "progress.json"
        timeout = run_stage(
            _worker(timeout_dir / "runner-result.json", "sleep", progress_path),
            timeout_dir,
            timeout_seconds=0.2,
            progress_path=progress_path,
            expected_runs=1,
        )
        assert timeout["status"] == "INVALID_TIMEOUT" and timeout["timeout"]
        assert timeout["timeout_scope"] == "measured:1"
        assert (timeout_dir / "performance.incomplete.json").is_file()
        assert not (timeout_dir / "performance.json").exists()
        cases.append("per_run_heartbeat_timeout_stops_only_the_exact_process")

        failure_dir = temp / "failure"
        failure = run_stage(
            _worker(failure_dir / "runner-result.json", "fail"),
            failure_dir,
            timeout_seconds=5.0,
        )
        assert failure["status"] == "PROCESS_FAILED" and failure["exit_code"] == 3
        assert (failure_dir / "performance.incomplete.json").is_file()
        assert not (failure_dir / "performance.json").exists()
        cases.append("nonzero_exit_never_promotes_partial_evidence")

        missing_dir = temp / "missing"
        missing = run_stage(
            _worker(missing_dir / "runner-result.json", "missing"),
            missing_dir,
            timeout_seconds=5.0,
        )
        assert missing["status"] == "RUNNER_RESULT_MISSING"
        assert (missing_dir / "performance.incomplete.json").is_file()
        cases.append("missing_runner_payload_has_a_stable_failure_status")

    print(json.dumps({"status": "passed", "tests": len(cases), "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
