# Phase 0B Blender Decimate Baseline

Profile: **smoke**. Overall status: **passed**.

| Model | Method | Requested ratio | Triangles | Achieved ratio | Fwd sampled max | Bwd sampled max | Volume drift | Runtime (s) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| icosphere | collapse | 0.50 | 160 | 0.5000 | 0.0291951 | 0.0258203 | 0.0147222 | 0.001407 |
| icosphere | planar | 0.50 | 164 | 0.5125 | 0.112302 | 0.109284 | 0.0853874 | 0.020138 |
| box_with_hole | preflight | — | — | — | — | — | — | — |

Distances are deterministic sampled measurements, not continuous Hausdorff guarantees.
Smoke-profile results validate the harness only and are not product benchmark claims.
