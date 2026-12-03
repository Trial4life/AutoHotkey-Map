"""E3-R3 read-only AHK tree inventory for the original shared File AHK browser.

This inventory is *display data*, never an authority for writes or source ownership.
Only project-local paths are collected; no symlinks/junctions, private/runtime
subtrees, external drives, or arbitrary extensions are exposed.
"""
from __future__ import annotations
import os
from pathlib import Path

EXCLUDED = {'_runtime', '.map', '__pycache__', '.git', 'data', 'snapshots'}
PRIMARY = ('Apps', 'Features', 'Hotkeys', 'Lib')
MAX_DIRS = 256
MAX_FILES = 2000


def preview_tree(project_root: Path) -> dict:
    project_root = Path(project_root)
    folder = project_root / 'AHK'
    directories = {'AHK', *(f'AHK/{part}' for part in PRIMARY)}
    files = set()
    if not folder.is_dir() or folder.is_symlink() or getattr(folder, 'is_junction', lambda: False)():
        return {'directories': sorted(directories), 'files': []}

    for current_name, dirnames, filenames in os.walk(folder, followlinks=False):
        current = Path(current_name)
        if not current.is_relative_to(folder):
            raise ValueError('AHK browser cannot enumerate outside project')
        if current.is_symlink() or getattr(current, 'is_junction', lambda: False)():
            dirnames[:] = []
            continue
        rel_dir = current.relative_to(project_root).as_posix()
        directories.add(rel_dir)
        dirnames[:] = sorted(d for d in dirnames if
            d.casefold() not in EXCLUDED and not d.startswith('.') and
            not (current / d).is_symlink() and
            not getattr(current / d, 'is_junction', lambda: False)())
        if len(directories) + len(dirnames) > MAX_DIRS:
            raise ValueError('AHK browser directory limit exceeded')
        for name in filenames:
            path = current / name
            if not name.casefold().endswith('.ahk') or path.is_symlink() or \
                    getattr(path, 'is_junction', lambda: False)() or not path.is_file():
                continue
            files.add(path.relative_to(project_root).as_posix())
            if len(files) > MAX_FILES:
                raise ValueError('AHK browser file limit exceeded')
    # The v1 scanner stages the real AHK/Main.ahk at a historical alias.
    # Browse must expose the actual project path, not the staging filename.
    v1main = project_root / 'AutoHotkey_Main.AHK'
    if v1main.is_file() and not v1main.is_symlink() and not getattr(v1main, 'is_junction', lambda: False)():
        files.add('AHK/Main.ahk')
    return {'directories': sorted(directories, key=str.casefold),
            'files': sorted(files, key=str.casefold)}
