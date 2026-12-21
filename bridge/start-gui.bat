@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem 找一个带 tkinter 的 python 来跑界面。
rem 注意：bridge 的 .venv 里通常没有 Tcl/tk，启动图形界面会报 "Can't find a usable init.tcl"。

set "PY="
for /f "delims=" %%I in ('where pythonw 2^>nul') do (
    if not defined PY set "PY=%%I"
)
if defined PY (
    "%PY%" -c "import tkinter" >nul 2>nul
    if errorlevel 1 set "PY="
)

for %%P in (
    "%LOCALAPPDATA%\Programs\Python\Python313\pythonw.exe"
    "%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe"
    "%LOCALAPPDATA%\Programs\Python\Python311\pythonw.exe"
    "%LOCALAPPDATA%\Programs\Python\Python310\pythonw.exe"
    "C:\Python313\pythonw.exe"
    "C:\Python312\pythonw.exe"
) do (
    if not defined PY if exist "%%~P" set "PY=%%~P"
)

if not defined PY (
    echo [X] 没找到带 tkinter 的 Python。
    echo     请安装 Python 3.10+ 并勾选 "tcl/tk and IDLE"，或用命令行运行：
    echo         python bridge_gui.py
    pause
    exit /b 1
)

start "" "%PY%" "bridge_gui.py"
