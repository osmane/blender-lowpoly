# Volume-limit performance benchmark

Commit: `51bbd7043dd1839fd33cfcf58b3326a61d9a671f`; dirty: `True`; Blender: `5.0.1`.

Warm-ups: 1; measured repetitions: 1; local-removal limit: 0.1000%; total-drift limit: 0.1000%.

Shape profile: **shape-off**.

| Input | Triangles | Final | Drift | Attempted/committed | Passes accepted/completed | Recovery | Core median [min-max] s | Operator median s | Heap push/pop/stale | Rebuilds | Peak heap | Max removal valence | Refresh degree scans | Fingerprint |
|---|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---|
| closed_cube_10092_triangles.obj | 10,092 | 5,616 | 0.0998% | 2,242/2,238 | 2/2 | salvaged | 26.887395 [26.887395-26.887395] | 27.455475 | 19,198/19,198/16,956 | 0 | 6,557 | 7 | 234,805 | `d3883898c7e7` |

The JSON artifact contains every measured run, phase timing, rejection count, heap/refresh counter, full input hash, and full output fingerprint.
