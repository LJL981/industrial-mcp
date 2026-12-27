@echo off
setlocal EnableExtensions DisableDelayedExpansion
rem Pass --client workbuddy --profile full, or --from "D:\MCP\GT-old".
rem To select a specific interpreter set GT_PYTHON to its absolute path first.
set "GT_EXE="
set "GT_LAUNCHER="
set "GT_PROBE=import sys,sysconfig;sys.exit(0 if sys.implementation.name=='cpython' and sys.version_info[:2]==(3,12) and sysconfig.get_platform()=='win-amd64' else 1)"
if not defined GT_PYTHON goto discover
call :probe "%GT_PYTHON%"
goto run

:discover
call :probe "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
call :probe "%LOCALAPPDATA%\Python\pythoncore-3.12-64\python.exe"
call :probe "%ProgramFiles%\Python312\python.exe"
call :probe "%SystemDrive%\Python312\python.exe"
call :probe "%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if defined GT_EXE goto run
for %%P in (python.exe) do if not "%%~$PATH:P"=="" call :probe "%%~$PATH:P"
if defined GT_EXE goto run
for %%P in (py.exe) do if not "%%~$PATH:P"=="" set "GT_LAUNCHER=%%~$PATH:P"
if not defined GT_LAUNCHER goto run
if /i not "%GT_LAUNCHER:\WindowsApps\=%"=="%GT_LAUNCHER%" goto run
rem Do not invoke py -3.12 when the launcher would install missing versions.
for /f "tokens=1,*" %%A in ('"%GT_LAUNCHER%" -0p 2^>nul') do if "%%A"=="-V:3.12" call :listed "%%B"

:run
if not defined GT_EXE (
    echo CPython 3.12 x64 with venv and pip is required. Set GT_PYTHON to the full path to python.exe.
    exit /b 1
)
echo Using "%GT_EXE%"
"%GT_EXE%" -I -B -X utf8 "%~dp0bootstrap.py" %*
exit /b %errorlevel%

:listed
for /f "tokens=* delims=* " %%C in ("%~1") do call :probe "%%C"
exit /b

:probe
if defined GT_EXE exit /b
if not exist "%~1" exit /b
set "GT_CANDIDATE=%~1"
if /i not "%GT_CANDIDATE:\WindowsApps\=%"=="%GT_CANDIDATE%" exit /b
"%GT_CANDIDATE%" -I -B -c "%GT_PROBE%" >nul 2>&1
if not errorlevel 1 set "GT_EXE=%GT_CANDIDATE%"
exit /b
