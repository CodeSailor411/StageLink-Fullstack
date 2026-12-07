@echo off
cd /d "%~dp0"
if not "%~1"=="" goto legacy
call START-PILOT.bat
exit /b %errorlevel%
:legacy
where py >nul 2>nul && (py run.py %*) || (python run.py %*)
pause
