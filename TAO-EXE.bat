@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    if /i "%~1"=="ci" (
        python -m venv .venv
    ) else (
        py -3 -m venv .venv
    )
    if errorlevel 1 python -m venv .venv
    if errorlevel 1 goto failed
)
if not exist ".venv\ready" (
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto failed
    type nul > ".venv\ready"
)
".venv\Scripts\python.exe" -m pip install "pyinstaller>=6.10,<7"
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --onefile --windowed --icon "planet.ico" --add-data "planet.ico;." --name Petit-Planet-Counter --add-data "digits.png;." --add-data "shapes.npz;." --add-data "hud.npz;." petit_counter.py
if errorlevel 1 goto failed
if /i "%~1"=="ci" exit /b 0
start "" "dist\Petit-Planet-Counter.exe"
exit /b 0

:failed
echo Check Python 3.12, pip, Tcl/Tk and your internet connection.
if /i not "%~1"=="ci" pause
exit /b 1
