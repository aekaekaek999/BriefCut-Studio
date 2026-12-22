@echo off
chcp 65001 >nul
title BriefCut Studio - 1-Click All-in-One Installer
echo ============================================================
echo   BriefCut Studio - 1-Click All-in-One Installer
echo   (Auto-installs Python, FFmpeg, Libraries and Premiere Panel)
echo ============================================================
echo.

:: Find a REAL Python interpreter (ignore Microsoft Store stub)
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

:: 1. Install Python if missing
if not defined PY_CMD (
    echo [1/4] Real Python not found. Installing Python 3.12 via winget...
    winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
    for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
        if exist "%%D\python.exe" set "PY_CMD=%%D\python.exe"
    )
    if not defined PY_CMD set "PY_CMD=py"
) else (
    echo [1/4] Python found: %PY_CMD%
)

:: 2. Check and Install FFmpeg
where ffmpeg >nul 2>nul
if %errorlevel% neq 0 (
    echo [2/4] FFmpeg not found. Installing FFmpeg via winget...
    winget install -e --id Gyan.FFmpeg --accept-package-agreements --accept-source-agreements
) else (
    echo [2/4] FFmpeg is already installed.
)

:: 3. Install Python dependencies
echo [3/4] Installing BriefCut Studio Python libraries...
"%PY_CMD%" -m pip install --upgrade pip
"%PY_CMD%" -m pip install -r "%~dp0requirements.txt"

:: 4. Install Premiere Pro CEP Panel and Enable Debug Mode
echo [4/4] Installing Adobe Premiere Pro CEP Panel...
set "DST=%APPDATA%\Adobe\CEP\extensions\com.briefcut.studio"
if not exist "%DST%" mkdir "%DST%"
xcopy /E /Y /I "%~dp0premiere-panel\*" "%DST%\" >nul

:: Save app_dir and python path so Premiere Pro Panel auto-starts engine silently!
"%PY_CMD%" -c "import json, os, sys; p=os.path.join(os.environ['APPDATA'],'Adobe','CEP','extensions','com.briefcut.studio','engine_path.json'); json.dump({'app_dir': r'%~dp0'.rstrip('\\'), 'python': sys.executable}, open(p,'w',encoding='utf-8'), ensure_ascii=False, indent=2)"

reg add "HKCU\Software\Adobe\CSXS.11" /v PlayerDebugMode /t REG_SZ /d 1 /f >nul
reg add "HKCU\Software\Adobe\CSXS.12" /v PlayerDebugMode /t REG_SZ /d 1 /f >nul

echo.
echo ============================================================
echo   [DONE] BriefCut Studio installed successfully!
echo ============================================================
echo   How to use:
echo     Just open Adobe Premiere Pro!
echo     Menu: Window ^> Extensions ^> BriefCut Studio
echo     (No need to open any other window or .bat file!)
echo ============================================================
pause
