from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np

from core.mesh_validation import topology_preflight
from core.topology import CollapseDelta, VertexRemovalPlan


VOLUME_EPSILON_SCALE = 1e-12
AREA_EPSILON_SCALE = 1e-12
THRESHOLD_TOLERANCE = float(np.finfo(np.float64).eps * 8.0)


def _mesh_arrays(verts: np.ndarray, tris: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    verts = np.asarray(verts, dtype=np.float64)
    tris = np.asarray(tris, dtype=np.int32)
    if verts.ndim != 2 or verts.shape[1:] != (3,):
        raise ValueError("verts must have shape (N, 3)")
    if tris.ndim != 2 or tris.shape[1:] != (3,):
        raise ValueError("tris must have shape (M, 3)")
    if not np.all(np.isfinite(verts)):
        raise ValueError("verts must be finite")
    if len(tris) and (int(tris.min()) < 0 or int(tris.max()) >= len(verts)):
        raise ValueError("triangle index is out of range")
    return verts, tris


def bbox_diagonal(verts: np.ndarray) -> float:
    verts = np.asarray(verts, dtype=np.float64)
    if verts.ndim != 2 or verts.shape[1:] != (3,) or len(verts) == 0:
        raise ValueError("verts must have non-empty shape (N, 3)")
    if not np.all(np.isfinite(verts)):
        raise ValueError("verts must be finite")
    return float(np.linalg.norm(verts.max(axis=0) - verts.min(axis=0)))


def signed_volume(
    verts: np.ndarray,
    tris: np.ndarray,
    origin: np.ndarray | None = None,
) -> float:
    verts, tris = _mesh_arrays(verts, tris)
    points = verts[tris]
    if origin is not None:
        origin = np.asarray(origin, dtype=np.float64)
        if origin.shape != (3,) or not np.all(np.isfinite(origin)):
            raise ValueError("origin must be a finite shape-(3,) point")
        points = points - origin
    terms = np.einsum("ij,ij->i", points[:, 0], np.cross(points[:, 1], points[:, 2]))
    return float(math.fsum(map(float, terms)) / 6.0)


def triangle_area_sum(verts: np.ndarray, tris: np.ndarray) -> float:
    """Total unsigned area of ``tris``, summed in a stable order."""

    verts, tris = _mesh_arrays(verts, tris)
    if len(tris) == 0:
        return 0.0
    points = verts[tris]
    crosses = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])
    lengths = np.linalg.norm(crosses, axis=1)
    return float(math.fsum(map(float, lengths)) * 0.5)


def patch_area_from_rows(
    rows,
    tri_tuples,
) -> float:
    """Numpy-free patch area for the per-candidate open-mesh displacement gate."""

    terms = []
    for a, b, c in tri_tuples:
        pa = rows[a]
        pb = rows[b]
        pc = rows[c]
        ux, uy, uz = pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2]
        vx, vy, vz = pc[0] - pa[0], pc[1] - pa[1], pc[2] - pa[2]
        cross_x = uy * vz - uz * vy
        cross_y = uz * vx - ux * vz
        cross_z = ux * vy - uy * vx
        terms.append(
            math.sqrt(cross_x * cross_x + cross_y * cross_y + cross_z * cross_z)
        )
    return math.fsum(terms) * 0.5


def patch_volume_delta(
    verts: np.ndarray,
    old_tris: np.ndarray,
    new_tris: np.ndarray,
) -> float:
    verts, old_tris = _mesh_arrays(verts, old_tris)
    _new_verts, new_tris = _mesh_arrays(verts, new_tris)
    indices = np.concatenate((old_tris.ravel(), new_tris.ravel()))
    if len(indices) == 0:
        return 0.0
    origin = verts[np.unique(indices)].mean(axis=0, dtype=np.float64)
    return signed_volume(verts, new_tris, origin) - signed_volume(verts, old_tris, origin)


def collapse_volume_delta(
    verts: np.ndarray,
    original_tris: np.ndarray,
    plan: CollapseDelta,
) -> float:
    old_faces = tuple(sorted(plan.removed_faces + plan.rewired_faces))
    old_patch = np.asarray(original_tris, dtype=np.int32)[list(old_faces)]
    new_patch = plan.rewired_tris
    return patch_volume_delta(verts, old_patch, new_patch)


def _patch_signed_volume_rows(
    rows,
    tri_tuples,
    origin_x: float,
    origin_y: float,
    origin_z: float,
) -> float:
    terms = []
    for a, b, c in tri_tuples:
        pa = rows[a]
        pb = rows[b]
        pc = rows[c]
        x0, y0, z0 = pa[0] - origin_x, pa[1] - origin_y, pa[2] - origin_z
        x1, y1, z1 = pb[0] - origin_x, pb[1] - origin_y, pb[2] - origin_z
        x2, y2, z2 = pc[0] - origin_x, pc[1] - origin_y, pc[2] - origin_z
        terms.append(
            x0 * (y1 * z2 - z1 * y2) + y0 * (z1 * x2 - x1 * z2) + z0 * (x1 * y2 - y1 * x2)
        )
    return math.fsum(terms) / 6.0


def vertex_removal_volume_delta(
    verts: np.ndarray,
    plan: VertexRemovalPlan,
    vert_rows=None,
) -> float:
    """Signed volume between the old and new patch of one removal.

    A boundary-vertex plan carries a virtual cap triangle; adding it to the old
    patch makes both patches span the same closed cycle, which is the condition
    that makes the difference independent of the origin.  The cap uses only
    vertices the star already contains, so the shared local origin is unchanged.
    """

    if vert_rows is None:
        old_tris = plan.old_tris
        if plan.cap_triangle is not None:
            old_tris = np.vstack(
                (
                    np.asarray(old_tris, dtype=np.int32),
                    np.asarray((plan.cap_triangle,), dtype=np.int32),
                )
            )
        return patch_volume_delta(verts, old_tris, plan.new_tris)
    verts = np.asarray(verts, dtype=np.float64)
    old_tris = np.asarray(plan.old_tris, dtype=np.int32)
    new_tris = np.asarray(plan.new_tris, dtype=np.int32)
    indices = np.concatenate((old_tris.ravel(), new_tris.ravel()))
    origin_x, origin_y, origin_z = (
        verts[np.unique(indices)].mean(axis=0, dtype=np.float64).tolist()
    )
    old_tuples = tuple(tuple(map(int, tri)) for tri in old_tris)
    if plan.cap_triangle is not None:
        old_tuples = old_tuples + (plan.cap_triangle,)
    new_tuples = plan.triangulation_key or tuple(
        tuple(map(int, tri)) for tri in new_tris
    )
    new_volume = _patch_signed_volume_rows(
        vert_rows,
        new_tuples,
        origin_x,
        origin_y,
        origin_z,
    )
    old_volume = _patch_signed_volume_rows(
        vert_rows,
        old_tuples,
        origin_x,
        origin_y,
        origin_z,
    )
    return new_volume - old_volume


@dataclass(frozen=True)
class VolumeEvaluation:
    rejection_reason: str | None
    delta_volume: float
    candidate_closed_volume: float
    local_drift: float
    total_drift: float


@dataclass(frozen=True)
class RetainedVolumeEvaluation:
    rejection_reason: str | None
    delta_volume: float
    candidate_closed_volume: float
    retained_volume_ratio: float


@dataclass(frozen=True)
class LocalVolumeEvaluation:
    rejection_reason: str | None
    delta_volume: float
    local_drift: float


@dataclass(frozen=True)
class TotalVolumeEvaluation:
    rejection_reason: str | None
    delta_volume: float
    candidate_closed_volume: float
    total_drift: float


@dataclass(frozen=True)
class OpenDisplacementEvaluation:
    rejection_reason: str | None
    delta_volume: float
    patch_area: float
    displacement_height: float
    displacement_ratio: float


@dataclass
class OpenVolumeState:
    """Budget bookkeeping for meshes that carry boundary edges.

    The closed pipeline normalises volume drift by the initial closed volume,
    which collapses to zero on a sheet.  The open contract replaces it with the
    surface-area/diagonal scale ``A0 * D``:

    * local gate   -- ``h = |dV| / A_patch`` is the mean displacement height of
      one removal, accepted while ``h <= ratio * D``;
    * total budget -- ``|sum dV| / (A0 * D)``, signed so that oscillations
      cancel the way ``total_drift`` does for closed meshes.

    ``dV`` itself needs no closedness: two patches sharing one boundary cycle
    enclose an origin-independent volume (Lindstrom-Turk, 1998), which is
    exactly the interior-vertex one-ring case.  The signed volume of the whole
    mesh *is* origin dependent, but while the boundary does not move the
    difference between two such measurements is not, so the pass-end
    reconciliation against ``sum dV`` still holds (handoff section 4.4).
    """

    initial_area: float
    diagonal: float
    denominator: float
    initial_signed_volume: float
    accumulated_delta: float
    volume_epsilon: float
    area_epsilon: float
    volume_origin: np.ndarray | None = None

    #: Lets ``simplify`` select the open contract without touching VolumeState.
    is_open_mesh: bool = True

    @classmethod
    def create(
        cls,
        initial_area: float,
        diagonal: float,
        initial_signed_volume: float = 0.0,
        volume_origin: np.ndarray | None = None,
    ) -> OpenVolumeState:
        initial_area = float(initial_area)
        diagonal = float(diagonal)
        initial_signed_volume = float(initial_signed_volume)
        if not all(
            np.isfinite(value)
            for value in (initial_area, diagonal, initial_signed_volume)
        ):
            raise ValueError("open volume inputs must be finite")
        if diagonal < 0.0 or initial_area < 0.0:
            raise ValueError("diagonal and area must be non-negative")
        area_epsilon = AREA_EPSILON_SCALE * diagonal**2
        if initial_area <= area_epsilon:
            raise ValueError("initial_area_too_small")
        if volume_origin is not None:
            volume_origin = np.asarray(volume_origin, dtype=np.float64).copy()
            if volume_origin.shape != (3,) or not np.all(np.isfinite(volume_origin)):
                raise ValueError("volume_origin must be a finite shape-(3,) point")
            volume_origin.setflags(write=False)
        return cls(
            initial_area=initial_area,
            diagonal=diagonal,
            denominator=initial_area * diagonal,
            initial_signed_volume=initial_signed_volume,
            accumulated_delta=0.0,
            volume_epsilon=VOLUME_EPSILON_SCALE * diagonal**3,
            area_epsilon=area_epsilon,
            volume_origin=volume_origin,
        )

    @classmethod
    def from_mesh(cls, verts: np.ndarray, tris: np.ndarray) -> OpenVolumeState:
        verts, tris = _mesh_arrays(verts, tris)
        topology_reason = topology_preflight(tris, allow_boundary=True)
        if topology_reason is not None:
            raise ValueError(topology_reason)
        diagonal = bbox_diagonal(verts) if len(verts) else 0.0
        origin = (
            (verts.min(axis=0) + verts.max(axis=0)) * 0.5
            if len(verts)
            else np.zeros(3, dtype=np.float64)
        )
        return cls.create(
            triangle_area_sum(verts, tris),
            diagonal,
            signed_volume(verts, tris, origin),
            origin,
        )

    @property
    def initial_closed_volume(self) -> float:
        """Fixed-origin signed volume of the input mesh: the reconciliation anchor."""

        return self.initial_signed_volume

    @property
    def current_closed_volume(self) -> float:
        return self.initial_signed_volume + self.accumulated_delta

    @property
    def total_drift(self) -> float:
        return abs(self.accumulated_delta) / self.denominator

    def evaluate_local_displacement(
        self,
        delta_volume: float,
        patch_area: float,
        max_local_displacement_ratio: float,
    ) -> OpenDisplacementEvaluation:
        """Bound one removal by its mean displacement height over the old patch."""

        delta_volume = float(delta_volume)
        patch_area = float(patch_area)
        limit = float(max_local_displacement_ratio)
        if not all(np.isfinite(value) for value in (delta_volume, patch_area, limit)):
            raise ValueError("open displacement inputs must be finite")
        if not 0.0 <= limit <= 1.0:
            raise ValueError("max_open_local_displacement_ratio must satisfy 0 <= value <= 1")
        if patch_area <= self.area_epsilon:
            return OpenDisplacementEvaluation(
                "degenerate_patch_area",
                delta_volume,
                patch_area,
                float("inf"),
                float("inf"),
            )
        height = abs(delta_volume) / patch_area
        ratio = height / self.diagonal
        reason = (
            "open_local_displacement"
            if ratio > limit + THRESHOLD_TOLERANCE
            else None
        )
        return OpenDisplacementEvaluation(
            reason,
            delta_volume,
            patch_area,
            height,
            ratio,
        )

    def evaluate_max_total_volume_drift(
        self,
        delta_volume: float,
        max_total_volume_drift: float,
    ) -> TotalVolumeEvaluation:
        """Limit the signed displacement budget accumulated over the whole run."""

        delta_volume = float(delta_volume)
        total_limit = float(max_total_volume_drift)
        if not np.isfinite(delta_volume) or not np.isfinite(total_limit):
            raise ValueError("total volume evaluation inputs must be finite")
        if not 0.0 <= total_limit <= 1.0:
            raise ValueError("max_open_total_volume_ratio must satisfy 0 <= value <= 1")

        candidate = self.current_closed_volume + delta_volume
        total_drift = abs(self.accumulated_delta + delta_volume) / self.denominator
        reason = (
            "total_volume_drift"
            if total_drift > total_limit + THRESHOLD_TOLERANCE
            else None
        )
        return TotalVolumeEvaluation(reason, delta_volume, candidate, total_drift)

    def accept(self, delta_volume: float) -> None:
        delta_volume = float(delta_volume)
        if not np.isfinite(delta_volume):
            raise ValueError("delta_volume must be finite")
        self.accumulated_delta += delta_volume

    def full_mesh_volume(self, verts: np.ndarray, tris: np.ndarray) -> float:
        return signed_volume(verts, tris, self.volume_origin)

    def full_volume_error(self, full_volume: float) -> float:
        full_volume = float(full_volume)
        if not np.isfinite(full_volume):
            raise ValueError("full_volume must be finite")
        return abs(full_volume - self.initial_signed_volume) / self.denominator

    def full_volume_within_limit(
        self,
        full_volume: float,
        max_total_volume_drift: float,
    ) -> bool:
        limit = float(max_total_volume_drift)
        if not np.isfinite(limit) or not 0.0 <= limit <= 1.0:
            raise ValueError("max_open_total_volume_ratio must satisfy 0 <= value <= 1")
        return self.full_volume_error(full_volume) <= limit + THRESHOLD_TOLERANCE

    def resync(self, full_volume: float) -> None:
        full_volume = float(full_volume)
        if not np.isfinite(full_volume):
            raise ValueError("full_volume must be finite")
        self.accumulated_delta = full_volume - self.initial_signed_volume


@dataclass
class VolumeState:
    initial_closed_volume: float
    current_closed_volume: float
    denominator: float
    volume_epsilon: float
    volume_origin: np.ndarray | None = None

    @classmethod
    def create(
        cls,
        initial_closed_volume: float,
        diagonal: float,
        volume_origin: np.ndarray | None = None,
    ) -> VolumeState:
        initial_closed_volume = float(initial_closed_volume)
        diagonal = float(diagonal)
        if not np.isfinite(initial_closed_volume) or not np.isfinite(diagonal) or diagonal < 0.0:
            raise ValueError("volume inputs must be finite and diagonal must be non-negative")
        volume_epsilon = VOLUME_EPSILON_SCALE * diagonal**3
        if abs(initial_closed_volume) <= volume_epsilon:
            raise ValueError("initial_volume_too_small")
        if volume_origin is not None:
            volume_origin = np.asarray(volume_origin, dtype=np.float64).copy()
            if volume_origin.shape != (3,) or not np.all(np.isfinite(volume_origin)):
                raise ValueError("volume_origin must be a finite shape-(3,) point")
            volume_origin.setflags(write=False)
        return cls(
            initial_closed_volume=initial_closed_volume,
            current_closed_volume=initial_closed_volume,
            denominator=abs(initial_closed_volume),
            volume_epsilon=volume_epsilon,
            volume_origin=volume_origin,
        )

    @classmethod
    def from_mesh(cls, verts: np.ndarray, tris: np.ndarray) -> VolumeState:
        verts, tris = _mesh_arrays(verts, tris)
        topology_reason = topology_preflight(tris)
        if topology_reason is not None:
            raise ValueError(topology_reason)
        diagonal = bbox_diagonal(verts) if len(verts) else 0.0
        origin = (
            (verts.min(axis=0) + verts.max(axis=0)) * 0.5
            if len(verts)
            else np.zeros(3, dtype=np.float64)
        )
        return cls.create(signed_volume(verts, tris, origin), diagonal, origin)

    @property
    def total_drift(self) -> float:
        return abs(self.current_closed_volume - self.initial_closed_volume) / self.denominator

    @property
    def retained_volume_ratio(self) -> float:
        return abs(self.current_closed_volume) / self.denominator

    def evaluate(
        self,
        delta_volume: float,
        max_local_volume_drift: float,
        max_total_volume_drift: float,
    ) -> VolumeEvaluation:
        delta_volume = float(delta_volume)
        local_limit = float(max_local_volume_drift)
        total_limit = float(max_total_volume_drift)
        if not all(np.isfinite(value) for value in (delta_volume, local_limit, total_limit)):
            raise ValueError("volume evaluation inputs must be finite")
        if not 0.0 <= local_limit <= 1.0 or not 0.0 <= total_limit <= 1.0:
            raise ValueError("volume drift limits must satisfy 0 <= value <= 1")

        local_evaluation = self.evaluate_max_local_volume_drift(delta_volume, local_limit)
        total_evaluation = self.evaluate_max_total_volume_drift(delta_volume, total_limit)
        reason = local_evaluation.rejection_reason
        if reason is None:
            reason = total_evaluation.rejection_reason
        return VolumeEvaluation(
            reason,
            delta_volume,
            total_evaluation.candidate_closed_volume,
            local_evaluation.local_drift,
            total_evaluation.total_drift,
        )

    def evaluate_max_local_volume_drift(
        self,
        delta_volume: float,
        max_local_volume_drift: float,
    ) -> LocalVolumeEvaluation:
        """Limit one collapse against the initial closed mesh's absolute volume."""

        delta_volume = float(delta_volume)
        local_limit = float(max_local_volume_drift)
        if not np.isfinite(delta_volume) or not np.isfinite(local_limit):
            raise ValueError("local volume evaluation inputs must be finite")
        if not 0.0 <= local_limit <= 1.0:
            raise ValueError("max_local_volume_drift must satisfy 0 <= value <= 1")

        local_drift = abs(delta_volume) / self.denominator
        reason = (
            "local_volume_drift"
            if local_drift > local_limit + THRESHOLD_TOLERANCE
            else None
        )
        return LocalVolumeEvaluation(reason, delta_volume, local_drift)

    def evaluate_max_total_volume_drift(
        self,
        delta_volume: float,
        max_total_volume_drift: float,
    ) -> TotalVolumeEvaluation:
        """Limit accumulated absolute drift from the initial closed volume."""

        delta_volume = float(delta_volume)
        total_limit = float(max_total_volume_drift)
        if not np.isfinite(delta_volume) or not np.isfinite(total_limit):
            raise ValueError("total volume evaluation inputs must be finite")
        if not 0.0 <= total_limit <= 1.0:
            raise ValueError("max_total_volume_drift must satisfy 0 <= value <= 1")

        candidate = self.current_closed_volume + delta_volume
        total_drift = abs(candidate - self.initial_closed_volume) / self.denominator
        reason = (
            "total_volume_drift"
            if total_drift > total_limit + THRESHOLD_TOLERANCE
            else None
        )
        return TotalVolumeEvaluation(reason, delta_volume, candidate, total_drift)

    def evaluate_minimum_retained_volume(
        self,
        delta_volume: float,
        minimum_retained_volume_ratio: float,
    ) -> RetainedVolumeEvaluation:
        """Apply a one-sided floor to the candidate's absolute closed volume."""

        delta_volume = float(delta_volume)
        minimum_ratio = float(minimum_retained_volume_ratio)
        if not np.isfinite(delta_volume) or not np.isfinite(minimum_ratio):
            raise ValueError("retained volume inputs must be finite")
        if not 0.0 <= minimum_ratio <= 1.0:
            raise ValueError("minimum_retained_volume_ratio must satisfy 0 <= value <= 1")

        candidate = self.current_closed_volume + delta_volume
        retained_ratio = abs(candidate) / self.denominator
        reason = (
            "minimum_retained_volume"
            if retained_ratio < minimum_ratio - THRESHOLD_TOLERANCE
            else None
        )
        return RetainedVolumeEvaluation(reason, delta_volume, candidate, retained_ratio)

    def accept(self, delta_volume: float) -> None:
        delta_volume = float(delta_volume)
        if not np.isfinite(delta_volume):
            raise ValueError("delta_volume must be finite")
        self.current_closed_volume += delta_volume

    def full_mesh_volume(self, verts: np.ndarray, tris: np.ndarray) -> float:
        return signed_volume(verts, tris, self.volume_origin)

    def full_volume_error(self, full_volume: float) -> float:
        full_volume = float(full_volume)
        if not np.isfinite(full_volume):
            raise ValueError("full_volume must be finite")
        return abs(full_volume - self.initial_closed_volume) / self.denominator

    def full_volume_within_limit(
        self,
        full_volume: float,
        max_total_volume_drift: float,
    ) -> bool:
        limit = float(max_total_volume_drift)
        if not np.isfinite(limit) or not 0.0 <= limit <= 1.0:
            raise ValueError("max_total_volume_drift must satisfy 0 <= value <= 1")
        return self.full_volume_error(full_volume) <= limit + THRESHOLD_TOLERANCE

    def resync(self, full_volume: float) -> None:
        full_volume = float(full_volume)
        if not np.isfinite(full_volume):
            raise ValueError("full_volume must be finite")
        self.current_closed_volume = full_volume
