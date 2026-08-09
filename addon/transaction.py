from __future__ import annotations

from collections.abc import Callable

import numpy as np

from addon.bridge import CommitResult, MeshSnapshot, capture_snapshot, commit_mesh
from core.contracts import OperationCancelled


ComputeFunction = Callable[[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]]


def run_transaction(
    obj,
    compute: ComputeFunction,
    is_cancelled: Callable[[], bool] | None = None,
) -> tuple[MeshSnapshot, CommitResult]:
    snapshot = capture_snapshot(obj)
    if is_cancelled is not None and is_cancelled():
        raise OperationCancelled("cancelled_before_compute")
    working_verts = snapshot.verts.copy()
    working_tris = snapshot.tris.copy()
    result_verts, result_tris = compute(working_verts, working_tris)
    if is_cancelled is not None and is_cancelled():
        raise OperationCancelled("cancelled_before_commit")
    commit = commit_mesh(obj, result_verts, result_tris)
    return snapshot, commit
