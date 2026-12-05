@echo off
setlocal EnableExtensions

:: SOE Explorer launcher.
:: A .cmd shim is used because Smart App Control blocks newly built .exe
:: files on this machine, while batch files and python.exe are permitted.

if defined SOE_PYTHON goto :have_py

set "PY="
for %%I in (python.exe) do if exist "%%~$PATH:I" set "PY=%%~$PATH:I"
if defined PY goto :have_py
if exist "D:\Program_Files\miniforge3\python.exe" set "PY=D:\Program_Files\miniforge3\python.exe"
if defined PY goto :have_py
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if defined PY goto :have_py

echo [SOE Explorer] Python not found.
echo Set SOE_PYTHON to the full path of python.exe and try again.
pause
exit /b 1

:have_py
set "RUN=%PY%"
set "PYW=%PY:python.exe=pythonw.exe%"
if exist "%PYW%" set "RUN=%PYW%"

cd /d "%~dp0"
"%RUN%" -m soe_explorer %*
set "RC=%ERRORLEVEL%"
if "%RC%"=="0" exit /b 0

echo.
echo [SOE Explorer] exited with code %RC%
pause
exit /b %RC%
