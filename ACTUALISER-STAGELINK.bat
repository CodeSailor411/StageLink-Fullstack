@echo off
setlocal
cd /d "%~dp0"
python backend\catalog_cli.py refresh
pause
