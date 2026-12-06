@echo off
cd /d "%~dp0.."
powershell -ExecutionPolicy Bypass -File ".\tools\stop_all.ps1"
pause

