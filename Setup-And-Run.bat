@echo off
REM ============================================================================
REM  Import Doctor - one-click setup and run (Windows)
REM  Double-click this file. It will:
REM    1) find Python 3.12+          2) create a private environment (.venv-win)
REM    3) install the app + deps     4) launch Import Doctor
REM  First run downloads PySide6/pandas/pyarrow and takes a few minutes; every
REM  run after that launches instantly.
REM ============================================================================
setlocal
cd /d "%~dp0"
title Import Doctor - Setup ^& Run

echo(
echo   ===========================================
echo     Import Doctor - one-click setup ^& run
echo   ===========================================
echo(

REM --- 1) locate a Python 3.12+ interpreter -----------------------------------
set "PYCMD="
py -3.12 --version >nul 2>&1 && set "PYCMD=py -3.12"
if not defined PYCMD ( py -3 --version >nul 2>&1 && set "PYCMD=py -3" )
if not defined PYCMD ( python --version >nul 2>&1 && set "PYCMD=python" )
if not defined PYCMD (
  echo [ERROR] Python 3.12 or newer was not found on this PC.
  echo(
  echo   Install it from  https://www.python.org/downloads/
  echo   IMPORTANT: on the first installer screen, tick "Add python.exe to PATH".
  echo   Then double-click this file again.
  echo(
  pause
  exit /b 1
)
echo Using Python: %PYCMD%

REM --- 2) create the virtual environment (once) -------------------------------
if not exist ".venv-win\Scripts\python.exe" (
  echo Creating a private environment in .venv-win ...
  %PYCMD% -m venv .venv-win
  if errorlevel 1 (
    echo [ERROR] Could not create the virtual environment.
    pause
    exit /b 1
  )
)
call ".venv-win\Scripts\activate.bat"

REM --- 3) install the app + dependencies (only if not already installed) ------
python -c "import importdoctor" >nul 2>&1
if errorlevel 1 (
  echo(
  echo Installing Import Doctor and its dependencies...
  echo   ^(first run downloads PySide6 / pandas / pyarrow - please wait a few minutes^)
  python -m pip install --upgrade pip
  python -m pip install -e .
  if errorlevel 1 (
    echo [ERROR] Installation failed. Scroll up to see what went wrong.
    pause
    exit /b 1
  )
)

REM --- 4) launch --------------------------------------------------------------
echo(
echo Starting Import Doctor...
importdoctor
if errorlevel 1 (
  echo(
  echo Import Doctor exited with an error. See the message above.
  pause
)
endlocal
