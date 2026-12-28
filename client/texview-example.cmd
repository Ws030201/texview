@echo off
setlocal
powershell.exe -NoLogo -NoProfile -File "%~dp0texview.ps1" -Example
if errorlevel 1 pause
