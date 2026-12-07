@echo off
setlocal
cd /d "%~dp0"
echo Construction de StageLink.exe. Le premier build installe PyInstaller dans build.
python build_exe.py --use-local-key %*
pause
