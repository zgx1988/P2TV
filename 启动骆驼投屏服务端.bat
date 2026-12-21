@echo off
chcp 65001 >nul
title 骆驼投屏 - 电脑服务器端
cd /d "%~dp0"
python "pc_server\server_app.py"
if errorlevel 1 (
    echo.
    echo 启动失败，请确认已安装 Python 3.10+ 及依赖: pip install -r pc_server\requirements.txt
    pause
)
