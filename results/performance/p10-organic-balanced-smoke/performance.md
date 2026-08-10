# Volume-limit performance benchmark

Commit: `c3656faac840791dbf85f44db5f8a77a0906087a`; dirty: `True`; Blender: `5.0.1`.

Warm-ups: 1; measured repetitions: 1; volume floor: 0.90.

Shape profile: **organic-balanced**. P10 organic profiles are experimental acceptance inputs, not product defaults.

| Input | Triangles | Final | Retained | Accepted max distance/BBox | Accepted max normal | Core median [min-max] s | Operator median s | Heap push/pop/stale | Rebuilds | Peak heap | Max target degree | Refresh degree scans | Fingerprint |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| organic_creature_closed_50000_triangles.obj | 50,000 | 5,004 | 97.7236% | 0.4998% | 19.998 deg | 94.493591 [94.493591-94.493591] | 97.499827 | 1,293,472/1,293,472/1,244,082 | 0 | 460,096 | 14 | 884,334 | `4d3b85a3ef3d` |

The JSON artifact contains every measured run, phase timing, rejection count, heap/refresh counter, full input hash, and full output fingerprint.
