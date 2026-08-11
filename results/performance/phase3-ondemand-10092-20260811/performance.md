# Volume-limit performance benchmark

Commit: `334b56c46cabd72d47851f606578e1eea0ef82ca`; dirty: `True`; Blender: `5.0.1`.

Warm-ups: 1; measured repetitions: 1; local-removal limit: 0.1000%; total-drift limit: 0.1000%.

Shape profile: **shape-off**.

| Input | Triangles | Final | Drift | Attempted/committed | Passes accepted/completed | Recovery | Core median [min-max] s | Operator median s | Heap push/pop/stale | Rebuilds | Peak heap | Max removal valence | Refresh degree scans | Fingerprint |
|---|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---|
| closed_cube_10092_triangles.obj | 10,092 | 350 | 0.0998% | 4,871/4,871 | 17/18 | not_needed | 22.146270 [22.146270-22.146270] | 22.694516 | 0/0/0 | 0 | 0 | 10 | 0 | `3ad38da598f8` |

The JSON artifact contains every measured run, phase timing, rejection count, heap/refresh counter, full input hash, and full output fingerprint.
