@echo off
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m tools.painel_fechamento
) else if exist "venv\Scripts\python.exe" (
    "venv\Scripts\python.exe" -m tools.painel_fechamento
) else (
    python -m tools.painel_fechamento
)

if errorlevel 1 pause
