# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""Stable resource and per-user storage paths for source and frozen builds."""
from pathlib import Path
import os
import shutil
import sys

APP_ID = "WSPAnalyzer95"


def resource_dir():
    return Path(getattr(sys,"_MEIPASS",Path(__file__).resolve().parent))


def user_data_dir():
    override = os.environ.get("WSP95_DATA_DIR")
    if override:
        folder = Path(override)
    elif os.name=="nt":
        folder = Path(os.environ.get("LOCALAPPDATA",Path.home()/"AppData"/"Local"))/APP_ID
    else:
        folder = Path(os.environ.get("XDG_DATA_HOME",Path.home()/".local"/"share"))/APP_ID
    folder.mkdir(parents=True,exist_ok=True)
    return folder


def log_path(name):
    return user_data_dir()/name


def demo_project():
    bundled = resource_dir()/"demo"
    if not getattr(sys,"frozen",False):
        return bundled/"demo.wsp95.json"
    # One-file executables extract into a temporary folder on every launch.
    # Never save a project that depends on those transient image paths.
    target = user_data_dir()/"demo"
    target.mkdir(exist_ok=True)
    for source in bundled.iterdir():
        if source.is_file() and source.suffix.lower() in {".png",".json",".txt"}:
            dest = target/source.name
            if not dest.exists():
                try:
                    # Exclusive creation preserves any existing user file.
                    with source.open("rb") as src,dest.open("xb") as out:
                        shutil.copyfileobj(src,out)
                except FileExistsError:
                    pass
    return target/"demo.wsp95.json"
