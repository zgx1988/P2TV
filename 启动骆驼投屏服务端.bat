@echo off
title Camel Cast PC Server
cd /d "%~dp0"

set "PY_EXE="

for %%P in (
    "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
    "python"
    "%LOCALAPPDATA%\miniconda3\python.exe"
) do (
    if not defined PY_EXE (
        "%%~P" -c "import mss, cv2, numpy, PIL" >nul 2>&1
        if not errorlevel 1 (
            set "PY_EXE=%%~P"
        )
    )
)

if not defined PY_EXE (
    echo [Camel Cast] Installing missing Python dependencies...
    python -m pip install -r "pc_server\requirements.txt"
    if errorlevel 1 (
        echo [Camel Cast] Failed to install dependencies. Please run:
        echo   pip install -r pc_server\requirements.txt
        pause
        exit /b 1
    )
    set "PY_EXE=python"
)

echo [Camel Cast] Using Python: %PY_EXE%
"%PY_EXE%" "pc_server\server_app.py" %*
if errorlevel 1 (
    echo.
    echo [Camel Cast] Server exited with an error.
    pause
)
