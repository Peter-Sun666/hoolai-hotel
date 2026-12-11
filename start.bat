@echo off
cd /d "%~dp0"
setlocal

if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "import sqlalchemy" >nul 2>nul
  if not errorlevel 1 goto run
  echo The existing environment cannot load the database driver. Rebuilding it.
  rmdir /s /q .venv
)

echo Preparing the Python environment. This takes about a minute.
call :build 3.12
if not defined OK call :build 3.13
if not defined OK call :build 3.11
if not defined OK call :build 3.10
if not defined OK goto nopython
goto run

:build
if defined OK exit /b
py -%~1 -m venv .venv >nul 2>nul || exit /b
".venv\Scripts\python.exe" -m pip install -q --upgrade pip >nul 2>nul
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt >nul 2>nul
".venv\Scripts\python.exe" -c "import sqlalchemy, flask" >nul 2>nul
if errorlevel 1 (
  rmdir /s /q .venv
  exit /b
)
set OK=1
exit /b

:nopython
echo.
echo No usable Python was found.
echo Install Python 3.12 from python.org, tick "Add python.exe to PATH",
echo then run start.bat again.
pause
exit /b 1

:run
echo Starting the hotel site on http://127.0.0.1:5003/
start "" cmd /c "ping -n 4 127.0.0.1 >nul & start http://127.0.0.1:5003/"
".venv\Scripts\python.exe" app.py
echo.
echo Server stopped.
pause
