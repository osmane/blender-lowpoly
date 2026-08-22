from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from metrics.run_high_poly_performance import (
    _options,
    _process_working_set_bytes,
    _run_once,
    assert_deterministic,
    deterministic_stats,
)
from spike.phase0a_common import flag_grid, subdivided_icosphere


def _args(mesh_type: str, primitive: str, boundary_mode: str = "PRESERVE"):
    return argparse.Namespace(
        mesh_type=mesh_type,
        simplify_primitive=primitive,
        target_ratio=0.50,
        boundary_mode=boundary_mode,
    )


def _run(fingerprint="same", report=None, stats=None, topology=None):
    return {
        "output_fingerprint": fingerprint,
        "report": report or {"simplify_primitive": "FUSE"},
        "stats": stats
        or {"heap_pops": 4, "pass_seconds": [0.1], "prefix_scan_seconds": 0.2, "replay_seconds": 0.0},
        "output_topology": topology or {"boundary_loops": 0},
    }


def _write_obj(path: Path, verts, tris) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for x, y, z in verts:
            handle.write(f"v {float(x):.17g} {float(y):.17g} {float(z):.17g}\n")
        for a, b, c in tris:
            handle.write(f"f {int(a) + 1} {int(b) + 1} {int(c) + 1}\n")


def main() -> None:
    cases = []
    closed_fuse = _options(_args("CLOSED", "FUSE"))
    closed_both = _options(_args("CLOSED", "BOTH"))
    assert closed_fuse.optimization_mode == "TARGET_RATIO"
    assert closed_fuse.target_ratio == 0.50 and closed_fuse.preserve_surface_shape
    assert closed_fuse.simplify_primitive == "FUSE"
    assert closed_both.simplify_primitive == "BOTH"
    assert not closed_fuse.open_mesh_enabled
    assert (_process_working_set_bytes() or 0) > 0
    cases.append("closed_fuse_and_both_use_the_product_target_ratio_profile")

    preserve = _options(_args("OPEN", "FUSE", "PRESERVE"))
    simplify = _options(_args("OPEN", "BOTH", "SIMPLIFY"))
    assert preserve.open_mesh_enabled and preserve.open_goal == "TARGET_RATIO"
    assert preserve.boundary_mode == "PRESERVE" and simplify.boundary_mode == "SIMPLIFY"
    assert preserve.max_open_local_displacement_ratio == 0.005
    assert preserve.max_open_total_volume_ratio == 0.005
    assert not preserve.temp_hole_fill
    cases.append("open_boundary_modes_and_displacement_budgets_are_forwarded")

    with tempfile.TemporaryDirectory(prefix="phase9-runner-") as raw_temp:
        temp = Path(raw_temp)
        closed_path = temp / "closed.obj"
        open_path = temp / "open.obj"
        _write_obj(closed_path, *subdivided_icosphere(1))
        _write_obj(open_path, *flag_grid(4, 3))
        closed_run = _run_once(closed_path, "CLOSED", closed_fuse)
        open_run = _run_once(open_path, "OPEN", simplify)
        assert closed_run["report"]["simplify_primitive"] == "FUSE"
        assert open_run["report"]["simplify_primitive"] == "BOTH"
        assert closed_run["output_topology"]["boundary_loops"] == 0
        assert open_run["output_topology"]["boundary_loops"] == 1
        assert closed_run["stats"]["pass_seconds"]
        assert open_run["stats"]["pass_seconds"]
    cases.append("small_closed_and_open_fixtures_exercise_real_fuse_and_both_runs")

    first = _run()
    second = _run(
        stats={"heap_pops": 4, "pass_seconds": [9.0], "prefix_scan_seconds": 8.0, "replay_seconds": 7.0}
    )
    assert_deterministic([first, second])
    assert deterministic_stats(first["stats"]) == {"heap_pops": 4}
    cases.append("timing_fields_are_excluded_from_counter_determinism")

    for field, changed in (
        ("fingerprint", _run(fingerprint="changed")),
        ("report", _run(report={"simplify_primitive": "BOTH"})),
        ("counters", _run(stats={"heap_pops": 5})),
        ("topology", _run(topology={"boundary_loops": 1})),
    ):
        try:
            assert_deterministic([first, changed])
        except ValueError as exc:
            assert "NON_DETERMINISTIC" in str(exc), (field, exc)
        else:
            raise AssertionError(f"Expected deterministic rejection for {field}")
    cases.append("fingerprint_report_counters_and_topology_are_binding")

    print(json.dumps({"status": "passed", "tests": len(cases), "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
