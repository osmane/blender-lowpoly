# Phase 0A Probe Results

Overall automated status: **passed**.

| Probe | Status | Key result |
|---|---|---|
| Topology/collapse/volume | passed | Icosphere 20 -> 18 triangles; incremental volume error 0.000e+00 |
| Envelope sampling | passed | Selected `adaptive_barycentric_grid` |
| Transaction | passed | Success/exception/cancel/shared-data background cases passed |

## Decisions carried to Phase 0B

- Envelope candidate: `adaptive_barycentric_grid`.
- Minimum triangle angle: `preserve_5_deg_for_phase0b`.
- Volume epsilon remains `1e-12 * bbox_diagonal^3`; the boundary probe passed.
- Candidate comparison defaults for Phase 0B: local volume drift 0.5%, total volume drift 1%, surface distance 1% of bbox diagonal, and normal deviation 15 degrees. These are experiment candidates, not frozen product defaults.

## Foreground Undo acceptance

Interactive single-step Undo passed: geometry and the shared mesh-data link were restored.
