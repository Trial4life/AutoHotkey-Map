"""Synchronous Win32 Explorer-style file chooser, owned by the active window.

Unlike launching a hidden PowerShell process, the native common dialog has a
real foreground owner and does not depend on an external shell process or
its profile/startup. Called ONLY from an explicit authenticated user action,
outside the project transaction lock; never executes the selected program.
"""
from __future__ import annotations
import ctypes
import os
from ctypes import wintypes
from project_store import ProjectError

# Classic common-dialog flags (Explorer UI, no working-directory mutation).
OFN_PATHMUSTEXIST = 0x00000800
OFN_FILEMUSTEXIST = 0x00001000
OFN_EXPLORER = 0x00080000
OFN_NOCHANGEDIR = 0x00000008
OFN_DONTADDTORECENT = 0x02000000


class OPENFILENAMEW(ctypes.Structure):
    _fields_ = [
        ('lStructSize', wintypes.DWORD),
        ('hwndOwner', wintypes.HWND),
        ('hInstance', wintypes.HINSTANCE),
        ('lpstrFilter', wintypes.LPCWSTR),
        ('lpstrCustomFilter', wintypes.LPWSTR),
        ('nMaxCustFilter', wintypes.DWORD),
        ('nFilterIndex', wintypes.DWORD),
        ('lpstrFile', wintypes.LPWSTR),
        ('nMaxFile', wintypes.DWORD),
        ('lpstrFileTitle', wintypes.LPWSTR),
        ('nMaxFileTitle', wintypes.DWORD),
        ('lpstrInitialDir', wintypes.LPCWSTR),
        ('lpstrTitle', wintypes.LPCWSTR),
        ('Flags', wintypes.DWORD),
        ('nFileOffset', wintypes.WORD),
        ('nFileExtension', wintypes.WORD),
        ('lpstrDefExt', wintypes.LPCWSTR),
        ('lCustData', wintypes.LPARAM),
        ('lpfnHook', ctypes.c_void_p),
        ('lpTemplateName', wintypes.LPCWSTR),
        ('pvReserved', ctypes.c_void_p),
        ('dwReserved', wintypes.DWORD),
        ('FlagsEx', wintypes.DWORD),
    ]


def choose_executable(title: str) -> str | None:
    return choose_file(title, programs_only=True)


def choose_file(title: str, *, programs_only: bool) -> str | None:
    if os.name != 'nt':
        raise ProjectError('Windows file picker is available only on Windows')
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    comdlg32 = ctypes.WinDLL('comdlg32', use_last_error=True)
    ole32 = ctypes.WinDLL('ole32', use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    comdlg32.GetOpenFileNameW.argtypes = [ctypes.POINTER(OPENFILENAMEW)]
    comdlg32.GetOpenFileNameW.restype = wintypes.BOOL
    comdlg32.CommDlgExtendedError.restype = wintypes.DWORD
    ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    ole32.CoInitializeEx.restype = ctypes.c_long
    ole32.CoUninitialize.argtypes = []
    ole32.CoUninitialize.restype = None

    # Attach to the foreground top-level browser window, making the picker
    # visibly modal instead of appearing behind it. A null owner is a fallback
    # when Windows reports no foreground window.
    foreground = user32.GetForegroundWindow()
    owner = user32.GetAncestor(foreground, 2) if foreground else None  # GA_ROOT
    file_buffer = ctypes.create_unicode_buffer(32768)
    ofn = OPENFILENAMEW()
    ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
    ofn.hwndOwner = owner or foreground
    ofn.lpstrFilter = 'Windows programs (*.exe)\0*.exe\0\0' if programs_only else '*.*\0*.*\0\0'
    ofn.lpstrFile = ctypes.cast(file_buffer, wintypes.LPWSTR)
    ofn.nMaxFile = len(file_buffer)
    ofn.lpstrTitle = title
    ofn.nFilterIndex = 1
    ofn.Flags = (OFN_EXPLORER | OFN_FILEMUSTEXIST | OFN_PATHMUSTEXIST |
                 OFN_NOCHANGEDIR | OFN_DONTADDTORECENT)
    # Each ThreadingHTTPServer worker is independent; initialize COM for
    # the common dialog's shell integration without touching any AHK process.
    hr = ole32.CoInitializeEx(None, 2)  # COINIT_APARTMENTTHREADED
    if hr not in (0, 1):  # RPC_E_CHANGED_MODE is not a successful STA init
        raise ProjectError('Windows file picker could not initialize')
    try:
        if comdlg32.GetOpenFileNameW(ctypes.byref(ofn)):
            return file_buffer.value
        error = comdlg32.CommDlgExtendedError()
        if error:
            raise ProjectError(f'Windows file picker failed (0x{error:04X})')
        return None  # User cancelled: unchanged settings.
    finally:
        ole32.CoUninitialize()
