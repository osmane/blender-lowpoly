from __future__ import annotations

import numpy as np

from spike.phase0a_common import (
    VolumeState,
    bbox_diagonal,
    bow_tie_vertex,
    cube_with_hole,
    edge_faces,
    euler_characteristic,
    icosahedron,
    link_condition_counterexample,
    link_condition_reason,
    minimum_triangle_angle_deg,
    open_plane,
    preflight_topology,
    signed_volume,
    simulate_collapse,
    tetrahedron,
    triangulated_cube,
)


def _find_valid_collapse(verts, tris):
    for source, target in sorted(edge_faces(tris)):
        for directed in ((source, target), (target, source)):
            simulation, reason = simulate_collapse(verts, tris, *directed)
            if simulation is not None and preflight_topology(simulation.tris) is None:
                return directed, simulation
    raise AssertionError("No valid endpoint collapse found in procedural mesh")


def _volume_budget_checks() -> dict:
    state = VolumeState.create(initial=10.0, diagonal=2.0)
    exact_positive = state.evaluate(1.0, 0.1, 0.2)
    exact_negative = state.evaluate(-1.0, 0.1, 0.2)
    assert exact_positive[0] is None and exact_negative[0] is None
    assert exact_positive[1:] == exact_negative[1:]

    over_local = state.evaluate(1.0 + 1e-10, 0.1, 1.0)
    assert over_local[0] == "local_volume_drift"

    state.current = 11.5
    before = state.current
    over_total = state.evaluate(0.4, 0.1, 0.18)
    assert over_total[0] == "total_volume_drift" and state.current == before
    accepted = state.evaluate(-0.2, 0.1, 0.18)
    assert accepted[0] is None
    state.accept(-0.2)
    assert state.current == before - 0.2

    small_volume_rejected = False
    try:
        VolumeState.create(initial=8e-12, diagonal=2.0)
    except ValueError as exc:
        small_volume_rejected = str(exc) == "initial_volume_too_small"
    assert small_volume_rejected
    return {
        "positive_negative_symmetric": True,
        "exact_threshold_accepted": True,
        "over_local_rejected": True,
        "over_total_rejected_without_mutation": True,
        "accepted_updates_once": True,
        "near_zero_initial_rejected": True,
    }


def run() -> dict:
    tetra_verts, tetra_tris = tetrahedron()
    cube_verts, cube_tris = triangulated_cube()
    sphere_verts, sphere_tris = icosahedron()
    hole_verts, hole_tris = cube_with_hole()
    plane_verts, plane_tris = open_plane()
    bow_verts, bow_tris = bow_tie_vertex()
    counter_verts, counter_tris = link_condition_counterexample()

    preflight = {
        "tetrahedron": preflight_topology(tetra_tris),
        "triangulated_cube": preflight_topology(cube_tris),
        "low_subdiv_icosphere": preflight_topology(sphere_tris),
        "box_with_hole": preflight_topology(hole_tris),
        "open_plane": preflight_topology(plane_tris),
        "bow_tie_vertex": preflight_topology(bow_tris),
    }
    assert preflight == {
        "tetrahedron": None,
        "triangulated_cube": None,
        "low_subdiv_icosphere": None,
        "box_with_hole": "open_mesh_unsupported",
        "open_plane": "open_mesh_unsupported",
        "bow_tie_vertex": "non_manifold_vertex",
    }
    assert link_condition_reason(counter_tris, 0, 1) == "topology_link_condition"

    tetra_volume = signed_volume(tetra_verts, tetra_tris)
    assert tetra_volume > 0.0
    assert np.isclose(tetra_volume, 8.0 / 3.0)
    _tetra_collapse, tetra_reason = simulate_collapse(tetra_verts, tetra_tris, 0, 1)
    assert tetra_reason == "duplicate_or_degenerate"

    (cube_source, cube_target), cube_simulation = _find_valid_collapse(cube_verts, cube_tris)
    assert len(cube_simulation.tris) == len(cube_tris) - 2
    assert preflight_topology(cube_simulation.tris) is None
    _flipped_cube, cube_flip_reason = simulate_collapse(cube_verts, cube_tris, 0, 2)
    assert cube_flip_reason == "normal_flip"

    (source, target), simulation = _find_valid_collapse(sphere_verts, sphere_tris)
    assert len(simulation.removed_faces) == 2
    assert source not in set(map(int, simulation.tris.ravel()))
    assert all(len(faces) == 2 for faces in edge_faces(simulation.tris).values())
    assert euler_characteristic(len(sphere_verts), sphere_tris) == 2
    assert euler_characteristic(len(sphere_verts) - 1, simulation.tris) == 2

    initial_volume = signed_volume(sphere_verts, sphere_tris)
    final_volume = signed_volume(sphere_verts, simulation.tris)
    local_origin = sphere_verts[np.unique(simulation.changed_old)].mean(axis=0)
    delta = signed_volume(sphere_verts, simulation.changed_new, local_origin) - signed_volume(
        sphere_verts, simulation.changed_old, local_origin
    )
    absolute_error = abs((initial_volume + delta) - final_volume)
    relative_error = absolute_error / abs(final_volume)
    tolerance = 1e-12 * bbox_diagonal(sphere_verts) ** 3
    assert absolute_error <= tolerance or relative_error <= 1e-10

    translated = sphere_verts + np.asarray([1e6, -2e6, 3e6], dtype=np.float64)
    translated_origin = translated[np.unique(simulation.changed_old)].mean(axis=0)
    translated_delta = signed_volume(translated, simulation.changed_new, translated_origin) - signed_volume(
        translated, simulation.changed_old, translated_origin
    )
    translation_error = abs(delta - translated_delta)
    translation_tolerance = max(tolerance, 1e-8 * abs(delta))
    assert translation_error <= translation_tolerance, {
        "delta": delta,
        "translated_delta": translated_delta,
        "error": translation_error,
        "tolerance": translation_tolerance,
    }

    valid_topological_candidates = []
    for verts, tris in ((cube_verts, cube_tris), (sphere_verts, sphere_tris)):
        for source_candidate, target_candidate in sorted(edge_faces(tris)):
            for directed in ((source_candidate, target_candidate), (target_candidate, source_candidate)):
                candidate, _ = simulate_collapse(verts, tris, *directed)
                if candidate is not None and preflight_topology(candidate.tris) is None:
                    valid_topological_candidates.append(minimum_triangle_angle_deg(verts, candidate.tris))
    assert valid_topological_candidates
    below_five = sum(angle < 5.0 for angle in valid_topological_candidates)

    return {
        "status": "passed",
        "preflight": preflight,
        "link_condition_counterexample": "topology_link_condition",
        "procedural_details": {
            "tetrahedron_signed_volume": tetra_volume,
            "tetrahedron_collapse_rejection": tetra_reason,
            "cube_valid_collapse": {
                "source": cube_source,
                "target": cube_target,
                "initial_triangles": len(cube_tris),
                "final_triangles": len(cube_simulation.tris),
            },
            "cube_normal_flip_rejection": cube_flip_reason,
        },
        "collapse": {
            "mesh": "low_subdiv_icosphere",
            "source": source,
            "target": target,
            "initial_triangles": len(sphere_tris),
            "final_triangles": len(simulation.tris),
            "removed_triangles": len(simulation.removed_faces),
            "closed_two_manifold_after": True,
            "euler_before": 2,
            "euler_after": 2,
        },
        "volume": {
            "initial": initial_volume,
            "full_after": final_volume,
            "incremental_after": initial_volume + delta,
            "delta": delta,
            "absolute_error": absolute_error,
            "relative_error": relative_error,
            "absolute_tolerance": tolerance,
            "translation_invariance_error": translation_error,
            "translation_invariance_tolerance": translation_tolerance,
        },
        "volume_budget": _volume_budget_checks(),
        "minimum_angle_probe": {
            "valid_candidate_count": len(valid_topological_candidates),
            "minimum_observed_deg": min(valid_topological_candidates),
            "candidates_below_5_deg": below_five,
            "decision": "preserve_5_deg_for_phase0b" if below_five == 0 else "review_5_deg_before_phase0b",
        },
    }
