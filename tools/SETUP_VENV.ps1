<#
.SYNOPSIS
Creates .venv with Python 3.12 and installs local/requirements_all.txt if needed after extracting the project ZIP elsewhere.
#>
$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $RepoRoot

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "[setup] Creating .venv (Python 3.12)..."
    if (Get-Command py -ErrorAction SilentlyContinue) {
        py -3.12 -m venv .venv
    } else {
        python -m venv .venv
    }
}

Write-Host "[setup] Installing pinned requirements from tools\requirements_all.txt..."
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\.venv\Scripts\python.exe" -m pip install -r "tools\requirements_all.txt"
Write-Host "[setup] Done! Run .\tools\START_HARDWARE_DEMO.bat or .\tools\run_all.ps1"
