[CmdletBinding()]
param(
    [ValidateSet('smoke', 'success', 'cancel')]
    [string]$Scenario = 'success',

    [string]$BlenderPath = 'C:\Program Files\Blender Foundation\Blender 5.0\blender.exe'
)

$phase10Root = Split-Path -Parent $PSScriptRoot
$harnessPath = Join-Path $phase10Root 'tests\manual_phase10_interactive_acceptance.py'
$evidencePath = Join-Path $phase10Root "local-assets\phase10\foreground-$Scenario-working.json"

if (-not (Test-Path -LiteralPath $BlenderPath -PathType Leaf)) {
    throw "Blender executable not found: $BlenderPath"
}
if (-not (Test-Path -LiteralPath $harnessPath -PathType Leaf)) {
    throw "Phase 10 harness not found: $harnessPath"
}

Write-Host "Opening the Phase 10 $Scenario harness from: $phase10Root"
Write-Host 'The harness registers the source add-on itself; do not enable another copy manually.'
Write-Host "Evidence will be written to: $evidencePath"

& $BlenderPath `
    --factory-startup `
    --python $harnessPath `
    -- `
    --scenario $Scenario `
    --output $evidencePath

if ($LASTEXITCODE -ne 0) {
    throw "Blender exited with code $LASTEXITCODE"
}
