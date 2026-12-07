@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe py -3 -m venv .venv
if errorlevel 1 goto fail
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
if errorlevel 1 goto fail
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --windowed --onefile --name Symforge --collect-all imageio_ffmpeg --add-data "studio;studio" --add-data "examples;examples" main.py
if errorlevel 1 goto fail
exit /b 0
:fail
pause
exit /b 1
