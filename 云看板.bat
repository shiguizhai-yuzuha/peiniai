@echo off
chcp 65001 >nul
title 云上看板
cd /d "%~dp0"

set PY=C:\Users\HUAWEI\AppData\Local\Programs\Python\Python313\python.exe

powershell -NoProfile -Command "if (Get-NetTCPConnection -State Listen -LocalPort 6006 -ErrorAction SilentlyContinue) { exit 1 } else { exit 0 }"
if errorlevel 1 goto :open

start "隧道 6006" /min "%PY%" -X utf8 tools\tunnel_6006.py
timeout /t 5 >nul

:open
start "" http://127.0.0.1:6006/live
exit /b 0
