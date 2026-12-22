@echo off
title BriefCut Studio - Premiere Pro Panel Installer
echo ==========================================
echo   Installing BriefCut Studio for Premiere
echo ==========================================
set "DST=%APPDATA%\Adobe\CEP\extensions\com.briefcut.studio"
if not exist "%DST%" mkdir "%DST%"
xcopy /E /Y /I "%~dp0premiere-panel\*" "%DST%\" >nul

reg add "HKCU\Software\Adobe\CSXS.11" /v PlayerDebugMode /t REG_SZ /d 1 /f >nul
reg add "HKCU\Software\Adobe\CSXS.12" /v PlayerDebugMode /t REG_SZ /d 1 /f >nul

echo.
echo [OK] Installed successfully to:
echo      %DST%
echo.
echo Next steps:
echo   1. Double-click Launch_BriefCut.bat (or BriefCutStudio.exe)
echo   2. Restart Adobe Premiere Pro
echo   3. Open: Window ^> Extensions ^> BriefCut Studio
echo.
pause
