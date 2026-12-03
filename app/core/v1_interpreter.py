"""Conservative Windows discovery for project-bound AHK v1 validation.

This module locates a candidate only. The mandatory #Requires/v1.1 /iLib
validation remains the authority. A missing or invalid interpreter fails closed.
"""
from __future__ import annotations
import os
from pathlib import Path
import shutil

from project_store import ProjectError
from core.ahk_binary_identity import checked_ahk_executable

class InterpreterUnavailable(ProjectError):
    pass


def resolve_v1_executable() -> Path:
    if os.name != 'nt':
        raise InterpreterUnavailable('AHK v1.1 validation is available only on Windows')
    # BAT-only interpreter pin: the exact executable accepted by phases 1/2
    # remains the validation target even if unrelated tests alter preferences.
    # This does NOT bypass binary identity verification and is never persisted.
    from core.ahk_batch_pins import bat_pinned_executable
    pinned = bat_pinned_executable('v1')
    if pinned:
        try:
            return checked_ahk_executable(pinned, 'v1')
        except ProjectError as exc:
            raise InterpreterUnavailable('Verified BAT v1.1 interpreter is no longer available') from exc
    from app_preferences import read_preferences
    saved=(read_preferences() or {}).get('ahk_v1_executable')
    if saved:
        try:return checked_ahk_executable(saved,'v1')
        except ProjectError as exc:
            raise InterpreterUnavailable('Configured AHK v1.1 executable is unavailable or invalid; review Settings') from exc
    candidates = []
    override = os.environ.get('AHKMAP_AHK_V1_EXE', '').strip()
    if override:
        candidate = Path(override)
        if not candidate.is_absolute() or not candidate.is_file():
            raise InterpreterUnavailable('AHKMAP_AHK_V1_EXE does not point to an existing executable')
        try:return checked_ahk_executable(candidate,'v1')
        except ProjectError as exc:raise InterpreterUnavailable('AHKMAP_AHK_V1_EXE must be a verified v1.1 executable') from exc
    for env_var in ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA'):
        base = os.environ.get(env_var)
        if not base:
            continue
        for relative in ('AutoHotkey/AutoHotkeyU64.exe',
                         'AutoHotkey/v1.1/AutoHotkeyU64.exe',
                         'AutoHotkey/v1.1/AutoHotkey.exe',
                         'AutoHotkey/AutoHotkey.exe',
                         'Programs/AutoHotkey/v1.1/AutoHotkeyU64.exe',
                         'Programs/AutoHotkey/AutoHotkeyU64.exe'):
            candidates.append(Path(base) / relative)
    for name in ('AutoHotkeyU64.exe', 'AutoHotkey.exe'):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    seen = set()
    for candidate in candidates:
        if candidate.is_file() and candidate.suffix.casefold() == '.exe':
            resolved = candidate.resolve()
            if str(resolved).casefold() not in seen:
                try:return checked_ahk_executable(resolved,'v1')
                except ProjectError:continue
            seen.add(str(resolved).casefold())
    raise InterpreterUnavailable('AutoHotkey v1.1 was not found. Install AHK v1.1 or configure AHKMAP_AHK_V1_EXE to the full v1.1 executable path.')
