<#
.SYNOPSIS
    Copy the four vlsit-sdf-* skills into a project, or into your user folders, for Claude Code,
    Codex, or DeepSeek Harness.

.DESCRIPTION
    Project install:  <Target>\.claude\skills\  <Target>\.agents\skills\  <Target>\.dsh\skills\
    User install:     $HOME\.claude\skills\      $HOME\.agents\skills\      $HOME\.dsh\skills\
    Install all four folders together: they follow the flow orchestrated by flow.py.
    An existing skill folder is skipped unless -Force is given (then it is replaced).

.EXAMPLE
    .\tools\install.ps1 -Target C:\work\myapp
    .\tools\install.ps1 -Target C:\work\myapp -Tool claude
    .\tools\install.ps1 -User
.NOTES
    Author: Nguyen Quan (https://github.com/nguyenquanicd) - VLSIT Software Development Flow, Apache License 2.0
#>
[CmdletBinding()]
param(
    [string]$Target = '',
    [ValidateSet('claude', 'codex', 'dsh', 'all')][string]$Tool = 'all',
    [switch]$User,
    [switch]$Force
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if (-not $User -and -not $Target) { throw 'Give -Target <project folder> or -User.' }
if ($Target -and -not (Test-Path -LiteralPath $Target)) { throw "Target folder not found: $Target" }

$base = if ($User) { $HOME } else { (Resolve-Path -LiteralPath $Target).Path }
$pairs = @()
if ($Tool -in @('claude', 'all')) { $pairs += , @((Join-Path $root '.claude\skills'), (Join-Path $base '.claude\skills')) }
if ($Tool -in @('codex', 'all')) { $pairs += , @((Join-Path $root '.agents\skills'), (Join-Path $base '.agents\skills')) }
if ($Tool -in @('dsh', 'all')) { $pairs += , @((Join-Path $root '.dsh\skills'), (Join-Path $base '.dsh\skills')) }

foreach ($pair in $pairs) {
    $src = $pair[0]; $dst = $pair[1]
    if (-not (Test-Path -LiteralPath $src)) { throw "Source not found: $src (run tools\sync-skills.ps1 first)" }
    [void](New-Item -ItemType Directory -Path $dst -Force)
    foreach ($skill in (Get-ChildItem -LiteralPath $src -Directory | Where-Object { $_.Name -like 'vlsit-sdf-*' })) {
        $dest = Join-Path $dst $skill.Name
        if (Test-Path -LiteralPath $dest) {
            if (-not $Force) { "skipped (exists): $dest   (use -Force to replace)"; continue }
            Remove-Item -LiteralPath $dest -Recurse -Force
        }
        Copy-Item -LiteralPath $skill.FullName -Destination $dest -Recurse
        "installed: $dest"
    }
    # The skills were renamed from sdf-* to vlsit-sdf-*: point out leftovers of the old names.
    $former = @(Get-ChildItem -LiteralPath $dst -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -like 'sdf-*' })
    if ($former.Count -gt 0) {
        "NOTICE: folders with the former names exist in ${dst}: $(($former | ForEach-Object { $_.Name }) -join ', '). They are replaced by the vlsit-sdf-* folders; delete them so that each skill appears only once."
    }
}
'Done. In Claude Code use /skills, in Codex use /skills, in DeepSeek Harness use /skills (restart the agent if a new skill does not appear), then start the flow with: python flow.py init --project <dir>'
