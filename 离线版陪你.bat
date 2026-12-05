@echo off
chcp 65001 >nul
title 陪你 · 离线版
cd /d "%~dp0"

set PY=C:\Users\HUAWEI\AppData\Local\Programs\Python\Python313\python.exe
set PORT=7860
set SERVE_MODE=local
set PEINI_LOCAL_MODEL=xiaogong:0.5b
set PYTHONIOENCODING=utf-8

echo ==========================================
echo   陪你 · 离线版
echo   模型：%PEINI_LOCAL_MODEL%（本地 Ollama）
echo   地址：http://127.0.0.1:%PORT%
echo ==========================================
echo.

rem 已经在跑就直接开浏览器
powershell -NoProfile -Command "if (Get-NetTCPConnection -State Listen -LocalPort %PORT% -ErrorAction SilentlyContinue) { exit 1 } else { exit 0 }"
if not errorlevel 1 goto :start

echo 已经在跑了，直接打开页面。
start "" http://127.0.0.1:%PORT%/
timeout /t 2 >nul
exit /b 0

:start
echo [1/2] 自检……
"%PY%" -X utf8 tools\offline_doctor.py --model %PEINI_LOCAL_MODEL%
if errorlevel 1 (
  echo.
  echo 自检没过，按上面的提示修好再试。
  pause
  exit /b 1
)

echo.
echo [2/2] 启动……浏览器会自动打开
start "" http://127.0.0.1:%PORT%/
"%PY%" -X utf8 app.py

echo.
echo 服务已停止。
pause
