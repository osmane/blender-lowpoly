# Low-Poly Mesh Optimizer

A Blender add-on that simplifies closed, triangulated meshes while enforcing
topology, volume, and geometric quality constraints. The optimization core uses
vertex removal with one-ring cavity retriangulation, and the Blender integration
applies the result to the active object as a single operation.

![Blender Low-Poly Mesh Optimizer preview](docs/images/blender-low-poly-optimizer-preview.jpg)

## Features

- **Triangle Target:** Progresses toward a requested triangle ratio. Quality or
  volume constraints may stop the process before the target is reached.
- **Volume Limit:** Removes vertices in passes according to local and total
  volume-drift budgets, without using triangle count as a target.
- Both modes enforce closed 2-manifold topology, consistent winding, minimum
  triangle-angle, and local volume checks.
- Sampled surface-distance and normal-deviation checks are always used in
  Triangle Target mode and can be enabled in Volume Limit mode.
- Deterministic traversal prevents newly created patches from being processed
  again during the same pass.
- The result panel reports triangle counts, the achieved ratio, volume drift,
  the stop reason, and rejected candidate counts.
- Failed preflight checks or computation errors leave the source mesh unchanged.

## Requirements

- Blender 5.0 or newer. Development and automated validation were performed
  with Blender 5.0.1.
- One active mesh object in Object Mode.
- Applied object scale `(1, 1, 1)` and an empty modifier stack.
- Fully triangulated, closed/watertight 2-manifold geometry with consistent
  winding.
- At most one material, with no UV layers, shape keys, vertex groups, or custom
  mesh attributes.

When unsupported input is detected, the add-on cancels without modifying the
mesh and displays a suggested corrective action.

## Installation

Build the installation package from the repository root in PowerShell:

```powershell
.\tools\build_addon.ps1 `
  -OutputPath .\dist\low-poly-mesh-optimizer.zip
```

Then, in Blender:

1. Open **Edit > Preferences > Add-ons**.
2. Choose **Install from Disk** and select
   `dist/low-poly-mesh-optimizer.zip`.
3. Enable **Low-Poly Mesh Optimizer**.
4. In the 3D Viewport, press `N` and open the **Low-Poly** tab.

## Usage

1. Triangulate the mesh, close any holes, correct face orientation, and apply
   the object scale.
2. Make the mesh the active object in Object Mode.
3. Select **Triangle Target** or **Volume Limit**.
4. Set the target ratio or volume limits. If needed, configure surface-distance
   and normal-deviation protection in the advanced section.
5. Click **Optimize Low-Poly Mesh** and review the **Last Result** report.

`Max Surface Distance` is interpreted as a ratio of the object's bounding-box
diagonal. Triangle count is not a stopping target in Volume Limit mode; the
operation finishes when no further valid removals are found or the volume
budget prevents additional progress.

## Known limitations

- Open, non-manifold, or non-triangulated meshes are not supported.
- UV layers, shape keys, vertex groups, multiple materials, and custom mesh
  attributes are rejected during preflight.
- The current version does not guarantee that a patch cannot intersect remote,
  unaffected geometry.
- Results are deterministic but depend on the input vertex order.
- Protection constraints may prevent Triangle Target mode from reaching the
  requested ratio on some models.

## Development and testing

The Blender-independent optimization core lives in `core/`, while the Blender
integration lives in `addon/`. Run the core tests from PowerShell with:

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

See `docs/` for detailed architecture and acceptance notes.
