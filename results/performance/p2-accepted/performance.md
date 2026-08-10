# Volume-limit performance benchmark

Commit: `c3656faac840791dbf85f44db5f8a77a0906087a`; dirty: `True`; Blender: `5.0.1`.

Warm-ups: 1; measured repetitions: 3; volume floor: 0.90.

| Input | Triangles | Final | Retained | Core median [min-max] s | Operator median s | Heap push/pop/stale | Rebuilds | Peak heap | Max target degree | Refresh degree scans | Fingerprint |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| closed_cube_108_triangles.obj | 108 | 12 | 100.0000% | 0.051122 [0.050916-0.053370] | 0.057400 | 2,296/2,296/2,206 | 0 | 2,193 | 6 | 1,616 | `23af037ac16c` |
| closed_cube_972_triangles.obj | 972 | 12 | 100.0000% | 0.519794 [0.518766-0.566440] | 0.568002 | 25,818/25,818/25,289 | 0 | 23,432 | 6 | 18,057 | `4dec49866edf` |
| closed_cube_10092_triangles.obj | 10,092 | 12 | 100.0000% | 6.298140 [6.201147-6.310835] | 6.858671 | 291,124/291,124/285,853 | 0 | 250,338 | 7 | 203,362 | `fa0fdbdcc50b` |

Empirical core-time scaling exponent: **1.061**.

The JSON artifact contains every measured run, phase timing, rejection count, heap/refresh counter, full input hash, and full output fingerprint.
