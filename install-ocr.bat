@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo EMCO Transport - Local OCR Setup
echo.
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-ocr.ps1"
set "result=%ERRORLEVEL%"
echo.
pause
exit /b %result%
