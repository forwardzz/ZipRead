@echo off
chcp 65001 >nul
cd /d "%~dp0"
"C:\ProgramData\anaconda3\python.exe" -X utf8 qt.py %*
echo.
echo exit code: %ERRORLEVEL%
pause
