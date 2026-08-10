# Volume-limit performance benchmark

Commit: `c3656faac840791dbf85f44db5f8a77a0906087a`; dirty: `True`; Blender: `5.0.1`.

Warm-ups: 1; measured repetitions: 3; volume floor: 0.90.

Shape profile: **fast-planar**. P10 organic profiles are experimental acceptance inputs, not product defaults.

| Input | Triangles | Final | Retained | Accepted max distance/BBox | Accepted max normal | Core median [min-max] s | Operator median s | Heap push/pop/stale | Rebuilds | Peak heap | Max target degree | Refresh degree scans | Fingerprint |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| closed_cube_108_triangles.obj | 108 | 12 | 100.0000% | - | - | 0.047403 [0.047269-0.047672] | 0.053194 | 2,296/2,296/2,206 | 0 | 2,193 | 6 | 1,616 | `23af037ac16c` |
| closed_cube_972_triangles.obj | 972 | 12 | 100.0000% | - | - | 0.513150 [0.491377-0.527379] | 0.564507 | 25,818/4,962/4,433 | 3 | 12,758 | 6 | 18,057 | `4dec49866edf` |
| closed_cube_10092_triangles.obj | 10,092 | 12 | 100.0000% | - | - | 5.633092 [5.584202-5.707245] | 6.142736 | 291,124/39,572/34,301 | 7 | 133,675 | 7 | 203,362 | `fa0fdbdcc50b` |

Empirical core-time scaling exponent: **1.053**.

The JSON artifact contains every measured run, phase timing, rejection count, heap/refresh counter, full input hash, and full output fingerprint.
