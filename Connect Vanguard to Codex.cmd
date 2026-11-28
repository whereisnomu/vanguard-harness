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
".venv\Scripts\python.exe" -m vanguard.cli connect codex
set "vanguardExit=%errorlevel%"
if "%vanguardExit%"=="0" (
  echo.
  echo Restart Codex, open a Git project, and describe the result you want.
)
popd
pause
exit /b %vanguardExit%
