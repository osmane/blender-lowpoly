# Phase 9 FUSE 10K→20K scaling baseline

Commit `8831e88`; Blender 5.0.1; `TARGET_RATIO=0.50`; FUSE; Open lane
`PRESERVE`; 1 warm-up + 3 measured repetitions per configuration.

| Family | T10 median | T20 median | Spread 10K / 20K | R20 | p | T50 estimate | RSS10 / RSS20 | RSS ratio | Decision |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Closed Organic / Mei | 35.392 s | 39.085 s | 0.81% / 3.54% | 1.104x | 0.143 | 44.565 s | 55.95 / 93.73 MiB | 1.675x | GREEN |
| Open Boundary / chair | 18.298 s | 16.911 s | 4.98% / 0.72% | 0.924x | -0.114 | 15.237 s | 54.42 / 97.84 MiB | 1.798x | GREEN |

Fingerprint, full report, timing-excluded counters and topology were identical
across all three measured repetitions. Closed outputs stayed one-component and
watertight. Open outputs stayed one-component manifold-with-boundary and the
single three-edge boundary loop's coordinate fingerprint was bit-identical in
PRESERVE mode.

The Closed 10K input stopped at the total-volume gate with 6,374 triangles;
Closed 20K reached 10,000. This product-equivalent stop behavior is retained in
the evidence and is not normalized away. The binding formula still classifies
both families green: every spread is below 10%, both R20 values are below 2.30,
both T50 estimates are below 90 seconds, RSS ratios are below 2.50, projected
50K incremental RSS is below 0.22 GiB, and every run started above 18 GiB
available RAM.

Result: `GREEN_50K_FUSE_ALLOWED`. Phase ordering still requires the 10K/20K
Automatic/BOTH bank before any 50K run.
