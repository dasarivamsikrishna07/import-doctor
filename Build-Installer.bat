@echo off
REM ============================================================================
REM  Import Doctor - one-click STANDALONE build (Windows)
REM  Double-click to produce a self-contained app that needs no Python:
REM      dist\ImportDoctor\ImportDoctor.exe
REM  Runs fast on native Windows (unlike WSL). Signing an installer is a separate
REM  release step (see packaging\README.md).
REM ============================================================================
setlocal
cd /d "%~dp0"
title Import Doctor - Build Standalone App

echo(
echo   ===========================================
echo     Import Doctor - build standalone .exe
echo   ===========================================
echo(

set "PYCMD="
py -3.12 --version >nul 2>&1 && set "PYCMD=py -3.12"
if not defined PYCMD ( py -3 --version >nul 2>&1 && set "PYCMD=py -3" )
if not defined PYCMD ( python --version >nul 2>&1 && set "PYCMD=python" )
if not defined PYCMD (
  echo [ERROR] Python 3.12+ not found. Install from https://www.python.org/downloads/
  echo         ^(tick "Add python.exe to PATH"^), then run this again.
  pause
  exit /b 1
)

if not exist ".venv-win\Scripts\python.exe" (
  echo Creating a private environment in .venv-win ...
  %PYCMD% -m venv .venv-win
  if errorlevel 1 ( echo [ERROR] venv creation failed. & pause & exit /b 1 )
)
call ".venv-win\Scripts\activate.bat"

echo Installing app + build tools ^(first time takes a few minutes^)...
python -m pip install --upgrade pip
python -m pip install -e . pyinstaller
if errorlevel 1 ( echo [ERROR] Installation failed. & pause & exit /b 1 )

echo(
echo Building the standalone app with PyInstaller...
pyinstaller packaging\importdoctor.spec --noconfirm
if errorlevel 1 ( echo [ERROR] Build failed. Scroll up for details. & pause & exit /b 1 )

echo(
echo   Done.  Your standalone app is here:
echo       %cd%\dist\ImportDoctor\ImportDoctor.exe
echo   ^(zip the dist\ImportDoctor folder to share it - no Python needed to run it^)
echo(
pause
endlocal
