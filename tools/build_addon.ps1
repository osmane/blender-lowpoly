param(
    [string]$OutputPath = "dist/low-poly-mesh-optimizer-0.2.0.zip"
)

$ErrorActionPreference = "Stop"
$repoRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$outputFull = if ([IO.Path]::IsPathRooted($OutputPath)) {
    [IO.Path]::GetFullPath($OutputPath)
} else {
    [IO.Path]::GetFullPath((Join-Path $repoRoot $OutputPath))
}
if ([IO.Path]::GetExtension($outputFull) -ne ".zip") {
    throw "OutputPath must end with .zip"
}

$tempBase = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
$stageRoot = [IO.Path]::GetFullPath(
    (Join-Path $tempBase ("blender-lowpoly-package-" + [guid]::NewGuid().ToString("N")))
)
if (-not $stageRoot.StartsWith($tempBase, [StringComparison]::OrdinalIgnoreCase)) {
    throw "Temporary staging path escaped the system temp directory"
}

try {
    $packageRoot = Join-Path $stageRoot "blender_lowpoly"
    New-Item -ItemType Directory -Path $stageRoot | Out-Null
    Copy-Item -LiteralPath (Join-Path $repoRoot "addon") -Destination $packageRoot -Recurse
    Copy-Item -LiteralPath (Join-Path $repoRoot "core") -Destination (Join-Path $packageRoot "core") -Recurse

    Get-ChildItem -LiteralPath $stageRoot -Recurse -Directory -Filter "__pycache__" |
        ForEach-Object { Remove-Item -LiteralPath $_.FullName -Recurse -Force }
    Get-ChildItem -LiteralPath $stageRoot -Recurse -File -Include "*.pyc", "*.pyo" |
        ForEach-Object { Remove-Item -LiteralPath $_.FullName -Force }

    $outputDirectory = Split-Path -Parent $outputFull
    New-Item -ItemType Directory -Path $outputDirectory -Force | Out-Null
    if (Test-Path -LiteralPath $outputFull) {
        Remove-Item -LiteralPath $outputFull -Force
    }
    Compress-Archive -LiteralPath $packageRoot -DestinationPath $outputFull
    Write-Output $outputFull
} finally {
    if (Test-Path -LiteralPath $stageRoot) {
        Remove-Item -LiteralPath $stageRoot -Recurse -Force
    }
}
