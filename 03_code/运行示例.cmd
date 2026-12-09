@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
set "imu_python=%USERPROFILE%\miniconda3\envs\JJenv1\python.exe"
if not exist "%imu_python%" set "imu_python=python"
"%imu_python%" -B "%~dp0复现实验.py" %*
if errorlevel 1 goto failed
echo.
echo 已完成。按任意键关闭窗口。
pause >nul
exit /b 0
:failed
echo.
echo 请保留上面的错误信息，按《代码解释教程》第一页检查 Python 环境和目录。
pause
exit /b 1
