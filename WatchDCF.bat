@echo off
setlocal
title WatchDCF
cd /d "%~dp0"

if not exist "webui.py" (
  echo Some files are missing next to this one.
  echo If you opened this from inside a ZIP file, close it, right-click the ZIP,
  echo choose "Extract All", and start this file from the extracted folder.
  goto :fail
)

call :findpython
if defined PY goto :havepython

echo WatchDCF needs Python 3.10 or newer, and it was not found on this computer.
echo Python is a free program from python.org.
echo.
where winget >nul 2>nul
if errorlevel 1 goto :manualpython
choice /c YN /m "Download and install Python 3.13 now"
if errorlevel 2 goto :manualpython
echo.
winget install --exact --id Python.Python.3.13 --source winget --scope user
call :findpython
if defined PY goto :havepython

:manualpython
echo.
echo Please install Python yourself:
echo   1. Go to https://www.python.org/downloads/ and download Python.
echo   2. Open the download. Tick "Add python.exe to PATH", then "Install Now".
echo   3. Start this file again.
goto :fail

:havepython
set "VPY=%~dp0.venv\Scripts\python.exe"
if exist "%VPY%" "%VPY%" -c "import numpy, sounddevice" >nul 2>nul && goto :run
echo First start: setting up. This takes about a minute and needs the internet.
"%PY%" -m venv --clear "%~dp0.venv"
if errorlevel 1 goto :setupfailed
"%VPY%" -m pip install --quiet --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto :setupfailed
echo Done.
echo.

:run
if not "%~1"=="" (
  "%VPY%" webui.py %*
  exit /b
)
choice /c YN /t 15 /d N /m "Also control it from your phone, on the same WiFi (No in 15 seconds)"
set "PHONE=--phone"
if errorlevel 2 set "PHONE="
echo.
echo Keep this window open while you use WatchDCF. Close it to quit.
echo.
"%VPY%" webui.py %PHONE%
if errorlevel 1 goto :fail
exit /b 0

:setupfailed
echo.
echo Setting up did not work. Check your internet connection and start this file again.
:fail
echo.
pause
exit /b 1

rem ---- sets PY to a Python 3.10+ (the Microsoft Store placeholder "python" fails the test)
:findpython
set "PY="
for %%C in ("py -3" "python") do if not defined PY call :try %%~C
for %%V in (314 313 312 311 310) do if not defined PY if exist "%LocalAppData%\Programs\Python\Python%%V\python.exe" set "PY=%LocalAppData%\Programs\Python\Python%%V\python.exe"
exit /b 0

:try
%* -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul
if errorlevel 1 exit /b 0
for /f "delims=" %%P in ('%* -c "import sys; print(sys.executable)"') do set "PY=%%P"
exit /b 0
