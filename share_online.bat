@echo off
chcp 65001 >nul
title Semarang Tree Inventory - Online Tunnel

cd /d "%~dp0"

echo ============================================================================
echo   MEMBUKA AKSES ONLINE SEMARANG TREE INVENTORY
echo ============================================================================
echo.
echo Pastikan aplikasi Streamlit sudah berjalan (atau jalankan run.bat terlebih dahulu).
echo Jangan tutup jendela ini selama rekan Anda mengakses link online!
echo.

set CF_EXE=
where cloudflared >nul 2>&1
if not errorlevel 1 (
    set CF_EXE=cloudflared
) else if exist "C:\Program Files (x86)\cloudflared\cloudflared.exe" (
    set "CF_EXE=C:\Program Files (x86)\cloudflared\cloudflared.exe"
) else if exist "C:\Program Files\cloudflared\cloudflared.exe" (
    set "CF_EXE=C:\Program Files\cloudflared\cloudflared.exe"
)

if defined CF_EXE (
    echo Mencoba Cloudflare Quick Tunnel...
    "%CF_EXE%" tunnel --url http://localhost:8501
    echo.
    echo [INFO] Cloudflare Tunnel berhenti atau sedang sibuk, beralih ke localhost.run...
)

echo Membuka tunnel gratis via localhost.run (SSH)...
ssh -o StrictHostKeyChecking=no -o ServerAliveInterval=30 -R 80:localhost:8501 nokey@localhost.run
pause
