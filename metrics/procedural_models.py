from __future__ import annotations

from dataclasses import dataclass
import bpy
import numpy as np

from spike.phase0a_common import (
    bow_tie_vertex,
    cube_with_hole,
    flag_grid,
    icosahedron,
    open_cylinder,
    pinched_boundary,
    sphere_with_holes,
    triangulated_cube,
)


@dataclass(frozen=True)
class ModelCase:
    key: str
    label: str
    supported: bool
    expected_preflight: str | None
    verts: np.ndarray
    tris: np.ndarray
    provenance: dict
    #: Phase 4: the case is only supported once the Open Mesh contract is on.
    open_mesh: bool = False


def _subdivide_sphere(level: int) -> tuple[np.ndarray, np.ndarray]:
    verts, tris = icosahedron()
    vertices = [vertex.copy() for vertex in verts]
    faces = [tuple(map(int, tri)) for tri in tris]
    for _ in range(level):
        midpoint_cache: dict[tuple[int, int], int] = {}

        def midpoint(a: int, b: int) -> int:
            edge = tuple(sorted((a, b)))
            if edge not in midpoint_cache:
                point = (vertices[a] + vertices[b]) * 0.5
                point /= np.linalg.norm(point)
                midpoint_cache[edge] = len(vertices)
                vertices.append(point)
            return midpoint_cache[edge]

        subdivided = []
        for a, b, c in faces:
            ab, bc, ca = midpoint(a, b), midpoint(b, c), midpoint(c, a)
            subdivided.extend(((a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)))
        faces = subdivided
    return np.asarray(vertices, dtype=np.float64), np.asarray(faces, dtype=np.int32)


def _extract_evaluated(obj: bpy.types.Object) -> tuple[np.ndarray, np.ndarray]:
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        mesh.calc_loop_triangles()
        verts = np.asarray([vertex.co[:] for vertex in mesh.vertices], dtype=np.float64)
        tris = np.asarray([triangle.vertices[:] for triangle in mesh.loop_triangles], dtype=np.int32)
        return verts, tris
    finally:
        evaluated.to_mesh_clear()


def _delete_object(obj: bpy.types.Object) -> None:
    mesh = obj.data
    bpy.data.objects.remove(obj, do_unlink=True)
    if mesh.users == 0:
        bpy.data.meshes.remove(mesh)


def _beveled_cube() -> tuple[np.ndarray, np.ndarray]:
    verts, tris = triangulated_cube()
    mesh = bpy.data.meshes.new("phase0b_beveled_cube_source")
    mesh.from_pydata(verts.tolist(), [], tris.tolist())
    obj = bpy.data.objects.new("phase0b_beveled_cube", mesh)
    bpy.context.scene.collection.objects.link(obj)
    bevel = obj.modifiers.new("Deterministic Bevel", "BEVEL")
    bevel.width = 0.18
    bevel.segments = 2
    bevel.affect = "EDGES"
    triangulate = obj.modifiers.new("Triangulate", "TRIANGULATE")
    try:
        return _extract_evaluated(obj)
    finally:
        _delete_object(obj)


def _organic_character(level: int) -> tuple[np.ndarray, np.ndarray]:
    verts, tris = _subdivide_sphere(level)
    source = verts.copy()
    head = np.exp(-((source[:, 2] - 0.38) / 0.32) ** 2)
    jaw = np.exp(-((source[:, 2] + 0.18) / 0.22) ** 2)
    nose = np.exp(-((source[:, 0] / 0.22) ** 2 + ((source[:, 2] - 0.18) / 0.18) ** 2))
    verts[:, 0] *= 0.68 + 0.16 * head + 0.08 * jaw
    verts[:, 1] *= 0.62 + 0.10 * head
    verts[:, 1] += 0.16 * nose * np.maximum(source[:, 1], 0.0)
    verts[:, 2] *= 1.08
    return verts, tris


def _subdivide_linear(verts: np.ndarray, tris: np.ndarray, levels: int) -> tuple[np.ndarray, np.ndarray]:
    vertices = [vertex.copy() for vertex in np.asarray(verts, dtype=np.float64)]
    faces = [tuple(map(int, tri)) for tri in np.asarray(tris, dtype=np.int32)]
    for _ in range(levels):
        midpoint_cache: dict[tuple[int, int], int] = {}

        def midpoint(a: int, b: int) -> int:
            edge = tuple(sorted((a, b)))
            if edge not in midpoint_cache:
                midpoint_cache[edge] = len(vertices)
                vertices.append((vertices[a] + vertices[b]) * 0.5)
            return midpoint_cache[edge]

        subdivided = []
        for a, b, c in faces:
            ab, bc, ca = midpoint(a, b), midpoint(b, c), midpoint(c, a)
            subdivided.extend(((a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)))
        faces = subdivided
    return np.asarray(vertices, dtype=np.float64), np.asarray(faces, dtype=np.int32)


def _thin_walled_shell(level: int) -> tuple[np.ndarray, np.ndarray]:
    outer_verts, outer_tris = triangulated_cube()
    outer_verts, outer_tris = _subdivide_linear(outer_verts, outer_tris, level)
    inner_verts = outer_verts * 0.94
    inner_tris = outer_tris[:, [0, 2, 1]] + len(outer_verts)
    return np.vstack((outer_verts, inner_verts)), np.vstack((outer_tris, inner_tris))


def _static_prop(level: int) -> tuple[np.ndarray, np.ndarray]:
    verts, tris = _subdivide_sphere(level)
    verts = verts * np.asarray([1.55, 0.72, 0.48], dtype=np.float64)
    # A deterministic low-poly prop-like asymmetry without topology changes.
    verts[:, 2] += 0.12 * (verts[:, 0] ** 2 - verts[:, 1] ** 2)
    return verts, tris


def build_open_cases(profile: str) -> list[ModelCase]:
    """Phase 4 fixtures: manifolds with boundary, plus the pinched rejection."""

    columns, rows = (10, 8) if profile == "smoke" else (40, 30)
    segments, rings = (12, 4) if profile == "smoke" else (32, 12)
    sphere_level = 2 if profile == "smoke" else 4
    return [
        ModelCase(
            "flag_sheet",
            f"Sine-displaced {columns}x{rows} flag sheet",
            True,
            None,
            *flag_grid(columns, rows),
            {"generator": "sine_grid", "columns": columns, "rows": rows},
            open_mesh=True,
        ),
        ModelCase(
            "uncapped_cylinder",
            f"Uncapped {segments}x{rings} cylinder",
            True,
            None,
            *open_cylinder(segments, rings),
            {"generator": "open_tube", "segments": segments, "rings": rings},
            open_mesh=True,
        ),
        ModelCase(
            "sphere_one_hole",
            f"Subdiv {sphere_level} sphere with one hole",
            True,
            None,
            *sphere_with_holes(sphere_level, 1),
            {"generator": "punched_icosphere", "level": sphere_level, "holes": 1},
            open_mesh=True,
        ),
        ModelCase(
            "sphere_many_holes",
            f"Subdiv {sphere_level} sphere with four holes",
            True,
            None,
            *sphere_with_holes(sphere_level, 4),
            {"generator": "punched_icosphere", "level": sphere_level, "holes": 4},
            open_mesh=True,
        ),
        ModelCase(
            "pinched_boundary",
            "Two sheets welded at one boundary vertex",
            False,
            "boundary_non_manifold",
            *pinched_boundary(),
            {"generator": "two_triangles_sharing_a_vertex"},
            open_mesh=True,
        ),
    ]


def build_cases(profile: str) -> list[ModelCase]:
    sphere_level = 2 if profile == "smoke" else 5
    prop_level = 1 if profile == "smoke" else 3
    character_level = 2 if profile == "smoke" else 3
    shell_level = 1 if profile == "smoke" else 2
    sphere = _subdivide_sphere(sphere_level)
    bevel = _beveled_cube()
    character = _organic_character(character_level)
    shell = _thin_walled_shell(shell_level)
    prop = _static_prop(prop_level)
    hole = cube_with_hole()
    bow_tie = bow_tie_vertex()
    return [
        ModelCase("icosphere", f"Subdiv {sphere_level} icosphere", True, None, *sphere, {"generator": "fixed_icosahedron_midpoint", "level": sphere_level}),
        ModelCase("beveled_cube", "Beveled cube", True, None, *bevel, {"generator": "fixed_cube_blender_bevel", "width": 0.18, "segments": 2}),
        ModelCase("organic_character", "Procedural organic character proxy", True, None, *character, {"generator": "deformed_fixed_icosphere", "level": character_level}),
        ModelCase("thin_walled_shell", "Thin-walled watertight shell", True, None, *shell, {"generator": "subdivided_nested_fixed_cubes", "inner_scale": 0.94, "level": shell_level}),
        ModelCase("static_prop", "UV-free static prop", True, None, *prop, {"generator": "anisotropic_icosphere", "level": prop_level}),
        ModelCase("box_with_hole", "Box with a hole", False, "open_mesh_unsupported", *hole, {"generator": "fixed_cube_remove_one_triangle"}),
        ModelCase("bow_tie", "Non-manifold bow-tie vertex", False, "non_manifold_vertex", *bow_tie, {"generator": "two_fixed_tetrahedra_share_vertex"}),
    ]
