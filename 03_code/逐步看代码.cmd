@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
set "imu_python=%USERPROFILE%\miniconda3\envs\JJenv1\python.exe"
if not exist "%imu_python%" set "imu_python=python"
"%imu_python%" -B "%~dp0逐步看代码.py" --暂停
pause
