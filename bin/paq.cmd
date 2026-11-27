@echo off
rem Personal archive RESTRICTED read-only query entry (ASCII only: cmd parses this file in the OEM codepage).
rem All argument filtering happens in paq.py: only personal search / personal show / query --view resume|portfolio.
rem Write commands (init/demo/render/candidate/review/...) and global flags such as --home are rejected.
rem If PERSONAL_ARCHIVE_HOME is set (tests/fixtures), that directory is used; otherwise this repo's data folder.
rem Usage from cmd:        bin\paq.cmd personal search --keyword "KEYWORD" --format json
rem Usage from PowerShell: & "C:\path\to\bin\paq.cmd" personal search --keyword "KEYWORD" --format json
setlocal
set "PY=python"
where python >nul 2>nul || set "PY=py -3"
%PY% "%~dp0paq.py" %*
exit /b %ERRORLEVEL%
