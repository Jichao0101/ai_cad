@echo off
setlocal
if "%~1"=="" exit /b 2
set "_MkmkMSWSDKvers=10.0.19041.0"
call D:\catia\win_b64\code\command\tck_init.bat
call tck_profile V5_6R2022_B32
if errorlevel 1 exit /b 1
cd /d "%~1"
call mkmk -a -p D:\catia -u -nodoc -showcmd -creatertv > mkmk.log 2>&1
set "_AICAD_BUILD_RESULT=%errorlevel%"
type mkmk.log
if not "%_AICAD_BUILD_RESULT%"=="0" exit /b %_AICAD_BUILD_RESULT%
findstr /C:"# make-ERROR:" /C:"# syst-ERROR:" /C:"error C" /C:"error LNK" mkmk.log >nul
if not errorlevel 1 exit /b 1
if not exist "win_b64\code\bin\AiCadClient.dll" exit /b 3
if not exist "win_b64\code\bin\AiCadNativeRead.dll" exit /b 3
if not exist "win_b64\code\bin\AiCadNativeCommands.dll" exit /b 3
if not exist "win_b64\code\bin\AiCadSketchInspect.exe" exit /b 3
exit /b 0
