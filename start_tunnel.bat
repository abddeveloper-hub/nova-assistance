@echo off
title Nova HTTPS Tunnel (Cloudflare)
where cloudflared >nul 2>nul
if %errorlevel% neq 0 (
    echo cloudflared is not installed yet.
    echo Installing it now via winget...
    winget install --id Cloudflare.cloudflared --accept-package-agreements --accept-source-agreements
    if %errorlevel% neq 0 (
        echo.
        echo Could not install automatically. Run manually:
        echo   winget install Cloudflare.cloudflared
        pause
        exit /b 1
    )
)
echo.
echo Starting free HTTPS tunnel to Nova (http://127.0.0.1:47831)...
echo Copy the https://xxxx.trycloudflare.com link below and open it on your phone!
echo (Your 6-digit PIN from Nova Settings keeps your laptop protected.)
echo.
cloudflared tunnel --url http://127.0.0.1:47831
pause
