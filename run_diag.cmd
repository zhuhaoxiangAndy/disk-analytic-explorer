@echo off
cd /d "D:\Downloads\SOE888\explorer"
echo [1] cwd=%CD%
echo [2] args=%*
set "PY=D:\Program_Files\miniforge3\python.exe"
echo [3] PY=%PY% exists=
if exist "%PY%" echo     yes
echo [4] launching...
"%PY%" -m soe_explorer %*
echo [5] exit code=%ERRORLEVEL%
