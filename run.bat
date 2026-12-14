@echo off
chcp 65001 >nul
title Semarang Tree Inventory - AI Tree Identification System

cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Virtual environment belum ditemukan. Menjalankan install.bat terlebih dahulu...
    call install.bat
)

echo Menjalankan Semarang Tree Inventory di browser lokal...
echo Jangan tutup jendela ini selama aplikasi digunakan.
echo.

".venv\Scripts\python.exe" -m streamlit run app.py --server.port 8501 --server.headless false
pause
