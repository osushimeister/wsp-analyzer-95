@rem SPDX-License-Identifier: GPL-3.0-only
@rem Copyright (C) 2026 osushimeister
@echo off
setlocal
python -m pip install -r "%~dp0requirements.txt"
if errorlevel 1 (
    echo Installation failed. Check your Python and network settings.
) else (
    echo Setup complete. Double-click Start.cmd to launch.
)
pause
