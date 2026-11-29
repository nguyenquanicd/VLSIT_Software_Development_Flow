<#
.SYNOPSIS
    Verify the SDD flow repo: the 4 skills in both trees, valid frontmatter, flow.py
    compiles and its tests pass, the templates carry the required headings, the
    constitution carries its rules, and the 9 legacy skills are archived.
.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\verify-skills.ps1
.NOTES
    Author: Nguyen Quan (https://github.com/nguyenquanicd) - VLSIT Software Development Flow, Apache License 2.0
#>
[CmdletBinding()]
param([switch]$SkipTests)

$ErrorActionPreference = 'Stop'
$utf8 = New-Object System.Text.UTF8Encoding($false)
$root = Split-Path -Parent $PSScriptRoot
$active = @('vlsit-sdf-specify', 'vlsit-sdf-plan', 'vlsit-sdf-implement', 'vlsit-sdf-verify')
$legacyCount = 9
$trees = @('.claude\skills', '.agents\skills', '.dsh\skills')
$fails = New-Object System.Collections.ArrayList
$checks = 0
function Pass([string]$m) { $script:checks++; Write-Output "PASS  $m" }
function Fail([string]$m) { $script:checks++; [void]$fails.Add($m); Write-Output "FAIL  $m" }
function Read-Text([string]$p) { [System.IO.File]::ReadAllText($p, $utf8) }

# 1 ---- trees hold the four active skills, byte-identical
foreach ($t in $trees) {
    $dir = Join-Path $root $t
    if (-not (Test-Path -LiteralPath $dir)) { Fail "$t does not exist"; continue }
    $names = @(Get-ChildItem -LiteralPath $dir -Directory | Where-Object { $_.Name -like 'vlsit-sdf-*' } | ForEach-Object { $_.Name })
    $missing = $active | Where-Object { $names -notcontains $_ }
    $extra = $names | Where-Object { $active -notcontains $_ }
    if ($missing) { Fail "$t is missing: $($missing -join ', ')" }
    elseif ($extra) { Fail "$t has unexpected skills: $($extra -join ', ')" }
    else { Pass "$t holds the four skills" }
}
$syncOut = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'sync-skills.ps1') -Check
if ($LASTEXITCODE -eq 0) { Pass '.agents/skills and .dsh/skills are byte-identical to .claude/skills' }
else { Fail "a mirror tree is out of sync: $($syncOut -join '; ')" }

# 2 ---- frontmatter
foreach ($name in $active) {
    $md = Join-Path $root ".claude\skills\$name\SKILL.md"
    if (-not (Test-Path -LiteralPath $md)) { Fail "$name has no SKILL.md"; continue }
    $text = Read-Text $md
    $m = [regex]::Match($text, '(?s)\A---\r?\n(.*?)\r?\n---\r?\n')
    if (-not $m.Success) { Fail "$name has no frontmatter"; continue }
    $fm = $m.Groups[1].Value
    $n = [regex]::Match($fm, '(?m)^name:\s*(.+?)\s*$').Groups[1].Value
    $d = [regex]::Match($fm, '(?m)^description:\s*(.+?)\s*$').Groups[1].Value
    $ok = $true
    if ($n -ne $name) { Fail "$name : frontmatter name '$n' differs from the folder"; $ok = $false }
    if ($d.Length -lt 20 -or $d.Length -gt 1024) { Fail "$name : description length $($d.Length) outside 20..1024"; $ok = $false }
    if ($d -notmatch 'G[1-4]') { Fail "$name : description does not name its gate (G1..G4)"; $ok = $false }
    if ($ok) { Pass "$name frontmatter ok" }
}

# 3 ---- flow.py compiles and tests pass
$flow = Join-Path $root 'flow.py'
if (-not (Test-Path -LiteralPath $flow)) { Fail 'flow.py is missing' }
else {
    $python = Get-Command python -ErrorAction SilentlyContinue
    if (-not $python) { Fail 'python is not on PATH (Python 3.12 is required to check flow.py)' }
    else {
        & python -m py_compile $flow
        if ($LASTEXITCODE -eq 0) { Pass 'flow.py compiles' } else { Fail 'flow.py does not compile' }
        if (-not $SkipTests) {
            $t = & python -m pytest (Join-Path $root 'tests') -q 2>&1
            if ($LASTEXITCODE -eq 0) { Pass 'flow.py test suite passes' }
            else { Fail "flow.py test suite fails: $($t -join ' ')" }
        }
    }
}

# 4 ---- constitution rules
$con = Read-Text (Join-Path $root 'constitution.md')
foreach ($k in @('single source of truth', 'NOT MEASURED', 'rebuild from scratch', 'Decision taxonomy')) {
    if ($con.IndexOf($k, [System.StringComparison]::OrdinalIgnoreCase) -ge 0) { Pass "constitution carries '$k'" }
    else { Fail "constitution lacks '$k'" }
}

# 5 ---- templates
$ug = Read-Text (Join-Path $root 'templates\USER_GUIDE.template.md')
$ugCount = ([regex]::Matches($ug, '(?m)^## ')).Count
if ($ugCount -eq 6) { Pass 'USER_GUIDE.template.md has 6 sections' }
else { Fail "USER_GUIDE.template.md has $ugCount sections (want 6)" }
$spec = Read-Text (Join-Path $root 'templates\spec.template.md')
foreach ($h in @('Requirements', 'Non-functional', 'Constraints', 'Deliverables', 'Priorities')) {
    if ($spec -match ('(?m)^##\s+' + [regex]::Escape($h))) { Pass "spec template has '$h'" }
    else { Fail "spec template lacks '$h'" }
}

# 6 ---- legacy archive
$lc = @(Get-ChildItem -LiteralPath (Join-Path $root 'legacy\claude') -Directory -ErrorAction SilentlyContinue).Count
if ($lc -eq $legacyCount) { Pass "legacy/claude holds the $legacyCount old skills" }
else { Fail "legacy/claude holds $lc skills (want $legacyCount)" }

''
if ($fails.Count -eq 0) { "ALL $checks CHECKS PASSED"; exit 0 }
"$($fails.Count) of $checks CHECKS FAILED"
exit 1
