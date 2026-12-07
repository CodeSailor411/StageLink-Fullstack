@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%CD%\.stage-private\pdf-deps;%PYTHONPATH%"
python -c "import pypdf" >nul 2>nul
if errorlevel 1 (
    echo Installation de la lecture locale des CV PDF...
    python -m pip install --disable-pip-version-check --retries 1 --timeout 10 --target ".stage-private\pdf-deps" -r backend\requirements-pdf.txt
    if errorlevel 1 echo Import PDF indisponible. Tu pourras coller le texte du CV.
)
echo Ouvre http://127.0.0.1:8001/pilote/ quand StageLink est pret.
python backend\catalog_cli.py serve --pilot --gemini --port 8001
if errorlevel 1 pause
