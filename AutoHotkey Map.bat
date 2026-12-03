@echo off
setlocal
set "MAP_ROOT=%~dp0"
set "MAP_PYTHON=%MAP_ROOT%runtime\python\pythonw.exe"
set "MAP_ENTRY=%MAP_ROOT%app\bootstrap\launch.pyw"
if not exist "%MAP_PYTHON%" (
    echo AutoHotkey Map: embedded Python is missing.
    echo This portable package requires runtime\python\pythonw.exe.
    echo See README.md. No online installation is attempted.
    pause
    exit /b 2
)
if not exist "%MAP_ENTRY%" (
    echo AutoHotkey Map: app bootstrap not found.
    pause
    exit /b 2
)
start "" /D "%MAP_ROOT%" "%MAP_PYTHON%" "%MAP_ENTRY%"
if errorlevel 1 (
    echo AutoHotkey Map: unable to start the Python bootstrap.
    pause
    exit /b 1
)
exit /b 0
