"""Best-effort foreground requests for explicitly opened Windows documents."""
from __future__ import annotations

import os
from pathlib import PureWindowsPath
import re
import subprocess
import threading
import time


def _same_editor(editor, image):
    if not image:
        return False
    expected, actual = PureWindowsPath(editor), PureWindowsPath(image)
    if expected == actual:
        return True
    # Windows 11 can redirect System32 Notepad to the packaged application.
    windows = PureWindowsPath(os.environ.get('SystemRoot', r'C:\Windows'))
    return (expected == windows / 'System32/notepad.exe'
            and actual.name.lower() == 'notepad.exe'
            and any(re.fullmatch(r'Microsoft\.WindowsNotepad_[^\\]+__8wekyb3d8bbwe', part, re.I)
                    for part in actual.parts))


def _choose(windows, pid, editor, document, image_for):
    """Prefer the launched process. A handoff needs both editor and document."""
    direct = [w for w in windows if w[1] == pid]
    if len(direct) == 1:
        return direct[0]
    if not editor or not document:
        return None
    path = PureWindowsPath(document)
    name = re.compile(r'(?<![\w.-])' + re.escape(path.name) + r'(?![\w.-])', re.I)
    candidates = []
    for window in direct or windows:
        _, owner, title = window
        if not name.search(title):
            continue
        if owner != pid and not _same_editor(editor, image_for(owner)):
            continue
        candidates.append(window)
    full = [w for w in candidates if str(path).casefold() in w[2].casefold()]
    if len(full) == 1:
        return full[0]
    if len(candidates) == 1 and not re.search(r'[a-z]:[\\/]', candidates[0][2], re.I):
        return candidates[0]
    return None


def _activate(pid, editor, document):
    import ctypes as c
    from ctypes import wintypes as w
    user, kernel = c.WinDLL('user32'), c.WinDLL('kernel32')

    def bind(fn, result, *args):
        fn.restype, fn.argtypes = result, args
        return fn

    callback = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    windows = bind(user.EnumWindows, w.BOOL, callback, w.LPARAM)
    get_pid = bind(user.GetWindowThreadProcessId, w.DWORD, w.HWND, c.POINTER(w.DWORD))
    visible = bind(user.IsWindowVisible, w.BOOL, w.HWND)
    caption = bind(user.GetWindowTextW, c.c_int, w.HWND, w.LPWSTR, c.c_int)
    minimized = bind(user.IsIconic, w.BOOL, w.HWND)
    show = bind(user.ShowWindowAsync, w.BOOL, w.HWND, c.c_int)
    current = bind(user.GetForegroundWindow, w.HWND)
    activate = bind(user.SetForegroundWindow, w.BOOL, w.HWND)
    open_process = bind(kernel.OpenProcess, w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
    query = bind(kernel.QueryFullProcessImageNameW, w.BOOL, w.HANDLE, w.DWORD,
                 w.LPWSTR, c.POINTER(w.DWORD))
    close = bind(kernel.CloseHandle, w.BOOL, w.HANDLE)

    def image_for(owner):
        handle = open_process(0x1000, False, owner)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return None
        try:
            buffer = c.create_unicode_buffer(32768)
            length = w.DWORD(len(buffer))
            if query(handle, 0, buffer, c.byref(length)):
                return buffer.value
        finally:
            close(handle)

    def owner_of(hwnd):
        owner = w.DWORD()
        get_pid(hwnd, c.byref(owner))
        return owner.value

    @callback
    def visit(hwnd, _):
        if visible(hwnd):
            owner = owner_of(hwnd)
            if owner == pid or allow_handoff:
                text = c.create_unicode_buffer(2048)
                if caption(hwnd, text, len(text)):
                    found.append((hwnd, owner, text.value))
        return True

    initial = current()
    start = time.monotonic()
    while time.monotonic() - start < 2.5:
        found = []
        allow_handoff = bool(editor and document and time.monotonic() - start >= 0.25)
        windows(visit, 0)
        target = _choose(found, pid, editor, document, image_for)
        if current() != initial:
            return  # The editor came forward itself or the user switched tasks.
        if target:
            hwnd, owner, _ = target
            if owner_of(hwnd) != owner:
                return
            if minimized(hwnd):
                show(hwnd, 9)  # SW_RESTORE only for minimized windows.
            if hwnd != initial:
                activate(hwnd)  # Windows can refuse. Do not force a second attempt.
            return
        time.sleep(0.08)


def request_foreground(pid, editor=None, document=None):
    if os.name != 'nt' or type(pid) is not int or pid <= 0:
        return

    def worker():
        try:
            _activate(pid, editor, document)
        except (OSError, ValueError, AttributeError):
            pass  # The document has already been opened.

    try:
        threading.Thread(target=worker, name='document-focus', daemon=True).start()
    except RuntimeError:
        pass  # Thread creation is optional, including during shutdown.


def launch_editor(args, document):
    """Use only the explicit editor command, preserving any line arguments."""
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 1  # SW_SHOWNORMAL
    process = subprocess.Popen(
        args, shell=False, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, startupinfo=startup,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    request_foreground(process.pid, args[0], document)
