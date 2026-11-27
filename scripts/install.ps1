[CmdletBinding()]
param(
    [string]$InstallDir = '',
    [string]$CodexSkillRoot = '',
    [string]$CodexSkillName = 'personal-memory-archive',
    [switch]$SkipCodexSkill,
    [switch]$Quiet
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function Fail([string]$Message) { throw $Message }

function Get-FullPath([string]$Path) {
    return [IO.Path]::GetFullPath($Path)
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
    $versionText = (& $python.Source @pythonArgs --version 2>&1 | Out-String).Trim()
} catch {
    Fail "Python was found but cannot run ($($python.Source)). Fix Python 3.12, then rerun."
}
$versionMatch = [regex]::Match($versionText, 'Python\s+(\d+)\.(\d+)')
if (-not $versionMatch.Success) {
    Fail "Could not read Python version from '$versionText'. Install/repair Python 3.12, then rerun."
}
$major = [int]$versionMatch.Groups[1].Value
$minor = [int]$versionMatch.Groups[2].Value
if ($major -lt 3 -or ($major -eq 3 -and $minor -lt 12)) {
    Fail "Python 3.12+ required; found '$versionText'. Install Python 3.12 and ensure 'python' or 'py -3' uses it, then rerun."
}
$git = Get-Command git -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $git) {
    Fail "Git not found. Install Git from https://git-scm.com/download/win and ensure 'git --version' works, then rerun."
}
try { & $git.Source --version | Out-Null } catch { Fail "Git was found but cannot run. Repair Git, then rerun." }

$SourceDir = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if (-not (Test-Path -LiteralPath (Join-Path $SourceDir 'bin\paq.cmd'))) {
    Fail "Incomplete source dir: $SourceDir"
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

if (Test-Path -LiteralPath $InstallDir) {
    if (-not (Test-Path -LiteralPath $InstallDir -PathType Container)) { Fail "InstallDir is not a directory: $InstallDir" }
    if (-not (Test-Path -LiteralPath $MarkerPath)) {
        $existing = @(Get-ChildItem -LiteralPath $InstallDir -Force)
        if ($existing.Count -gt 0) {
            Fail "Refusing non-empty directory without this tool's marker: $InstallDir. Choose an empty directory or an existing owned install."
        }
    } else {
        try { $oldMarker = Get-Content -LiteralPath $MarkerPath -Raw | ConvertFrom-Json } catch { Fail "Invalid install marker: $MarkerPath" }
        if ($oldMarker.tool -ne 'personal-memory-archive') { Fail "Marker is not owned by this tool: $MarkerPath" }
        if ((Get-FullPath $oldMarker.install_dir) -ne $InstallDir) { Fail "Marker install_dir does not match: $MarkerPath" }
        if ($oldMarker.install_id) { $InstallId = [string]$oldMarker.install_id }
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
foreach ($file in (Get-ChildItem (Join-Path $SourceDir 'examples') -File -Filter '*.json' -ErrorAction SilentlyContinue)) {
    $relativeFiles += 'examples\' + $file.Name
}
$relativeFiles += '.agents\skills\personal-archive\SKILL.md'

# Validate the user-skill target before copying code, so a conflict cannot leave a partial install.
if (-not $SkipCodexSkill) {
    if ([string]::IsNullOrWhiteSpace($CodexSkillRoot)) {
        $CodexSkillRoot = Join-Path $env:USERPROFILE '.agents\skills'
    }
    if ($CodexSkillName -notmatch '^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$') {
        Fail "CodexSkillName must be 1-64 chars: letters, digits, dot, underscore, hyphen."
    }
    $CodexSkillRoot = Get-FullPath $CodexSkillRoot
    Test-ReparseAncestors $CodexSkillRoot
    $skillDir = Join-Path $CodexSkillRoot $CodexSkillName
    $skillMarker = Join-Path $skillDir '.personal-memory-archive-skill.json'
    $skillFile = Join-Path $skillDir 'SKILL.md'
    if (Test-Path -LiteralPath $skillDir) {
        if (-not (Test-Path -LiteralPath $skillDir -PathType Container)) { Fail "Skill path is not a directory: $skillDir" }
        if (-not (Test-Path -LiteralPath $skillMarker)) {
            $existingSkill = @(Get-ChildItem -LiteralPath $skillDir -Force)
            if ($existingSkill.Count -gt 0) {
                Fail "Refusing existing non-owned skill dir: $skillDir. Use -CodexSkillName <unique> or -SkipCodexSkill."
            }
        } else {
            try { $oldSkill = Get-Content -LiteralPath $skillMarker -Raw | ConvertFrom-Json } catch { Fail "Invalid skill marker: $skillMarker" }
            if ($oldSkill.tool -ne 'personal-memory-archive' -or (Get-FullPath $oldSkill.install_dir) -ne $InstallDir) {
                Fail "Skill marker is not owned by this install: $skillMarker"
            }
        }
    }
}

foreach ($relative in $relativeFiles) { Copy-Safe $relative }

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
if (-not $SkipCodexSkill) {
    if ([string]::IsNullOrWhiteSpace($CodexSkillRoot)) {
        $CodexSkillRoot = Join-Path $env:USERPROFILE '.agents\skills'
    }
    if ($CodexSkillName -notmatch '^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$') {
        Fail "CodexSkillName must be 1-64 chars: letters, digits, dot, underscore, hyphen."
    }
    $CodexSkillRoot = Get-FullPath $CodexSkillRoot
    Test-ReparseAncestors $CodexSkillRoot
    $skillDir = Join-Path $CodexSkillRoot $CodexSkillName
    $skillMarker = Join-Path $skillDir '.personal-memory-archive-skill.json'
    $skillFile = Join-Path $skillDir 'SKILL.md'
    if (Test-Path -LiteralPath $skillDir) {
        if (-not (Test-Path -LiteralPath $skillDir -PathType Container)) { Fail "Skill path is not a directory: $skillDir" }
        if (-not (Test-Path -LiteralPath $skillMarker)) {
            $existingSkill = @(Get-ChildItem -LiteralPath $skillDir -Force)
            if ($existingSkill.Count -gt 0) {
                Fail "Refusing existing non-owned skill dir: $skillDir. Use -CodexSkillName <unique> or -SkipCodexSkill."
            }
        } else {
            try { $oldSkill = Get-Content -LiteralPath $skillMarker -Raw | ConvertFrom-Json } catch { Fail "Invalid skill marker: $skillMarker" }
            if ($oldSkill.tool -ne 'personal-memory-archive' -or (Get-FullPath $oldSkill.install_dir) -ne $InstallDir) {
                Fail "Skill marker is not owned by this install: $skillMarker"
            }
        }
    } else {
        New-Item -ItemType Directory -Path $skillDir -Force | Out-Null
    }
    $wrapper = @"
---
name: $CodexSkillName
description: Read this skill before querying the local personal memory archive installed on this machine.
---
# Personal Memory Archive

Install root: $InstallDir
Read-only entry: $InstallDir\bin\paq.cmd
Manual: $InstallDir\AGENTS.md
Full skill manual: $InstallDir\.agents\skills\personal-archive\SKILL.md

Use the read-only entry from any working directory. Do not read the archive wholesale.
For writes, use the management CLI candidate/review flow described in the full manual.
This wrapper is generated by the installer; do not edit it by hand.
"@
    if (Test-Path -LiteralPath $skillFile) {
        $oldText = (Get-Content -LiteralPath $skillFile -Raw).TrimStart([char]0xFEFF)
        $oldNormalized = ($oldText -replace "`r`n", "`n").TrimEnd()
        $newNormalized = ($wrapper -replace "`r`n", "`n").TrimEnd()
        if ($oldNormalized -ne $newNormalized) {
            Copy-Item -LiteralPath $skillFile -Destination "$skillFile.bak-$Stamp" -Force
        }
    }
    Set-Content -LiteralPath $skillFile -Value $wrapper -Encoding UTF8
    $wrapperHash = (Get-FileHash -LiteralPath $skillFile -Algorithm SHA256).Hash
    $skillMarkerObj = [pscustomobject]@{
        tool = 'personal-memory-archive'
        install_id = $InstallId
        install_dir = $InstallDir
        skill_name = $CodexSkillName
        skill_dir = $skillDir
        skill_file_sha256 = $wrapperHash
    }
    $skillMarkerObj | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $skillMarker -Encoding UTF8
    $skillInfo = [pscustomobject]@{
        name = $CodexSkillName
        dir = $skillDir
        skill_file = $skillFile
        marker = $skillMarker
    }
}

$manifest = [pscustomobject]@{
    tool = 'personal-memory-archive'
    schema = 1
    install_id = $InstallId
    install_dir = $InstallDir
    files = $manifestFiles
    codex_skill = $skillInfo
}
$manifest | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $MarkerPath -Encoding UTF8

if (-not $Quiet) {
    Write-Host ""
    Write-Host "Installed: $InstallDir"
    Write-Host "Python: $versionText"
    Write-Host "Read-only entry: & `"$InstallDir\bin\paq.cmd`" personal search --keyword <word>"
    Write-Host "Skill: $InstallDir\.agents\skills\personal-archive\SKILL.md"
    if ($skillInfo) {
        Write-Host "Codex user skill: $($skillInfo.skill_file)"
        Write-Host "Start a new Codex session to pick up the user skill."
    } else {
        Write-Host "Codex user skill: skipped (program-only install)."
    }
    Write-Host "Data: $InstallDir\data (not created by the installer)"
    Write-Host "Uninstall: & `"$InstallDir\scripts\uninstall.ps1`" -InstallDir `"$InstallDir`""
    Write-Host "Uninstall keeps data and any unknown/modified files."
}
