# Volume-limit performance benchmark

Commit: `c3656faac840791dbf85f44db5f8a77a0906087a`; dirty: `True`; Blender: `5.0.1`.

Warm-ups: 1; measured repetitions: 3; volume floor: 0.90.

| Input | Triangles | Final | Retained | Core median [min-max] s | Operator median s | Heap push/pop/stale | Rebuilds | Peak heap | Max target degree | Refresh degree scans | Fingerprint |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| closed_cube_108_triangles.obj | 108 | 12 | 100.0000% | 0.064358 [0.057237-0.065908] | 0.074383 | 2,854/2,854/2,764 | 0 | 2,745 | 6 | 1,831 | `23af037ac16c` |
| closed_cube_972_triangles.obj | 972 | 12 | 100.0000% | 0.639433 [0.639267-0.649000] | 0.693418 | 33,432/33,432/32,903 | 0 | 30,902 | 6 | 21,566 | `4dec49866edf` |
| closed_cube_10092_triangles.obj | 10,092 | 12 | 100.0000% | 7.497465 [7.452262-7.765187] | 8.049449 | 368,082/368,082/362,808 | 0 | 325,100 | 7 | 238,074 | `fa0fdbdcc50b` |

Empirical core-time scaling exponent: **1.049**.

The JSON artifact contains every measured run, phase timing, rejection count, heap/refresh counter, full input hash, and full output fingerprint.
