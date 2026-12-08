@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem 依次尝试：本地虚拟环境 > anaconda > PATH 里的 python
set "PY="
if exist "%~dp0.venv\Scripts\python.exe" set "PY=%~dp0.venv\Scripts\python.exe"
if not defined PY if exist "C:\ProgramData\anaconda3\python.exe" set "PY=C:\ProgramData\anaconda3\python.exe"
if not defined PY for %%i in (python.exe) do set "PY=%%~$PATH:i"
if not defined PY (
    echo 未找到 python.exe，请先安装 Python 或创建 .venv
    pause
    exit /b 1
)

echo 使用解释器：%PY%
"%PY%" -X utf8 qt.py %*
echo.
echo exit code: %ERRORLEVEL%
pause
