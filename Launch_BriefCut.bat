@echo off
chcp 65001 >nul
title BriefCut Studio - Offline Premiere Pro Automation

set "PY_CMD="
for /f "delims=" %%P in ('where python 2^>nul') do (
    echo "%%P" | findstr /I "WindowsApps" >nul
    if errorlevel 1 (
        if not defined PY_CMD set "PY_CMD=%%P"
    )
)
if not defined PY_CMD (
    where py >nul 2>nul
    if %errorlevel% equ 0 set "PY_CMD=py"
)
if not defined PY_CMD (
    for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
        if exist "%%D\python.exe" set "PY_CMD=%%D\python.exe"
    )
)

if not defined PY_CMD (
    echo [ERROR] Python not found. Please run SETUP_ALL_IN_ONE.bat first!
    pause
    exit /b 1
)

cd /d "%~dp0backend"
start "" "http://127.0.0.1:8765"
"%PY_CMD%" server.py
pause
