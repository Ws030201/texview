@echo off
setlocal
powershell.exe -NoLogo -NoProfile -STA -File "%~dp0texview-papers.ps1"
if errorlevel 1 pause
