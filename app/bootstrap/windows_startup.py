"""06.A3: single per-installation Windows Startup *shortcut*.

The link runs the portable, headless Map bootstrap, NEVER Main.ahk or a
file-association interpreter. A trusted CLI mode reads exactly one selected
project ID from ignored settings, checks and launches it through the existing
ManagedProjects Popen path, and keeps its shell alive to retain ownership.

This module never starts scripts: it only configures a shortcut. A foreign
shortcut is not overwritten, and a non-owned shortcut is never removed.
"""
from __future__ import annotations

import ctypes
import hashlib
import os
from pathlib import Path
import secrets

from app_preferences import read_preferences, _defaults, _verify, SETTINGS, _safe_location
from windows_shortcut_com import read_shortcut, create_shortcut
from project_store import ProjectError, _id, _read_registry, _project, atomic_json

ROOT = Path(__file__).resolve().parents[2]
INSTALL_ID = hashlib.sha256(os.path.normcase(str(ROOT.resolve())).encode('utf-8')).hexdigest()[:20]
LINK_NAME = 'AutoHotkey Map.lnk'
DESCRIPTION = f'AutoHotkey Map managed Windows startup {INSTALL_ID}'


def _is_windows() -> bool:
    return os.name == 'nt'

def startup_folder() -> Path:
    if not _is_windows():
        raise ProjectError('Windows startup configuration requires Windows')
    # Windows Known Folder API, *not* a browser-supplied or %APPDATA% path.
    buffer = ctypes.create_unicode_buffer(32768)
    result = ctypes.windll.shell32.SHGetFolderPathW(None, 0x0007, None, 0, buffer)  # CSIDL_STARTUP
    if result or not buffer.value:
        raise ProjectError('Could not find the current user Windows Startup folder')
    folder = Path(buffer.value)
    if folder.is_symlink() or getattr(folder, 'is_junction', lambda: False)():
        raise ProjectError('Unsafe Windows Startup directory')
    if not folder.is_dir():
        raise ProjectError('Windows Startup directory is unavailable')
    return folder


def _link_path() -> Path:
    return startup_folder() / LINK_NAME


def _expected() -> tuple[str, str, str]:
    pythonw = ROOT / 'runtime' / 'python' / 'pythonw.exe'
    entry = ROOT / 'app' / 'bootstrap' / 'launch.pyw'
    if not pythonw.is_file() or not entry.is_file():
        raise ProjectError('Portable Python or bootstrap is missing; startup setting unchanged')
    if pythonw.is_symlink() or entry.is_symlink():
        raise ProjectError('Unsafe portable startup program')
    return str(pythonw), f'"{entry}" --windows-startup', str(ROOT)


def _read_link(path: Path) -> dict:
    if path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
        raise ProjectError('Unsafe Windows Startup shortcut')
    return read_shortcut(path)


def _owned_link(path: Path) -> bool:
    if not path.is_file() or path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
        return False
    target, args, cwd = _expected()
    info = _read_link(path)
    # Compare canonical filesystem paths without requiring the file to have
    # any particular case or slash convention on Windows.
    eq = lambda x, y: os.path.normcase(os.path.normpath(x)) == os.path.normcase(os.path.normpath(y))
    return (info.get('description') == DESCRIPTION and
            isinstance(info.get('target'), str) and eq(info['target'], target) and
            info.get('args') == args and isinstance(info.get('workdir'), str) and eq(info['workdir'], cwd))


def _write_link(path: Path) -> None:
    target, args, cwd = _expected()
    temp = path.with_name(f'.ahkmap-{secrets.token_hex(10)}.lnk')
    try:
        # ShellLink is an in-process COM object. This never opens a console
        # or spawns a PowerShell child, including in the existing HTTP thread.
        create_shortcut(temp, target=target, args=args, workdir=cwd, description=DESCRIPTION)
        if not _owned_link(temp):
            raise ProjectError('Generated Windows shortcut could not be verified')
        if path.exists() or path.is_symlink():
            # Do not replace unknown content planted between initial check and commit.
            raise ProjectError('A Windows Startup shortcut already exists; no replacement performed')
        # On Windows os.rename refuses an already-existing destination, so a
        # raced foreign shortcut is not replaced (unlike os.replace).
        os.rename(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def startup_status(settings: dict | None = None, *, verify_link: bool = False) -> dict:
    """Read-only visibility: no implicit startup configuration or process launch."""
    pref = settings if settings is not None else read_preferences()
    configured = pref.get('windows_startup_project_id') if pref else None
    if not configured or not _is_windows():
        return {'project_id': None}
    try:
        path = _link_path()
        if not path.is_file() or path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
            return {'project_id': None}
        if verify_link and not _owned_link(path):
            return {'project_id': None}
        records = _read_registry()
        record = next((r for r in records['projects'] if r['id'] == configured), None)
        if record is None or _project(record).get('state') != 'ready':
            return {'project_id': None}
    except (ProjectError, OSError):
        return {'project_id': None}
    return {'project_id': configured}


def set_windows_startup(project_id: str, enabled: bool) -> dict:
    """Explicit same-user POST. One project per installation; no script launched."""
    pid = _id(project_id)
    if type(enabled) is not bool:
        raise ProjectError('Invalid Windows startup preference')
    path = _link_path()
    _safe_location()
    current=read_preferences() or _defaults()
    if enabled:
        created=False
        record=next((r for r in _read_registry()['projects'] if r['id']==pid), None)
        if record is None or _project(record).get('state')!='ready':
            raise ProjectError('Only a registered, ready project can start with Windows')
        if path.exists() or path.is_symlink():
            if not _owned_link(path):
                raise ProjectError('Windows Startup shortcut is not owned by this Map installation')
        else:
            _write_link(path)
            created=True
        # Shortcut resolves the ID in this portable installation's settings on
        # *every* login, allowing a single link even when projects are switched.
        next_value=_verify({**current,'windows_startup_project_id':pid})
        try:
            atomic_json(SETTINGS,next_value)
        except Exception:
            if created and _owned_link(path):
                path.unlink(missing_ok=True)
            raise
    else:
        if current['windows_startup_project_id']!=pid:
            raise ProjectError('Only the configured startup project can be disabled')
        # Clear preference *before* removing the link. If deletion fails, the
        # existing link cannot start anything: launch mode reads the preference.
        if path.exists() or path.is_symlink():
            if not _owned_link(path):
                raise ProjectError('Windows Startup shortcut has changed; no files were removed')
        next_value=_verify({**current,'windows_startup_project_id':None})
        atomic_json(SETTINGS,next_value)
        if path.exists():
            if not _owned_link(path):
                raise ProjectError('Startup disabled, but the shortcut changed during removal; remove it manually')
            try:
                path.unlink()
            except OSError as exc:
                raise ProjectError('Startup disabled but the Windows shortcut could not be removed; remove it manually') from exc
    return next_value
