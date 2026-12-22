@echo off
setlocal
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
chcp 65001 >nul 2>nul
pushd "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
  echo First use: open PowerShell in this folder and run .\tools\bootstrap.ps1
  pause
  popd
  exit /b 1
)
if /i "%~1"=="codex" goto codex
if /i "%~1"=="opencode" goto opencode
if /i "%~1"=="pi" goto pi
choice /c COP /n /m "Connect [C]odex, [O]penCode, or [P]i? "
if errorlevel 4 goto cancelled
if errorlevel 3 goto pi
if errorlevel 2 goto opencode
if errorlevel 1 goto codex
goto cancelled
:codex
set "client=codex"
goto connect
:opencode
set "client=opencode"
goto connect
:pi
set "client=pi"
:connect
".venv\Scripts\python.exe" -m vanguard.cli connect %client%
set "vanguardExit=%errorlevel%"
if "%vanguardExit%"=="0" echo Restart %client%. From your project, run vanguard connect check %client%.
popd
pause
exit /b %vanguardExit%
:cancelled
popd
exit /b 1
