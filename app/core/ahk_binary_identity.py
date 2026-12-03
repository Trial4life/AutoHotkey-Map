"""Verify Windows AHK interpreter executable *metadata* without launching it.

A v1 and v2 portable runtime can coexist; only the requested family may be
selected, and .ahk file associations or filename guesses are never authoritative.
"""
from __future__ import annotations
import ctypes
import os
from ctypes import wintypes
from pathlib import Path
from project_store import ProjectError


def checked_ahk_executable(path: str | Path, family: str) -> Path:
    if family not in ('v1', 'v2') or os.name != 'nt':
        raise ProjectError('AutoHotkey executable validation requires Windows')
    if not isinstance(path, (str, Path)):
        raise ProjectError('Invalid AutoHotkey executable path')
    raw = str(path)
    candidate = Path(raw)
    if (not raw or len(raw)>1024 or raw.startswith('\\\\') or
            not candidate.is_absolute() or candidate.suffix.casefold() != '.exe' or
            any(part in ('.','..') for part in candidate.parts)):
        raise ProjectError('Choose a local absolute AutoHotkey .exe path')
    for component in (candidate,*candidate.parents):
        if component.is_symlink() or getattr(component,'is_junction',lambda:False)():
            raise ProjectError('AutoHotkey executable cannot use a symlink or junction')
    if not candidate.is_file():
        raise ProjectError('AutoHotkey executable was not found')
    actual_major, actual_minor = executable_major_minor_version(candidate)
    expected = 1 if family == 'v1' else 2
    if actual_major != expected or (family=='v1' and actual_minor!=1):
        raise ProjectError(f'Selected executable is not verified AutoHotkey {"v1.1" if family == "v1" else "v2"}')
    return candidate.resolve()


def executable_major_minor_version(path: Path) -> tuple[int,int]:
    """Read VERSIONINFO VS_FIXEDFILEINFO, not AHK script or shell execution."""
    class Fixed(ctypes.Structure):
        _fields_=[(name,wintypes.DWORD) for name in (
            'signature','structure_version','file_version_ms','file_version_ls',
            'product_version_ms','product_version_ls','flags_mask','flags',
            'os','file_type','subtype','date_ms','date_ls')]
    dll=ctypes.WinDLL('version', use_last_error=True)
    dll.GetFileVersionInfoSizeW.argtypes=[wintypes.LPCWSTR,ctypes.POINTER(wintypes.DWORD)]
    dll.GetFileVersionInfoSizeW.restype=wintypes.DWORD
    dll.GetFileVersionInfoW.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,ctypes.c_void_p]
    dll.GetFileVersionInfoW.restype=wintypes.BOOL
    dll.VerQueryValueW.argtypes=[ctypes.c_void_p,wintypes.LPCWSTR,ctypes.POINTER(ctypes.c_void_p),ctypes.POINTER(wintypes.UINT)]
    dll.VerQueryValueW.restype=wintypes.BOOL
    unused=wintypes.DWORD()
    size=dll.GetFileVersionInfoSizeW(str(path),ctypes.byref(unused))
    if not size:
        raise ProjectError('Cannot verify AutoHotkey executable: version metadata missing')
    buf=ctypes.create_string_buffer(size)
    ptr=ctypes.c_void_p(); length=wintypes.UINT()
    if (not dll.GetFileVersionInfoW(str(path),0,size,buf) or
        not dll.VerQueryValueW(buf,'\\',ctypes.byref(ptr),ctypes.byref(length)) or
        length.value<ctypes.sizeof(Fixed)):
        raise ProjectError('Cannot verify AutoHotkey executable: invalid version resource')
    record=ctypes.cast(ptr,ctypes.POINTER(Fixed)).contents
    if record.signature!=0xFEEF04BD:
        raise ProjectError('Cannot verify AutoHotkey executable: invalid signature')
    return (record.file_version_ms >> 16, record.file_version_ms & 0xFFFF)
