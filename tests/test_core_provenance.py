from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.contracts import SimplifyOptions
from core.simplify import simplify, simplify_outcome_steps
from core.volume import VolumeState
from spike.phase0a_common import icosahedron


class PermissiveReference:
    def nearest(self, points):
        normals = np.zeros_like(points)
        normals[:, 2] = 1.0
        return np.zeros(len(points), dtype=np.float64), normals


def consume(steps):
    while True:
        try:
            next(steps)
        except StopIteration as completed:
            return completed.value


def options(primitive):
    return SimplifyOptions(
        target_ratio=0.75,
        max_local_volume_drift=1.0,
        max_total_volume_drift=1.0,
        max_surface_distance_ratio=1.0,
        max_normal_deviation_deg=180.0,
        min_triangle_angle_deg=0.001,
        simplify_primitive=primitive,
    )


def main() -> None:
    cases = []
    verts, tris = icosahedron()
    for primitive in ("REMOVAL", "FUSE", "BOTH"):
        expected = simplify(
            verts,
            tris,
            None,
            PermissiveReference(),
            VolumeState.from_mesh(verts, tris),
            options(primitive),
        )
        outcomes = []
        for _ in range(2):
            outcomes.append(
                consume(
                    simplify_outcome_steps(
                        verts,
                        tris,
                        None,
                        PermissiveReference(),
                        VolumeState.from_mesh(verts, tris),
                        options(primitive),
                    )
                )
            )
        first, second = outcomes
        assert first.verts.tobytes() == expected[0][0].tobytes()
        assert first.tris.tobytes() == expected[0][1].tobytes()
        assert first.report == expected[1]
        for array in asdict(first.provenance).values():
            assert isinstance(array, np.ndarray)
        assert not first.provenance.source_vertex_ids.flags.writeable
        assert not first.provenance.live_face_slots.flags.writeable
        assert not first.provenance.face_creation_pass_ids.flags.writeable
        assert np.array_equal(
            verts[first.provenance.source_vertex_ids],
            first.verts,
        )
        assert len(first.provenance.live_face_slots) == len(first.tris)
        assert first.provenance.source_vertex_ids.tobytes() == second.provenance.source_vertex_ids.tobytes()
        assert first.provenance.live_face_slots.tobytes() == second.provenance.live_face_slots.tobytes()
        assert first.provenance.face_creation_pass_ids.tobytes() == second.provenance.face_creation_pass_ids.tobytes()
        cases.append(f"{primitive.lower()}_legacy_parity_and_provenance")

    class PassEndOnlyTotalState(VolumeState):
        def evaluate_max_total_volume_drift(self, delta_volume, _limit):
            return super().evaluate_max_total_volume_drift(delta_volume, 1.0)

    recovery_options = SimplifyOptions(
        optimization_mode="VOLUME_LIMIT",
        max_local_volume_drift=1.0,
        max_total_volume_drift=0.20,
        max_surface_distance_ratio=1.0,
        max_normal_deviation_deg=180.0,
        min_triangle_angle_deg=0.001,
    )
    recovery_outcomes = []
    for _ in range(2):
        base = VolumeState.from_mesh(verts, tris)
        state = PassEndOnlyTotalState(
            base.initial_closed_volume,
            base.current_closed_volume,
            base.denominator,
            base.volume_epsilon,
            base.volume_origin,
        )
        recovery_outcomes.append(
            consume(
                simplify_outcome_steps(
                    verts,
                    tris,
                    None,
                    PermissiveReference(),
                    state,
                    recovery_options,
                )
            )
        )
    first, second = recovery_outcomes
    assert first.report.rollback_count > 0
    assert first.report.recovery_status == second.report.recovery_status
    assert first.provenance.source_vertex_ids.tobytes() == second.provenance.source_vertex_ids.tobytes()
    assert first.provenance.live_face_slots.tobytes() == second.provenance.live_face_slots.tobytes()
    assert first.provenance.face_creation_pass_ids.tobytes() == second.provenance.face_creation_pass_ids.tobytes()
    cases.append("recovery_provenance_is_deterministic")

    print(json.dumps({"status": "passed", "tests": len(cases), "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
