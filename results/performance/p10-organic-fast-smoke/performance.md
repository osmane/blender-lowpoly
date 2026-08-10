# Volume-limit performance benchmark

Commit: `c3656faac840791dbf85f44db5f8a77a0906087a`; dirty: `True`; Blender: `5.0.1`.

Warm-ups: 1; measured repetitions: 1; volume floor: 0.90.

Shape profile: **fast-planar**. P10 organic profiles are experimental acceptance inputs, not product defaults.

| Input | Triangles | Final | Retained | Accepted max distance/BBox | Accepted max normal | Core median [min-max] s | Operator median s | Heap push/pop/stale | Rebuilds | Peak heap | Max target degree | Refresh degree scans | Fingerprint |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| organic_creature_closed_50000_triangles.obj | 50,000 | 14 | 90.6161% | - | - | 36.825601 [36.825601-36.825601] | 39.880525 | 1,521,268/513,487/488,245 | 8 | 630,908 | 10 | 1,031,368 | `9b70e7b51341` |
| humanoid_closed_50000_triangles.obj | 50,000 | 12 | 90.5953% | - | - | 36.567313 [36.567313-36.567313] | 39.566215 | 1,521,568/409,622/384,145 | 8 | 660,896 | 18 | 1,032,002 | `61d12f9315c0` |

The JSON artifact contains every measured run, phase timing, rejection count, heap/refresh counter, full input hash, and full output fingerprint.
