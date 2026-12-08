@echo off
setlocal
"%~dp0.venv\Scripts\python.exe" -m pip install -r "%~dp0requirements-build.txt"
if errorlevel 1 exit /b 1
"%~dp0.venv\Scripts\python.exe" "%~dp0tools\build_steering_package.py" %*
exit /b %errorlevel%
