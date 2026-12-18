@echo off
setlocal
cd /d "%~dp0"
call "%~dp0ABRIR_PAINEL.bat" %*
set "RC=%ERRORLEVEL%"
endlocal & exit /b %RC%
