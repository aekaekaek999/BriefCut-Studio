@echo off
echo Building BriefCut Studio standalone .EXE with PyInstaller...
pip install --quiet pyinstaller
pyinstaller --noconfirm --onedir --name "BriefCutStudio" ^
  --add-data "frontend;frontend" ^
  --add-data "backend/data;data" ^
  backend/server.py
echo.
echo Build complete! Output is in dist\BriefCutStudio\BriefCutStudio.exe
pause
