@echo off
setlocal
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
chcp 65001 >nul 2>nul
pushd "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Vanguard is not installed here. Run tools\bootstrap.ps1 first.
  pause
  popd
  exit /b 1
)
".venv\Scripts\python.exe" -m vanguard.cli start %*
set "vanguardExit=%errorlevel%"
popd
if not "%vanguardExit%"=="0" pause
exit /b %vanguardExit%
