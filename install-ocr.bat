@echo off
cd /d "%~dp0"
python -m pip install PyMuPDF
echo.
echo Install Tesseract OCR with Russian (rus) and English (eng) language packs separately.
echo The base application does not require these optional packages.
pause
