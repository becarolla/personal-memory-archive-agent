[CmdletBinding()]
param(
    [string]$InstallDir = '',
    [switch]$RemoveData,
    [switch]$Quiet
)

$ErrorActionPreference = 'Stop'
if ([string]::IsNullOrWhiteSpace($InstallDir)) {
    $base = $env:LOCALAPPDATA
    if (-not $base) { $base = $env:USERPROFILE }
    $InstallDir = Join-Path $base 'personal-memory-archive'
}
$InstallDir = [IO.Path]::GetFullPath($InstallDir)

if (-not (Test-Path -LiteralPath $InstallDir)) {
    if (-not $Quiet) { Write-Host "Not installed: $InstallDir" }
    return
}

$codePaths = @(
    'bin',
    'personal_archive',
    '.agents',
    'examples',
    'scripts',
    'README.md',
    'INSTALL.md',
    'AGENTS.md',
    'LICENSE'
)
foreach ($relative in $codePaths) {
    $p = Join-Path $InstallDir $relative
    if (Test-Path -LiteralPath $p) {
        Remove-Item -LiteralPath $p -Recurse -Force
    }
}

if ($RemoveData) {
    $data = Join-Path $InstallDir 'data'
    if (Test-Path -LiteralPath $data) {
        Remove-Item -LiteralPath $data -Recurse -Force
        if (-not $Quiet) { Write-Host "Removed data: $data" }
    }
} else {
    if (-not $Quiet) { Write-Host "Kept data: $InstallDir\data" }
}

$remaining = @(Get-ChildItem -LiteralPath $InstallDir -Force -ErrorAction SilentlyContinue)
if ($remaining.Count -eq 0) {
    Remove-Item -LiteralPath $InstallDir -Force
}
if (-not $Quiet) {
    Write-Host "Uninstalled code from: $InstallDir"
    Write-Host "No global Agent configuration was changed."
}
