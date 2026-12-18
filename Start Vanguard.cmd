@echo off
setlocal
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
chcp 65001 >nul 2>nul
pushd "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
  echo First use: open PowerShell in this folder and run .\tools\bootstrap.ps1
  echo Then open Start Vanguard.cmd again.
  pause
  popd
  exit /b 1
)
".venv\Scripts\python.exe" -m vanguard.cli start %*
set "vanguardExit=%errorlevel%"
popd
if not "%vanguardExit%"=="0" pause
exit /b %vanguardExit%
