@echo off
setlocal
if not exist "%~dp0.venv\Scripts\python.exe" (
  python -m venv "%~dp0.venv"
  if errorlevel 1 exit /b 1
)
"%~dp0.venv\Scripts\python.exe" -m pip install -r "%~dp0requirements-build.txt" -r "%~dp0requirements.txt" "setuptools>=68"
if errorlevel 1 exit /b 1
"%~dp0.venv\Scripts\python.exe" -m pip install --no-build-isolation --no-deps -e "%~dp0."
if errorlevel 1 exit /b 1
"%~dp0.venv\Scripts\python.exe" "%~dp0tools\build_steering_package.py" %*
exit /b %errorlevel%
