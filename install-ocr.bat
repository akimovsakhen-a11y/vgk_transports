@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo EMCO Transport - Local OCR Setup (no PowerShell)
echo.
where py >nul 2>nul
if errorlevel 1 goto python
py -X utf8 install_ocr.py %*
set "result=%ERRORLEVEL%"
goto end
:python
python -X utf8 install_ocr.py %*
set "result=%ERRORLEVEL%"
:end
echo.
pause
exit /b %result%
