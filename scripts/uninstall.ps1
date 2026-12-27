[CmdletBinding()]
param(
    [string]$InstallDir = '',
    [switch]$Quiet
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function Fail([string]$Message) { throw $Message }

function Get-FullPath([string]$Path) { return [IO.Path]::GetFullPath($Path) }

function Test-ReparseAncestors([string]$Path) {
    $current = Get-FullPath $Path
    while ($true) {
        if (Test-Path -LiteralPath $current) {
            $item = Get-Item -LiteralPath $current -Force
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
                Fail "Refusing reparse/symlink path: $current"
            }
        }
        $parent = Split-Path -Parent $current
        if ([string]::IsNullOrWhiteSpace($parent) -or $parent -eq $current) { break }
        $current = $parent
    }
}

function Test-UnderRoot([string]$Root, [string]$Path) {
    $r = (Get-FullPath $Root).TrimEnd('\') + '\'
    $p = Get-FullPath $Path
    return $p.StartsWith($r, [StringComparison]::OrdinalIgnoreCase) -or
        $p.Equals((Get-FullPath $Root), [StringComparison]::OrdinalIgnoreCase)
}

if ([string]::IsNullOrWhiteSpace($InstallDir)) {
    $base = $env:LOCALAPPDATA
    if (-not $base) { $base = $env:USERPROFILE }
    $InstallDir = Join-Path $base 'personal-memory-archive'
}
$InstallDir = Get-FullPath $InstallDir
Test-ReparseAncestors $InstallDir
$MarkerPath = Join-Path $InstallDir '.personal-memory-archive-install.json'
if (-not (Test-Path -LiteralPath $MarkerPath)) {
    Fail "No owned install marker at: $MarkerPath. Refusing to touch this directory."
}
Test-ReparseAncestors $MarkerPath
try { $manifest = Get-Content -LiteralPath $MarkerPath -Raw -Encoding UTF8 | ConvertFrom-Json } catch { Fail "Invalid install marker: $MarkerPath" }
if ($manifest.tool -ne 'personal-memory-archive') { Fail "Marker is not owned by this tool: $MarkerPath" }
if ((Get-FullPath ([string]$manifest.install_dir)) -ne $InstallDir) {
    Fail "Marker install_dir does not match: $MarkerPath"
}
$installedVersion = [string]$manifest.version

$kept = @()
$removed = @()
foreach ($entry in @($manifest.files)) {
    if (-not $entry.path) { continue }
    $relative = [string]$entry.path
    if ([IO.Path]::IsPathRooted($relative)) { Fail "Refusing absolute manifest path: $relative" }
    $full = Get-FullPath (Join-Path $InstallDir $relative)
    if (Test-UnderRoot (Join-Path $InstallDir 'data') $full) { Fail "Archive data must never be in the program manifest." }
    if (-not (Test-UnderRoot $InstallDir $full)) { Fail "Refusing path outside install dir: $relative" }
    Test-ReparseAncestors $full
    if (-not (Test-Path -LiteralPath $full -PathType Leaf)) { continue }
    $hash = (Get-FileHash -LiteralPath $full -Algorithm SHA256).Hash
    if ($hash -eq [string]$entry.sha256) {
        Remove-Item -LiteralPath $full -Force
        $removed += $relative
    } else {
        $kept += "modified: $relative"
    }
}

# Remove only empty directories that contained owned files; never recurse.
$dirs = @()
foreach ($entry in @($manifest.files)) {
    if (-not $entry.path) { continue }
    $full = Get-FullPath (Join-Path $InstallDir ([string]$entry.path))
    $parent = Split-Path -Parent $full
    while ($parent -and (Test-UnderRoot $InstallDir $parent) -and $parent -ne $InstallDir) {
        if ($dirs -notcontains $parent) { $dirs += $parent }
        $parent = Split-Path -Parent $parent
    }
}
foreach ($dir in ($dirs | Sort-Object Length -Descending)) {
    if (-not (Test-Path -LiteralPath $dir -PathType Container)) { continue }
    Test-ReparseAncestors $dir
    if (@(Get-ChildItem -LiteralPath $dir -Force).Count -eq 0) {
        Remove-Item -LiteralPath $dir -Force
    }
}

# Remove only the generated wrapper skill and its marker; never a pre-existing skill.
if ($manifest.codex_skill -and $manifest.codex_skill.dir) {
    $skillDir = Get-FullPath ([string]$manifest.codex_skill.dir)
    Test-ReparseAncestors $skillDir
    $skillMarker = Join-Path $skillDir '.personal-memory-archive-skill.json'
    $skillFile = Join-Path $skillDir 'SKILL.md'
    if (Test-Path -LiteralPath $skillMarker) {
        try { $skill = Get-Content -LiteralPath $skillMarker -Raw -Encoding UTF8 | ConvertFrom-Json } catch { $skill = $null }
        if ($skill -and $skill.tool -eq 'personal-memory-archive' -and
            (Get-FullPath ([string]$skill.install_dir)) -eq $InstallDir) {
            if (Test-Path -LiteralPath $skillFile -PathType Leaf) {
                $h = (Get-FileHash -LiteralPath $skillFile -Algorithm SHA256).Hash
                if ($h -eq [string]$skill.skill_file_sha256) {
                    Remove-Item -LiteralPath $skillFile -Force
                    $removed += "skill: $skillFile"
                } else {
                    $kept += "modified: $skillFile"
                }
            }
            if (-not (Test-Path -LiteralPath $skillFile)) {
                Remove-Item -LiteralPath $skillMarker -Force
            }
            if (@(Get-ChildItem -LiteralPath $skillDir -Force).Count -eq 0) {
                Remove-Item -LiteralPath $skillDir -Force
            }
        } else {
            $kept += "not-owned: $skillDir"
        }
    }
}

# Keep the marker and data so a reinstall is safe and user data is never touched.
if (-not $Quiet) {
    if ($installedVersion) {
        Write-Host "Uninstalling version: $installedVersion"
    } else {
        Write-Host "Uninstalling version: not recorded (older install)"
    }
    Write-Host "Removed owned files: $($removed.Count)"
    if ($kept.Count -gt 0) {
        Write-Host "Preserved unknown/modified files:"
        foreach ($item in $kept) { Write-Host "  $item" }
    }
    Write-Host "Kept data: $InstallDir\data"
    Write-Host "Kept install marker: $MarkerPath"
    Write-Host "No global Agent configuration was changed."
}
