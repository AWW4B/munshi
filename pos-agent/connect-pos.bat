@echo off
setlocal enabledelayedexpansion
title POS Agent Auto-Installer
echo ==========================================
echo    POS Data Assistant: Auto-Install      
echo ==========================================

set "SERVER_URL=%~1"
if "%SERVER_URL%"=="" set "SERVER_URL=https://yusuf-unheard-studly.ngrok-free.dev"

echo Downloading and running installer from: %SERVER_URL%
echo.

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$env:SERVER_URL='%SERVER_URL%'; $script=(New-Object Net.WebClient).DownloadString('%SERVER_URL%/install.ps1'); Invoke-Expression $script"

if %errorlevel% neq 0 (
    echo.
    echo Auto-installation encountered an issue.
    echo Check that Python is installed and try again.
    pause
)
