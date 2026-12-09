@echo off
chcp 65001 >nul
setlocal
set "app=%~dp0启明星单板实采\采集台"
set "imu_python=%USERPROFILE%\miniconda3\envs\JJenv1\python.exe"
if not exist "%imu_python%" set "imu_python=python"
"%imu_python%" -B -c "import sys;sys.path.insert(0,sys.argv[1]);import paramiko" "%app%\.runtime" >nul 2>nul
if errorlevel 1 (
  echo 正在准备项目专用的 SSH 连接库，首次打开需要联网。
  "%imu_python%" -m pip install --disable-pip-version-check --only-binary=:all: --target "%app%\.runtime" "paramiko>=3.5,<6"
  if errorlevel 1 goto failed
)
"%imu_python%" -B "%app%\server.py" --port 8771 %*
if errorlevel 1 goto failed
exit /b 0
:failed
echo 启动遇到问题，请查看上面的错误信息。
pause
exit /b 1
