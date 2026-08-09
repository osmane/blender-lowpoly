# Phase 0B Frozen Decisions

Source: `results/baseline.json`, full profile, Blender 5.0.1, seed `20260810`.

## Runtime envelope sampling

Use the Phase 0A adaptive barycentric grid candidate:
`ceil(longest_triangle_edge / distance_threshold)`. Fixed 4- and 7-sample
patterns each missed three known adversarial violations. This remains sampled
evidence, not a continuous Hausdorff guarantee.

## Initial v0.1 defaults

| Option | Frozen initial value |
|---|---:|
| `target_ratio` | `0.50` |
| `max_local_volume_drift` | `0.005` (0.5%) |
| `max_total_volume_drift` | `0.01` (1%) |
| `max_surface_distance_ratio` | `0.01` (1% bbox diagonal) |
| `max_normal_deviation_deg` | `25` |
| `min_triangle_angle_deg` | `5` |

The Phase 0A normal candidate was 15 degrees. In the full Collapse baseline at
ratio 0.50 it also rejected the organic-character and static-prop measurements.
At 25 degrees those two normal measurements fit while the beveled-cube hard
degradation remains outside the combined quality defaults. These defaults are
starting budgets for the quality-gated Phase 1 method, not claims that Blender
Decimate itself satisfies every gate.

## Numerical epsilon

Keep `volume_epsilon = 1e-12 * bbox_diagonal^3`. Phase 0A boundary and
incremental/full-volume probes passed with this value.

## Phase 1 profiling target

- Reference workload: 20,480 input triangles, target ratio 0.50.
- Core simplification target: at most 10 seconds on the recorded Phase 0B host,
  excluding sampled metrics and renders.
- Peak process-memory target: below 1 GiB for the reference workload.

The 10-second value is an engineering target for the Python core, not a measured
Phase 1 result. Phase 0B's full measurement harness used up to 204,800 samples
per row and is intentionally outside the interactive runtime target.
