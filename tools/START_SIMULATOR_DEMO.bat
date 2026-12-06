@echo off
cd /d "%~dp0.."
powershell -ExecutionPolicy Bypass -File ".\tools\run_all.ps1" -DataSource simulator -Scenario rain_to_tilt -VisionSource synthetic
pause

