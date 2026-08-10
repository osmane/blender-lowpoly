# Volume-limit performance benchmark

Commit: `c3656faac840791dbf85f44db5f8a77a0906087a`; dirty: `True`; Blender: `5.0.1`.

Warm-ups: 1; measured repetitions: 1; volume floor: 0.90.

Shape profile: **organic-conservative**. P10 organic profiles are experimental acceptance inputs, not product defaults.

| Input | Triangles | Final | Retained | Accepted max distance/BBox | Accepted max normal | Core median [min-max] s | Operator median s | Heap push/pop/stale | Rebuilds | Peak heap | Max target degree | Refresh degree scans | Fingerprint |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| organic_creature_closed_50000_triangles.obj | 50,000 | 6,442 | 99.2404% | 0.1986% | 11.999 deg | 214.210553 [214.210553-214.210553] | 217.295071 | 1,257,400/1,257,400/1,202,503 | 0 | 460,041 | 14 | 856,448 | `051fd5463559` |
| humanoid_closed_50000_triangles.obj | 50,000 | 11,298 | 98.6217% | 0.1987% | 11.999 deg | 139.571404 [139.571404-139.571404] | 142.603069 | 1,132,798/1,132,798/1,056,620 | 0 | 441,886 | 15 | 760,367 | `2d0d21373f57` |

The JSON artifact contains every measured run, phase timing, rejection count, heap/refresh counter, full input hash, and full output fingerprint.
