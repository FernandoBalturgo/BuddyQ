@echo off
title BuddyQ Voice Assistant
setlocal EnableExtensions

echo ================================================================================
echo BuddyQ Voice Assistant - Starting
echo ================================================================================
echo.

REM ----------------------------------------------------------------------
REM 0) Anchor EVERYTHING to the folder this script lives in, so it works
REM    from any directory, shortcut or Explorer double-click.
REM ----------------------------------------------------------------------
cd /d "%~dp0"
set "ROOT=%~dp0"

REM ----------------------------------------------------------------------
REM 1) Locate the project virtual environment (relative to this script).
REM    Checked in priority order; the first one that exists wins:
REM        stt\venv   (README default)
REM        venv
REM        .venv
REM    If none exists, create stt\venv automatically ("spin up the env").
REM ----------------------------------------------------------------------
set "VENV_DIR=%ROOT%stt\venv"
if not exist "%VENV_DIR%\Scripts\python.exe" set "VENV_DIR=%ROOT%venv"
if not exist "%VENV_DIR%\Scripts\python.exe" set "VENV_DIR=%ROOT%.venv"

if not exist "%VENV_DIR%\Scripts\python.exe" (
    echo No virtual environment found. Creating one at:
    echo     %ROOT%stt\venv
    echo.
    python -m venv "%ROOT%stt\venv"
    if errorlevel 1 (
        echo ERROR: Failed to create the virtual environment.
        echo Install Python 3.10+ and make sure "python" is on PATH.
        pause
        exit /b 1
    )
    "%ROOT%stt\venv\Scripts\python.exe" -m pip install --upgrade pip
    set "VENV_DIR=%ROOT%stt\venv"
)

set "PYTHON_EXE=%VENV_DIR%\Scripts\python.exe"

REM ----------------------------------------------------------------------
REM 2) Diagnostics: show WHICH environment / interpreter / version is used.
REM    NOTE: deliberately no "2>nul" here. A broken interpreter must be
REM    visible instead of silently collapsing into a generic error.
REM ----------------------------------------------------------------------
echo [0/3] Virtual environment:
echo     %VENV_DIR%
echo     %PYTHON_EXE%
"%PYTHON_EXE%" -c "import sys; print('     version   :', sys.version.split()[0]); print('     executable:', sys.executable)"
if errorlevel 1 (
    echo ERROR: Could not run %PYTHON_EXE%
    echo Delete the venv folder and let start.bat recreate it, or fix the path above.
    pause
    exit /b 1
)

REM ----------------------------------------------------------------------
REM 3) Verify required packages are installed in THIS environment.
REM    The import check prints the exact failing module (no 2>nul), so a
REM    missing or incompatible dependency is obvious. If anything is missing
REM    we install the pinned set from requirements.txt once, then re-validate.
REM ----------------------------------------------------------------------
echo.
echo [1/3] Checking required Python packages...
"%PYTHON_EXE%" -c "import faster_whisper, sounddevice, numpy, mss, PIL"
if errorlevel 1 (
    echo.
    echo Missing or incompatible Python packages detected.
    echo Installing pinned dependencies from requirements.txt:
    echo     "%PYTHON_EXE%" -m pip install -r requirements.txt
    echo.
    "%PYTHON_EXE%" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo ERROR: Dependency installation failed. Fix the pip error above.
        pause
        exit /b 1
    )
    echo.
    echo Re-checking required Python packages...
    "%PYTHON_EXE%" -c "import faster_whisper, sounddevice, numpy, mss, PIL"
    if errorlevel 1 (
        echo ERROR: Packages still missing after install. See the import error above.
        pause
        exit /b 1
    )
)

echo [1/3] Environment checked (required Python packages available)
echo.

REM ----------------------------------------------------------------------
REM 4) Set environment variables (all relative to this script's folder).
REM ----------------------------------------------------------------------
set "HF_HOME=%ROOT%stt\model_cache"
set "HF_HUB_DISABLE_SYMLINKS_WARNING=1"
set "PYTHONPATH=%ROOT%core"

echo [2/3] Configuration set
echo.

echo [3/3] Starting main.py...
echo.

REM ----------------------------------------------------------------------
REM 5) Run main.py using the environment's Python.
REM ----------------------------------------------------------------------
"%PYTHON_EXE%" core\main.py

if errorlevel 1 (
    echo.
    echo ================================================================================
    echo ERROR: main.py exited with an error
    echo ================================================================================
    pause
    exit /b 1
)

echo.
echo ================================================================================
echo BuddyQ Voice Assistant - Stopped
echo ================================================================================
pause
endlocal