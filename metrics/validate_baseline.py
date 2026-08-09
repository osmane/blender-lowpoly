from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from metrics.decimate_baseline import collapse, planar
from metrics.procedural_models import build_cases
from spike.phase0a_common import preflight_topology


REQUIRED_METRICS = {
    "tri_count", "vert_count", "sampled_hausdorff_fwd", "sampled_hausdorff_bwd",
    "sampled_surface_distance_mean", "volume_drift", "normal_dev_p50",
    "normal_dev_p95", "normal_dev_max", "min_tri_angle", "tri_angle_p01",
    "render_diff", "runtime_seconds", "peak_memory_bytes", "sample_count", "seed",
}


def _after_double_dash() -> list[str]:
    return sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default=str(ROOT / "results" / "baseline.json"))
    args = parser.parse_args(_after_double_dash())
    path = Path(args.input)
    if not path.is_absolute():
        path = (ROOT / path).resolve()
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("profile") != "full" or payload.get("status") != "passed":
        raise AssertionError("Expected a passed full-profile baseline")
    rows = payload["rows"]
    measured = [row for row in rows if row["status"] == "ok"]
    unsupported = [row for row in rows if row["status"] == "unsupported_input"]
    if len(measured) != 40 or len(unsupported) != 2:
        raise AssertionError((len(measured), len(unsupported)))
    if {row["preflight_result"] for row in unsupported} != {"open_mesh_unsupported", "non_manifold_vertex"}:
        raise AssertionError("Unexpected preflight result set")
    for row in measured:
        missing = REQUIRED_METRICS - row.keys()
        if missing:
            raise AssertionError(f"{row['model']} missing {sorted(missing)}")
        numeric = [row[key] for key in REQUIRED_METRICS if key not in {"seed", "sample_count"}]
        if any(value is None or not math.isfinite(value) for value in numeric):
            raise AssertionError(f"{row['model']} has non-finite metrics")
        if row["tri_count"] <= 0 or row["sample_count"] < 100_000 or row["peak_memory_bytes"] <= 0:
            raise AssertionError(f"{row['model']} has invalid count/memory fields")

    by_key = {(row["model"], row["method"], float(row["requested_ratio"])): row for row in measured}
    rerun_counts = []
    for case in build_cases("full"):
        preflight = preflight_topology(case.tris)
        if preflight is not None:
            continue
        for method in ("collapse", "planar"):
            for ratio in (0.75, 0.50, 0.25, 0.10):
                result = collapse(case.verts, case.tris, ratio) if method == "collapse" else planar(case.verts, case.tris, ratio)
                expected = by_key[(case.key, method, ratio)]
                if len(result.tris) != expected["tri_count"]:
                    raise AssertionError(
                        f"Nondeterministic count for {case.key}/{method}/{ratio}: "
                        f"{len(result.tris)} != {expected['tri_count']}"
                    )
                rerun_counts.append((case.key, method, ratio, len(result.tris)))
    print(json.dumps({"status": "passed", "validated_rows": len(measured), "deterministic_count_reruns": len(rerun_counts)}, indent=2))


if __name__ == "__main__":
    main()
