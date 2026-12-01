# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""Color the native Windows frame without replacing any window-manager behavior."""
import sys
from tkinter import TclError


def apply_classic_frame(window):
    def apply(event=None):
        if event is not None and event.widget is not window:
            return
        if sys.platform!="win32":
            return
        try:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.WinDLL("user32",use_last_error=True)
            ancestor = user32.GetAncestor
            ancestor.argtypes = [wintypes.HWND,wintypes.UINT]
            ancestor.restype = wintypes.HWND
            handle = ancestor(window.winfo_id(),2)
            if not handle:
                return
            dwm = ctypes.WinDLL("dwmapi",use_last_error=True)
            setter = dwm.DwmSetWindowAttribute
            setter.argtypes = [wintypes.HWND,wintypes.DWORD,ctypes.c_void_p,wintypes.DWORD]
            setter.restype = ctypes.c_long
            # COLORREF stores RGB as 0x00BBGGRR. Unsupported attributes on
            # older Windows simply leave that part of the native frame intact.
            for attribute,value in ((20,0),(33,1),(34,0x00808080),(35,0x00800000),(36,0x00ffffff)):
                setting = wintypes.DWORD(value)
                setter(handle,attribute,ctypes.byref(setting),ctypes.sizeof(setting))
        except (OSError,AttributeError,RuntimeError,TclError):
            pass
    window.bind("<Map>",apply,add=True)
    apply()
