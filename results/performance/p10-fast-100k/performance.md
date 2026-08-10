# Volume-limit performance benchmark

Commit: `c3656faac840791dbf85f44db5f8a77a0906087a`; dirty: `True`; Blender: `5.0.1`.

Warm-ups: 1; measured repetitions: 3; volume floor: 0.90.

Shape profile: **fast-planar**. P10 organic profiles are experimental acceptance inputs, not product defaults.

| Input | Triangles | Final | Retained | Accepted max distance/BBox | Accepted max normal | Core median [min-max] s | Operator median s | Heap push/pop/stale | Rebuilds | Peak heap | Max target degree | Refresh degree scans | Fingerprint |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| closed_cube_100000_triangles.obj | 100,000 | 12 | 100.0000% | - | - | 69.596440 [69.388616-69.671848] | 75.320247 | 2,953,166/384,250/333,250 | 11 | 1,334,650 | 7 | 2,064,621 | `4b452474c0a2` |

The JSON artifact contains every measured run, phase timing, rejection count, heap/refresh counter, full input hash, and full output fingerprint.
