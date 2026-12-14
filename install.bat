@echo off
chcp 65001 >nul
title Instalasi Semarang Tree Inventory - AI Tree Identification System

echo ============================================================================
echo   INSTALASI SEMARANG TREE INVENTORY - AI TREE IDENTIFICATION SYSTEM
echo ============================================================================
echo.

cd /d "%~dp0"

echo [1/6] Memeriksa instalasi Python...
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python tidak ditemukan di PATH.
    echo Silakan instal Python 3.11 atau lebih baru dari https://www.python.org/downloads/
    echo Pastikan mencentang opsi "Add Python to PATH" saat instalasi.
    pause
    exit /b 1
)
python --version

echo.
echo [2/6] Membuat virtual environment (.venv)...
if not exist ".venv" (
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Gagal membuat virtual environment.
        pause
        exit /b 1
    )
) else (
    echo Virtual environment .venv sudah ada, melanjutkan...
)

echo.
echo [3/6] Mengaktifkan virtual environment dan memperbarui pip...
call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip

echo.
echo [4/6] Menginstal seluruh library dependencies (mohon tunggu)...
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Terjadi kendala saat menginstal dependencies.
    pause
    exit /b 1
)

echo.
echo [5/6] Menyiapkan konfigurasi awal (.env)...
if not exist ".env" (
    if exist ".env.example" (
        copy ".env.example" ".env" >nul
        echo File .env berhasil dibuat dari .env.example.
    )
)

echo.
echo [6/6] Membuat folder penyimpanan dan menginisialisasi database SQLite...
python -c "from config.settings import ensure_directories; from database.db import init_db; ensure_directories(); init_db(); print('Database dan folder penyimpanan siap!')"
if errorlevel 1 (
    echo [ERROR] Gagal menginisialisasi database.
    pause
    exit /b 1
)

echo.
echo ============================================================================
echo   INSTALASI SELESAI!
echo   Klik dua kali file run.bat untuk menjalankan aplikasi.
echo ============================================================================
pause
