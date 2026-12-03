"""Native, synchronous Windows ShellLink COM access without a console process.

Uses only the portable Python standard library / system COM. No PowerShell,
WScript executable, shell association, user-provided commands or external PID.
The API returns metadata for explicit ownership checks in windows_startup.py.
"""
from __future__ import annotations

import ctypes
from contextlib import contextmanager
from pathlib import Path
import os
import uuid

from project_store import ProjectError


class _GUID(ctypes.Structure):
    _fields_ = [('Data1', ctypes.c_uint32), ('Data2', ctypes.c_uint16),
                ('Data3', ctypes.c_uint16), ('Data4', ctypes.c_ubyte * 8)]

    @classmethod
    def parse(cls, value: str) -> '_GUID':
        return cls.from_buffer_copy(uuid.UUID(value).bytes_le)


CLSID_SHELL_LINK = _GUID.parse('00021401-0000-0000-C000-000000000046')
IID_SHELL_LINK_W = _GUID.parse('000214F9-0000-0000-C000-000000000046')
IID_PERSIST_FILE = _GUID.parse('0000010B-0000-0000-C000-000000000046')


def _check(hr: int) -> None:
    if hr < 0:
        # The caller deliberately receives no private file path, output from
        # an executable, or unrestricted COM diagnostic in an HTTP response.
        raise ProjectError('Windows ShellLink API failed; startup setting unchanged')


def _invoke(obj: ctypes.c_void_p, method: int, types: tuple, *args):
    """Dispatch a fixed, audited IUnknown/IShellLinkW/IPersistFile vtable slot."""
    vtable = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    function = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(vtable[method])
    result = function(obj, *args)
    _check(result)
    return result


@contextmanager
def _shell_link():
    if os.name != 'nt':
        raise ProjectError('Windows Startup is available only on Windows')
    ole = ctypes.windll.ole32
    ole.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    ole.CoInitializeEx.restype = ctypes.c_long
    # Requests are handled in separate Python HTTP threads; COM needs an
    # apartment in *each* thread. CoUninitialize exactly once per success.
    initialized = ole.CoInitializeEx(None, 2)   # COINIT_APARTMENTTHREADED
    _check(initialized)
    shell = ctypes.c_void_p()
    persist = ctypes.c_void_p()
    try:
        ole.CoCreateInstance.argtypes = [ctypes.POINTER(_GUID), ctypes.c_void_p,
                                          ctypes.c_uint32, ctypes.POINTER(_GUID),
                                          ctypes.POINTER(ctypes.c_void_p)]
        ole.CoCreateInstance.restype = ctypes.c_long
        _check(ole.CoCreateInstance(ctypes.byref(CLSID_SHELL_LINK), None, 1,
                                    ctypes.byref(IID_SHELL_LINK_W), ctypes.byref(shell)))
        _invoke(shell, 0, (ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)),
                ctypes.byref(IID_PERSIST_FILE), ctypes.byref(persist))
        yield shell, persist
    finally:
        if persist.value:
            _invoke(persist, 2, ())  # IUnknown::Release
        if shell.value:
            _invoke(shell, 2, ())
        ole.CoUninitialize()


def _get_string(shell, slot: int) -> str:
    text = ctypes.create_unicode_buffer(32768)
    if slot == 3:  # IShellLinkW::GetPath(path, cch, WIN32_FIND_DATA*, flags)
        _invoke(shell, slot, (ctypes.c_wchar_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32),
                text, len(text), None, 4)  # SLGP_RAWPATH: no network/path resolution
    else:  # GetDescription / GetWorkingDirectory / GetArguments
        _invoke(shell, slot, (ctypes.c_wchar_p, ctypes.c_int), text, len(text))
    return text.value


def read_shortcut(path: Path) -> dict:
    """Read only declared .lnk properties; the shortcut is never executed."""
    with _shell_link() as (shell, persist):
        _invoke(persist, 5, (ctypes.c_wchar_p, ctypes.c_uint32), str(path), 0)  # STGM_READ
        return {'target': _get_string(shell, 3),
                'args': _get_string(shell, 10),
                'workdir': _get_string(shell, 8),
                'description': _get_string(shell, 6)}


def create_shortcut(path: Path, *, target: str, args: str, workdir: str, description: str):
    """Write a *new temporary* .lnk. Ownership/atomic commit belong to caller."""
    with _shell_link() as (shell, persist):
        _invoke(shell, 20, (ctypes.c_wchar_p,), target)      # SetPath
        _invoke(shell, 11, (ctypes.c_wchar_p,), args)        # SetArguments
        _invoke(shell, 9, (ctypes.c_wchar_p,), workdir)     # SetWorkingDirectory
        _invoke(shell, 7, (ctypes.c_wchar_p,), description) # SetDescription
        _invoke(shell, 15, (ctypes.c_int,), 7)             # SetShowCmd(SW_SHOWMINNOACTIVE)
        _invoke(persist, 6, (ctypes.c_wchar_p, ctypes.c_int), str(path), 1)  # IPersistFile::Save
