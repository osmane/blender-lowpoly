from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from addon.bvh_ref import BlenderBVHReference
from core.gates import evaluate_surface_patch
from spike.envelope_probe import (
    CANDIDATE,
    CASES,
    DISTANCE_THRESHOLD,
    NORMAL_THRESHOLD_DEG,
    _grid_bvh,
)


def main() -> None:
    tris = np.asarray(((0, 1, 2),), dtype=np.int32)
    cases = []
    original_reference = BlenderBVHReference.from_mesh(CANDIDATE, tris)
    original_result = evaluate_surface_patch(
        CANDIDATE,
        tris,
        original_reference,
        bbox_diagonal=3.0,
        max_surface_distance_ratio=DISTANCE_THRESHOLD / 3.0,
        max_normal_deviation_deg=NORMAL_THRESHOLD_DEG,
    )
    assert original_result.rejection_reason is None
    cases.append("original_mesh_bvh")
    for case in CASES:
        reference = BlenderBVHReference(_grid_bvh(case))
        result = evaluate_surface_patch(
            CANDIDATE,
            tris,
            reference,
            bbox_diagonal=3.0,
            max_surface_distance_ratio=DISTANCE_THRESHOLD / 3.0,
            max_normal_deviation_deg=NORMAL_THRESHOLD_DEG,
        )
        assert (result.rejection_reason is not None) == case.expected_violation, (case.key, result)
        cases.append(case.key)
    print(json.dumps({"status": "passed", "tests": len(cases), "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
