# Volume-limit performance benchmark

Commit: `c3656faac840791dbf85f44db5f8a77a0906087a`; dirty: `True`; Blender: `5.0.1`.

Warm-ups: 1; measured repetitions: 1; volume floor: 0.90.

Shape profile: **organic-balanced**. P10 organic profiles are experimental acceptance inputs, not product defaults.

| Input | Triangles | Final | Retained | Accepted max distance/BBox | Accepted max normal | Core median [min-max] s | Operator median s | Heap push/pop/stale | Rebuilds | Peak heap | Max target degree | Refresh degree scans | Fingerprint |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| closed_cube_108_triangles.obj | 108 | 12 | 100.0000% | 0.0000% | 0.000 deg | 5.988082 [5.988082-5.988082] | 5.994425 | 2,296/2,296/2,206 | 0 | 2,193 | 6 | 1,616 | `23af037ac16c` |

The JSON artifact contains every measured run, phase timing, rejection count, heap/refresh counter, full input hash, and full output fingerprint.
