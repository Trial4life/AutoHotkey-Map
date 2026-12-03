"""Native, dependency-free Windows folder chooser (IFileOpenDialog / FOS_PICKFOLDERS).

Called ONLY after an authenticated, same-origin click on the legacy import
modal. A picker returns a display path; it never copies or opens its contents.
The pre-existing projects/import-legacy endpoint owns all copy validation.
No PowerShell, CMD, external helper, or browser-granted filesystem access.
"""
from __future__ import annotations
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import uuid
from project_store import ProjectError

FOS_PICKFOLDERS = 0x00000020
FOS_FORCEFILESYSTEM = 0x00000040
FOS_PATHMUSTEXIST = 0x00000800
SIGDN_FILESYSPATH = 0x80058000
HRESULT_CANCELLED = 0x800704C7


class GUID(ctypes.Structure):
    _fields_ = [('Data1', wintypes.DWORD), ('Data2', wintypes.WORD),
                ('Data3', wintypes.WORD), ('Data4', ctypes.c_ubyte * 8)]

    @classmethod
    def parse(cls, value: str):
        return cls.from_buffer_copy(uuid.UUID(value).bytes_le)


def _hr(result: int, label: str):
    if result < 0:
        raise ProjectError(f'Windows folder chooser failed in {label} (0x{result & 0xffffffff:08X})')


def _call(obj, index, *signature):
    # The argument layout is the documented COM vtable, *not* a guessed
    # Python object pointer or a shell command. Windows only.
    table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    func = ctypes.WINFUNCTYPE(*signature)(table[index])
    return func


def choose_folder(title: str = 'Select the AHK source folder') -> str | None:
    if os.name != 'nt':
        raise ProjectError('Windows folder chooser is available only on Windows')
    ole32 = ctypes.WinDLL('ole32', use_last_error=True)
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    ole32.CoInitializeEx.restype = ctypes.c_long
    ole32.CoUninitialize.argtypes = []
    ole32.CoCreateInstance.argtypes = [ctypes.POINTER(GUID), ctypes.c_void_p,
                                      wintypes.DWORD, ctypes.POINTER(GUID),
                                      ctypes.POINTER(ctypes.c_void_p)]
    ole32.CoCreateInstance.restype = ctypes.c_long
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    ole32.CoTaskMemFree.restype = None
    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND

    hr = ole32.CoInitializeEx(None, 2)  # STA: IFileOpenDialog depends on it.
    if hr not in (0, 1):
        raise ProjectError('Windows folder chooser could not initialize COM')
    dialog = ctypes.c_void_p()
    item = ctypes.c_void_p()
    path_mem = ctypes.c_void_p()
    try:
        clsid = GUID.parse('DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7')
        iid = GUID.parse('D57C7288-D4AD-4768-BE02-9D969532D960')
        _hr(ole32.CoCreateInstance(ctypes.byref(clsid), None, 1,
                                    ctypes.byref(iid), ctypes.byref(dialog)), 'create')
        options = wintypes.DWORD()
        _hr(_call(dialog, 10, ctypes.c_long, ctypes.c_void_p,
                  ctypes.POINTER(wintypes.DWORD))(dialog, ctypes.byref(options)), 'get options')
        _hr(_call(dialog, 9, ctypes.c_long, ctypes.c_void_p,
                  wintypes.DWORD)(dialog, options.value |
                  FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM | FOS_PATHMUSTEXIST), 'set options')
        _hr(_call(dialog, 17, ctypes.c_long, ctypes.c_void_p,
                  wintypes.LPCWSTR)(dialog, title), 'set title')
        foreground = user32.GetForegroundWindow()
        owner = user32.GetAncestor(foreground, 2) if foreground else None
        result = _call(dialog, 3, ctypes.c_long, ctypes.c_void_p,
                       wintypes.HWND)(dialog, owner or foreground)
        if (result & 0xffffffff) == HRESULT_CANCELLED:
            return None
        _hr(result, 'show')
        _hr(_call(dialog, 20, ctypes.c_long, ctypes.c_void_p,
                  ctypes.POINTER(ctypes.c_void_p))(dialog, ctypes.byref(item)), 'get result')
        _hr(_call(item, 5, ctypes.c_long, ctypes.c_void_p, wintypes.DWORD,
                  ctypes.POINTER(ctypes.c_void_p))(item, SIGDN_FILESYSPATH,
                    ctypes.byref(path_mem)), 'get folder path')
        folder = ctypes.wstring_at(path_mem)
        if not folder or not Path(folder).is_absolute() or not Path(folder).is_dir():
            raise ProjectError('The selected folder is unavailable')
        return folder
    finally:
        if path_mem.value:
            ole32.CoTaskMemFree(path_mem)
        if item.value:
            _call(item, 2, wintypes.ULONG, ctypes.c_void_p)(item)
        if dialog.value:
            _call(dialog, 2, wintypes.ULONG, ctypes.c_void_p)(dialog)
        ole32.CoUninitialize()
