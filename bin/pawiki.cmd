@echo off
setlocal
where python >nul 2>nul
if errorlevel 1 (
    py -3 "%~dp0pawiki.py" %*
) else (
    python "%~dp0pawiki.py" %*
)
exit /b %ERRORLEVEL%
