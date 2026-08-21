"""The nine-case regression matrix the Phase 5 primitive must not disturb.

``simplify_primitive = REMOVAL`` is required to stay byte-identical to the
Phase 4 pipeline (Phase 5 handoff section 9, R1).  The matrix below is the
contract that check runs against: five closed cases, four open ones, covering
both goals, the surface gates, boundary SIMPLIFY, and the Mode B temporary
fill.  ``tests/phase5_removal_baseline.json`` holds the digests recorded from
the pre-Phase-5 code, so the check compares against history and not against a
second run of the same build.
"""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import asdict
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
for entry in (str(ROOT), str(HERE)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from core.contracts import SimplifyOptions
from core.hole_fill import simplify_with_temporary_fill
from core.mesh_validation import boundary_vertex_mask
from core.simplify import simplify
from core.volume import OpenVolumeState, VolumeState
from spike.phase0a_common import (
    flag_grid,
    icosahedron,
    open_cylinder,
    sphere_with_holes,
    subdivided_cube,
    subdivided_icosphere,
    triangulated_cube,
)
from open_reference import BruteForceReference


BASELINE_PATH = Path(__file__).resolve().parent / "phase5_removal_baseline.json"

#: Report fields Phase 5 added.  The recorded baseline predates them, so R1
#: compares everything except these, then asserts them separately.
PHASE5_REPORT_FIELDS = (
    "simplify_primitive",
    "accepted_removals",
    "accepted_fuses",
    "fuse_tie_wins",
    "max_accepted_valence",
)


def _mesh(name: str):
    builders = {
        "cube": triangulated_cube,
        "cube4": lambda: subdivided_cube(4),
        "icosahedron": icosahedron,
        "icosphere2": lambda: subdivided_icosphere(2),
        "flag": lambda: flag_grid(8, 6),
        "cylinder": lambda: open_cylinder(12, 4),
        "sphere_holes": lambda: sphere_with_holes(2, 1),
    }
    verts, tris = builders[name]()
    return np.asarray(verts, dtype=np.float64), np.asarray(tris, dtype=np.int32)


FIXTURE_MATRIX: tuple[tuple[str, str, dict], ...] = (
    ("closed_cube_target", "cube", dict(target_ratio=0.50)),
    (
        "closed_cube4_target",
        "cube4",
        dict(target_ratio=0.50, max_total_volume_drift=0.05),
    ),
    (
        "closed_icosahedron_volume",
        "icosahedron",
        dict(
            optimization_mode="VOLUME_LIMIT",
            max_local_volume_drift=0.05,
            max_total_volume_drift=0.20,
        ),
    ),
    (
        "closed_icosphere_target",
        "icosphere2",
        dict(
            target_ratio=0.60,
            max_total_volume_drift=0.05,
            max_surface_distance_ratio=0.05,
            max_normal_deviation_deg=60.0,
            min_triangle_angle_deg=1.0,
        ),
    ),
    (
        "closed_icosphere_volume_shape",
        "icosphere2",
        dict(
            optimization_mode="VOLUME_LIMIT",
            preserve_surface_shape=True,
            max_local_volume_drift=0.005,
            max_total_volume_drift=0.02,
            max_surface_distance_ratio=0.02,
            max_normal_deviation_deg=45.0,
        ),
    ),
    (
        "open_flag_target",
        "flag",
        dict(
            open_mesh_enabled=True,
            open_goal="TARGET_RATIO",
            target_ratio=0.55,
            max_open_local_displacement_ratio=0.01,
            max_open_total_volume_ratio=0.05,
            max_surface_distance_ratio=0.02,
            max_normal_deviation_deg=45.0,
            min_triangle_angle_deg=1.0,
        ),
    ),
    (
        "open_flag_displacement",
        "flag",
        dict(
            open_mesh_enabled=True,
            open_goal="DISPLACEMENT_LIMIT",
            max_open_local_displacement_ratio=0.01,
            max_open_total_volume_ratio=0.05,
            min_triangle_angle_deg=1.0,
        ),
    ),
    (
        "open_cylinder_boundary_simplify",
        "cylinder",
        dict(
            open_mesh_enabled=True,
            open_goal="TARGET_RATIO",
            target_ratio=0.60,
            boundary_mode="SIMPLIFY",
            max_boundary_distance_ratio=0.05,
            max_open_local_displacement_ratio=0.02,
            max_open_total_volume_ratio=0.10,
            max_surface_distance_ratio=0.05,
            max_normal_deviation_deg=60.0,
            min_triangle_angle_deg=1.0,
        ),
    ),
    (
        "open_sphere_holes_temp_fill",
        "sphere_holes",
        dict(
            open_mesh_enabled=True,
            open_goal="TARGET_RATIO",
            target_ratio=0.60,
            temp_hole_fill=True,
            max_fill_loop_edges=64,
            max_local_volume_drift=0.01,
            max_total_volume_drift=0.05,
            max_surface_distance_ratio=0.05,
            max_normal_deviation_deg=60.0,
        ),
    ),
)


def mesh_digest(mesh) -> str:
    verts, tris = mesh
    return hashlib.sha256(
        np.asarray(verts, dtype="<f8").tobytes()
        + np.asarray(tris, dtype="<i4").tobytes()
    ).hexdigest()


def run_case(mesh_name: str, overrides: dict):
    """Run one matrix case and return ``(mesh, report)``."""

    verts, tris = _mesh(mesh_name)
    options = SimplifyOptions(**overrides)
    goal = options.open_goal if options.open_mesh_enabled else options.optimization_mode
    surface_shape_enabled = goal == "TARGET_RATIO" or options.preserve_surface_shape
    reference = BruteForceReference(verts, tris) if surface_shape_enabled else None

    if options.open_mesh_enabled and options.temp_hole_fill:
        return simplify_with_temporary_fill(verts, tris, reference, options)

    if options.open_mesh_enabled:
        volume_state = OpenVolumeState.from_mesh(verts, tris)
        locked = (
            boundary_vertex_mask(tris, len(verts))
            if options.boundary_mode == "PRESERVE"
            else None
        )
    else:
        volume_state = VolumeState.from_mesh(verts, tris)
        locked = None
    return simplify(
        verts,
        tris,
        locked=locked,
        reference=reference,
        volume_state=volume_state,
        options=options,
    )


def case_record(name: str, mesh_name: str, overrides: dict) -> dict:
    mesh, report = run_case(mesh_name, overrides)
    payload = asdict(report)
    return {
        "name": name,
        "mesh_sha256": mesh_digest(mesh),
        "report": payload,
    }


def collect(strip_phase5: bool = False) -> list[dict]:
    records = []
    for name, mesh_name, overrides in FIXTURE_MATRIX:
        record = case_record(name, mesh_name, overrides)
        if strip_phase5:
            for field in PHASE5_REPORT_FIELDS:
                record["report"].pop(field, None)
        records.append(record)
    return records


def main() -> None:
    """Regenerate the recorded baseline.

    Guarded behind ``--write`` on purpose: the file is R1's only evidence that
    the removal path did not move, and it is only meaningful when recorded from
    a build whose removal path is known good.
    """

    if "--write" not in sys.argv[1:]:
        raise SystemExit(
            "refusing to overwrite the recorded R1 baseline without --write"
        )
    BASELINE_PATH.write_text(
        json.dumps(collect(), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"status": "written", "path": str(BASELINE_PATH)}, indent=2))


if __name__ == "__main__":
    main()
