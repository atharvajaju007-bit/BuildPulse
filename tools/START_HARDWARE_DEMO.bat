@echo off
cd /d "%~dp0.."
powershell -ExecutionPolicy Bypass -File ".\tools\run_all.ps1" -DataSource bridge -ComPort auto -VisionSource synthetic
pause

