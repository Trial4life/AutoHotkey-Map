"""E3-R5: standalone v1.1 AHK file creation from the original File AHK modal.

Never invoke the old file:// protocol handler or run Main. A user file and an
optional canonical Main include are staged and committed in one transaction.
"""
from __future__ import annotations

import re
from pathlib import Path
from core.project_transactions import TransactionError, _path, sha256
from core.project_write_adapter import commit_v1_changes
from core.v1_hotkey_operations import _project_root, _read_source, _plan_new_file_include

NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,78}\.ahk\Z', re.I)
SHA = re.compile(r'[0-9a-f]{64}\Z', re.I)
FOLDERS = ('AHK/Hotkeys', 'AHK/Apps', 'AHK/Features', 'AHK/Lib')
MARKERS = {
    'AHK/Hotkeys': '; Add #Include entries for scripts placed in Hotkeys/.',
    'AHK/Apps': '; Add #Include entries for scripts placed in Apps/.',
}


def create_v1_user_file(pid: str, *, folder: str, filename: str, include: bool,
                        main_sha256: str, interpreter: Path) -> dict:
    if folder not in FOLDERS or type(include) is not bool:
        raise TransactionError('Invalid v1 user file destination')
    if include and folder not in MARKERS:
        raise TransactionError('New Features/Lib sources require an explicit reviewed include')
    if not isinstance(filename, str) or not NAME.fullmatch(filename) or (filename.casefold().startswith(('mapv2','snippets')) or filename.casefold()=='hotstrings.ahk'):
        raise TransactionError('Invalid or reserved v1 source filename')
    if not isinstance(main_sha256,str) or not SHA.fullmatch(main_sha256):
        raise TransactionError('Main source checksum required')
    root = _project_root(pid)
    main_path = _path(root, 'AHK/Main.ahk')
    original, lines, full_lines, bom, eol, _ = _read_source(main_path)
    if sha256(original) != main_sha256.lower():
        raise TransactionError('Main changed; refresh the Map')
    target_rel = folder + '/' + filename
    target = _path(root, target_rel)
    if not target.parent.is_dir() or any(p.name.casefold() == filename.casefold() for p in target.parent.iterdir()):
        raise TransactionError('AHKMAP_FILE_EXISTS_OR_DESTINATION_UNAVAILABLE')
    changes = {target_rel: ('; ' + filename + '\n').encode('utf-8')}
    expected = {target_rel: None}
    dependencies = {}
    if include:
        replacement, dependencies = _plan_new_file_include(root, original, lines, full_lines, bom, eol, folder, filename)
        changes['AHK/Main.ahk'] = replacement
        expected['AHK/Main.ahk'] = main_sha256.lower()
    return commit_v1_changes(pid, changes, expected, interpreter=interpreter, dependencies=dependencies)
