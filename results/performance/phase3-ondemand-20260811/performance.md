# Volume-limit performance benchmark

Commit: `334b56c46cabd72d47851f606578e1eea0ef82ca`; dirty: `True`; Blender: `5.0.1`.

Warm-ups: 1; measured repetitions: 1; local-removal limit: 100.0000%; total-drift limit: 100.0000%.

Shape profile: **shape-off**.

| Input | Triangles | Final | Drift | Attempted/committed | Passes accepted/completed | Recovery | Core median [min-max] s | Operator median s | Heap push/pop/stale | Rebuilds | Peak heap | Max removal valence | Refresh degree scans | Fingerprint |
|---|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---|
| closed_cube_108_triangles.obj | 108 | 4 | 99.3827% | 52/52 | 8/9 | not_needed | 0.070993 [0.070993-0.070993] | 0.076940 | 0/0/0 | 0 | 0 | 7 | 0 | `6426bf682b60` |
| closed_cube_972_triangles.obj | 972 | 4 | 98.1481% | 484/484 | 16/17 | not_needed | 0.891400 [0.891400-0.891400] | 0.954338 | 0/0/0 | 0 | 0 | 10 | 0 | `ec859ca66820` |

Empirical core-time scaling exponent: **1.152**.

The JSON artifact contains every measured run, phase timing, rejection count, heap/refresh counter, full input hash, and full output fingerprint.
