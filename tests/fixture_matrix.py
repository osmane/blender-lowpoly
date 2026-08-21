"""The regression matrices the engine work must not disturb.

Two matrices live here.  ``FIXTURE_MATRIX`` is the nine closed/open removal
cases of Phase 5 R1; ``FUSE_FIXTURE_MATRIX`` is the Phase 6 addition that
pins the ``FUSE`` and ``BOTH`` modes, whose digests are recorded in
``tests/phase6_fuse_baseline.json`` from the pre-Phase-6 core.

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
#: Phase 6 B3: the fuse-side digests, recorded from the pre-Phase-6 core so the
#: bit-identity check compares against history rather than against a second run
#: of the build under test.
FUSE_BASELINE_PATH = Path(__file__).resolve().parent / "phase6_fuse_baseline.json"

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
        "cube2": lambda: subdivided_cube(2),
        "cube4": lambda: subdivided_cube(4),
        "cube8": lambda: subdivided_cube(8),
        "icosahedron": icosahedron,
        "icosphere2": lambda: subdivided_icosphere(2),
        "icosphere3": lambda: subdivided_icosphere(3),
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


#: Phase 6, section 9 R2.  Eleven closed cases -- the fuse primitive never runs
#: on an open mesh, so every case here is closed -- chosen to cover both gate
#: regimes, because section 2.1 measured that the two have different
#: bottlenecks: with the surface gate on a run is 68-85% reference queries,
#: with it off it is numpy dispatch inside the candidate scan.  Both goals,
#: both fuse-capable primitives, flat and curved geometry.
FUSE_FIXTURE_MATRIX: tuple[tuple[str, str, dict], ...] = (
    (
        "fuse_cube4_volume_shape",
        "cube4",
        dict(
            simplify_primitive="FUSE",
            optimization_mode="VOLUME_LIMIT",
            preserve_surface_shape=True,
            max_local_volume_drift=0.005,
            max_total_volume_drift=0.05,
            max_surface_distance_ratio=0.02,
            max_normal_deviation_deg=45.0,
        ),
    ),
    (
        "both_cube4_volume_shape",
        "cube4",
        dict(
            simplify_primitive="BOTH",
            optimization_mode="VOLUME_LIMIT",
            preserve_surface_shape=True,
            max_local_volume_drift=0.005,
            max_total_volume_drift=0.05,
            max_surface_distance_ratio=0.02,
            max_normal_deviation_deg=45.0,
        ),
    ),
    (
        "fuse_cube4_volume_open_gate",
        "cube4",
        dict(
            simplify_primitive="FUSE",
            optimization_mode="VOLUME_LIMIT",
            max_local_volume_drift=0.005,
            max_total_volume_drift=0.05,
        ),
    ),
    (
        "both_cube4_volume_open_gate",
        "cube4",
        dict(
            simplify_primitive="BOTH",
            optimization_mode="VOLUME_LIMIT",
            max_local_volume_drift=0.005,
            max_total_volume_drift=0.05,
        ),
    ),
    (
        "fuse_icosphere2_target",
        "icosphere2",
        dict(
            simplify_primitive="FUSE",
            target_ratio=0.60,
            max_total_volume_drift=0.05,
            max_surface_distance_ratio=0.05,
            max_normal_deviation_deg=60.0,
            min_triangle_angle_deg=1.0,
        ),
    ),
    (
        "both_icosphere2_target",
        "icosphere2",
        dict(
            simplify_primitive="BOTH",
            target_ratio=0.60,
            max_total_volume_drift=0.05,
            max_surface_distance_ratio=0.05,
            max_normal_deviation_deg=60.0,
            min_triangle_angle_deg=1.0,
        ),
    ),
    (
        "fuse_icosphere2_volume_shape",
        "icosphere2",
        dict(
            simplify_primitive="FUSE",
            optimization_mode="VOLUME_LIMIT",
            preserve_surface_shape=True,
            max_local_volume_drift=0.005,
            max_total_volume_drift=0.02,
            max_surface_distance_ratio=0.02,
            max_normal_deviation_deg=45.0,
        ),
    ),
    (
        "fuse_cube8_volume_open_gate",
        "cube8",
        dict(
            simplify_primitive="FUSE",
            optimization_mode="VOLUME_LIMIT",
            max_local_volume_drift=0.005,
            max_total_volume_drift=0.01,
        ),
    ),
    (
        "both_icosphere3_volume_open_gate",
        "icosphere3",
        dict(
            simplify_primitive="BOTH",
            optimization_mode="VOLUME_LIMIT",
            max_local_volume_drift=0.005,
            max_total_volume_drift=0.01,
        ),
    ),
    (
        "both_cube2_volume_open_gate",
        "cube2",
        dict(
            simplify_primitive="BOTH",
            optimization_mode="VOLUME_LIMIT",
            max_local_volume_drift=0.005,
            max_total_volume_drift=0.05,
        ),
    ),
    (
        "fuse_icosahedron_volume_open_gate",
        "icosahedron",
        dict(
            simplify_primitive="FUSE",
            optimization_mode="VOLUME_LIMIT",
            max_local_volume_drift=0.05,
            max_total_volume_drift=0.20,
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


def collect_fuse() -> list[dict]:
    """Run the fuse matrix.

    Nothing is stripped here: the Phase 6 baseline is recorded from a core that
    already reports every Phase 5 field, so B2 covers ``asdict(report)`` whole.
    """

    return [
        case_record(name, mesh_name, overrides)
        for name, mesh_name, overrides in FUSE_FIXTURE_MATRIX
    ]


def main() -> None:
    """Regenerate one of the recorded baselines.

    Guarded behind ``--write`` / ``--write-fuse`` on purpose: these files are
    the only evidence that the removal and the fuse paths did not move, and
    they are only meaningful when recorded from a build whose result is known
    good.
    """

    arguments = sys.argv[1:]
    if "--write" in arguments:
        BASELINE_PATH.write_text(
            json.dumps(collect(), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        print(json.dumps({"status": "written", "path": str(BASELINE_PATH)}, indent=2))
        return
    if "--write-fuse" in arguments:
        FUSE_BASELINE_PATH.write_text(
            json.dumps(collect_fuse(), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        print(
            json.dumps({"status": "written", "path": str(FUSE_BASELINE_PATH)}, indent=2)
        )
        return
    raise SystemExit(
        "refusing to overwrite a recorded baseline without --write or --write-fuse"
    )


if __name__ == "__main__":
    main()
