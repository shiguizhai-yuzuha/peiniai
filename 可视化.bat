@echo off
chcp 65001 >nul
title 陪你 · 可视化
cd /d "%~dp0"

set PY=C:\Users\HUAWEI\AppData\Local\Programs\Python\Python313\python.exe
set PYTHONIOENCODING=utf-8

rem 7871 可视化页（/live 动画、/ 讲解、/term 网页终端）
powershell -NoProfile -Command "if (Get-NetTCPConnection -State Listen -LocalPort 7871 -ErrorAction SilentlyContinue) { exit 1 } else { exit 0 }"
if errorlevel 1 goto :open

start "可视化 7871" /min "%PY%" -X utf8 tools\pipeline_view.py
timeout /t 4 >nul

:open
start "" http://127.0.0.1:7871/live

rem 7870 老看板
powershell -NoProfile -Command "if (Get-NetTCPConnection -State Listen -LocalPort 7870 -ErrorAction SilentlyContinue) { exit 1 } else { exit 0 }"
if errorlevel 1 goto :end
start "看板 7870" /min "%PY%" -X utf8 tools\dashboard.py

:end
timeout /t 2 >nul
exit /b 0
