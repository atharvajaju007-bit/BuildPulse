<#
.SYNOPSIS
Stop all BuildPulse FF-180 windows and processes started by tools/run_all.ps1.
#>
$ErrorActionPreference = "SilentlyContinue"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$PidsFile = Join-Path $RepoRoot "local\.pids.json"

if (Test-Path $PidsFile) {
    $Raw = Get-Content -Raw $PidsFile | ConvertFrom-Json
    $Items = if ($Raw -is [System.Array]) { $Raw } else { @($Raw) }
    foreach ($Item in $Items) {
        if ($Item.pid) {
            & taskkill.exe /PID $Item.pid /T /F 2>&1 | Out-Null
        }
    }
    Remove-Item $PidsFile -Force
}

# Fallback sweep for orphaned BuildPulse processes bound to this repo
$RepoMatch = [regex]::Escape((Resolve-Path (Join-Path $PSScriptRoot "..")).Path)
Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
    $_.CommandLine -and ($_.CommandLine -match $RepoMatch) -and (
        $_.CommandLine -match "mosquitto\.conf|uvicorn app\.main:app|streamlit run dashboard|simulator\.py|vision\.laser_tool|tools\.logger|serial_mqtt_bridge\.py"
    )
} | ForEach-Object {
    & taskkill.exe /PID $_.ProcessId /T /F 2>&1 | Out-Null
}

Write-Host "[stop_all] Stopped BuildPulse local stack processes."
