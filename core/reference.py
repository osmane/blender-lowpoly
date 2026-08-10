from __future__ import annotations

from typing import Protocol

import numpy as np


class ReferenceSurface(Protocol):
    def nearest(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Return nearest distances and oriented geometric normals for (N, 3) points."""

        ...

    # Blender's adapter may additionally provide nearest_matching_normals().
    # The core detects it dynamically so simple/reference test doubles remain valid.
