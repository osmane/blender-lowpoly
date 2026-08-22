# Phase 9 Automatic/BOTH 10K→20K scaling baseline

Commit `bddbc76`; Blender 5.0.1; `TARGET_RATIO=0.50`; BOTH; Open lane
`PRESERVE`; 1 warm-up + 3 measured repetitions per configuration.

| Family | T10 median | T20 median | Spread 10K / 20K | R20 | p | T50 estimate | RSS10 / RSS20 | RSS ratio | Decision |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Closed Organic / Mei | 159.287 s | 118.514 s | 0.97% / 0.11% | 0.744x | -0.427 | 80.171 s | 52.66 / 98.27 MiB | 1.866x | GREEN |
| Open Boundary / chair | 56.328 s | 44.683 s | 1.42% / 1.80% | 0.793x | -0.334 | 32.898 s | 49.72 / 88.03 MiB | 1.771x | GREEN |

Fingerprint, full report, timing-excluded counters and topology were identical
across all three measured repetitions. `accepted_removals + accepted_fuses ==
committed_removals` held in every run. Closed outputs stayed one-component and
watertight. Open outputs stayed one-component manifold-with-boundary and the
single three-edge boundary loop fingerprint was preserved.

Closed 10K stopped at the total-volume gate with 6,144 triangles; Closed 20K
reached 10,000. This product-equivalent behavior is retained in the evidence.
Both families exceed the planning-only 10K budget, and Closed also exceeds the
planning-only 20K budget. That is not an automatic yellow/red condition under
the binding rules: all spreads are below 2%, R20 is below 2.30, T50 estimates
are below 240 seconds, RSS ratios are below 2.50, projected 50K incremental RSS
is below 0.22 GiB, and every run started above 18 GiB available RAM.

Result: `GREEN_50K_BOTH_ALLOWED_AFTER_FUSE`. Phase ordering requires the 50K
FUSE canary and acceptance before any 50K BOTH run.
