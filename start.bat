@echo off
REM ============================================================
REM  0110 Hallucination Detector - Windows Launcher
REM  Double-click to run, or run from command line: start.bat
REM ============================================================

chcp 65001 >nul
REM Force Python to use UTF-8 for stdout/stdin (fixes Chinese garbled text)
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8

echo.
echo ============================================
echo   0110 Hallucination Detector - Launcher
echo ============================================
echo.

REM check python
where python >nul 2>nul
if errorlevel 1 (
    echo [X] python not found. Please install Python 3.6+
    echo     Download: https://www.python.org/downloads/
    pause
    exit /b 1
)

REM forward to run.py with all args
python "%~dp0run.py" %*

echo.
pause
