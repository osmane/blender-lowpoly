# Volume-limit performance benchmark

Commit: `c3656faac840791dbf85f44db5f8a77a0906087a`; dirty: `True`; Blender: `5.0.1`.

Warm-ups: 1; measured repetitions: 3; volume floor: 0.90.

| Input | Triangles | Final | Retained | Core median [min-max] s | Operator median s | Heap push/pop/stale | Rebuilds | Peak heap | Max target degree | Refresh degree scans | Fingerprint |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| closed_cube_100000_triangles.obj | 100,000 | 12 | 100.0000% | 71.962185 [71.905774-72.052442] | 77.708692 | 2,953,166/384,250/333,250 | 11 | 1,334,650 | 7 | 2,064,621 | `4b452474c0a2` |

The JSON artifact contains every measured run, phase timing, rejection count, heap/refresh counter, full input hash, and full output fingerprint.
