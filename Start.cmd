@rem SPDX-License-Identifier: GPL-3.0-only
@rem Copyright (C) 2026 osushimeister
@echo off
setlocal
where pythonw >nul 2>nul
if not errorlevel 1 (
    start "" pythonw "%~dp0launcher.py" %*
    exit /b
)
where pyw >nul 2>nul
if not errorlevel 1 (
    start "" pyw -3 "%~dp0launcher.py" %*
    exit /b
)
echo Python 3.11 or later with Tcl/Tk is required.
echo Install Python and then run Setup.cmd.
pause
