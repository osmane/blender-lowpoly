# Volume-limit performance benchmark

Commit: `c3656faac840791dbf85f44db5f8a77a0906087a`; dirty: `True`; Blender: `5.0.1`.

Warm-ups: 1; measured repetitions: 3; volume floor: 0.90.

| Input | Triangles | Final | Retained | Core median [min-max] s | Operator median s | Heap push/pop/stale | Rebuilds | Peak heap | Max target degree | Refresh degree scans | Fingerprint |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| closed_cube_108_triangles.obj | 108 | 12 | 100.0000% | 0.052322 [0.051249-0.052603] | 0.059279 | 2,296/2,296/2,206 | 0 | 2,193 | 6 | 1,616 | `23af037ac16c` |
| closed_cube_972_triangles.obj | 972 | 12 | 100.0000% | 0.551592 [0.538489-0.558546] | 0.602407 | 25,818/4,962/4,433 | 3 | 12,758 | 6 | 18,057 | `4dec49866edf` |
| closed_cube_10092_triangles.obj | 10,092 | 12 | 100.0000% | 6.299894 [6.262008-6.354750] | 6.878894 | 291,124/39,572/34,301 | 7 | 133,675 | 7 | 203,362 | `fa0fdbdcc50b` |

Empirical core-time scaling exponent: **1.056**.

The JSON artifact contains every measured run, phase timing, rejection count, heap/refresh counter, full input hash, and full output fingerprint.
