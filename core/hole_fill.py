"""Mode B: cap small boundary loops, run the closed pipeline, strip the caps.

The virtual fan added here is accounting scaffolding, not geometry the user ever
sees.  It exists so a *nearly* closed mesh -- a sphere with a few small holes,
say -- can be simplified against the closed volume budget it deserves instead of
the weaker displacement budget of Mode A.  A sheet has no volume to preserve
once capped, so the fill refuses it (``sheet_like_input``) and the caller falls
back to Mode A.

No self-intersection test is performed on the fan; per handoff section 5.1 that
is an accepted limitation, made visible through the filled/skipped counters.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from core.contracts import SimplifyOptions, SimplifyReport
from core.mesh_validation import boundary_loops, boundary_vertex_mask
from core.reference import ReferenceSurface
from core.simplify import simplify
from core.volume import VolumeState, bbox_diagonal, triangle_area_sum


#: A capped input counts as a sheet when the volume it encloses is negligible
#: against the surface-area/diagonal scale.  Measured on the Phase 4 fixtures:
#: sheets land at 1e-18 in exact arithmetic and around 1e-7 once Blender's
#: single-precision vertex storage breaks the cancellation, a thin tube
#: (r/h = 0.01) at 4.9e-3, and solids -- sphere, cylinder -- at ~1e-1.  The
#: purely numerical initial_volume_too_small test of handoff section 5.1 sits
#: below the float32 noise floor and therefore never fires on a real mesh.
SHEET_VOLUME_RATIO = 1e-3


class HoleFillUnavailable(RuntimeError):
    """Mode B cannot run on this input; the caller should fall back to Mode A."""

    def __init__(self, reason: str, *, skipped_loop_count: int = 0):
        super().__init__(reason)
        self.reason = reason
        self.skipped_loop_count = int(skipped_loop_count)


@dataclass(frozen=True)
class HoleFill:
    verts: np.ndarray
    tris: np.ndarray
    locked: np.ndarray
    real_vertex_count: int
    real_triangle_count: int
    filled_loop_count: int
    virtual_triangle_count: int

    @property
    def virtual_vertex_count(self) -> int:
        return len(self.verts) - self.real_vertex_count


def fill_boundary_loops(
    verts: np.ndarray,
    tris: np.ndarray,
    max_fill_loop_edges: int,
) -> HoleFill:
    """Cap every boundary loop with a centroid fan wound against the real faces.

    Raises :class:`HoleFillUnavailable` when any loop exceeds the budget, since
    a partially filled mesh is still open and the closed pipeline cannot run on
    it at all.
    """

    verts = np.asarray(verts, dtype=np.float64)
    tris = np.asarray(tris, dtype=np.int32)
    if verts.ndim != 2 or verts.shape[1:] != (3,):
        raise ValueError("verts must have shape (N, 3)")
    if tris.ndim != 2 or tris.shape[1:] != (3,):
        raise ValueError("tris must have shape (M, 3)")
    limit = int(max_fill_loop_edges)
    if limit < 3:
        raise ValueError("max_fill_loop_edges must be at least 3")

    loops = boundary_loops(tris)
    if not loops:
        raise HoleFillUnavailable("already_closed")
    oversized = [loop for loop in loops if len(loop) > limit]
    if oversized:
        raise HoleFillUnavailable(
            "fill_loop_too_large",
            skipped_loop_count=len(oversized),
        )

    real_vertex_count = len(verts)
    extra_points = []
    extra_faces = []
    for loop in loops:
        centroid_index = real_vertex_count + len(extra_points)
        extra_points.append(verts[list(loop)].mean(axis=0))
        for index, vertex in enumerate(loop):
            following = loop[(index + 1) % len(loop)]
            # The loop runs along the real faces' winding, so the cap has to
            # run against it for the capped surface to stay consistently wound.
            extra_faces.append((following, vertex, centroid_index))

    filled_verts = np.vstack((verts, np.asarray(extra_points, dtype=np.float64)))
    filled_tris = np.vstack((tris, np.asarray(extra_faces, dtype=np.int32)))
    locked = np.zeros(len(filled_verts), dtype=bool)
    locked[real_vertex_count:] = True
    locked[: real_vertex_count] = boundary_vertex_mask(tris, real_vertex_count)
    return HoleFill(
        verts=filled_verts,
        tris=filled_tris,
        locked=locked,
        real_vertex_count=real_vertex_count,
        real_triangle_count=len(tris),
        filled_loop_count=len(loops),
        virtual_triangle_count=len(extra_faces),
    )


def strip_virtual_geometry(
    verts: np.ndarray,
    tris: np.ndarray,
    virtual_vertex_count: int,
    expected_virtual_triangles: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Remove the virtual fan from a compacted simplification result.

    ``compact_mesh`` renumbers surviving vertices in ascending original order
    and the virtual vertices are both the highest indices and permanently
    locked, so they occupy the trailing block of the result.  Anything that
    contradicts that -- a missing cap, a virtual index left in a real face --
    means the plan and the mesh disagreed, which is a ``plan_mismatch``.
    """

    verts = np.asarray(verts, dtype=np.float64)
    tris = np.asarray(tris, dtype=np.int32)
    virtual_vertex_count = int(virtual_vertex_count)
    if virtual_vertex_count <= 0:
        raise ValueError("virtual_vertex_count must be positive")
    boundary_index = len(verts) - virtual_vertex_count
    if boundary_index <= 0:
        raise ValueError("plan_mismatch: virtual geometry outnumbers the result")

    virtual_faces = np.any(tris >= boundary_index, axis=1)
    if int(virtual_faces.sum()) != int(expected_virtual_triangles):
        raise ValueError("plan_mismatch: the temporary fill did not survive intact")
    if not np.all(np.all(tris[virtual_faces] < len(verts), axis=1)):
        raise ValueError("plan_mismatch: virtual face references an unknown vertex")
    real_tris = tris[~virtual_faces].copy()
    if len(real_tris) == 0:
        raise ValueError("plan_mismatch: the temporary fill consumed the mesh")
    if int(real_tris.max()) >= boundary_index:
        raise ValueError("plan_mismatch: a real face still references virtual geometry")
    used = np.unique(real_tris)
    if len(used) != boundary_index or int(used[0]) != 0 or int(used[-1]) != boundary_index - 1:
        raise ValueError("plan_mismatch: stripping left unused real vertices")
    return verts[:boundary_index].copy(), real_tris


def simplify_with_temporary_fill(
    verts: np.ndarray,
    tris: np.ndarray,
    reference: ReferenceSurface | None,
    options: SimplifyOptions,
) -> tuple[tuple[np.ndarray, np.ndarray], SimplifyReport]:
    """Run Mode B end to end, or raise :class:`HoleFillUnavailable`.

    ``reference`` must be built from the *real* triangles only (handoff section
    5.3): sampling against the virtual fan would make distances near a capped
    hole meaningless.
    """

    if not options.open_mesh_enabled or not options.temp_hole_fill:
        raise ValueError("simplify_with_temporary_fill requires the Mode B options")

    fill = fill_boundary_loops(verts, tris, options.max_fill_loop_edges)
    try:
        volume_state = VolumeState.from_mesh(fill.verts, fill.tris)
    except ValueError as exc:
        # A capped sheet encloses numerically nothing, which is exactly the
        # signal that the percentage-based closed budget cannot work here.
        if str(exc) in ("initial_volume_too_small", "open_mesh_unsupported"):
            raise HoleFillUnavailable("sheet_like_input") from exc
        raise
    sheet_scale = triangle_area_sum(verts, tris) * bbox_diagonal(fill.verts)
    if abs(volume_state.initial_closed_volume) <= SHEET_VOLUME_RATIO * sheet_scale:
        raise HoleFillUnavailable("sheet_like_input")

    # The closed pipeline never removes the locked cap, so the requested ratio
    # is re-expressed against the filled triangle count before handing it over.
    requested_real_triangles = options.target_ratio * fill.real_triangle_count
    filled_ratio = (
        requested_real_triangles + fill.virtual_triangle_count
    ) / len(fill.tris)
    closed_options = replace(
        options,
        open_mesh_enabled=False,
        temp_hole_fill=False,
        # Mode B hands the closed pipeline a scaffolded mesh, and a merge into
        # a virtual cap vertex would rewire a real face onto geometry that is
        # about to be stripped.  Section 9, R2 keeps Open Mesh on removal, and
        # that includes the capped route.
        simplify_primitive="REMOVAL",
        optimization_mode=(
            "TARGET_RATIO" if options.open_goal == "TARGET_RATIO" else "VOLUME_LIMIT"
        ),
        target_ratio=float(min(1.0, max(1e-6, filled_ratio))),
    )
    (result_verts, result_tris), report = simplify(
        fill.verts,
        fill.tris,
        locked=fill.locked,
        reference=reference,
        volume_state=volume_state,
        options=closed_options,
    )
    stripped_verts, stripped_tris = strip_virtual_geometry(
        result_verts,
        result_tris,
        fill.virtual_vertex_count,
        fill.virtual_triangle_count,
    )

    # Report the mesh the user handed in, not the scaffolded one.
    report.initial_triangles = fill.real_triangle_count
    report.final_triangles = len(stripped_tris)
    report.achieved_ratio = report.final_triangles / report.initial_triangles
    report.requested_ratio = options.target_ratio
    report.open_mesh_enabled = True
    report.open_goal = options.open_goal
    report.boundary_mode = options.boundary_mode
    report.max_open_local_displacement_ratio = options.max_open_local_displacement_ratio
    report.max_open_total_volume_ratio = options.max_open_total_volume_ratio
    report.boundary_vertex_count = int(
        boundary_vertex_mask(tris, fill.real_vertex_count).sum()
    )
    report.boundary_locked_count = report.boundary_vertex_count
    report.boundary_removed_count = 0
    report.filled_loop_count = fill.filled_loop_count
    report.skipped_loop_count = 0
    report.virtual_triangle_count = fill.virtual_triangle_count
    return (stripped_verts, stripped_tris), report
