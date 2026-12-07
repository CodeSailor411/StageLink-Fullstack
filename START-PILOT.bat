@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%CD%\.stage-private\pdf-deps;%PYTHONPATH%"
where python >nul 2>nul
if errorlevel 1 (
    echo Python 3.11 ou version plus recente est requis.
    pause
    exit /b 1
)
echo Ouvre http://127.0.0.1:8000/pilote/ dans ton navigateur.
python backend\catalog_cli.py serve --pilot
if errorlevel 1 pause
