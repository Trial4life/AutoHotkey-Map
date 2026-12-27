"""Step 05.E2: project-bound original context chooser, safe Windows enumeration.

The original legacy modal is reused; only this version-specific backend is new.
All creations delegate to the proven include-upload transaction. Neither the
GUI nor the iframe can choose a filesystem destination or execute a script.
"""
from __future__ import annotations
import base64
import hashlib
import os
from pathlib import Path
import re

from project_store import ProjectError, _id, _read_registry, _project, _folder
from core.project_transactions import _path
from core.v1_include_operations import SIMPLE, include_inventory, include_upload, HASH, MARKERS
from core.v2_include_operations import include_inventory_v2, include_upload_v2
from core.v1_interpreter import resolve_v1_executable

# From the historical Map's window inventory. Windows framework / system hosts
# without an ordinary application context do not belong in the picker.
IGNORED = frozenset({
    'applicationframehost.exe', 'runtimebroker.exe', 'searchhost.exe',
    'startmenuexperiencehost.exe', 'shellexperiencehost.exe', 'textinputhost.exe',
})
EXE = re.compile(r'[A-Za-z0-9][A-Za-z0-9 ._()+-]{0,125}\.exe\Z', re.I)
MAX_APPS = 180
MAX_TITLES = 5


def _project_root(pid: str) -> tuple[Path, str]:
    identity = _id(pid)
    found = next((row for row in _read_registry()['projects'] if row['id'] == identity), None)
    if found is None:
        raise ProjectError('Unknown context project')
    metadata = _project(found)
    if metadata['state'] != 'ready' or metadata['family'] not in ('v1', 'v2'):
        raise ProjectError('Context chooser requires a ready AHK project')
    root = _folder(found)
    if root.is_symlink() or getattr(root, 'is_junction', lambda: False)():
        raise ProjectError('Unsafe project root')
    return root, metadata['family']


def _icon_png(black: bytes, white: bytes) -> str:
    """Recover straight RGBA from two 32x32 BGRA renders, including masked icons."""
    import struct
    import zlib

    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data))

    rows = bytearray()
    for i in range(0, 4096, 4):
        if i % 128 == 0:
            rows.append(0)
        alpha = min(255, 255 + black[i] - white[i])
        for offset in (2, 1, 0):
            rows.append(min(255, (black[i + offset] * 255 + alpha // 2) // alpha) if alpha else 0)
        rows.append(alpha)
    header = struct.pack('>IIBBBBB', 32, 32, 8, 6, 0, 0, 0)
    png = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header)
           + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))
    return 'data:image/png;base64,' + base64.b64encode(png).decode('ascii')


def _window_icon(hwnd: int, timeout: int) -> str:
    """Read a borrowed window/class icon. Only the temporary DC and bitmap are ours."""
    import ctypes as c
    import struct
    user = c.WinDLL('user32')
    gdi = c.WinDLL('gdi32')
    ptr, uint, integer = c.c_void_p, c.c_uint, c.c_int

    def bind(lib, name, result, *args):
        fn = getattr(lib, name)
        fn.argtypes, fn.restype = args, result
        return fn

    icon = ptr()
    if timeout:
        send = bind(user, 'SendMessageTimeoutW', c.c_ssize_t, ptr, uint, c.c_size_t,
                    c.c_ssize_t, uint, uint, c.POINTER(ptr))
        if not send(hwnd, 0x7F, 1, 0, 0x22, timeout, c.byref(icon)):  # WM_GETICON, ICON_BIG
            icon.value = None
    if not icon:
        name = 'GetClassLongPtrW' if c.sizeof(ptr) == 8 else 'GetClassLongW'
        get_class = bind(user, name, ptr, ptr, integer)
        icon.value = get_class(hwnd, -14) or get_class(hwnd, -34)
    if not icon:
        return ''

    create_dc = bind(gdi, 'CreateCompatibleDC', ptr, ptr)
    create_dib = bind(gdi, 'CreateDIBSection', ptr, ptr, ptr, uint, c.POINTER(ptr), ptr, uint)
    select = bind(gdi, 'SelectObject', ptr, ptr, ptr)
    delete = bind(gdi, 'DeleteObject', integer, ptr)
    delete_dc = bind(gdi, 'DeleteDC', integer, ptr)
    flush = bind(gdi, 'GdiFlush', integer)
    draw = bind(user, 'DrawIconEx', integer, ptr, integer, integer, ptr, integer, integer, uint, ptr, uint)
    header = c.create_string_buffer(struct.pack('<IiiHH24x', 40, 32, -32, 1, 32))
    bits = ptr()
    dc = create_dc(None)
    if not dc:
        return ''
    bitmap = previous = None
    try:
        bitmap = create_dib(dc, header, 0, c.byref(bits), None, 0)
        if not bitmap or not bits:
            return ''
        previous = select(dc, bitmap)
        if not previous:
            return ''
        renders = []
        for background in (0, 255):
            c.memset(bits, background, 4096)
            if not draw(dc, 0, 0, icon, 32, 32, 0, None, 3) or not flush():
                return ''
            renders.append(c.string_at(bits, 4096))
        return _icon_png(*renders)
    finally:
        if previous:
            select(dc, previous)
        delete_dc(dc)
        if bitmap:
            delete(bitmap)


def _attach_icons(apps, windows):
    """One lookup per grouped application per refresh, with a shared message budget."""
    import time
    deadline = time.monotonic() + 0.25
    for app in apps:
        hwnd = windows.get(app['exe'].casefold())
        if hwnd:
            timeout = max(0, min(25, int((deadline - time.monotonic()) * 1000)))
            try:
                icon = _window_icon(hwnd, timeout)
            except (OSError, AttributeError, ValueError):
                continue
            if icon:
                app['icon'] = icon


def _enumerate_window_apps() -> list[dict]:
    """Reuse the legacy semantics: visible top-level Windows, uncloaked,
    nonempty title, executable basename only. Never return executable paths.
    """
    if os.name != 'nt':
        raise ProjectError('Open-window selection is available on Windows only')
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    try:
        dwmapi = ctypes.windll.dwmapi
    except AttributeError:
        dwmapi = None
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    if dwmapi is not None:
        dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long

    def basename(pid: int) -> str:
        handle = kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return ''
        try:
            size = wintypes.DWORD(32768)
            buf = ctypes.create_unicode_buffer(size.value)
            if not kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                return ''
            return Path(buf.value).name
        finally:
            kernel32.CloseHandle(handle)

    windows = {}
    grouped: dict[str, dict] = {}
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def collect(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        if dwmapi is not None:
            cloaked = wintypes.DWORD(0)
            if dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked)) == 0 and cloaked.value:
                return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(min(length + 1, 1025))
        user32.GetWindowTextW(hwnd, buf, len(buf))
        title = buf.value.strip()
        if not title:
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        exe = basename(pid.value) if pid.value else ''
        if not EXE.fullmatch(exe) or exe.casefold() in IGNORED:
            return True
        windows.setdefault(exe.casefold(), hwnd)
        entry = grouped.setdefault(exe.casefold(), {'exe': exe, 'name': Path(exe).stem, 'titles': []})
        if title not in entry['titles'] and len(entry['titles']) < MAX_TITLES:
            entry['titles'].append(title)
        return True
    if not user32.EnumWindows(collect, 0):
        raise ProjectError('Cannot enumerate visible application windows')
    apps = sorted(grouped.values(), key=lambda app: (app['name'].casefold(), app['exe'].casefold()))[:MAX_APPS]
    _attach_icons(apps, windows)
    return apps


def _name_for(exe: str) -> str:
    # Import writers intentionally permit only simple portable basenames.
    # Unlike the legacy direct writer, never let spaces or punctuation escape
    # the source-ownership model. The original text input remains editable.
    stem = Path(exe).stem
    cleaned = re.sub(r'[^A-Za-z0-9_-]+', '_', stem).strip('_')[:70]
    return cleaned if cleaned and cleaned[0].isalnum() else 'Application'


def _existing(root: Path, exe: str, suggested: str, family: str) -> list[str]:
    apps = root / 'AHK' / 'Apps'
    if not apps.exists():
        return []
    if apps.is_symlink() or getattr(apps, 'is_junction', lambda: False)():
        raise ProjectError('Unsafe Apps directory')
    result = []
    v1 = re.compile(r'^\s*#IfWinActive\s+ahk_exe\s+' + re.escape(exe) + r'\s*$', re.I | re.M)
    v2 = re.compile(r'^\s*#HotIf\s+WinActive\("ahk_exe\s+' + re.escape(exe) + r'"\)\s*$', re.I | re.M)
    for path in sorted(apps.iterdir(), key=lambda p: p.name.casefold()):
        if path.suffix.casefold() != '.ahk':
            continue
        if path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
            raise ProjectError('Unsafe Apps source link')
        if not path.is_file() or path.stat().st_size > 2 * 1024 * 1024:
            continue
        raw = path.read_bytes()
        try:
            text = raw.decode('utf-8-sig')
        except UnicodeError:
            continue
        # Do not treat a mere comment as an existing user context.
        if family=='v2':
            from core.v2_user_hotkeys import contexts
            from core.project_transactions import TransactionError
            try:
                scopes=contexts(raw)
                context=any(re.fullmatch(r'''WinActive\s*\(\s*["']ahk_exe\s+'''+re.escape(exe)+r'''["']\s*\)''',scope,re.I) for scope in scopes)
            except TransactionError:context=False
        else:
            context=v1.search('\n'.join(l for l in text.splitlines() if not l.lstrip().startswith(';')))
        if context or path.stem.casefold() == suggested.casefold():
            result.append('AHK/Apps/' + path.name)
        if len(result) > 100:
            raise ProjectError('Too many context sources')
    return result


def list_context_apps(pid: str) -> dict:
    root, family = _project_root(pid)
    inventory = include_inventory(pid) if family == 'v1' else include_inventory_v2(pid)
    apps = []
    for entry in _enumerate_window_apps():
        exe = entry['exe']
        suggested = _name_for(exe)
        apps.append({**entry, 'suggested_name': suggested,
                     'existing_files': _existing(root, exe, suggested, family)})
    return {'apps': apps, 'main_hash': inventory['main_hash'], 'family': family}


def create_context(pid: str, *, exe: str, name: str, main_hash: str, acknowledged: bool) -> dict:
    root, family = _project_root(pid)
    if not acknowledged or not isinstance(exe, str) or not EXE.fullmatch(exe):
        raise ProjectError('Invalid application selection')
    if not isinstance(name, str):
        raise ProjectError('Invalid context file name')
    filename = name[:-4] if name.lower().endswith('.ahk') else name
    if not SIMPLE.fullmatch(filename + '.ahk'):
        raise ProjectError('Invalid context file name')
    if filename.casefold().startswith('mapv2') or filename.casefold() in ('snippets','hotstrings'):
        raise ProjectError('Reserved source name')
    apps = _enumerate_window_apps()
    if exe.casefold() not in {row['exe'].casefold() for row in apps}:
        raise ProjectError('The selected application no longer has a visible window')
    if _existing(root, exe, _name_for(exe), family):
        raise ProjectError('A context already exists for this application')
    target = _path(root, 'AHK/Apps/' + filename + '.ahk')
    if target.exists() or any(p.name.casefold() == target.name.casefold() for p in target.parent.iterdir()):
        raise ProjectError('A context file with that name already exists')
    # Escape-free EXE is authoritative because the file is generated only for
    # a Windows process actually visible on this machine at this moment.
    if family == 'v1':
        source = (f'; AutoHotkey Map context: {exe}\n'
                  f'#IfWinActive ahk_exe {exe}\n\n#IfWinActive\n')
    else:
        source = (f'; AutoHotkey Map context: {exe}\n'
                  f'#HotIf WinActive("ahk_exe {exe}")\n\n#HotIf\n')
    data = [{'name': target.name, 'folder': 'Apps',
             'content': base64.b64encode(source.encode('utf-8')).decode('ascii')}]
    if family == 'v1':
        # This source is generated here, not an arbitrary uploaded script.
        # Share the bounded include planner used by the hotkey/file editor;
        # the generated #IfWinActive pair is already balanced.
        from core.v1_hotkey_operations import _read_source, _plan_new_file_include
        from core.project_write_adapter import commit_v1_changes
        if not isinstance(main_hash, str) or not HASH.fullmatch(main_hash):
            raise ProjectError('Invalid Main source hash')
        raw, lines, keepends, bom, newline, _ = _read_source(_path(root, 'AHK/Main.ahk'))
        digest = hashlib.sha256(raw).hexdigest()
        if digest != main_hash:
            raise ProjectError('Main changed externally; reload the dialog')
        if any(line.strip() in MARKERS.values() for line in lines):
            # Keep the original managed-template upload/reset/unlink contract.
            # A damaged or partial managed template still fails closed.
            result = include_upload(pid, main_hash=main_hash, uploads=data,
                                    interpreter=resolve_v1_executable(), acknowledged=True)
        else:
            updated, pins = _plan_new_file_include(root, raw, lines, keepends, bom, newline, 'AHK/Apps', target.name)
            relative = 'AHK/Apps/' + target.name
            result = commit_v1_changes(pid, {'AHK/Main.ahk': updated, relative: source.replace('\n', newline).encode('utf-8')},
                                       {'AHK/Main.ahk': digest, relative: None},
                                       interpreter=resolve_v1_executable(), dependencies=pins)
    else:
        result = include_upload_v2(pid, main_hash=main_hash, uploads=data, acknowledged=True)
    return {'file': 'AHK/Apps/' + filename + '.ahk', 'family': family,
            'committed': True, 'write': result}


def verified_hotkey_application(value: str) -> str:
    """Resolve an explicit process selection, never a browser-supplied directive."""
    if not isinstance(value, str) or not value.startswith('@app:') or not EXE.fullmatch(value[5:]):
        raise ProjectError('Invalid application selection')
    exe = value[5:]
    for app in _enumerate_window_apps():
        if app['exe'].casefold() == exe.casefold():
            return app['exe']
    raise ProjectError('The selected application no longer has a visible window')
