@echo off
setlocal
if "%~1"=="" exit /b 2
set "_MkmkMSWSDKvers=10.0.19041.0"
call D:\catia\win_b64\code\command\tck_init.bat
call tck_profile V5_6R2022_B32
if errorlevel 1 exit /b 1
cd /d "%~1"
call mkmk -a -p D:\catia -u -nodoc -showcmd -creatertv
exit /b %errorlevel%
