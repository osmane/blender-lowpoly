# VoluLithe

**Volume-Aware Mesh Simplifier for Blender**

VoluLithe simplifies triangulated meshes -- closed or open -- while enforcing
topology, volume, and geometric quality constraints. The optimization core
offers two local operations -- vertex removal with one-ring cavity
retriangulation, and fusing a vertex onto a neighbour -- and the Blender
integration applies the result to the active object as a single operation.

![VoluLithe Phase 7 interface](assets/readme/volulithe-ui-phase7.png)

## Features

- **Triangle Target:** Progresses toward a requested triangle ratio. Quality or
  volume constraints may stop the process before the target is reached.
- **Volume Limit:** Removes vertices in passes according to local and total
  volume-drift budgets, without using triangle count as a target.
- **Method:** *Remove Vertex* drops a vertex and retriangulates the hole it
  leaves. *Fuse to Neighbour* is the UI name for an **endpoint-preserving
  directed halfedge collapse**: it collapses a source vertex into an adjacent
  target, leaves the target at its original position, and rewires the surviving
  source faces to it. Every surviving vertex therefore stays exactly on the
  original surface -- which is what lets a hard-surface model keep its corners.
  *Automatic* runs both operations per vertex and applies whichever changes the
  volume least. Removal is the default; on a 4x4-subdivided cube it stops at 68
  triangles where Automatic reaches the theoretical minimum of 12 with all
  eight corners intact, while on a sphere the two finish within a few percent
  of each other.
- **Closed Mesh / Open Mesh:** Two equal, top-level mesh modes share one
  **Optimize with VoluLithe** action and one separate **Last Result** panel.
  For meshes with boundary edges, each
  removal is bounded by its mean displacement height, the patch volume change
  divided by the patch area, as a fraction of the bounding-box diagonal.
  Boundary loops are preserved by default and can optionally be simplified
  while staying closed. Nearly closed meshes can instead be capped
  temporarily, run through the closed pipeline, and uncapped again.
- All modes enforce oriented 2-manifold topology, consistent winding, minimum
  triangle-angle, and local volume checks.
- Sampled surface-distance and normal-deviation checks are always used in
  Triangle Target mode and can be enabled in Volume Limit mode.
- Deterministic traversal prevents newly created patches from being processed
  again during the same pass.
- *Remove Vertex*, *Fuse to Neighbour*, and *Automatic* are available for both
  Closed Mesh and Open Mesh. Open-boundary operations preserve manifold loops
  and apply the selected boundary policy explicitly.
- Optimization runs as a responsive modal job with live progress. Press `Esc`
  to cancel safely before the single final mesh commit.
- Meshes with one UV layer are supported. VoluLithe preserves UV charts and
  seams, reconstructs output corner coordinates deterministically, and keeps
  the existing material datablock unchanged.
- The result panel reports triangle counts, the achieved ratio, volume drift,
  the stop reason, rejected candidate counts, and UV-transfer details when
  applicable.
- Failed preflight checks or computation errors leave the source mesh unchanged.

## Requirements

- Blender 5.0 or newer. Development and automated validation were performed
  with Blender 5.0.1.
- One active mesh object in Object Mode.
- Applied object scale `(1, 1, 1)` and an empty modifier stack.
- Fully triangulated, oriented 2-manifold geometry with consistent winding.
  Closed/watertight in Closed Mesh mode; boundary edges are accepted in Open
  Mesh mode, where every boundary vertex must touch exactly two boundary edges.
- At most one material and at most one finite, aligned UV layer. Shape keys,
  vertex groups, and custom mesh attributes are not supported.

When unsupported input is detected, the add-on cancels without modifying the
mesh and displays a suggested corrective action.

## Installation

Build the installation package from the repository root in PowerShell:

```powershell
.\tools\build_addon.ps1 `
  -OutputPath .\dist\volulithe-0.6.0.zip
```

Then, in Blender:

1. Open **Edit > Preferences > Add-ons**.
2. Choose **Install from Disk** and select
   `dist/volulithe-0.6.0.zip`.
3. Enable **VoluLithe**.
4. In the 3D Viewport, press `N` and open the **VoluLithe** tab.

## Usage

1. Triangulate the mesh, correct face orientation, and apply the object scale.
2. Make the mesh the active object in Object Mode.
3. Choose **Closed Mesh** or **Open Mesh** at the top of the panel.
4. Select a goal and set its target or limits. If needed, configure surface-distance
   and normal-deviation protection in the advanced section.
5. Pick a **Method**. Selecting anything other than *Remove Vertex* switches
   **Preserve Surface Shape** on, because the volume budget alone does not
   protect sharp corners: a merge can shave a cube corner without spending a
   measurable amount of it.
6. Click the single **Optimize with VoluLithe** button. The panel shows live
   progress while the viewport remains responsive; press `Esc` to cancel
   without changing the mesh. Review the separate, shared **Last Result** panel
   when the operation finishes. In
   *Fuse* or *Automatic* mode it also reports how many vertices were removed
   and how many were fused.

`Max Surface Distance` is interpreted as a ratio of the object's bounding-box
diagonal. Triangle count is not a stopping target in Volume Limit mode; the
operation finishes when no further valid removals are found or the volume
budget prevents additional progress.

### Open Mesh

Choose **Open Mesh** in the top-level **Mesh Type** selector for meshes that
have boundary edges. It is a first-class mode beside Closed Mesh and uses the
same Optimize button and Last Result panel. The **Method** selector offers
**Remove Vertex**, **Fuse to Neighbour**, and **Automatic**.

1. Choose **Triangle Target** or **Displacement Limit**.
2. `Max Local Displacement` bounds a single removal; `Max Total Displacement`
   bounds the accumulated, signed change over the whole run. Both are relative
   to the bounding-box diagonal.
3. **Boundary: Preserve** never removes a boundary vertex. **Simplify** allows
   it while the loop stays closed, bounded by the vertex's distance to the
   chord between its two boundary neighbours.
4. **Temporary Hole Fill** (Advanced) caps small boundary loops, runs the
   closed volume-budget pipeline, and removes the caps again. Inputs that
   enclose no meaningful volume once capped -- sheets -- fall back to the local
   displacement criterion and say so in the report.

For a mesh with a UV layer, Open Mesh currently requires **Boundary: Preserve**
and cannot use **Temporary Hole Fill**. The preflight report explains these
combinations without modifying the source mesh.

Mode A also applies to closed meshes; the add-on says so and does not block it.

## Known limitations

- Non-manifold or non-triangulated meshes are not supported. In Open Mesh mode,
  a boundary vertex touching more than two boundary edges
  is rejected.
- Temporary Hole Fill uses a centroid fan and does not test it for
  self-intersection; the report shows how many loops were filled or skipped.
- More than one UV layer, shape keys, vertex groups, multiple materials, and
  custom mesh attributes are rejected during preflight. UV transfer does not
  bake, repack, or rewrite source texture images, and UV coordinates outside
  the `0..1` range are preserved without a UDIM-specific guarantee.
- The current version does not guarantee that a patch cannot intersect remote,
  unaffected geometry.
- Fusing costs more per candidate than removal -- it evaluates every one-ring
  target instead of returning the first valid retriangulation -- so *Fuse* and
  *Automatic* run slower than *Remove Vertex* on the same mesh.
- Results are deterministic but depend on the input vertex order.
- Protection constraints may prevent Triangle Target mode from reaching the
  requested ratio on some models.

## Development and testing

The Blender-independent optimization core lives in `core/`, while the Blender
integration lives in `addon/`. Here, *halfedge collapse* names the directed
topological operation, not the core's storage representation: the implementation
uses triangle arrays and adjacency tables rather than a classic half-edge mesh
data structure. The complete Fuse method is more precisely described as
**volume-guided endpoint-preserving halfedge-collapse simplification**, with
directional QEM used to break equal-volume target choices.

Run the core tests from PowerShell with:

```powershell
Get-ChildItem .\tests\test_core_*.py | ForEach-Object {
  python $_.FullName
}
```

Run the Blender integration smoke test with:

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup --python .\tests\run_blender_tests.py
```

Run the Phase 5 primitive suite with:

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup --python .\tests\test_addon_fuse.py
```

Run the Open Mesh add-on suite with:

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup --python .\tests\test_addon_open_mesh.py
```

Run the Phase 7 UI contract suite with:

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup --python .\tests\test_addon_ui_hierarchy.py
```

Run the modal lifecycle and UV-transfer suites with:

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup --python .\tests\test_addon_modal_operator.py

& 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe' `
  --background --factory-startup --python .\tests\test_addon_uv_transfer.py
```
