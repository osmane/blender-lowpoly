# Phase 11 UV transfer benchmark

Status: **INVALID_TIMEOUT** (not acceptance).

- Canonical object: `phase11_uv_checker_sphere_320` (162 vertices, 320 triangles)
- Frozen matrix: REMOVAL, FUSE, BOTH; 1 warm-up + 2 measured each
- Blender processes / mesh objects: 1 / 1
- Hard timeout: 60.0 s
- Observed supervisor wall time: 60.0330527 s
- Final benchmark JSON: not promoted
- Failure artefact: `uv-texture-benchmark.incomplete.json`
- 50K or alternate asset command: none
- Foreground Undo: `DEFERRED_TO_PROJECT_FINAL`

The exact in-flight primitive was not persisted by the first runner, so the
failure artefact records that instrumentation gap instead of inventing a value.
The runner now writes per-run progress for any explicitly authorized future
rerun.

## Diagnostic profile (not acceptance)

The stop-rule diagnostic used the same canonical object and REMOVAL only:

- operator wall time under `cProfile`: 19.6173937 s;
- UV transfer: 0.0014430 s;
- `evaluate_surface_patch`: 18.687 s cumulative;
- `BlenderBVHReference.nearest_matching_normals`: 17.562 s cumulative;
- about 1.46 million nearest/range and NumPy reduction calls.

The timeout is therefore not caused by UV reconstruction. The pre-existing
surface-gate nearest-normal query path dominates the run. Phase 11 remains open
until the user authorizes a result-preserving performance correction and a new
single canonical benchmark attempt, or changes the acceptance decision.
