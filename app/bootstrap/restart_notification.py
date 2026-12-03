"""Short-lived native Windows tray balloon from the independent restart client.

The old AHK process may already have exited; no notification is delegated to it.
Failure to notify never changes the outcome of the already completed request.
"""
from __future__ import annotations
import ctypes
from ctypes import wintypes as w
import os
import time


def tray_notification(title: str, message: str, *, error: bool) -> bool:
    if os.name != 'nt':
        return False
    class NotifyIconData(ctypes.Structure):
        _fields_ = [('cbSize', w.DWORD), ('hWnd', w.HWND), ('uID', w.UINT),
                    ('uFlags', w.UINT), ('uCallbackMessage', w.UINT), ('hIcon', w.HICON),
                    ('szTip', w.WCHAR * 128), ('dwState', w.DWORD), ('dwStateMask', w.DWORD),
                    ('szInfo', w.WCHAR * 256), ('uTimeout', w.UINT),
                    ('szInfoTitle', w.WCHAR * 64), ('dwInfoFlags', w.DWORD),
                    ('guidItem', ctypes.c_ubyte * 16), ('hBalloonIcon', w.HICON)]
    user = ctypes.WinDLL('user32', use_last_error=True)
    shell = ctypes.WinDLL('shell32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    # Set an explicit product identity before the client presents UI. Windows
    # can still choose the executable's publisher name for a portable Win32
    # balloon without a registered shortcut; never modify registry/shortcuts
    # just to customize a transient notification.
    try:
        identity=shell.SetCurrentProcessExplicitAppUserModelID
        identity.argtypes=[w.LPCWSTR];identity.restype=ctypes.c_long
        identity('AutoHotkeyMap.Portable')
    except (AttributeError,OSError):
        pass
    kernel.GetModuleHandleW.argtypes = [w.LPCWSTR]
    kernel.GetModuleHandleW.restype = w.HMODULE
    user.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]
    user.CreateWindowExW.restype = w.HWND
    user.LoadIconW.argtypes = [w.HINSTANCE, ctypes.c_void_p]
    user.LoadIconW.restype = w.HICON
    user.DestroyWindow.argtypes = [w.HWND]
    user.PeekMessageW.argtypes = [ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT, w.UINT]
    user.TranslateMessage.argtypes = [ctypes.POINTER(w.MSG)]
    user.DispatchMessageW.argtypes = [ctypes.POINTER(w.MSG)]
    user.DispatchMessageW.restype = ctypes.c_ssize_t
    shell.Shell_NotifyIconW.argtypes = [w.DWORD, ctypes.POINTER(NotifyIconData)]
    shell.Shell_NotifyIconW.restype = w.BOOL
    hwnd = user.CreateWindowExW(0, 'STATIC', title, 0, 0, 0, 0, 0,
                               None, None, kernel.GetModuleHandleW(None), None)
    if not hwnd:
        return False
    data = NotifyIconData()
    data.cbSize = ctypes.sizeof(data)
    data.hWnd, data.uID = hwnd, 1
    data.uFlags = 0x2 | 0x4  # NIF_ICON | NIF_TIP
    data.hIcon = user.LoadIconW(None, ctypes.c_void_p(32513 if error else 32512))
    data.szTip = title[:127]
    added = False
    try:
        added = bool(shell.Shell_NotifyIconW(0, ctypes.byref(data)))  # NIM_ADD
        if not added:
            return False
        data.uFlags = 0x10  # NIF_INFO
        data.szInfoTitle = title[:63]
        # UTF-16 surrogate pairs count as two WCHARs on Windows.
        data.szInfo = message.encode('utf-16-le', errors='replace')[:508].decode('utf-16-le', errors='ignore')
        data.dwInfoFlags = 3 if error else 1  # NIIF_ERROR / NIIF_INFO
        data.uTimeout = 10000
        if not shell.Shell_NotifyIconW(1, ctypes.byref(data)):  # NIM_MODIFY
            return False
        until = time.monotonic() + 10
        msg = w.MSG()
        while time.monotonic() < until:
            while user.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                user.TranslateMessage(ctypes.byref(msg))
                user.DispatchMessageW(ctypes.byref(msg))
            time.sleep(0.05)
        return True
    finally:
        if added:
            shell.Shell_NotifyIconW(2, ctypes.byref(data))  # NIM_DELETE
        user.DestroyWindow(hwnd)
