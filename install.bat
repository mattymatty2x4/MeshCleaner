@echo off
setlocal enabledelayedexpansion
title Mesh Cleaner — Installer
color 0E

echo.
echo  =============================================
echo   MESH CLEANER — INSTALL
echo  =============================================
echo.

:: ── Check Python ──────────────────────────────────────────────────────────
echo  Checking for Python...
python --version >nul 2>&1
if errorlevel 1 (
    echo.
    echo  [!] Python was not found on your PATH.
    echo      Download and install Python 3.10+ from:
    echo      https://www.python.org/downloads/
    echo.
    echo      IMPORTANT: Check "Add Python to PATH" during install.
    echo.
    pause
    exit /b 1
)

for /f "tokens=2" %%v in ('python --version 2^>^&1') do set PY_VER=%%v
echo  Found Python %PY_VER%
echo.

:: ── Upgrade pip ───────────────────────────────────────────────────────────
echo  Upgrading pip...
python -m pip install --upgrade pip --quiet
echo.

:: ── Install dependencies ──────────────────────────────────────────────────
echo  Installing dependencies (this may take a few minutes)...
echo  open3d, pymeshfix, customtkinter, numpy
echo.
python -m pip install -r "%~dp0requirements.txt"

if errorlevel 1 (
    echo.
    echo  [!] Installation failed. Check the error above.
    echo      Try running this script as Administrator.
    echo.
    pause
    exit /b 1
)

echo.
echo  [OK] Libraries installed.
echo.

:: ── Desktop shortcut ──────────────────────────────────────────────────────
echo  Creating desktop shortcut...

set SCRIPT_DIR=%~dp0
:: Remove trailing backslash
if "%SCRIPT_DIR:~-1%"=="\" set "SCRIPT_DIR=%SCRIPT_DIR:~0,-1%"

set PY_EXE=
for /f "tokens=*" %%p in ('where pythonw.exe 2^>nul') do (
    if not defined PY_EXE set "PY_EXE=%%p"
)

:: Fall back to python.exe if pythonw.exe not found
if not defined PY_EXE (
    for /f "tokens=*" %%p in ('where python.exe 2^>nul') do (
        if not defined PY_EXE set "PY_EXE=%%p"
    )
)

set SHORTCUT=%USERPROFILE%\Desktop\Mesh Cleaner.lnk

:: Write VBScript to a temp file and run it
set VBS=%TEMP%\make_shortcut.vbs
(
echo Set oWS = WScript.CreateObject^("WScript.Shell"^)
echo sLinkFile = "%SHORTCUT%"
echo Set oLink = oWS.CreateShortcut^(sLinkFile^)
echo oLink.TargetPath = "%PY_EXE%"
echo oLink.Arguments = """%SCRIPT_DIR%\mesh_cleaner.py"""
echo oLink.WorkingDirectory = "%SCRIPT_DIR%"
echo oLink.Description = "Mesh Cleaner — Scan repair tool"
echo oLink.IconLocation = "%PY_EXE%"
echo oLink.Save
) > "%VBS%"

cscript //nologo "%VBS%"
del "%VBS%" >nul 2>&1

if exist "%SHORTCUT%" (
    echo  [OK] Desktop shortcut created: "Mesh Cleaner"
) else (
    echo  [!] Could not create desktop shortcut.
    echo      You can launch the app by double-clicking mesh_cleaner.py
    echo      or running:  pythonw "%SCRIPT_DIR%\mesh_cleaner.py"
)

echo.
echo  =============================================
echo   INSTALL COMPLETE
echo  =============================================
echo.
echo  Double-click "Mesh Cleaner" on your desktop to launch.
echo.
pause
