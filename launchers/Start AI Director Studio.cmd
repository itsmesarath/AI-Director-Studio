@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Start AI Director Studio.ps1" %*
if errorlevel 1 pause
