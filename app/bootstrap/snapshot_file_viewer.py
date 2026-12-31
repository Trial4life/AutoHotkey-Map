"""07.A3-R4: safe on-demand read-only snapshot comparison file viewing.

Clicking a diff row NEVER opens the real project path: we stage a private,
transient *copy*. Added files come from the current project; modified, removed
and unchanged files come from the verified snapshot archive. Neither source is
written to. Unknown/executable file types use a text editor instead of shell
associations, especially .ahk files which must never be executed by the Map.
"""
from __future__ import annotations

import atexit
import io
import os
from pathlib import Path
import stat
import tempfile
import threading
import uuid
import zipfile

import project_store as store
from snapshot_store import (_project_root, _snap_dir, _snapshot_file, _verify_bytes,
                            preview_snapshot)

# Safe passive document/media formats allowed to use Windows file associations.
# Executable/script formats and unknown extensions are opened as text, not run.
_PASSIVE_EXTENSIONS = frozenset('''
.txt .md .markdown .csv .json .xml .ini .cfg .yaml .yml .log .pdf .png .jpg
.jpeg .gif .bmp .webp .ico .tif .tiff .rtf .doc .docx .xls .xlsx .ppt
.pptx .odt .ods .odp .css .zip .7z .rar .wav .mp3 .mp4 .webm .avi .ttf .otf
'''.split())
_view_lock = threading.RLock()
_view_root = None


def _temporary_view_path(name):
    global _view_root
    with _view_lock:
        if _view_root is None:
            _view_root = tempfile.TemporaryDirectory(prefix='ahkmap-snapshot-view-')
            atexit.register(_view_root.cleanup)
        folder = Path(_view_root.name) / uuid.uuid4().hex
        folder.mkdir(mode=0o700)
        return folder / name


def _launch_passive_document(path):
    """ShellExecuteExW requests SW_SHOWNORMAL and returns a PID when available.

    A reused/single-instance registered app may not yield a process handle.
    In that case Windows receives SW_SHOWNORMAL; foreground behavior remains
    subject to the user's Windows focus-stealing restrictions.
    """
    import ctypes
    from ctypes import wintypes
    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [
            ('cbSize', wintypes.DWORD), ('fMask', wintypes.ULONG),
            ('hwnd', wintypes.HWND), ('lpVerb', wintypes.LPCWSTR),
            ('lpFile', wintypes.LPCWSTR), ('lpParameters', wintypes.LPCWSTR),
            ('lpDirectory', wintypes.LPCWSTR), ('nShow', ctypes.c_int),
            ('hInstApp', wintypes.HINSTANCE), ('lpIDList', ctypes.c_void_p),
            ('lpClass', wintypes.LPCWSTR), ('hkeyClass', wintypes.HKEY),
            ('dwHotKey', wintypes.DWORD), ('hIcon', wintypes.HANDLE),
            ('hProcess', wintypes.HANDLE),
        ]
    shell = ctypes.WinDLL('shell32', use_last_error=True)
    execute = shell.ShellExecuteExW
    execute.argtypes = [ctypes.POINTER(SHELLEXECUTEINFOW)]
    execute.restype = wintypes.BOOL
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.GetProcessId.argtypes = [wintypes.HANDLE]
    kernel.GetProcessId.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    request = SHELLEXECUTEINFOW()
    request.cbSize = ctypes.sizeof(request)
    request.fMask = 0x00000040 # SEE_MASK_NOCLOSEPROCESS
    request.lpVerb = 'open'
    request.lpFile = str(path)
    request.nShow = 1 # SW_SHOWNORMAL, not the shell's background/default policy
    if not execute(ctypes.byref(request)):
        raise OSError(ctypes.get_last_error(), 'Could not open file with its Windows default application')
    if request.hProcess:
        try:
            pid = int(kernel.GetProcessId(request.hProcess))
        finally:
            kernel.CloseHandle(request.hProcess)
        from core.editor_foreground import request_foreground
        request_foreground(pid)


def _launch_viewer(path: Path):
    if os.name != 'nt':
        raise store.ProjectError('Snapshot file opening is supported on Windows only')
    if path.suffix.casefold() in _PASSIVE_EXTENSIONS:
        _launch_passive_document(path)
        return 'default'
    # Do not use file associations for AHK, scripts, executables or unknown types.
    from core.custom_source_editor import checked_editor_executable
    from core.editor_foreground import launch_editor
    from app_preferences import read_preferences
    windows = Path(os.environ.get('SystemRoot', r'C:\Windows'))
    notepad = windows / 'System32' / 'notepad.exe'
    configured = (read_preferences() or {}).get('editor_executable')
    editor = checked_editor_executable(configured) if configured else notepad
    if not editor.is_file():
        raise store.ProjectError('No safe text editor is available for this file')
    launch_editor([str(editor), str(path)], path)
    return 'editor'


def open_snapshot_comparison_file(project_id, snapshot_id, file, change):
    """Open only a file enumerated by a *fresh*, verified snapshot preview.

    The request cannot specify a path outside the selected project or archive;
    it cannot request an arbitrary script to be executed. Never modify the
    snapshot or project. No persistent state or project writer is invoked.
    """
    if change not in ('added','modified','removed','unchanged'):
        raise store.ProjectError('Invalid comparison type')
    rel=store._checked_relative(file)
    pid,root=_project_root(project_id)
    comparison=preview_snapshot(pid,snapshot_id)
    rows=list(comparison['changes'])+[
        {'path':path,'change':'unchanged'} for path in comparison['unchanged_files']]
    if not any(r['path']==rel and r['change']==change for r in rows):
        raise store.ProjectError('File comparison is obsolete; select the snapshot again')
    # Always use a temporary copy. AHK source is opened with a text editor;
    # binary passive documents with their registered viewer. No editor writes
    # into the project, and the preview is always tied to its specific archive.
    if change=='added':
        # Project export's scan rejects symlinks/junctions and case-mismatches.
        matches=[p for name,p in store._project_files(root) if name==rel]
        if len(matches)!=1:
            raise store.ProjectError('Current file is no longer available')
        source=matches[0]
        before=source.lstat()
        if not stat.S_ISREG(before.st_mode) or source.is_symlink():
            raise store.ProjectError('Unsafe current file')
        data=source.read_bytes()
        after=source.lstat()
        if ((before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)!=
            (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns)):
            raise store.ProjectError('Project file changed while opening; try again')
        origin='current'
    else:
        archive=_snapshot_file(_snap_dir(root),snapshot_id)
        blob=archive.read_bytes()
        reg=store._read_registry()
        entry=next((p for p in reg['projects'] if p['id']==pid),None)
        if entry is None:
            raise store.ProjectError('Unknown project')
        _verify_bytes(blob,pid,store._project(entry)['family'])
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            # Exact path and SHA are checked by _verify_bytes; no extraction
            # and no following of symlink entries or archive traversal.
            data=z.read(rel)
        origin='snapshot'
    if len(data)>store.MAX_BYTES:
        raise store.ProjectError('Comparison file is too large to open')
    target=_temporary_view_path(Path(rel).name)
    try:
        with target.open('xb') as stream:
            stream.write(data)
        # A read-only copy is intentional. Windows associations receive a copy
        # in the OS temp directory, never the project or .ahkproj original.
        target.chmod(stat.S_IREAD)
        mode=_launch_viewer(target)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return {'opened':True,'origin':origin,'viewer':mode}
