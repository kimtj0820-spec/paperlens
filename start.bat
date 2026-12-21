@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title PaperLens

if exist ".venv\Scripts\python.exe" goto check_deps

echo [PaperLens] First run: creating a Python environment in .venv ...
set "PYCMD="
py -3.13 -c "import sys" >nul 2>&1 && set "PYCMD=py -3.13"
if not defined PYCMD py -3.12 -c "import sys" >nul 2>&1 && set "PYCMD=py -3.12"
if not defined PYCMD py -3.11 -c "import sys" >nul 2>&1 && set "PYCMD=py -3.11"
if not defined PYCMD python -c "import sys; sys.exit(0 if (3,11) <= sys.version_info[:2] <= (3,13) else 1)" >nul 2>&1 && set "PYCMD=python"
if not defined PYCMD goto no_python

:make_venv
%PYCMD% -m venv .venv
if errorlevel 1 goto venv_failed

:check_deps
fc /b requirements.txt ".venv\installed-requirements.txt" >nul 2>&1
if not errorlevel 1 goto run
echo [PaperLens] Installing packages (first run or update). This takes 1-5 minutes ...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q --upgrade pip
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto pip_failed
copy /y requirements.txt ".venv\installed-requirements.txt" >nul

:run
rem Double-clicked (no options): offer to install Claude Code and log in if needed. Skipped when opened from a PDF.
if "%~1"=="" ".venv\Scripts\python.exe" -m paperlens.claude_setup
".venv\Scripts\python.exe" -m paperlens %*
if errorlevel 1 pause
goto :eof

:no_python
echo [PaperLens] Python 3.11 - 3.13 was not found.
echo PaperLens can download Python 3.13.17 from python.org and install it for this Windows user only
echo (about 30MB, no administrator rights needed).
set "ANS="
set /p "ANS=Install Python 3.13 now? [Y/n] "
if /i "%ANS%"=="n" goto no_python_manual
rem The download is checked against the SHA-256 published on python.org before it runs.
powershell -NoProfile -Command "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; $f=Join-Path $env:TEMP 'python-3.13.17-amd64.exe'; Write-Host 'Downloading Python 3.13.17 ...'; Invoke-WebRequest 'https://www.python.org/ftp/python/3.13.17/python-3.13.17-amd64.exe' -OutFile $f -UseBasicParsing; if ((Get-FileHash $f -Algorithm SHA256).Hash -ne '5da012101ba2e17113a9a1cd901e9ce1441086f2b7ecb5de06ec94163899a190') { Remove-Item $f; throw 'The downloaded file is damaged (checksum mismatch).' }; Write-Host 'Installing Python 3.13.17 ...'; $p=Start-Process $f -ArgumentList '/passive','InstallAllUsers=0','Include_launcher=1','InstallLauncherAllUsers=0','PrependPath=0','Include_test=0' -Wait -PassThru; Remove-Item $f -ErrorAction SilentlyContinue; exit $p.ExitCode"
if errorlevel 1 goto python_install_failed
set "PYCMD="%LOCALAPPDATA%\Programs\Python\Python313\python.exe""
if not exist %PYCMD% goto python_install_failed
echo [PaperLens] Python 3.13 installed. Creating the Python environment in .venv ...
goto make_venv

:python_install_failed
echo [PaperLens] Python could not be installed automatically.

:no_python_manual
echo Install Python 3.13 yourself from
echo   https://www.python.org/ftp/python/3.13.17/python-3.13.17-amd64.exe
echo (check "Add python.exe to PATH", then "Install Now") and run start.bat again.
pause
goto :eof

:venv_failed
echo [PaperLens] Could not create the Python environment (.venv).
pause
goto :eof

:pip_failed
echo [PaperLens] Package installation failed. Check your internet connection and run start.bat again.
echo If the error mentions "Long Path", move the PaperLens folder to a short path such as C:\PaperLens,
echo delete the .venv folder inside it, and run start.bat again.
pause
goto :eof
