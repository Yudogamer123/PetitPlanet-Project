@echo off
setlocal
cd /d "%~dp0"
set "APP=Petit-Planet-Counter.exe"
if not exist "%APP%" set "APP=dist\Petit-Planet-Counter.exe"
if not exist "%APP%" goto missing
if /i "%~1"=="--smoke-test" goto test
start "" "%APP%"
if errorlevel 1 goto failed
exit /b 0

:test
start "" /wait "%APP%" --smoke-test
exit /b %errorlevel%

:missing
echo Thu muc nay chua co Petit-Planet-Counter.exe.
echo Tai file EXE va mo truc tiep. Khong can cai Python.
echo https://github.com/Yudogamer123/PetitPlanet-Project/releases/latest/download/Petit-Planet-Counter.exe
if /i "%~1"=="--smoke-test" exit /b 2
start "" "https://github.com/Yudogamer123/PetitPlanet-Project/releases/latest/download/Petit-Planet-Counter.exe"
pause
exit /b 2

:failed
echo Khong mo duoc ung dung. Hay giai nen day du va kiem tra file EXE.
pause
exit /b 1
