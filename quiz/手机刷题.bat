@echo off
cd /d "%~dp0"
title Moto Quiz Server
start "" http://localhost:8765/
python server.py
echo.
echo Server stopped. Press any key to close.
pause >nul
