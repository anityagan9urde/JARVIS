<#
.SYNOPSIS
  Checks this PC can run JARVIS, then installs everything and downloads the models.

.DESCRIPTION
  1. Checks the PC: Windows, NVIDIA GPU memory, system memory, disk space, CPU,
     Node 24, Python 3.12 and Ollama. If a minimum is not met it stops before
     installing anything.
  2. Installs the Node packages and the Python environment (pinned with hashes).
  3. Pulls the local language model through Ollama.
  4. Downloads the speech, voice and vision models and checks their checksums.
  5. Builds the app.

  JARVIS was built and tuned on: AMD Ryzen 7 7800X3D, 32 GB RAM,
  NVIDIA RTX 4070 SUPER with 12 GB of video memory, Windows 11.

.PARAMETER CheckOnly
  Only check the PC and report. Installs nothing.

.PARAMETER Force
  Carry on even when a minimum is not met. Expect it to be slow or to fail.

.PARAMETER Model
  The Ollama model to use instead of gemma4:12b, for example qwen3.5:9b on an
  8 GB card. It is saved as the JARVIS_MODEL user environment variable.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -CheckOnly
#>
param(
  [switch]$CheckOnly,
  [switch]$Force,
  [string]$Model = ''
)

$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
Set-Location $project

$defaultModel = 'gemma4:12b'
if ($Model -eq '') { $Model = $defaultModel }

# Minimum: below this, setup stops. Recommended: what JARVIS was built on.
$need = @{
  VramMinGB = 8;   VramRecGB = 12
  RamMinGB  = 16;  RamRecGB  = 32
  DiskMinGB = 25
  CoresMin  = 6
  WinBuild  = 19045
}

$failures = New-Object System.Collections.ArrayList
$warnings = New-Object System.Collections.ArrayList

function Write-Row([string]$status, [string]$what, [string]$detail) {
  $colour = @{ 'ok' = 'Green'; 'warn' = 'Yellow'; 'FAIL' = 'Red' }[$status]
  Write-Host ('  {0,-5} {1,-14} {2}' -f $status, $what, $detail) -ForegroundColor $colour
}

function Test-Check([string]$what, [bool]$ok, [string]$detail, [string]$fix, [switch]$Soft) {
  if ($ok) { Write-Row 'ok' $what $detail; return }
  if ($Soft) { Write-Row 'warn' $what "$detail - $fix"; [void]$warnings.Add("${what}: $fix"); return }
  Write-Row 'FAIL' $what "$detail - $fix"
  [void]$failures.Add("${what}: $fix")
}

function Get-CommandVersion([string]$exe, [string[]]$arguments) {
  if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { return $null }
  try { return (& $exe @arguments 2>$null | Out-String).Trim() } catch { return $null }
}

Write-Host ''
Write-Host 'JARVIS setup' -ForegroundColor Cyan
Write-Host 'Built on: Ryzen 7 7800X3D, 32 GB RAM, RTX 4070 SUPER 12 GB, Windows 11'
Write-Host ''
Write-Host 'Checking this PC' -ForegroundColor Cyan

# Windows
$os = Get-CimInstance Win32_OperatingSystem
$build = [int]$os.BuildNumber
$is64 = [Environment]::Is64BitOperatingSystem
Test-Check 'Windows' ($is64 -and $build -ge $need.WinBuild) "$($os.Caption) build $build" 'needs 64-bit Windows 10 22H2 or Windows 11'

# GPU
$gpuName = $null; $vramGB = 0
$smi = Get-CommandVersion 'nvidia-smi' @('--query-gpu=name,memory.total', '--format=csv,noheader,nounits')
if ($smi) {
  $first = ($smi -split "`n")[0].Split(',')
  $gpuName = $first[0].Trim()
  $vramGB = [math]::Round([double]$first[1].Trim() / 1024, 1)
}
if (-not $gpuName) {
  Test-Check 'NVIDIA GPU' $false 'none found (nvidia-smi is missing)' 'needs an NVIDIA GPU with current drivers'
} elseif ($vramGB -lt $need.VramMinGB) {
  Test-Check 'NVIDIA GPU' $false "$gpuName, $vramGB GB" "needs at least $($need.VramMinGB) GB of video memory"
} elseif ($vramGB -lt $need.VramRecGB -and $Model -eq $defaultModel) {
  Test-Check 'NVIDIA GPU' $false "$gpuName, $vramGB GB" "$defaultModel needs 12 GB; it will spill into system memory and slow down. Try -Model qwen3.5:9b" -Soft
} else {
  Test-Check 'NVIDIA GPU' $true "$gpuName, $vramGB GB" ''
}

# Memory
$ramGB = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
if ($ramGB -lt $need.RamMinGB) {
  Test-Check 'Memory' $false "$ramGB GB" "needs at least $($need.RamMinGB) GB"
} else {
  Test-Check 'Memory' ($ramGB -ge $need.RamRecGB - 1) "$ramGB GB" "works, but $($need.RamRecGB) GB is recommended" -Soft
}

# CPU
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
Test-Check 'CPU' ($cpu.NumberOfCores -ge $need.CoresMin) "$($cpu.Name.Trim()), $($cpu.NumberOfCores) cores" "fewer than $($need.CoresMin) cores; the cameras and voice may lag" -Soft

# Disk
$drive = (Get-Item $project).PSDrive
$freeGB = [math]::Round($drive.Free / 1GB)
Test-Check 'Disk' ($freeGB -ge $need.DiskMinGB) "$freeGB GB free on $($drive.Name):" "needs about $($need.DiskMinGB) GB for packages and models"

# Tools
$nodeVersion = Get-CommandVersion 'node' @('-v')
$nodeMajor = 0
if ($nodeVersion -match '^v(\d+)') { $nodeMajor = [int]$Matches[1] }
Test-Check 'Node' ($nodeMajor -ge 24) $(if ($nodeVersion) { $nodeVersion } else { 'not installed' }) 'install Node 24: winget install OpenJS.NodeJS'

$pyVersion = Get-CommandVersion 'py' @('-3.12', '--version')
Test-Check 'Python 3.12' ($pyVersion -match '3\.12') $(if ($pyVersion) { $pyVersion } else { 'not installed' }) 'install Python 3.12: winget install Python.Python.3.12'

$ollamaVersion = Get-CommandVersion 'ollama' @('--version')
Test-Check 'Ollama' ([bool]$ollamaVersion) $(if ($ollamaVersion) { $ollamaVersion } else { 'not installed' }) 'install Ollama: winget install Ollama.Ollama'

$gitVersion = Get-CommandVersion 'git' @('--version')
Test-Check 'Git' ([bool]$gitVersion) $(if ($gitVersion) { $gitVersion } else { 'not installed' }) 'install Git: winget install Git.Git'

# Optional hardware
$camera = Get-CimInstance Win32_PnPEntity -Filter "PNPClass = 'Camera' OR PNPClass = 'Image'" -ErrorAction SilentlyContinue | Select-Object -First 1
Test-Check 'Webcam' ([bool]$camera) $(if ($camera) { $camera.Name } else { 'none found' }) 'optional; Watching and Health need one' -Soft

Write-Host ''
if ($failures.Count -gt 0) {
  Write-Host "This PC does not meet $($failures.Count) minimum(s):" -ForegroundColor Red
  $failures | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red }
  if (-not $Force) {
    Write-Host ''
    Write-Host 'Nothing was installed. Fix the items above and run setup again,'
    Write-Host 'or add -Force to try anyway.'
    exit 1
  }
  Write-Host 'Continuing because of -Force.' -ForegroundColor Yellow
} elseif ($warnings.Count -gt 0) {
  Write-Host 'This PC can run JARVIS, with the warnings above.' -ForegroundColor Yellow
} else {
  Write-Host 'This PC can run JARVIS.' -ForegroundColor Green
}

if ($CheckOnly) { exit 0 }

function Test-Ollama {
  try { $null = & ollama list 2>$null; return ($LASTEXITCODE -eq 0) } catch { return $false }
}

function Invoke-Step([string]$title, [scriptblock]$action) {
  Write-Host ''
  Write-Host $title -ForegroundColor Cyan
  & $action
  if ($LASTEXITCODE -ne 0) { throw "$title failed (exit code $LASTEXITCODE)" }
}

Invoke-Step 'Installing Node packages' { npm ci }

Invoke-Step 'Creating the Python environment' {
  if (-not (Test-Path '.venv312\Scripts\python.exe')) { py -3.12 -m venv .venv312 }
  else { Write-Host '  .venv312 already exists' }
}

Invoke-Step 'Installing Python packages (pinned with hashes)' {
  .\.venv312\Scripts\python.exe -m pip install --disable-pip-version-check --no-deps --require-hashes -r backend\requirements.txt
}

Invoke-Step 'Turning on the secret-checking commit hook' { git config core.hooksPath scripts/hooks }

Invoke-Step "Pulling the language model ($Model)" {
  if (-not (Test-Ollama)) {
    Write-Host '  Starting Ollama'
    Start-Process -FilePath 'ollama' -ArgumentList 'serve' -WindowStyle Hidden
    $ready = $false
    for ($i = 0; $i -lt 30 -and -not $ready; $i++) {
      Start-Sleep -Seconds 1
      $ready = Test-Ollama
    }
    if (-not $ready) { throw 'Ollama did not start. Open the Ollama app and run setup again.' }
  }
  ollama pull $Model
}

if ($Model -ne $defaultModel) {
  [Environment]::SetEnvironmentVariable('JARVIS_MODEL', $Model, 'User')
  $env:JARVIS_MODEL = $Model
  Write-Host "  Saved JARVIS_MODEL=$Model for your user account"
}

Invoke-Step 'Downloading speech, voice and vision models' {
  .\.venv312\Scripts\python.exe scripts\fetch-models.py
}

Invoke-Step 'Building the app' { npm run build }

Write-Host ''
Write-Host 'JARVIS is ready.' -ForegroundColor Green
Write-Host '  Start it:        npm start'
Write-Host '  Add shortcuts:   node desktop\launch.cjs --install-shortcuts'
Write-Host ''
