from __future__ import annotations

import numpy as np

from addon.bridge import mesh_arrays
from addon.uv_transfer import capture_uv_layer
from core.contracts import PreflightIssue
from core.mesh_validation import boundary_loops, topology_preflight
from core.volume import OpenVolumeState, VolumeState


MESSAGES = {
    "object_mode_required": ("Object Mode is required.", "Switch to Object Mode."),
    "active_mesh_required": ("One active mesh object is required.", "Select one mesh object."),
    "scale_not_applied": ("Object scale must be (1, 1, 1).", "Apply Scale."),
    "modifiers_unsupported": ("Modifier stack must be empty.", "Apply or remove modifiers."),
    "mesh_not_triangulated": ("All faces must be triangles.", "Triangulate the mesh."),
    "open_mesh_unsupported": (
        "This mesh has boundary edges.",
        "Select Open Mesh above, or close the holes first.",
    ),
    "boundary_non_manifold": (
        "A boundary vertex touches more than two boundary edges.",
        "Repair the pinched boundary.",
    ),
    "sheet_like_input": (
        "Temporary hole filling needs an input that encloses a volume once capped.",
        "Turn off Temporary Hole Fill and use the local displacement criterion.",
    ),
    "fill_loop_too_large": (
        "A boundary loop is longer than the temporary fill limit.",
        "Raise Max Fill Loop Edges or turn off Temporary Hole Fill.",
    ),
    "initial_area_too_small": (
        "Mesh surface area is too small for the displacement budget.",
        "Use a mesh with a numerically meaningful surface area.",
    ),
    "non_manifold_edge": ("Non-manifold edges are unsupported.", "Repair manifold topology."),
    "non_manifold_vertex": ("Non-manifold vertex fans are unsupported.", "Repair manifold topology."),
    "inconsistent_winding": ("Face winding is inconsistent.", "Recalculate face orientation."),
    "multiple_materials_unsupported": ("Only one material is supported.", "Reduce the mesh to one material."),
    "multiple_uv_layers_unsupported": ("Only one UV layer is supported.", "Keep one active UV layer."),
    "uv_non_finite": ("The active UV layer contains NaN or infinite values.", "Repair the UV coordinates."),
    "uv_layout_misaligned": ("The UV corner layout does not match the triangular mesh.", "Rebuild the UV layer."),
    "uv_boundary_simplify_unsupported": ("UV transfer does not support simplified open boundaries yet.", "Select Preserve Boundary."),
    "uv_temp_fill_unsupported": ("UV transfer does not support Temporary Hole Fill yet.", "Turn off Temporary Hole Fill."),
    "shape_keys_unsupported": ("Shape keys are unsupported in this version.", "Remove or apply shape keys."),
    "vertex_groups_unsupported": ("Vertex groups are unsupported in this version.", "Remove vertex groups."),
    "custom_attributes_unsupported": ("Custom mesh attributes are unsupported in this version.", "Remove custom attributes."),
    "initial_volume_too_small": (
        "Closed mesh volume is too small for percentage-based limits.",
        "Use a closed mesh with a numerically meaningful volume.",
    ),
}


def _issue(code: str) -> PreflightIssue:
    message, action = MESSAGES[code]
    return PreflightIssue(code, message, action)


def open_mesh_advisory(verts, tris) -> str | None:
    """Non-blocking note shown when the open contract runs on an odd input."""

    if not len(boundary_loops(tris)):
        return (
            "This mesh is already closed; the main VoluLithe panel is the "
            "usual choice. The local displacement criterion still applies."
        )
    return None


def preflight(
    context,
    obj=None,
    open_mesh: bool = False,
    boundary_mode: str = "PRESERVE",
    temp_hole_fill: bool = False,
) -> PreflightIssue | None:
    if context.mode != "OBJECT":
        return _issue("object_mode_required")
    obj = obj or context.active_object
    if obj is None or obj.type != "MESH":
        return _issue("active_mesh_required")
    if not np.allclose(tuple(obj.scale), (1.0, 1.0, 1.0), rtol=0.0, atol=1e-8):
        return _issue("scale_not_applied")
    if len(obj.modifiers):
        return _issue("modifiers_unsupported")
    mesh = obj.data
    if any(len(polygon.vertices) != 3 for polygon in mesh.polygons):
        return _issue("mesh_not_triangulated")
    if len(mesh.materials) > 1:
        return _issue("multiple_materials_unsupported")
    if len(mesh.uv_layers) > 1:
        return _issue("multiple_uv_layers_unsupported")
    if len(mesh.uv_layers) == 1:
        if open_mesh and boundary_mode == "SIMPLIFY":
            return _issue("uv_boundary_simplify_unsupported")
        if open_mesh and temp_hole_fill:
            return _issue("uv_temp_fill_unsupported")
        try:
            capture_uv_layer(mesh, len(mesh.polygons))
        except ValueError as exc:
            if str(exc) in ("uv_non_finite", "uv_layout_misaligned"):
                return _issue(str(exc))
            raise
    if mesh.shape_keys is not None:
        return _issue("shape_keys_unsupported")
    if len(obj.vertex_groups):
        return _issue("vertex_groups_unsupported")
    # Blender's OBJ importer creates ``material_index`` even when the source
    # has no material assignments.  It is a built-in face attribute, not
    # user-authored custom data, and is harmless under the single-material
    # input contract checked above.
    builtin_attributes = {"position", "material_index", "sharp_face"}
    if len(mesh.uv_layers) == 1:
        builtin_attributes.add(mesh.uv_layers[0].name)
    custom_attributes = [
        attribute.name for attribute in mesh.attributes
        if attribute.name not in builtin_attributes and not attribute.is_internal
    ]
    if custom_attributes:
        return _issue("custom_attributes_unsupported")
    verts, tris = mesh_arrays(mesh)
    topology_code = topology_preflight(tris, allow_boundary=open_mesh)
    if topology_code is not None:
        return _issue(topology_code)
    try:
        if open_mesh:
            OpenVolumeState.from_mesh(verts, tris)
        else:
            VolumeState.from_mesh(verts, tris)
    except ValueError as exc:
        if str(exc) in ("initial_volume_too_small", "initial_area_too_small"):
            return _issue(str(exc))
        raise
    return None
