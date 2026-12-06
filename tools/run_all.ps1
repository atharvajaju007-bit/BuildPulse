<#
.SYNOPSIS
Launch the complete BuildPulse FF-180 local stack, each service in its own window.
.EXAMPLE
.\local\run_all.ps1
.\local\run_all.ps1 -DataSource simulator -Scenario rain_to_tilt -VisionSource synthetic
.\local\run_all.ps1 -DataSource replay -ReplayCsv "data\sessions\2026-12-06_170835_761869.csv"
.\local\run_all.ps1 -DataSource serial -ComPort COM3 -VisionSource camera -CameraIndex 0
#>
param(
    [ValidateSet("simulator", "replay", "serial", "bridge", "none")]
    [string]$DataSource = "simulator",

    [ValidateSet("healthy", "rain_to_tilt", "earthquake", "gas_leak", "sensor_fault", "wifi_gap")]
    [string]$Scenario = "rain_to_tilt",

    [double]$Rate = 0.4,
    [double]$Duration = 600,
    [int]$Seed = 42,

    [string]$ReplayCsv = "data\sessions\2026-12-06_170835_761869.csv",
    [double]$Speed = 10.0,
    [string]$ComPort = "auto",

    [ValidateSet("synthetic", "camera", "none")]
    [string]$VisionSource = "synthetic",
    [int]$CameraIndex = 0,

    [switch]$NoOpenBrowser
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$PyExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $PyExe)) {
    throw "Missing virtual environment at $PyExe. Run .\tools\SETUP_VENV.ps1 first."
}

$MosqCmd = Get-Command mosquitto -ErrorAction SilentlyContinue
$MosqExe = if ($MosqCmd) { $MosqCmd.Source } elseif (Test-Path "C:\Program Files\mosquitto\mosquitto.exe") { "C:\Program Files\mosquitto\mosquitto.exe" } else { $null }
if (-not $MosqExe) {
    throw "Mosquitto 2.x not found on PATH or at C:\Program Files\mosquitto\mosquitto.exe"
}

$PidsFile = Join-Path $RepoRoot "local\.pids.json"
if (Test-Path $PidsFile) {
    Write-Host "[run_all] Stopping previous BuildPulse processes..."
    & (Join-Path $PSScriptRoot "stop_all.ps1")
}

$Started = @()
function Start-Window {
    param([string]$Title, [string]$BodyCommand)
    $Full = "`$Host.UI.RawUI.WindowTitle = '$Title'; Set-Location -LiteralPath '$RepoRoot'; $BodyCommand"
    $Encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($Full))
    $Proc = Start-Process -FilePath "powershell.exe" -ArgumentList @("-NoExit", "-ExecutionPolicy", "Bypass", "-EncodedCommand", $Encoded) -PassThru
    return [PSCustomObject]@{ name = $Title; pid = $Proc.Id }
}

# (a) Mosquitto broker
$MosqConf = Join-Path $RepoRoot "tools\mosquitto.conf"
$Started += Start-Window -Title "BuildPulse - Mosquitto (1883)" -BodyCommand "& '$MosqExe' -c '$MosqConf' -v"
Start-Sleep -Seconds 1

# (b) Backend API (cd backend; uvicorn app.main:app --reload, stub mode OFF in server_config.yaml)
$Started += Start-Window -Title "BuildPulse - Backend (8000)" -BodyCommand "Set-Location -LiteralPath '$RepoRoot\backend'; & '$PyExe' -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload"

# Wait for /health before starting data sources & dashboard
$Healthy = $false
for ($i = 0; $i -lt 30; $i++) {
    try {
        $Resp = Invoke-RestMethod -Uri "http://localhost:8000/health" -TimeoutSec 2
        if ($Resp.mqtt_connected) {
            $Healthy = $true
            break
        }
    } catch {}
    Start-Sleep -Milliseconds 500
}
if (-not $Healthy) {
    Write-Warning "Backend health did not report mqtt_connected=true within 15s; continuing launch."
}

# Seed simulator baseline when running simulator so risk z-scores & baseline age work cleanly
if ($DataSource -eq "simulator") {
    $SeedPy = "import json, pathlib, paho.mqtt.client as mqtt; p = json.loads(pathlib.Path(r'contract\message_examples\baseline_stable.json').read_text(encoding='utf-8')); c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2); c.connect('localhost', 1883, 15); c.loop_start(); c.publish('buildpulse/pillar1/status', 'online', qos=0).wait_for_publish(); c.publish('buildpulse/pillar1/baseline', json.dumps(p), qos=0).wait_for_publish(); c.loop_stop(); c.disconnect()"
    & $PyExe -c $SeedPy
}

# (c) Dashboard in LIVE mode (MOCK=0, API_URL=http://localhost:8000)
$DashCmd = "`$env:MOCK='0'; `$env:API_URL='http://localhost:8000'; & '$PyExe' -m streamlit run dashboard\app.py --server.port 8501 --server.headless true"
$Started += Start-Window -Title "BuildPulse - Dashboard (8501)" -BodyCommand $DashCmd

# (d) Data source (simulator | replay | serial | none)
switch ($DataSource) {
    "simulator" {
        $SimCmd = "& '$PyExe' simulator\simulator.py --scenario $Scenario --rate $Rate --duration $Duration --seed $Seed --ground-truth data\ground_truth.csv"
        $Started += Start-Window -Title "BuildPulse - Simulator ($Scenario)" -BodyCommand $SimCmd
    }
    "replay" {
        $ResolvedCsv = if ([System.IO.Path]::IsPathRooted($ReplayCsv)) { $ReplayCsv } else { Join-Path $RepoRoot $ReplayCsv }
        $RepCmd = "Set-Location -LiteralPath '$RepoRoot\backend'; & '$PyExe' -m app.replay '$ResolvedCsv' --speed $Speed --baseline-json '..\ml\models\baseline_dev.json'"
        $Started += Start-Window -Title "BuildPulse - Replay" -BodyCommand $RepCmd
    }
    "serial" {
        $ActualPort = $ComPort
        if ($ActualPort -eq "auto") {
            $Detected = & $PyExe -c "import sys; sys.path.insert(0, 'tools'); from serial_mqtt_bridge import resolve_serial_port; print(resolve_serial_port('auto') or 'COM3')"
            if ($Detected) { $ActualPort = $Detected.Trim() } else { $ActualPort = "COM3" }
        }
        $SerCmd = "& '$PyExe' -m tools.logger --serial $ActualPort"
        $Started += Start-Window -Title "BuildPulse - ESP32 Serial ($ActualPort)" -BodyCommand $SerCmd
    }
    "bridge" {
        $VisBuzz = if ($VisionSource -eq "camera") { "--enable-vision-buzzer" } else { "" }
        $BrCmd = "& '$PyExe' tools\serial_mqtt_bridge.py --port $ComPort $VisBuzz"
        $Started += Start-Window -Title "BuildPulse - ESP32 Bridge ($ComPort -> MQTT)" -BodyCommand $BrCmd
    }
    "none" {
        Write-Host "[run_all] DataSource=none (waiting for external ESP32 MQTT or manual publisher)."
    }
}

# (e) Vision tool (synthetic | camera | none)
switch ($VisionSource) {
    "synthetic" {
        $VisCmd = "while (`$true) { & '$PyExe' -m vision.laser_tool --video vision\bench_sample\combined_bench_aligned.mp4 --config vision\bench_sample\vision_config_bench.yaml; Start-Sleep -Seconds 2 }"
        $Started += Start-Window -Title "BuildPulse - Vision (Synthetic MP4)" -BodyCommand $VisCmd
    }
    "camera" {
        $VisCmd = "& '$PyExe' -m vision.laser_tool --camera $CameraIndex --config vision\vision_config.yaml"
        $Started += Start-Window -Title "BuildPulse - Vision (Camera $CameraIndex)" -BodyCommand $VisCmd
    }
    "none" {
        Write-Host "[run_all] VisionSource=none."
    }
}

New-Item -ItemType Directory -Force -Path (Split-Path $PidsFile -Parent) | Out-Null
$Started | ConvertTo-Json | Set-Content -Path $PidsFile -Encoding UTF8
Write-Host "[run_all] Stack started cleanly. PIDs saved to local/.pids.json"
Write-Host "  API Docs : http://localhost:8000/docs"
Write-Host "  Dashboard: http://localhost:8501"
Write-Host "  Stop all : .\tools\stop_all.ps1"

if (-not $NoOpenBrowser) {
    Start-Sleep -Seconds 2
    Start-Process "http://localhost:8000/docs"
    Start-Process "http://localhost:8501"
}

