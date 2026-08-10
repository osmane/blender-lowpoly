# P10 organic shape-protection smoke matrix

Date: 2026-08-10. Blender 5.0.1, Python 3.11.13, NumPy 1.26.4.

This is an engineering smoke comparison, not final product acceptance. Each
row used one warm-up and one measured run. Three-repeat medians, cross-run
fingerprint determinism, foreground visual acceptance, and source/license
clearance remain open.

## Input identity and provenance status

| Input | SHA-256 | Provenance status |
|---|---|---|
| `organic_creature_closed_50000_triangles.obj` | `940cc787bfe58c0131e8064d9b6704903eae274d1908948e5f2d993a576ce5db` | Already present as an untracked workspace benchmark asset. Its OBJ header says only “Organic creature-like watertight benchmark mesh” and “Exactly 50,000 triangular faces”. No generator, source URL, author, license, or Git history was found. |
| `humanoid_closed_50000_triangles.obj` | `ca5efe3bd477f38939ca14ef6d725d0ce8a4301be6bb5fd9f7a39b798cf4fed9` | Already present as an untracked workspace benchmark asset. Its OBJ header says “Humanoid-like closed benchmark mesh”, “Exactly 50,000 triangular faces”, and “Single connected component, watertight manifold”. No generator, source URL, author, license, or Git history was found. |

Because provenance is incomplete, these files and results are suitable for
local engineering smoke tests only; they are not cleared as distributable or
canonical product-acceptance assets.

## Experimental profiles

The add-on product default remains Fast / Planar. The two organic profiles are
benchmark inputs from the P10 handoff, not frozen UI presets.

| Profile | Per-collapse volume / initial absolute volume | Surface distance / BBox | Normal deviation |
|---|---:|---:|---:|
| Fast / Planar | Off | Off | Off |
| Organic / Balanced | 0.05% | 0.5% | 20 degrees |
| Organic / Conservative | 0.01% | 0.2% | 12 degrees |

## Results

`Max distance` and `Max normal` are maxima observed on accepted collapse
patches against the immutable original reference surface. They are sampled
metrics, not a continuous Hausdorff guarantee.

| Input | Profile | Final triangles | Retained volume | Max distance / BBox | Max normal | Core seconds | Stop reason |
|---|---|---:|---:|---:|---:|---:|---|
| Organic creature | Fast / Planar | 14 | 90.616% | n/a | n/a | 36.826 | `volume_limit_reached` |
| Organic creature | Organic / Balanced | 5,004 | 97.724% | 0.4998% | 19.998 degrees | 94.494 | `shape_budget_exhausted` |
| Organic creature | Organic / Conservative | 6,442 | 99.240% | 0.1986% | 11.999 degrees | 214.211 | `shape_budget_exhausted` |
| Humanoid | Fast / Planar | 12 | 90.595% | n/a | n/a | 36.567 | `volume_limit_reached` |
| Humanoid | Organic / Balanced | 9,878 | 96.742% | 0.4979% | 19.993 degrees | 89.385 | `shape_budget_exhausted` |
| Humanoid | Organic / Conservative | 11,298 | 98.622% | 0.1987% | 11.999 degrees | 139.571 | `shape_budget_exhausted` |

Balanced cost about 2.57x / 2.44x the Fast core time on creature / humanoid.
Conservative cost about 5.82x / 3.82x Fast. Protected rows stayed within their
configured sampled surface and normal limits.

Raw artifacts:

- `../p10-organic-fast-smoke/`
- `../p10-organic-balanced-smoke/`
- `../p10-humanoid-balanced-smoke/`
- `../p10-organic-conservative-smoke/`

## Acceptance still required

- Repeat each protected profile at least three times and require identical
  output fingerprints and reports.
- Review exported results in foreground Blender for silhouette and feature
  retention on both inputs.
- Establish source/generator/license provenance before promoting these assets
  to the canonical acceptance set.
- Do not make Balanced or Conservative the product default without that visual
  acceptance.
