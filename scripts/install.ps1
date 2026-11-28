[CmdletBinding()]
param(
    [string]$InstallDir = '',
    [Alias('CodexSkillRoot')]
    [string]$SkillRoot = '',
    [Alias('CodexSkillName')]
    [string]$SkillName = 'personal-memory-archive',
    [switch]$InstallUserSkill,
    [switch]$SkipCodexSkill,
    [switch]$Quiet,
    [switch]$Help
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

if ($Help) {
    @"
Usage:
  & "<this repo>\scripts\install.ps1" [-InstallDir <dir>] [-InstallUserSkill]
      [-SkillRoot <dir>] [-SkillName <name>] [-SkipCodexSkill] [-Quiet]

Defaults:
  InstallDir = %LOCALAPPDATA%\personal-memory-archive
  Program-only; no user-level skill, no global config, no data\ directory.

Custom directory (spaces are fine, always quote):
  & "<this repo>\scripts\install.ps1" -InstallDir "D:\Tools\Personal Archive"

User-level skill (only for runtimes that read %USERPROFILE%\.agents\skills):
  & "<this repo>\scripts\install.ps1" -InstallUserSkill
  & "<this repo>\scripts\install.ps1" -InstallUserSkill -SkillRoot "<dir>" -SkillName "<name>"

Update: rerun this script with the same -InstallDir. Data and custom skill settings are kept.
Version: printed by the installer; verify with  python -m personal_archive --version
         from the install directory. No Git tag or Release is used.
"@ | Write-Host
    return
}

function Fail([string]$Message) { throw $Message }

function Get-FullPath([string]$Path) {
    return [IO.Path]::GetFullPath($Path)
}

function Get-Prop($Object, [string]$Name) {
    if ($null -eq $Object) { return $null }
    $prop = $Object.PSObject.Properties[$Name]
    if ($prop) { return $prop.Value }
    return $null
}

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

function Copy-Safe([string]$Relative) {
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

# Locate the same interpreter that bin\paq.cmd would use: python, then py -3.
$python = Get-Command python -ErrorAction SilentlyContinue | Select-Object -First 1
$pythonArgs = @()
if (-not $python) {
    $py = Get-Command py -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($py) {
        $python = $py
        $pythonArgs = @('-3')
    }
}
if (-not $python) {
    Fail "Python 3.12 not found. Install Python 3.12 from https://www.python.org/downloads/windows/ and ensure 'python' or 'py -3' works, then rerun."
}
try {
    $pythonVersionText = (& $python.Source @pythonArgs --version 2>&1 | Out-String).Trim()
} catch {
    Fail "Python was found but cannot run ($($python.Source)). Fix Python 3.12, then rerun."
}
$versionMatch = [regex]::Match($pythonVersionText, 'Python\s+(\d+)\.(\d+)')
if (-not $versionMatch.Success) {
    Fail "Could not read Python version from '$pythonVersionText'. Install/repair Python 3.12, then rerun."
}
$major = [int]$versionMatch.Groups[1].Value
$minor = [int]$versionMatch.Groups[2].Value
if ($major -lt 3 -or ($major -eq 3 -and $minor -lt 12)) {
    Fail "Python 3.12+ required; found '$pythonVersionText'. Install Python 3.12 and ensure 'python' or 'py -3' uses it, then rerun."
}
$git = Get-Command git -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $git) {
    Fail "Git not found. Install Git from https://git-scm.com/download/win and ensure 'git --version' works, then rerun."
}
try { & $git.Source --version | Out-Null } catch { Fail "Git was found but cannot run. Repair Git, then rerun." }

$pyLabel = 'python'
if ($python.Name -notmatch '(?i)^python(\.exe)?$') { $pyLabel = $python.Name }
if ($pythonArgs.Count -gt 0) { $pyLabel = "$($python.Name) $($pythonArgs -join ' ')" }

$SourceDir = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if (-not (Test-Path -LiteralPath (Join-Path $SourceDir 'bin\paq.cmd'))) {
    Fail "Incomplete source dir: $SourceDir"
}

# Single source of truth for the tool version is personal_archive/__init__.py.
$VersionProbe = 'import sys; sys.path.insert(0, sys.argv[1]); import personal_archive; print(personal_archive.__version__)'
try {
    $toolVersion = (& $python.Source @pythonArgs -c $VersionProbe $SourceDir 2>&1 | Out-String).Trim()
} catch {
    Fail "Could not read the source version from $SourceDir. The source tree may be incomplete; re-clone the repository and rerun."
}
if ($LASTEXITCODE -ne 0) {
    Fail "Could not read the source version from $SourceDir (exit $LASTEXITCODE): $toolVersion"
}
if ($toolVersion -notmatch '^\d+\.\d+\.\d+$') {
    Fail "Unexpected source version '$toolVersion' in $SourceDir. Re-clone the repository and rerun."
}

if ([string]::IsNullOrWhiteSpace($InstallDir)) {
    $base = $env:LOCALAPPDATA
    if (-not $base) { $base = $env:USERPROFILE }
    $InstallDir = Join-Path $base 'personal-memory-archive'
}
$InstallDir = Get-FullPath $InstallDir
if ($InstallDir -eq [IO.Path]::GetPathRoot($InstallDir)) { Fail "Refusing drive root install dir: $InstallDir" }
Test-ReparseAncestors $InstallDir
$Stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$MarkerName = '.personal-memory-archive-install.json'
$MarkerPath = Join-Path $InstallDir $MarkerName
$InstallId = [guid]::NewGuid().ToString()
$oldMarker = $null
$oldVersion = ''

if (Test-Path -LiteralPath $InstallDir) {
    if (-not (Test-Path -LiteralPath $InstallDir -PathType Container)) { Fail "InstallDir is not a directory: $InstallDir" }
    if (-not (Test-Path -LiteralPath $MarkerPath)) {
        $existing = @(Get-ChildItem -LiteralPath $InstallDir -Force)
        if ($existing.Count -gt 0) {
            Fail "Refusing non-empty directory without this tool's marker: $InstallDir. Choose an empty directory or an existing owned install."
        }
    } else {
        try { $oldMarker = Get-Content -LiteralPath $MarkerPath -Raw | ConvertFrom-Json } catch { Fail "Invalid install marker: $MarkerPath" }
        if ((Get-Prop $oldMarker 'tool') -ne 'personal-memory-archive') { Fail "Marker is not owned by this tool: $MarkerPath" }
        if ((Get-FullPath (Get-Prop $oldMarker 'install_dir')) -ne $InstallDir) { Fail "Marker install_dir does not match: $MarkerPath" }
        $oldId = Get-Prop $oldMarker 'install_id'
        if ($oldId) { $InstallId = [string]$oldId }
        $oldVersion = [string](Get-Prop $oldMarker 'version')
    }
} else {
    New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
}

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
$relativeFiles += '.agents\skills\personal-archive\SKILL.md'

# Decide whether this run manages a user-level Agent skill.
# Default is program-only: no ~/.agents write, no global config change.
# A previous install that had a skill keeps it (and updates it) unless the caller says otherwise.
if ($InstallUserSkill -and $SkipCodexSkill) {
    Fail "Choose one: -InstallUserSkill (add/update a user-level skill) or -SkipCodexSkill (program only)."
}
$existingSkill = Get-Prop $oldMarker 'codex_skill'
$existingSkillFile = $null
if ($existingSkill) { $existingSkillFile = Get-Prop $existingSkill 'skill_file' }
$installSkill = [bool]$InstallUserSkill
if (-not $InstallUserSkill -and -not $SkipCodexSkill -and $existingSkill -and (Get-Prop $existingSkill 'dir') -and
    $existingSkillFile -and (Test-Path -LiteralPath ([string]$existingSkillFile) -PathType Leaf)) {
    $installSkill = $true
}

# Validate the skill target before copying code, so a conflict cannot leave a partial install.
# When the caller does not repeat -SkillRoot/-SkillName on update, reuse the previous
# custom settings from the marker instead of silently creating a second skill in the default root.
$skillPlan = $null
if ($installSkill) {
    $oldSkillDir = Get-Prop $existingSkill 'dir'
    $oldSkillName = Get-Prop $existingSkill 'name'
    if (-not $PSBoundParameters.ContainsKey('SkillRoot') -and $oldSkillDir) {
        $SkillRoot = Split-Path -Parent ([string]$oldSkillDir)
    }
    if (-not $PSBoundParameters.ContainsKey('SkillName') -and $oldSkillName) {
        $SkillName = [string]$oldSkillName
    }
    if ([string]::IsNullOrWhiteSpace($SkillRoot)) {
        $SkillRoot = Join-Path $env:USERPROFILE '.agents\skills'
    }
    if ($SkillName -notmatch '^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$') {
        Fail "SkillName must be 1-64 chars: letters, digits, dot, underscore, hyphen."
    }
    $SkillRoot = Get-FullPath $SkillRoot
    Test-ReparseAncestors $SkillRoot
    $skillDir = Join-Path $SkillRoot $SkillName
    $skillMarker = Join-Path $skillDir '.personal-memory-archive-skill.json'
    $skillFile = Join-Path $skillDir 'SKILL.md'
    if (Test-Path -LiteralPath $skillDir) {
        if (-not (Test-Path -LiteralPath $skillDir -PathType Container)) { Fail "Skill path is not a directory: $skillDir" }
        if (-not (Test-Path -LiteralPath $skillMarker)) {
            $existingSkillFiles = @(Get-ChildItem -LiteralPath $skillDir -Force)
            if ($existingSkillFiles.Count -gt 0) {
                Fail "Refusing existing non-owned skill dir: $skillDir. Use -SkillName <unique> or run a program-only install."
            }
        } else {
            try { $oldSkillMarker = Get-Content -LiteralPath $skillMarker -Raw | ConvertFrom-Json } catch { Fail "Invalid skill marker: $skillMarker" }
            if ((Get-Prop $oldSkillMarker 'tool') -ne 'personal-memory-archive' -or (Get-FullPath (Get-Prop $oldSkillMarker 'install_dir')) -ne $InstallDir) {
                Fail "Skill marker is not owned by this install: $skillMarker"
            }
        }
    }
    $skillPlan = [pscustomobject]@{
        dir = $skillDir
        marker = $skillMarker
        file = $skillFile
    }
}

foreach ($relative in $relativeFiles) { Copy-Safe $relative }

# Verify the version actually present in the install directory, not just the source tree.
Push-Location $InstallDir
try {
    $installedProbe = (& $python.Source @pythonArgs -m personal_archive --version 2>&1 | Out-String).Trim()
    $installedExit = $LASTEXITCODE
} finally {
    Pop-Location
}
$expectedProbe = "personal_archive $toolVersion"
if ($installedExit -ne 0 -or $installedProbe -ne $expectedProbe) {
    Fail "Installed files do not report version $toolVersion (expected '$expectedProbe', got '$installedProbe', exit $installedExit). The copy is incomplete; rerun or re-clone the repository."
}

# Remove example/fixture files copied by earlier releases. Only files listed in the old
# marker AND still hash-identical are deleted; user-modified files are kept and reported.
$newFiles = @{}
foreach ($relative in $relativeFiles) { $newFiles[$relative.ToLowerInvariant()] = $true }
$prunedExamples = @()
$keptExamples = @()
$oldFiles = Get-Prop $oldMarker 'files'
if ($oldFiles) {
    foreach ($entry in @($oldFiles)) {
        $relative = [string](Get-Prop $entry 'path')
        if ([string]::IsNullOrWhiteSpace($relative)) { continue }
        if ($newFiles.ContainsKey($relative.ToLowerInvariant())) { continue }
        if ($relative -notmatch '(?i)^examples\\') { continue }
        $full = Get-FullPath (Join-Path $InstallDir $relative)
        if (-not (Test-UnderRoot $InstallDir $full)) { continue }
        if (-not (Test-Path -LiteralPath $full -PathType Leaf)) { continue }
        $hash = (Get-FileHash -LiteralPath $full -Algorithm SHA256).Hash
        if ($hash -eq [string](Get-Prop $entry 'sha256')) {
            Remove-Item -LiteralPath $full -Force
            $prunedExamples += $relative
        } else {
            $keptExamples += $relative
        }
    }
}
$examplesDir = Join-Path $InstallDir 'examples'
if (Test-Path -LiteralPath $examplesDir -PathType Container) {
    if (@(Get-ChildItem -LiteralPath $examplesDir -Force).Count -eq 0) {
        Remove-Item -LiteralPath $examplesDir -Force
    }
}

$manifestFiles = @()
foreach ($relative in $relativeFiles) {
    $full = Join-Path $InstallDir $relative
    if (Test-Path -LiteralPath $full) {
        $manifestFiles += [pscustomobject]@{
            path = $relative
            sha256 = (Get-FileHash -LiteralPath $full -Algorithm SHA256).Hash
        }
    }
}

$skillInfo = $null
if ($skillPlan) {
    if (-not (Test-Path -LiteralPath $skillPlan.dir)) {
        New-Item -ItemType Directory -Path $skillPlan.dir -Force | Out-Null
    }
    $wrapper = @"
---
name: $SkillName
description: Read this skill before querying the local personal memory archive installed on this machine.
---
# Personal Memory Archive

Install root: $InstallDir
Version: $toolVersion
Read-only entry: $InstallDir\bin\paq.cmd
Manual: $InstallDir\AGENTS.md
Full skill manual: $InstallDir\.agents\skills\personal-archive\SKILL.md

Use the read-only entry from any working directory. Do not read the archive wholesale.
For writes, use the management CLI candidate/review flow described in the full manual.
This wrapper is generated by the installer; do not edit it by hand.
"@
    if (Test-Path -LiteralPath $skillPlan.file) {
        $oldText = (Get-Content -LiteralPath $skillPlan.file -Raw).TrimStart([char]0xFEFF)
        $oldNormalized = ($oldText -replace "`r`n", "`n").TrimEnd()
        $newNormalized = ($wrapper -replace "`r`n", "`n").TrimEnd()
        if ($oldNormalized -ne $newNormalized) {
            Copy-Item -LiteralPath $skillPlan.file -Destination "$($skillPlan.file).bak-$Stamp" -Force
        }
    }
    Set-Content -LiteralPath $skillPlan.file -Value $wrapper -Encoding UTF8
    $wrapperHash = (Get-FileHash -LiteralPath $skillPlan.file -Algorithm SHA256).Hash
    $skillMarkerObj = [pscustomobject]@{
        tool = 'personal-memory-archive'
        install_id = $InstallId
        install_dir = $InstallDir
        version = $toolVersion
        skill_name = $SkillName
        skill_dir = $skillPlan.dir
        skill_file_sha256 = $wrapperHash
    }
    $skillMarkerObj | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $skillPlan.marker -Encoding UTF8
    $skillInfo = [pscustomobject]@{
        name = $SkillName
        dir = $skillPlan.dir
        skill_file = $skillPlan.file
        marker = $skillPlan.marker
    }
} elseif ($existingSkill -and $existingSkillFile -and (Test-Path -LiteralPath ([string]$existingSkillFile) -PathType Leaf)) {
    # Program-only run over an install that already had a skill: keep it as-is so
    # uninstall can still clean it up, but do not rewrite it.
    $skillInfo = $existingSkill
    if (-not $Quiet) {
        Write-Host "Kept existing user skill unchanged: $(Get-Prop $existingSkill 'skill_file')"
    }
}
if ($existingSkill -and (Get-Prop $existingSkill 'dir') -and $skillPlan) {
    $oldDir = Get-FullPath ([string](Get-Prop $existingSkill 'dir'))
    if ($oldDir -ne $skillPlan.dir -and -not $Quiet) {
        Write-Host "Warning: previous user skill at $oldDir is not managed by this run; remove it manually if unwanted."
    }
}

$manifest = [pscustomobject]@{
    tool = 'personal-memory-archive'
    schema = 2
    install_id = $InstallId
    install_dir = $InstallDir
    version = $toolVersion
    files = $manifestFiles
    codex_skill = $skillInfo
}
$manifest | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $MarkerPath -Encoding UTF8

# Data status is read-only. The installer never creates, initializes, or writes data\.
$dataDir = Join-Path $InstallDir 'data'
$storePath = Join-Path $dataDir 'store.json'
$dataState = 'missing'
$entryCount = $null
if (Test-Path -LiteralPath $storePath -PathType Leaf) {
    $dataState = 'initialized'
    try {
        $stateJson = Get-Content -LiteralPath $storePath -Raw | ConvertFrom-Json
        if ($stateJson -and $stateJson.PSObject.Properties['entries']) {
            $entryCount = @($stateJson.entries.PSObject.Properties).Count
        }
    } catch {
        $dataState = 'unreadable'
    }
} elseif (Test-Path -LiteralPath $dataDir -PathType Container) {
    $dataState = 'directory'
}

if (-not $Quiet) {
    $previousLabel = if ($oldMarker) {
        if ($oldVersion) { $oldVersion } else { 'not recorded (older install)' }
    } else { '' }
    Write-Host ""
    Write-Host "Installed: $InstallDir"
    if ($previousLabel) {
        Write-Host "Version: $toolVersion (previous: $previousLabel)"
    } else {
        Write-Host "Version: $toolVersion"
    }
    Write-Host "Python: $pythonVersionText ($pyLabel)"
    Write-Host "Read-only entry (works from any directory):"
    Write-Host "  & `"$InstallDir\bin\paq.cmd`" personal search --keyword <word> --format json"
    Write-Host "Management commands (run in the install directory):"
    Write-Host "  cd `"$InstallDir`""
    Write-Host "  $pyLabel -m personal_archive --home `"$dataDir`" <command>"
    Write-Host "Version check (same directory):"
    Write-Host "  $pyLabel -m personal_archive --version"
    if ($dataState -eq 'initialized') {
        $countText = if ($null -ne $entryCount) { ", $entryCount entries" } else { '' }
        Write-Host "Data: $dataDir (already initialized$countText; left untouched)"
        Write-Host "Next (copy):"
        Write-Host "  & `"$InstallDir\bin\paq.cmd`" personal search --keyword <word> --format json"
    } elseif ($dataState -eq 'unreadable') {
        Write-Host "Data: $dataDir (store.json exists but could not be read; left untouched)"
        Write-Host "Next: inspect or restore the file before writing; do not re-init over it."
    } elseif ($dataState -eq 'directory') {
        Write-Host "Data: $dataDir (directory exists, but no store.json yet; left untouched)"
        Write-Host "Next (copy):"
        Write-Host "  cd `"$InstallDir`""
        Write-Host "  $pyLabel -m personal_archive --home `"$dataDir`" init"
    } else {
        Write-Host "Data: $dataDir (not initialized; the installer did not create it)"
        Write-Host "Next (copy):"
        Write-Host "  cd `"$InstallDir`""
        Write-Host "  $pyLabel -m personal_archive --home `"$dataDir`" init"
    }
    Write-Host "Full manual: $InstallDir\INSTALL.md"
    if ($skillPlan) {
        Write-Host "User-level skill: $($skillInfo.skill_file)"
        Write-Host "  root: $SkillRoot; name: $SkillName"
        Write-Host "  Start a new Agent session to pick it up (only runtimes that read %USERPROFILE%\.agents\skills)."
    } elseif ($skillInfo) {
        Write-Host "User-level skill: kept unchanged at $($skillInfo.skill_file)"
    } else {
        Write-Host "User-level skill: not installed (program-only default; add -InstallUserSkill if your Agent reads ~/.agents/skills)."
    }
    if ($prunedExamples.Count -gt 0) {
        Write-Host "Removed example files copied by an earlier release: $($prunedExamples -join ', ')"
    }
    if ($keptExamples.Count -gt 0) {
        Write-Host "Kept modified example files (left untouched): $($keptExamples -join ', ')"
    }
    Write-Host "Uninstall: & `"$InstallDir\scripts\uninstall.ps1`" -InstallDir `"$InstallDir`""
    Write-Host "Uninstall keeps data, the install marker, and any unknown/modified files."
}
