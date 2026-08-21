from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
for entry in (str(ROOT), str(HERE)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from core.contracts import SimplifyOptions
from core.mesh_validation import boundary_loops, topology_preflight
from core.simplify import _select_competing_operation, simplify
from core.volume import OpenVolumeState, THRESHOLD_TOLERANCE
from open_reference import BruteForceReference
from spike.phase0a_common import flag_grid, open_cylinder


MAX_TRIANGLES = 10_000


@dataclass(frozen=True)
class _Plan:
    local_volume_delta: float
    local_displacement_ratio: float


def _fixture(label, mesh):
    verts, tris = mesh
    print(f"FIXTURE {label}: V={len(verts)} T={len(tris)}")
    assert len(tris) <= MAX_TRIANGLES, (label, len(tris))
    return verts, tris


def _options(**overrides) -> SimplifyOptions:
    values = dict(
        open_mesh_enabled=True,
        open_goal="TARGET_RATIO",
        target_ratio=0.50,
        simplify_primitive="BOTH",
        boundary_mode="SIMPLIFY",
        max_boundary_distance_ratio=1.0,
        max_open_local_displacement_ratio=0.10,
        max_open_total_volume_ratio=0.20,
        max_surface_distance_ratio=0.10,
        max_normal_deviation_deg=90.0,
        min_triangle_angle_deg=1.0,
    )
    values.update(overrides)
    return SimplifyOptions(**values)


def _run(verts, tris, options):
    return simplify(
        verts,
        tris,
        locked=None,
        reference=BruteForceReference(verts, tris),
        volume_state=OpenVolumeState.from_mesh(verts, tris),
        options=options,
    )


def _mesh_bytes(mesh) -> bytes:
    verts, tris = mesh
    return (
        np.asarray(verts, dtype="<f8").tobytes()
        + np.asarray(tris, dtype="<i4").tobytes()
    )


def _choose(removal: _Plan, fuse: _Plan, total_limit: float = 1.0):
    return _select_competing_operation(
        removal,  # type: ignore[arg-type]
        fuse,  # type: ignore[arg-type]
        volume_state=OpenVolumeState.create(1.0, 1.0),
        total_budget_limit=total_limit,
        open_mode=True,
        volume_epsilon=1e-12,
    )


def main() -> None:
    cases = []

    removal = _Plan(local_volume_delta=1e-3, local_displacement_ratio=1e-3)
    fuse = _Plan(local_volume_delta=1e-6, local_displacement_ratio=1e-2)
    selection = _choose(removal, fuse)
    assert selection.primitive == "removal" and selection.plan is removal

    # Raw |dV| points the other way here.  The dimensionless patch-normalised
    # ratio is authoritative and therefore selects Fuse.
    removal = _Plan(local_volume_delta=1e-9, local_displacement_ratio=1e-2)
    fuse = _Plan(local_volume_delta=1e-3, local_displacement_ratio=1e-3)
    assert abs(removal.local_volume_delta) < abs(fuse.local_volume_delta)
    selection = _choose(removal, fuse)
    assert selection.primitive == "fuse" and selection.plan is fuse
    cases.append("open_competition_has_removal_and_fuse_winners_by_local_ratio")
    cases.append("patch_normalisation_overrides_the_opposite_raw_volume_order")

    removal = _Plan(
        local_volume_delta=1e-4,
        local_displacement_ratio=4.1 * THRESHOLD_TOLERANCE,
    )
    fuse = _Plan(
        local_volume_delta=2e-4,
        local_displacement_ratio=4.4 * THRESHOLD_TOLERANCE,
    )
    selection = _choose(removal, fuse)
    assert selection.primitive == "fuse" and selection.tie_win
    cases.append("exact_dimensionless_bucket_tie_goes_to_fuse")

    removal = _Plan(local_volume_delta=2.0, local_displacement_ratio=1e-6)
    fuse = _Plan(local_volume_delta=0.1, local_displacement_ratio=1e-2)
    selection = _choose(removal, fuse, total_limit=0.5)
    assert selection.primitive == "fuse" and selection.plan is fuse
    cases.append("prospective_total_budget_precedes_local_winner_selection")

    fixtures = {
        "flag": _fixture("flag_grid(8,6)", flag_grid(8, 6)),
        "cylinder": _fixture("open_cylinder(12,4)", open_cylinder(12, 4)),
    }
    measured = {}
    for label, (verts, tris) in fixtures.items():
        first_mesh, first_report = _run(verts, tris, _options())
        second_mesh, second_report = _run(verts, tris, _options())
        assert first_report.simplify_primitive == "BOTH"
        assert first_report.accepted_fuses > 0
        assert first_report.fuse_tie_wins > 0
        assert first_report.accepted_removals + first_report.accepted_fuses == (
            first_report.committed_removals
        )
        assert len(tris) - len(first_mesh[1]) == (
            2 * first_report.committed_removals
            - first_report.boundary_removed_count
        )
        assert first_report.open_max_local_displacement_ratio <= (
            first_report.max_open_local_displacement_ratio + THRESHOLD_TOLERANCE
        )
        assert first_report.open_total_displacement_ratio <= (
            first_report.max_open_total_volume_ratio + THRESHOLD_TOLERANCE
        )
        assert topology_preflight(first_mesh[1], allow_boundary=True) is None
        assert len(boundary_loops(first_mesh[1])) == len(boundary_loops(tris))
        assert any(key.startswith("fuse:") for key in first_report.rejected_by_reason)
        if label == "flag":
            assert any(
                key.startswith("removal:")
                for key in first_report.rejected_by_reason
            )
            assert first_report.accepted_removals > 0
        assert _mesh_bytes(first_mesh) == _mesh_bytes(second_mesh)
        assert asdict(first_report) == asdict(second_report)
        measured[label] = {
            "initial_triangles": len(tris),
            "final_triangles": len(first_mesh[1]),
            "accepted_removals": first_report.accepted_removals,
            "accepted_fuses": first_report.accepted_fuses,
            "fuse_tie_wins": first_report.fuse_tie_wins,
            "boundary_removed": first_report.boundary_removed_count,
        }
    cases.append("open_both_commits_exact_journal_counters_and_prefixed_reasons")
    cases.append("open_both_mesh_and_report_are_bit_deterministic")

    print(
        json.dumps(
            {"status": "passed", "tests": len(cases), "cases": cases, "measured": measured},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
