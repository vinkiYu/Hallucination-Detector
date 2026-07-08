@echo off
chcp 65001 >nul
REM ============================================================
REM  Windows 一键启动脚本
REM  双击运行 或 在命令行执行 start.bat
REM ============================================================

echo.
echo ============================================
echo   0110 客服回复幻觉检测 - Windows 启动器
echo ============================================
echo.

REM 检查 python
where python >nul 2>nul
if errorlevel 1 (
    echo [X] 未找到 python，请先安装 Python 3.6+
    echo     下载: https://www.python.org/downloads/
    pause
    exit /b 1
)

REM 转发给 run.py
python "%~dp0run.py" %*

echo.
pause
