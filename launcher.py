# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""No console window; dependency and error messages remain readable."""
import importlib.util
from pathlib import Path
import sys
import traceback
from app_paths import log_path

BASE = Path(__file__).resolve().parent
sys.path.insert(0,str(BASE))


def error(text):
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("WSP Analyzer 95",text,parent=root)
        root.destroy()
    except Exception:
        if sys.stderr:
            print(text,file=sys.stderr)


if __name__=="__main__":
    missing = [] if getattr(sys,"frozen",False) else [module for module in ("tkinter","numpy","PIL","scipy","matplotlib")
               if importlib.util.find_spec(module) is None]
    if missing:
        error("起動に必要なライブラリがありません: "+", ".join(missing)+
              "\n\n同じフォルダの Setup.cmd を実行してください。\nPython 3.11以降（Tcl/Tkを含む）が必要です。")
        sys.exit(1)
    try:
        from app import main
        main()
    except Exception:
        log = log_path("startup_error.log")
        try:
            log.write_text(traceback.format_exc(),encoding="utf-8")
        except OSError:
            pass
        error("アプリを起動できませんでした。\n\n"+traceback.format_exc()+"\n\nログ: "+str(log))
        sys.exit(1)
