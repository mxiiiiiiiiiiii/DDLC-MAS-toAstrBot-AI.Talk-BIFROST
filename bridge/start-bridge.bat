@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem 优先用 .venv，其次用系统 python
if exist ".venv\Scripts\python.exe" (
    set "PY=.venv\Scripts\python.exe"
) else (
    set "PY=python"
    echo [!] 没找到 .venv，用系统 Python 启动。如果缺依赖请先：
    echo     python -m venv .venv
    echo     .venv\Scripts\pip install -r requirements.txt
    echo.
)

"%PY%" -m uvicorn main:app --host 127.0.0.1 --port 8765
pause
