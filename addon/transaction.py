from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from addon.bridge import (
    CommitResult,
    MeshSnapshot,
    capture_snapshot,
    commit_mesh,
    mesh_arrays,
)
from addon.uv_transfer import capture_uv_layer
from core.contracts import OperationCancelled
from core.uv_transfer import UVTransferResult


ComputeFunction = Callable[[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]]


@dataclass
class OptimizationTransactionSession:
    """Own one immutable snapshot and defer Blender mutation until commit."""

    obj: object
    snapshot: MeshSnapshot
    working_verts: np.ndarray
    working_tris: np.ndarray
    finished: bool = False

    @classmethod
    def begin(cls, obj) -> OptimizationTransactionSession:
        snapshot = capture_snapshot(obj)
        return cls(
            obj=obj,
            snapshot=snapshot,
            working_verts=snapshot.verts.copy(),
            working_tris=snapshot.tris.copy(),
        )

    def _validate_identity(self, active_object=None) -> None:
        if self.finished:
            raise RuntimeError("transaction_session_finished")
        if active_object is not None and active_object != self.obj:
            raise OperationCancelled("active_object_changed_before_commit")
        if int(self.obj.data.as_pointer()) != self.snapshot.data_pointer:
            raise OperationCancelled("mesh_data_changed_before_commit")
        current_verts, current_tris = mesh_arrays(self.obj.data)
        if not (
            np.array_equal(current_verts, self.snapshot.verts)
            and np.array_equal(current_tris, self.snapshot.tris)
        ):
            raise OperationCancelled("mesh_geometry_changed_before_commit")
        current_uv = capture_uv_layer(self.obj.data, len(current_tris))
        expected_uv = self.snapshot.uv_layer
        if (current_uv is None) != (expected_uv is None) or (
            current_uv is not None
            and expected_uv is not None
            and current_uv.fingerprint != expected_uv.fingerprint
        ):
            raise OperationCancelled("mesh_uv_changed_before_commit")
        current_material = (
            None
            if len(self.obj.data.materials) == 0 or self.obj.data.materials[0] is None
            else int(self.obj.data.materials[0].as_pointer())
        )
        if current_material != self.snapshot.material_pointer:
            raise OperationCancelled("mesh_material_changed_before_commit")

    def commit(
        self,
        result_verts: np.ndarray,
        result_tris: np.ndarray,
        *,
        active_object=None,
        uv_transfer: UVTransferResult | None = None,
    ) -> CommitResult:
        self._validate_identity(active_object)
        result = commit_mesh(
            self.obj,
            result_verts,
            result_tris,
            uv_transfer=uv_transfer,
            uv_snapshot=self.snapshot.uv_layer,
        )
        self.finished = True
        return result

    def discard(self) -> None:
        self.finished = True


def run_transaction(
    obj,
    compute: ComputeFunction,
    is_cancelled: Callable[[], bool] | None = None,
) -> tuple[MeshSnapshot, CommitResult]:
    session = OptimizationTransactionSession.begin(obj)
    if is_cancelled is not None and is_cancelled():
        session.discard()
        raise OperationCancelled("cancelled_before_compute")
    result_verts, result_tris = compute(session.working_verts, session.working_tris)
    if is_cancelled is not None and is_cancelled():
        session.discard()
        raise OperationCancelled("cancelled_before_commit")
    commit = session.commit(result_verts, result_tris, active_object=obj)
    return session.snapshot, commit
