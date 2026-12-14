@echo off
setlocal
title CamHUB Ngrok Tunnel Launcher
cd /d "%~dp0.."
set "CAMHUB_NONINTERACTIVE=1"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_ngrok.ps1" %*
set "EXIT_CODE=%ERRORLEVEL%"
if %EXIT_CODE% NEQ 0 (
  echo.
  echo [ERROR] Ngrok launcher exited with error code %EXIT_CODE%.
  if not defined CAMHUB_NO_PAUSE pause
)
exit /b %EXIT_CODE%
