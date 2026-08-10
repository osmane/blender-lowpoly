from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from addon.bvh_ref import BlenderBVHReference
from core.contracts import SimplifyOptions
from core.mesh_validation import topology_preflight
from core.simplify import simplify
from core.volume import VolumeState, signed_volume
from spike.phase0a_common import icosahedron


def main() -> None:
    verts, tris = icosahedron()
    original_verts = verts.copy()
    original_tris = tris.copy()
    reference = BlenderBVHReference.from_mesh(verts, tris)
    volume_state = VolumeState.from_mesh(verts, tris)
    (result_verts, result_tris), report = simplify(
        verts,
        tris,
        locked=None,
        reference=reference,
        volume_state=volume_state,
        options=SimplifyOptions(),
    )
    assert report.stop_reason in ("target_reached", "quality_budget_exhausted")
    assert report.final_triangles == len(result_tris)
    assert topology_preflight(result_tris) is None
    assert np.array_equal(verts, original_verts) and np.array_equal(tris, original_tris)
    assert np.isclose(signed_volume(result_verts, result_tris), volume_state.current_closed_volume)
    print(
        json.dumps(
            {
                "status": "passed",
                "tests": 1,
                "cases": ["main_loop_with_blender_bvh"],
                "final_triangles": report.final_triangles,
                "stop_reason": report.stop_reason,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
