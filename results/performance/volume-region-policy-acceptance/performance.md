# Volume-limit performance benchmark

Commit: `c3656faac840791dbf85f44db5f8a77a0906087a`; dirty: `True`; Blender: `5.0.1`.

Warm-ups: 1; measured repetitions: 2; independent-region limit: 0.5000%; total-drift limit: 1.0000%.

Shape profile: **shape-off**.

| Input | Triangles | Final | Drift | Priority/total accepts | Region locks | Core median [min-max] s | Operator median s | Heap push/pop/stale | Rebuilds | Peak heap | Max target degree | Refresh degree scans | Fingerprint |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| closed_cube_108_triangles.obj | 108 | 80 | 0.0000% | 8/6 | 403 | 0.066679 [0.066246-0.067111] | 0.072771 | 1,294/1,294/706 | 0 | 574 | 6 | 553 | `d14e2ed760f7` |
| closed_cube_972_triangles.obj | 972 | 754 | 0.0000% | 95/14 | 4,140 | 0.666093 [0.655393-0.676792] | 0.715897 | 10,982/10,982/5,352 | 0 | 5,206 | 6 | 4,495 | `036fc383f207` |
| closed_cube_10092_triangles.obj | 10,092 | 7,694 | 0.0000% | 1,165/34 | 43,431 | 8.380590 [8.369768-8.391413] | 8.955844 | 116,572/116,572/57,392 | 0 | 50,149 | 6 | 49,490 | `d3e90a152465` |

Empirical core-time scaling exponent: **1.066**.

The JSON artifact contains every measured run, phase timing, rejection count, heap/refresh counter, full input hash, and full output fingerprint.
