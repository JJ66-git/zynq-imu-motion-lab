@echo off
chcp 65001 >nul
setlocal
set "PYTHONUTF8=1"
set "imu_py=%USERPROFILE%\miniconda3\envs\JJenv1\python.exe"
if not exist "%imu_py%" set "imu_py=python"
"%imu_py%" -B "%~dp0启明星单板实采\数字空写\个人参照\识别窗口.py" %*
if errorlevel 1 pause
