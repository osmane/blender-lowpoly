# Volume-limit performance benchmark

Commit: `c3656faac840791dbf85f44db5f8a77a0906087a`; dirty: `True`; Blender: `5.0.1`.

Warm-ups: 1; measured repetitions: 1; volume floor: 0.90.

Shape profile: **organic-balanced**. P10 organic profiles are experimental acceptance inputs, not product defaults.

| Input | Triangles | Final | Retained | Accepted max distance/BBox | Accepted max normal | Core median [min-max] s | Operator median s | Heap push/pop/stale | Rebuilds | Peak heap | Max target degree | Refresh degree scans | Fingerprint |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| humanoid_closed_50000_triangles.obj | 50,000 | 9,878 | 96.7420% | 0.4979% | 19.993 deg | 89.384763 [89.384763-89.384763] | 92.387345 | 1,169,638/1,169,638/1,094,745 | 0 | 442,158 | 13 | 788,497 | `3c5066258c03` |

The JSON artifact contains every measured run, phase timing, rejection count, heap/refresh counter, full input hash, and full output fingerprint.
