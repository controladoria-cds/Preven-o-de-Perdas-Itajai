@echo off
setlocal
set PYTHONUTF8=1
chcp 65001 >nul
cd /d "%~dp0"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0iniciar.ps1" -InstallOnly
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
  echo.
  echo Instalacao nao concluida. Consulte a mensagem acima.
  pause
)
endlocal & exit /b %RC%
