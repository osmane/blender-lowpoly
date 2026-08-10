# Volume-limit performance benchmark

Commit: `51bbd7043dd1839fd33cfcf58b3326a61d9a671f`; dirty: `True`; Blender: `5.0.1`.

Warm-ups: 1; measured repetitions: 1; local-removal limit: 100.0000%; total-drift limit: 100.0000%.

Shape profile: **shape-off**.

| Input | Triangles | Final | Drift | Attempted/committed | Passes accepted/completed | Recovery | Core median [min-max] s | Operator median s | Heap push/pop/stale | Rebuilds | Peak heap | Max removal valence | Refresh degree scans | Fingerprint |
|---|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---|
| closed_cube_108_triangles.obj | 108 | 6 | 100.0000% | 52/51 | 8/9 | no_valid_prefix | 0.556711 [0.556711-0.556711] | 0.563288 | 255/255/203 | 0 | 54 | 9 | 3,966 | `ab5d8bd54717` |
| closed_cube_972_triangles.obj | 972 | 4 | 98.1481% | 484/484 | 16/17 | not_needed | 10.988322 [10.988322-10.988322] | 11.038046 | 3,503/3,503/3,019 | 0 | 673 | 9 | 50,355 | `fe577324e8f4` |

Empirical core-time scaling exponent: **1.357**.

The JSON artifact contains every measured run, phase timing, rejection count, heap/refresh counter, full input hash, and full output fingerprint.
