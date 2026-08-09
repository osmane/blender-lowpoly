# Phase 0B Blender Decimate Baseline

Profile: **smoke**. Overall status: **passed**.

| Model | Method | Requested ratio | Triangles | Achieved ratio | Fwd sampled max | Bwd sampled max | Volume drift | Runtime (s) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| icosphere | collapse | 0.50 | 160 | 0.5000 | 0.0239119 | 0.0293735 | 0.0147222 | 0.001029 |
| icosphere | planar | 0.50 | 164 | 0.5125 | 0.108434 | 0.111934 | 0.0853874 | 0.018345 |
| beveled_cube | collapse | 0.50 | 54 | 0.5000 | 0.0392026 | 0.041551 | 0.0388789 | 0.000958 |
| beveled_cube | planar | 0.50 | 56 | 0.5185 | 0.0760749 | 0.0760749 | 0.110956 | 0.010708 |
| organic_character | collapse | 0.50 | 160 | 0.5000 | 0.0220546 | 0.0229437 | 0.0124902 | 0.000901 |
| organic_character | planar | 0.50 | 158 | 0.4938 | 0.081543 | 0.0827672 | 0.0728614 | 0.018584 |
| thin_walled_shell | collapse | 0.50 | 48 | 0.5000 | 1.40577e-07 | 2.98023e-07 | 3.73046e-08 | 0.000493 |
| thin_walled_shell | planar | 0.50 | 60 | 0.6250 | 1.49012e-07 | 2.42573e-07 | 3.73046e-08 | 0.008668 |
| static_prop | collapse | 0.50 | 40 | 0.5000 | 0.076071 | 0.0750156 | 0.0657731 | 0.000794 |
| static_prop | planar | 0.50 | 42 | 0.5250 | 0.17935 | 0.15837 | 0.268759 | 0.118555 |
| box_with_hole | preflight | — | — | — | — | — | — | — |
| bow_tie | preflight | — | — | — | — | — | — | — |

Distances are deterministic sampled measurements, not continuous Hausdorff guarantees.
Smoke-profile results validate the harness only and are not product benchmark claims.
