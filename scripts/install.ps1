[CmdletBinding()]
param(
    [string]$InstallDir = '',
    [switch]$Quiet
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$SourceDir = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if ([string]::IsNullOrWhiteSpace($InstallDir)) {
    $base = $env:LOCALAPPDATA
    if (-not $base) { $base = $env:USERPROFILE }
    $InstallDir = Join-Path $base 'personal-memory-archive'
}
$InstallDir = [IO.Path]::GetFullPath($InstallDir)
$Stamp = Get-Date -Format 'yyyyMMdd-HHmmss'

if (-not (Test-Path -LiteralPath (Join-Path $SourceDir 'bin\paq.cmd'))) {
    throw "Incomplete source dir: $SourceDir"
}
if (-not (Test-Path -LiteralPath $InstallDir)) {
    New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
}

function Copy-Safe {
    param([Parameter(Mandatory = $true)][string]$Relative)

    $src = Join-Path $SourceDir $Relative
    if (-not (Test-Path -LiteralPath $src)) { return }
    $dst = Join-Path $InstallDir $Relative
    $parent = Split-Path -Parent $dst
    if (-not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    if (Test-Path -LiteralPath $dst) {
        $srcHash = (Get-FileHash -LiteralPath $src -Algorithm SHA256).Hash
        $dstHash = (Get-FileHash -LiteralPath $dst -Algorithm SHA256).Hash
        if ($srcHash -eq $dstHash) { return }
        $backup = "$dst.bak-$Stamp"
        Copy-Item -LiteralPath $dst -Destination $backup -Force
    }
    Copy-Item -LiteralPath $src -Destination $dst -Force
}

if ($SourceDir -ne $InstallDir) {
    $relativeFiles = @(
        'bin\paq.cmd',
        'bin\paq.py',
        'scripts\install.ps1',
        'scripts\uninstall.ps1',
        'README.md',
        'INSTALL.md',
        'AGENTS.md',
        'LICENSE'
    )
    foreach ($file in (Get-ChildItem (Join-Path $SourceDir 'personal_archive') -File -Filter '*.py')) {
        $relativeFiles += 'personal_archive\' + $file.Name
    }
    foreach ($file in (Get-ChildItem (Join-Path $SourceDir 'examples') -File -Filter '*.json' -ErrorAction SilentlyContinue)) {
        $relativeFiles += 'examples\' + $file.Name
    }
    $relativeFiles += '.agents\skills\personal-archive\SKILL.md'

    foreach ($relative in $relativeFiles) {
        Copy-Safe -Relative $relative
    }
}

$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) {
    $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($pyLauncher) { $python = $pyLauncher }
}
if ($python) {
    try {
        $version = & $python.Source --version 2>&1
        if (-not $Quiet) { Write-Host "Python: $version" }
    } catch {
        if (-not $Quiet) { Write-Warning "Python 3.12 not found; code copied, install Python 3.12 before running." }
    }
} else {
    if (-not $Quiet) { Write-Warning "python/py not found; code copied, install Python 3.12 before running." }
}

if (-not $Quiet) {
    Write-Host ""
    Write-Host "Installed: $InstallDir"
    Write-Host "Read-only entry: & `"$InstallDir\bin\paq.cmd`" personal search --keyword <word>"
    Write-Host "Skill: $InstallDir\.agents\skills\personal-archive\SKILL.md"
    Write-Host "Agent instructions: $InstallDir\AGENTS.md"
    Write-Host "Data: $InstallDir\data (created only when you run init; installer does not create it)"
    Write-Host "Uninstall: & `"$InstallDir\scripts\uninstall.ps1`" (keeps data; add -RemoveData to delete data)"
}
