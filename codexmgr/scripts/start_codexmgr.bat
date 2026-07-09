@echo off
setlocal

set "SCRIPT_DIR=%~dp0"
set "LAUNCHER=%SCRIPT_DIR%start_codexmgr.py"

where python >nul 2>nul
if errorlevel 1 goto use_py

python "%LAUNCHER%" %*
exit /b %ERRORLEVEL%

:use_py
where py >nul 2>nul
if errorlevel 1 (
    echo python is required 1>&2
    exit /b 1
)

py -3 "%LAUNCHER%" %*
exit /b %ERRORLEVEL%
