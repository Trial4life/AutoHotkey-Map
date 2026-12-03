"""Open an existing project-local .ahk source in Windows Notepad, never execute .ahk.

Only used on an explicit user click sent by the currently displayed Map.
The local authenticated server supplies the registered project ID; the browser
cannot select an outside file or a different project. No shell/association run.
"""
from __future__ import annotations
import os
from pathlib import Path
import re
import stat
import subprocess
from project_store import ProjectError, _id, _read_registry, _project, _folder
from core.project_transactions import _path, TransactionError
from core.custom_source_editor import checked_editor_executable


def checked_source(pid: str, file: str) -> Path:
    pid = _id(pid)
    if (not isinstance(file,str) or len(file)>300 or
        not (file=='AutoHotkey_Main.AHK' or file.startswith('AHK/')) or
        not file.lower().endswith('.ahk') or len(file.split('/'))>7 or
        not all(re.fullmatch(r'[A-Za-z0-9_. -]+',p) for p in file.split('/'))):
        raise ProjectError('Only project-local AHK source files can be opened')
    entry = next((p for p in _read_registry()['projects'] if p['id']==pid),None)
    if not entry or _project(entry)['state']!='ready' or _project(entry)['family'] not in ('v1','v2'):
        raise ProjectError('Project is not available')
    if file=='AutoHotkey_Main.AHK' and _project(entry)['family']!='v1':
        raise ProjectError('The legacy main belongs only to v1 projects')
    root = _folder(entry)
    if root.is_symlink() or getattr(root,'is_junction',lambda:False)():
        raise ProjectError('Unsafe project directory')
    try:
        # The original v1 browser shows AutoHotkey_Main.AHK, a legacy
        # preview alias for the portable project's AHK/Main.ahk. Never
        # attempt to open the disposable preview's temporary file.
        real_file='AHK/Main.ahk' if file=='AutoHotkey_Main.AHK' else file
        path = _path(root,real_file)
    except TransactionError as exc:
        raise ProjectError('Unsafe AHK source path') from exc
    if not path.is_file() or path.stat().st_size>4*1024*1024:
        raise ProjectError('Source file is missing or exceeds the editor opening limit')
    return path


def source_editor_arguments(editor: Path, path: Path, line: int | None = None) -> list[str]:
    """Use documented CLI syntax only for known editors; safe plain open otherwise."""
    if line is not None and (type(line) is not int or not 1 <= line <= 2147483647):
        raise ProjectError('Invalid source line')
    exe = editor.name.casefold()
    if line is not None:
        if exe in ('code.exe', 'code - insiders.exe', 'code-insiders.exe'):
            return [str(editor), '--goto', f'{path}:{line}']
        if exe == 'notepad++.exe':
            return [str(editor), f'-n{line}', str(path)]
        if exe in ('sublime_text.exe', 'subl.exe'):
            return [str(editor), f'{path}:{line}']
    return [str(editor), str(path)]


def open_project_source(pid: str, file: str, line: int | None = None) -> dict:
    path=checked_source(pid,file)
    if os.name!='nt':
        raise ProjectError('Opening source files in a text editor is available only on Windows')
    # Explicit editor binary. os.startfile(path) would use the .ahk association
    # and could *execute* user code, contrary to the Map no-execution contract.
    windows=Path(os.environ.get('SystemRoot',r'C:\Windows'))
    notepad=windows/'System32'/'notepad.exe'
    if not notepad.is_file():
        raise ProjectError('Windows Notepad is unavailable')
    from app_preferences import read_preferences
    configured=(read_preferences() or {}).get('editor_executable')
    editor=checked_editor_executable(configured) if configured else notepad
    args=source_editor_arguments(editor,path,line)
    subprocess.Popen(args,shell=False,stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    return {'opened':True, 'editor_name':editor.stem, 'line_requested':line,
            'line_forwarded':line is not None and args[1:] != [str(path)]}
