@echo off
title OmniPull - Downloader Universal
echo ===================================================
echo   Iniciando OmniPull (Backend Python + Frontend)
echo ===================================================
echo.

if not exist "%~dp0backend\.venv\Scripts\python.exe" (
    echo [1/3] Criando ambiente virtual Python...
    python -m venv "%~dp0backend\.venv"
    "%~dp0backend\.venv\Scripts\pip.exe" install -r "%~dp0backend\requirements.txt"
)

start "OmniPull Backend (API :8000)" cmd /k "cd /d "%~dp0backend" && .venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000 --reload"

timeout /t 2 /nobreak > nul

start "OmniPull Frontend (UI :5173)" cmd /k "cd /d "%~dp0frontend" && npm run dev"

timeout /t 3 /nobreak > nul
start http://localhost:5173

echo.
echo OmniPull iniciado!
echo - No PC: http://localhost:5173
echo - API:   http://localhost:8000/api/health
echo.
pause
