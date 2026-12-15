<#
.SYNOPSIS
  agent-skills-pack installer for Windows (PowerShell).
  Mirrors setup.sh: clones GitHub-sourced skills, copies vendored ones,
  into %USERPROFILE%\.agents\skills and then into the OpenCode and
  Claude Code skill folders. Windows agents differ in symlink support,
  so this script copies files by default (-Link tries junctions first).
  Untested by the author (developed on Fedora Linux) — please report bugs.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\install.ps1 -SkipRtk
  powershell -ExecutionPolicy Bypass -File .\install.ps1 -Only vox-explainer,claude-drawing -Force
#>
[CmdletBinding()]
param(
  [string[]]$Only = @(),
  [switch]$Force,
  [switch]$SkipRtk,
  [switch]$Link,
  [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
$PackDir = $PSScriptRoot
$Canonical = Join-Path $HOME '.agents\skills'
$Targets = @(
  (Join-Path $HOME '.config\opencode\skills'),
  (Join-Path $HOME '.claude\skills')
)
function Copy-Tree($Src, $Dst) {
  if ($DryRun) { Write-Host "  [dry-run] copy $Src -> $Dst"; return }
  New-Item -ItemType Directory -Force -Path $Dst | Out-Null
  Copy-Item -Recurse -Force -Path (Join-Path $Src '*') -Destination $Dst `
    -Exclude '.git', 'node_modules', '__pycache__'
  Remove-Item -Recurse -Force -ErrorAction SilentlyContinue (Join-Path $Dst '.git'), (Join-Path $Dst 'node_modules')
}
function Install-One($Entry) {
  $id = $Entry.id; $dest = Join-Path $Canonical $id
  Write-Host "== $id ($($Entry.source_type))"
  if ((Test-Path $dest) -and -not $Force) { Write-Host '  already installed, keeping'; return }
  if (Test-Path $dest) { Move-Item $dest "$dest.bak.$(Get-Date -Format yyyyMMddHHmmss)" }
  if ($DryRun) { Write-Host "  [dry-run] install $id -> $dest"; return }
  if ($Entry.source_type -eq 'github') {
    $clone = Join-Path $env:TEMP "asp-$id"
    if (Test-Path $clone) { Remove-Item -Recurse -Force $clone }
    git clone --depth 1 -q $Entry.repo $clone
    if ($Entry.ref) { git -C $clone fetch -q --depth 1 origin $Entry.ref; git -C $clone checkout -q FETCH_HEAD }
    $src = if ($Entry.subpath -eq '.') { $clone } else { Join-Path $clone $Entry.subpath }
    Copy-Tree $src $dest
  } elseif ($Entry.source_type -eq 'vendored') {
    Copy-Tree (Join-Path $PackDir "vendored\$id") $dest
  } else { Write-Host "  skipped ($($Entry.source_type))"; return }
  foreach ($root in $Targets) {
    New-Item -ItemType Directory -Force -Path $root | Out-Null
    $link = Join-Path $root $id
    if (Test-Path $link) { continue }
    if ($Link) { New-Item -ItemType Junction -Path $link -Target $dest -ErrorAction SilentlyContinue | Out-Null }
    if (-not (Test-Path $link)) { Copy-Tree $dest $link }
  }
}
$manifest = Get-Content (Join-Path $PackDir 'manifest.json') -Raw | ConvertFrom-Json
foreach ($s in $manifest.skills) {
  if ($Only.Count -gt 0 -and $Only -notcontains $s.id) { continue }
  Install-One $s
}
if (-not $SkipRtk) {
  Write-Host '== RTK (installs via winget if missing, then wires OpenCode + Claude Code)'
  if (-not (Get-Command rtk -ErrorAction SilentlyContinue)) {
    if ($DryRun) { Write-Host '  [dry-run] winget install rtk-ai.rtk' }
    else { winget install --id rtk-ai.rtk -e --accept-source-agreements --accept-package-agreements }
  }
  if ((Get-Command rtk -ErrorAction SilentlyContinue) -and -not $DryRun) { rtk init -g --opencode --auto-patch }
}
Write-Host 'Done. Restart OpenCode / Claude Code. vox-explainer needs $env:ATLASCLOUD_API_KEY.'
