# Phase 9 50K background acceptance

Commit `9d6b554`; Blender 5.0.1; `TARGET_RATIO=0.50`; Open lane `PRESERVE`.
Each family/method first passed an isolated 1 warm-up + 1 measured canary, then
an independently isolated 1 warm-up + 3 measured acceptance bank.

| Family | Method | Canary | Acceptance median | Min / max | Spread | Incremental peak RSS | Final triangles | Decision |
|---|---|---:|---:|---:|---:|---:|---:|---|
| Closed Organic / Mei | FUSE | 30.287 s | 30.140 s | 30.135 / 30.174 s | 0.13% | 229.105 MiB | 25,000 | PASS |
| Closed Organic / Mei | BOTH | 74.930 s | 77.233 s | 77.061 / 77.289 s | 0.30% | 229.801 MiB | 25,000 | PASS |
| Open Boundary / chair | FUSE | 30.166 s | 30.068 s | 30.060 / 30.115 s | 0.18% | 228.414 MiB | 24,999 | PASS |
| Open Boundary / chair | BOTH | 75.907 s | 74.580 s | 74.557 / 74.892 s | 0.45% | 234.816 MiB | 24,999 | PASS |

Every binding run reached the 0.50 target without timeout or crash. All three
measured repetitions had identical output fingerprints, full reports,
timing-excluded counters and topology. Closed outputs remained one-component
and watertight. Open outputs remained one-component manifold-with-boundary and
preserved the single three-edge boundary loop fingerprint. BOTH preserved
`accepted_removals + accepted_fuses == committed_removals` in every run.

The Open 20K-derived time estimates underpredicted its real 50K timings, but
the actual medians remain comfortably inside the binding 90-second FUSE and
240-second BOTH targets. The worst actual median was 77.233 seconds, the worst
spread was 0.45%, and the highest incremental peak RSS was 234.816 MiB. Every
acceptance process started with more than 18 GiB available RAM.

Decision: `SCALING_ACCEPTED_50K_BACKGROUND`. This is background engineering
acceptance only. Interactive/UI 50K use is not accepted by Phase 9 because the
compute path still lacks progress reporting and cooperative cancellation; that
requires a separate product-safety phase.
