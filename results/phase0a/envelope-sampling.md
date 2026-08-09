# Phase 0A Envelope Sampling Decision

Blender BVH nearest queries were run against deterministic procedural adversarial surfaces.
The dense grid is an experimental oracle only; it is not a continuous proof.

| Pattern | Samples/triangle | Missed known violations | False rejections | Total BVH queries | Runtime (s) |
|---|---:|---:|---:|---:|---:|
| `vertices_centroid` | 4 | 3 | 0 | 24 | 0.000400 |
| `vertices_midpoints_centroid` | 7 | 3 | 0 | 42 | 0.000356 |
| `adaptive_barycentric_grid` | 1225 | 0 | 0 | 7350 | 0.057652 |

## Decision

Selected runtime pattern candidate: **`adaptive_barycentric_grid`**.
It was selected by the accepted rule: zero known adversarial misses, then the fewest BVH queries.
The adaptive subdivision count is `ceil(longest_triangle_edge / distance_threshold)`.

This remains sampled evidence, not a continuous Hausdorff or global self-intersection guarantee.
The choice is a Phase 0A candidate and must still be measured in Phase 0B before product defaults are frozen.
