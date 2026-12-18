@echo off
setlocal
set PYTHONUTF8=1
chcp 65001 >nul
cd /d "%~dp0"
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Ambiente nao instalado. Execute INSTALAR.bat primeiro.
  pause
  exit /b 3
)
"%~dp0.venv\Scripts\python.exe" "%~dp0atualizar.py" %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" echo Atualizacao terminou com codigo %RC%.
pause
endlocal & exit /b %RC%
