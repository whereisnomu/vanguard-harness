@echo off
setlocal
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
chcp 65001 >nul 2>nul
pushd "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Vanguard is not installed here. Run tools\bootstrap.ps1 first.
  pause
  popd
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -m vanguard.desktop %*
popd
exit /b 0
