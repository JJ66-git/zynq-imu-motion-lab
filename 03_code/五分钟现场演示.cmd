@echo off
chcp 65001 >nul
setlocal
set "imu_python=%~dp0.venv\Scripts\python.exe"
if not exist "%imu_python%" set "imu_python=%USERPROFILE%\miniconda3\envs\JJenv1\python.exe"
if exist "%imu_python%" goto run
where python >nul 2>nul
if errorlevel 1 goto offline
set "imu_python=python"
:run
"%imu_python%" -B "%~dp0启明星单板实采\实验入口.py" --stage
if not errorlevel 1 exit /b 0
:offline
start "" "%~dp0可视化\手势实验台\五分钟现场投影.html"
