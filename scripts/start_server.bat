@echo off
title CamHUB Host Server
cd /d "%~dp0.."
echo ==================================================
echo              Starting CamHUB Server               
echo ==================================================
echo.
if "%~1"=="" (
  python -u server.py --port 3000
) else (
  python -u server.py %*
)
pause

