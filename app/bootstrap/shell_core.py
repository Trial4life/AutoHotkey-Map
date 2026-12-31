"""Local application shell and isolated Step 02 project management.

No legacy parser/UI rewrite, protocol registration, or AHK process execution.
"""
from __future__ import annotations

import argparse
import re
import ctypes
import hashlib
from html import escape
import http.server
import json
import os
from pathlib import Path, PureWindowsPath
import secrets
import socket
import threading
import sys
import traceback
import urllib.error
import urllib.request
import webbrowser
from project_store import (ProjectError, list_projects, create_project, select_project,
                           rename_project, export_project, import_archive, inspect_archive, import_legacy, open_project_folder, delete_project, forget_unavailable_project, MAX_ARCHIVE,
                           _id, _read_registry, _project, record_project_change)
from snapshot_store import create_snapshot, list_snapshots, verify_snapshot, preview_snapshot, restore_snapshot, delete_snapshot, rename_snapshot
from snapshot_file_viewer import open_snapshot_comparison_file
from app_preferences import read_hotkey_view, write_hotkey_view
from app_preferences import read_preferences, update_preferences, update_session, public_preferences, update_auto_restart_main, update_highlight_outputs, set_editor_executable, set_ahk_executable
# Shared core is independent of the shell's filesystem layout.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.project_analysis import analyze_project, render_project_preview, LayoutPreviewError
from core.v1_hotkey_operations import update_static_hotkey, add_static_hotkey, add_new_static_hotkey
from core.v2_static_source_edit import write_static_hotkey
from core.v1_file_create import create_v1_user_file
from core.v1_snippet_operations import update_snippet
from core.v1_keymap_outputs import update_keymap_outputs
from core.v2_keymap_outputs import write_v2_physical_outputs
from core.v1_layout_operations import save_existing_layout, save_layout_as, create_layout_from_template, delete_existing_layout
from core.v2_hardware_create import create_first_v2_layout
from core.v2_hardware_save import save_existing_v2_hardware
from core.v2_hardware_manage import save_v2_hardware_as, select_v2_hardware, delete_v2_hardware
from core.v1_active_devices import choose_active_device
from core.v1_interpreter import resolve_v1_executable
from core.v1_include_operations import include_inventory, include_add, include_upload
from core.v2_include_operations import include_inventory_v2, include_sync_v2, include_upload_v2
from core.v2_hotstring_writer import preview_v2_managed_hotstrings, change_v2_plain_hotstring
from core.v2_hotkey_contract import preview_v2_managed_hotkeys, change_v2_managed_hotkey
from core.v2_file_hotkeys import write_file_hotkey, create_v2_user_file
from core.project_source_open import open_project_source
from core.project_context_operations import list_context_apps, create_context
from core.custom_source_editor import choose_editor_executable
from core.custom_ahk_interpreter import choose_ahk_executable
from project_process_manager import LaunchError, ManagedProjects
from windows_startup import set_windows_startup, startup_status, _is_windows
from native_folder_picker import choose_folder
from core.native_executable_picker import choose_file

APP_ROOT = Path(__file__).resolve().parents[2]
APP_UI = APP_ROOT / "app" / "ui"
LOCALES = APP_ROOT / "app" / "localization" / "shell"
VERSION_FILE = APP_ROOT / "VERSION.ini"
DATA_ROOT = APP_ROOT / "data"
RUNTIME_STATE = DATA_ROOT / ".runtime"
# Unique per physical installation path: two copies need separate instances.
ROOT_DIGEST = hashlib.sha256(os.path.normcase(str(APP_ROOT.resolve())).encode("utf-8")).hexdigest()


def version():
    import configparser
    parser = configparser.ConfigParser()
    parser.read(VERSION_FILE, encoding="utf-8")
    return parser.get("HotkeyMap", "version", fallback="unknown")


def _atomic_json_write(path: Path, data: dict):
    """Write state only in ignored data/. Never commit such files."""
    payload = json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")
    temp = path.with_name(path.name + "." + secrets.token_hex(8) + ".tmp")
    try:
        with temp.open("xb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


class InstallationLock:
    def __init__(self, path: Path):
        self.path = path
        self.handle = None
        self.acquired = False

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.handle = self.path.open("a+b", buffering=0)
        self.handle.seek(0, os.SEEK_END)
        if self.handle.tell() == 0:
            self.handle.write(b"0")
        self.handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (OSError, BlockingIOError):
            self.acquired = False
        else:
            self.acquired = True
        return self

    def __exit__(self, *ignored):
        if self.handle:
            if self.acquired:
                try:
                    self.handle.seek(0)
                    if os.name == "nt":
                        import msvcrt
                        msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass
            self.handle.close()


class ShellHandler(http.server.BaseHTTPRequestHandler):
    server_version = "AHKMapShell/step03-project-writer"
    def log_message(self, fmt, *args):
        # Do not log query strings or per-instance secrets.
        pass

    def do_GET(self):
        from urllib.parse import urlsplit, parse_qs
        url_info = urlsplit(self.path)
        uri = url_info.path
        if self.headers.get("Host", "") != f"127.0.0.1:{self.server.server_port}":
            return self._send(403, b"Forbidden", "text/plain; charset=utf-8")
        token = self.server.instance_token
        if uri == f"/health/{token}":
            return self._json({"installation_digest": ROOT_DIGEST, "phase": "step03-preview", "ready": True})
        if not uri.startswith(f"/app/{token}/") and uri != f"/app/{token}":
            return self._send(404, b"Not found", "text/plain; charset=utf-8")
        suffix = uri[len(f"/app/{token}"):]
        if suffix in ("", "/"):
            return self._file(APP_UI / "index.html", "text/html; charset=utf-8")
        if suffix == "/shell.css":
            return self._file(APP_UI / "shell.css", "text/css; charset=utf-8")
        if suffix == "/shell.js":
            return self._file(APP_UI / "shell.js", "text/javascript; charset=utf-8")
        if suffix == "/icon.svg":
            return self._file(APP_UI / "icon.svg", "image/svg+xml")
        if suffix.startswith('/project-preview/'):
            pid = suffix[len('/project-preview/'):]
            requested = parse_qs(url_info.query, keep_blank_values=False).get('lang', ['en-US'])[0]
            locale = requested if requested in {'en-US','it-IT','de-DE','es-ES','fr-FR','pt-BR','zh-CN','ja-JP','ru-RU','ko-KR','pl-PL'} else 'en-US'
            try:
                with self.server.project_lock:
                    preview = render_project_preview(pid)
                # Browser isolation is mandatory; original Map UI contains
                # editing actions which must not reach the real project yet.
                return self._send(200, preview, 'text/html; charset=utf-8', {
                    'Cache-Control': 'no-store',
                    'X-Content-Type-Options': 'nosniff',
                    'Content-Security-Policy': "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; connect-src 'none'; form-action 'none'; object-src 'none'; base-uri 'none'; frame-ancestors 'self'",
                })
            except Exception as e:
                # Any preview-rendering failure (including an internal template
                # contract error) must produce an embeddable response. An
                # uncaught handler exception cuts the HTTP response short and
                # can leave the parent indefinitely on its loading overlay.
                # Never expose project paths or source contents in the page.
                # Preview errors MUST remain embeddable. Returning the generic
                # JSON response sets X-Frame-Options:DENY and Firefox masks the
                # actual problem with a browser-level security screen.
                # Keep the identical sandbox/opaque-origin CSP for the error UI.
                labels = json.loads((LOCALES / (locale + '.json')).read_text(encoding='utf-8'))
                def txt(key):
                    return escape(labels[key], quote=True)
                if isinstance(e, LayoutPreviewError):
                    if e.reason == 'duplicate_id':
                        headline = labels['preview_error_duplicate'].replace('{id}', e.layout_id)
                        detail = labels['preview_error_duplicate_help']
                    elif e.reason == 'invalid_json':
                        headline = labels['preview_error_json']
                        detail = ''
                    elif e.reason == 'missing_id':
                        headline = labels['preview_error_missing_id']
                        detail = ''
                    else:
                        headline = labels['preview_error_generic']
                        detail = ''
                    paths = ''.join('<li><code>' + escape(p, quote=True) + '</code></li>' for p in e.paths)
                    reason = '<p>' + escape(headline, quote=True) + '</p>'
                    if paths:
                        reason += '<ul>' + paths + '</ul>'
                    if detail:
                        reason += '<p>' + escape(detail, quote=True) + '</p>'
                else:
                    # Internal parser exception messages are deliberately not
                    # exposed as raw strings or untranslated fragments.
                    reason = '<p>' + txt('preview_error_generic') + '</p>'
                page = ('<!doctype html><html lang="' + locale + '"><head><meta charset="utf-8">'
                        '<meta name="viewport" content="width=device-width,initial-scale=1">'
                        '<style>html,body{margin:0;min-height:100%;background:#0b1118;color:#f1f5fa;'
                        'font:14px system-ui,Segoe UI,sans-serif}main{max-width:670px;margin:11vh auto;'
                        'padding:28px}h1{font-size:21px}p{color:#b7c9dd;line-height:1.7}'
                        'ul{padding-left:20px;line-height:1.9;overflow-wrap:anywhere}'
                        'code{font:12px Consolas,monospace;color:#c9e5ff}'
                        'button{background:#1f4364;color:#fff;border:1px solid #527da5;'
                        'border-radius:7px;padding:11px 18px;cursor:pointer}</style></head><body>'
                        '<main><h1>' + txt('preview_error_title') + '</h1>'
                        + reason + '<p>' + txt('preview_error_unchanged') + '</p>'
                        '<button id="home" type="button">' + txt('preview_error_home') + '</button></main>'
                        '<script>document.getElementById("home").addEventListener("click",()=>'
                        'parent.postMessage({app:"AutoHotkeyMap",action:"home"},"*"));</script>'
                        '</body></html>').encode('utf-8')
                return self._send(200, page, 'text/html; charset=utf-8', {
                    'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
                    'Content-Security-Policy': "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; connect-src 'none'; form-action 'none'; object-src 'none'; base-uri 'none'; frame-ancestors 'self'",
                })
        if suffix == "/status.json":
            try:
                with self.server.project_lock:
                    report = list_projects()
                    runtime = self.server.process_manager.status(report['selected'])
                    settings = public_preferences()
                    hotkey_view = read_hotkey_view()
                return self._json({"step":"06.A3", "version":version(), **report,
                                   "settings":settings, "hotkey_view":hotkey_view, "windows_startup":startup_status(settings), "process":runtime, "projects_enabled":True})
            except ProjectError as e:
                return self._json({"step":"03", "version":version(), "registry_error":str(e),
                                   "projects":[], "selected":None, "projects_enabled":False})
        if suffix.startswith("/export/"):
            try:
                with self.server.project_lock:
                    blob, name = export_project(suffix[len("/export/"):])
                return self._send(200,blob,"application/octet-stream",
                                  {'Content-Disposition':f'attachment; filename="{name}"'})
            except ProjectError as e:
                return self._json({"error":str(e)},400)
        if suffix.startswith("/locales/"):
            requested = suffix[len("/locales/"):]
            valid = {"en-US","it-IT","de-DE","es-ES","fr-FR","pt-BR","zh-CN","ja-JP","ru-RU","ko-KR","pl-PL"}
            if requested.endswith(".json") and requested[:-5] in valid:
                # Reuse the Map settings vocabulary; no project or interpreter is needed.
                labels = json.loads((LOCALES / requested).read_text(encoding='utf-8'))
                settings_labels = json.loads((LOCALES.parent / requested).read_text(encoding='utf-8'))
                labels.update({key: settings_labels[key] for key in ('ui.general_settings', 'ui.static.8bfe8ec988', 'ui.static.661ea6edc2', 'ui.static.a3be8a9af8', 'ui.static.a9de6307cf', 'ui.settings.default_consolas', 'ui.editor.label', 'ui.editor.browse', 'ui.editor.reset', 'ui.editor.default', 'ui.editor.choosing', 'ui.editor.cancelled', 'ui.editor.saved', 'ui.ahk.v1', 'ui.ahk.v2', 'ui.ahk.auto', 'ui.ahk.detect', 'ui.ahk.saved', 'ui.editor.error_type', 'ui.editor.error_missing', 'ui.editor.error_unsafe', 'ui.editor.error_picker', 'ui.ahk.error_family', 'ui.ahk.error_missing', 'ui.ahk.error_identity', 'ui.ahk.error_unsafe', 'ui.ahk.error_picker')})
                return self._json(labels)
        self._send(404, b"Not found", "text/plain; charset=utf-8")

    def _discard_rejected_body(self):
        """Let a small POST finish sending before closing the rejected connection.

        The 403 has already been sent. Closing with unread bytes can cause a TCP
        reset instead of a readable response. Never parse or dispatch this body.
        """
        import time
        lengths = self.headers.get_all('Content-Length', [])
        if (len(lengths) != 1 or 'Transfer-Encoding' in self.headers
                or 'Expect' in self.headers or not re.fullmatch(r'[0-9]{1,5}', lengths[0])):
            return
        remaining = int(lengths[0])
        if not 0 < remaining <= 65536:
            return
        deadline = time.monotonic() + 0.5
        try:
            while remaining:
                budget = deadline - time.monotonic()
                if budget <= 0:
                    break
                self.connection.settimeout(budget)
                received = self.rfile.read1(min(8192, remaining))
                if not received:
                    break
                remaining -= len(received)
        except OSError:
            # The peer may have already closed. No more requests on this socket.
            pass

    def do_POST(self):
        """Same-origin project mutations; no arbitrary paths except explicit legacy import."""
        from urllib.parse import urlsplit
        token = self.server.instance_token
        origin = f"http://127.0.0.1:{self.server.server_port}"
        suffix = urlsplit(self.path).path
        prefix = f"/app/{token}/"
        if (self.headers.get("Host", "") != f"127.0.0.1:{self.server.server_port}"
            or self.headers.get("Origin", "") != origin
            or self.headers.get("X-AHKMap-Control", "") != "close"
            or not suffix.startswith(prefix)):
            self.close_connection = True
            self._send(403, b"Forbidden", "text/plain; charset=utf-8", {"Connection":"close"})
            self._discard_rejected_body()
            return
        action=suffix[len(prefix):]
        if action == 'shutdown-managed':
            # One authenticated operation, serialized with all project/process
            # mutations: a STOP failure never accepts shutdown, and there is
            # no gap between successful stop and the latched exit gate.
            try:
                if self.headers.get('Content-Type') != 'application/json':
                    raise ProjectError('Expected JSON request')
                length = int(self.headers.get('Content-Length', '-1'))
                if not 0 <= length <= 4096:
                    raise ProjectError('Invalid shutdown request length')
                raw = self.rfile.read(length)
                if len(raw) != length:
                    raise ProjectError('Incomplete shutdown request')
                value = json.loads(raw)
                if not isinstance(value, dict) or set(value) != {'id', 'acknowledged'} or value['acknowledged'] is not True:
                    raise ProjectError('Invalid explicit shutdown request')
                with self.server.project_lock:
                    if self.server.shutdown_pending:
                        return self._json({'error': 'The Map is already shutting down'}, 409)
                    pid = self.server.process_manager.running_id()
                    if pid is None or pid != value['id']:
                        return self._json({'error': 'Managed process changed; refresh before exiting'}, 409)
                    self.server.process_manager.stop(pid, acknowledged=True)
                    # stop() must have confirmed exit. Never orphan a Popen.
                    if self.server.process_manager.running_id() is not None:
                        return self._json({'error': 'Managed process is still running'}, 409)
                    self.server.shutdown_pending = True
                self._json({'closing': True, 'stopped_project_id': pid})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            except (ProjectError, ValueError, TypeError, json.JSONDecodeError) as error:
                return self._json({'error': str(error)}, 400)
        if action == 'shutdown':
            # Exiting while an owned script is active would orphan it and
            # falsely imply that the Map can still control it. The user must
            # explicitly stop it first; external processes are never touched.
            with self.server.project_lock:
                if self.server.shutdown_pending:
                    return self._json({'error':'The Map is already shutting down'},409)
                if self.server.process_manager.running_id() is not None:
                    return self._json({'error':'Stop the Map-managed project before exiting'},409)
                # A6: atomic shutdown gate. No new managed Main or project
                # mutation may be accepted after a positive shutdown ACK,
                # even if another HTTP handler was already waiting on the lock.
                self.server.shutdown_pending = True
            self._json({"closing":True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        accepted={'projects/preset-browse','projects/native-remap-write','projects/visual-output-write','projects/visual-layer-write','settings/hotkey-view','settings/update','settings/session','settings/auto-restart','settings/highlight-outputs','settings/windows-startup','settings/editor-choose','settings/editor-reset','settings/ahk-choose','settings/ahk-reset','projects/check-name','projects/create','projects/select','projects/rename','projects/settings',
                  'projects/inspect-archive','projects/import-archive','projects/import-legacy','projects/legacy-pick-folder','projects/snapshot-create','projects/snapshot-list','projects/snapshot-verify','projects/snapshot-preview','projects/snapshot-open-file','projects/snapshot-delete','projects/snapshot-rename','projects/snapshot-restore','projects/analyze','projects/open-folder','projects/open-source','projects/delete','projects/forget-unavailable',
                  'projects/managed-start','projects/managed-stop','projects/managed-apply','projects/managed-restart','projects/managed-switch','projects/context-apps','projects/context-create','projects/include-scan','projects/include-add','projects/include-sync','projects/include-upload','projects/v2-include-scan','projects/v2-include-sync','projects/v2-include-upload','projects/hotkey-write','projects/keymap-output-write','projects/v2-keymap-output-write','projects/snippet-write','projects/v2-hotstring-preview','projects/v2-hotstring-write','projects/v2-hotkey-preview','projects/v2-hotkey-write','projects/v2-file-hotkey-write','projects/v2-static-hotkey-write','projects/v2-file-create','projects/v1-file-create','projects/layout-write','projects/layout-create','projects/layout-remove','projects/device-select'}
        if action not in accepted:
            return self._json({'error':'Unknown action'},404)
        try:
            size=int(self.headers.get('Content-Length','-1'))
            limit=MAX_ARCHIVE if action in ('projects/import-archive','projects/inspect-archive') else (9 * 1024 * 1024 if action in ('projects/include-upload','projects/v2-include-upload') else 65536)
            if not 0<=size<=limit:
                raise ProjectError('Request exceeds the permitted size')
            content=self.rfile.read(size)
            if len(content)!=size:
                raise ProjectError('Incomplete request')
            # Native file dialogs are user interactions, NOT project writes.
            # Never hold project_lock across the dialog's OS message loop:
            # doing so would block all Map API requests for the entire wait.
            if action in ('projects/preset-browse','settings/editor-choose','settings/ahk-choose','projects/legacy-pick-folder'):
                if self.headers.get('Content-Type') != 'application/json':
                    raise ProjectError('Expected JSON request')
                value=json.loads(content)
                if not isinstance(value,dict):
                    raise ProjectError('Invalid request')
                if action=='projects/preset-browse':
                    if set(value) != {'kind'} or value['kind'] not in ('app','file','folder'):
                        raise ProjectError('Expected a preset target type only')
                elif action=='settings/editor-choose':
                    if value:raise ProjectError('Editor selection takes no browser path')
                elif action=='projects/legacy-pick-folder':
                    if value:raise ProjectError('Folder selection takes no browser path')
                elif set(value) != {'family'} or value['family'] not in ('v1','v2'):
                    raise ProjectError('Specify one AutoHotkey family; browser paths are prohibited')
                with self.server.project_lock:
                    if self.server.shutdown_pending:
                        return self._json({'error':'The Map is shutting down'},409)
                if not self.server.picker_lock.acquire(blocking=False):
                    raise ProjectError('Another native picker is already in progress')
                try:
                    if action=='projects/preset-browse':
                        kind=value['kind']
                        language=(read_preferences() or {}).get('language','en-US')
                        labels=json.loads((LOCALES.parent / (language+'.json')).read_text('utf-8'))
                        title=labels['ui.preset.'+kind]
                        chosen=choose_folder(title) if kind=='folder' else choose_file(title,programs_only=kind=='app')
                    else:
                        chosen=(choose_editor_executable() if action=='settings/editor-choose'
                                else choose_folder((json.loads((LOCALES / (read_preferences() or {}).get('language','en-US')).with_suffix('.json').read_text('utf-8')).get('legacy_path','Select source folder')))
                                  if action=='projects/legacy-pick-folder'
                                else choose_ahk_executable(value['family']))
                    with self.server.project_lock:
                        if self.server.shutdown_pending:
                            return self._json({'error':'The Map is shutting down'},409)
                        if action=='settings/editor-choose':
                            result=({'cancelled':True} if chosen is None else
                                    set_editor_executable(chosen))
                        elif action in ('projects/legacy-pick-folder','projects/preset-browse'):
                            # NO file I/O: the existing import-legacy path is
                            # the only writer and still validates the folder.
                            result=({'cancelled':True} if chosen is None else {'path':chosen})
                        else:
                            result=({'family':value['family'],'cancelled':True} if chosen is None else
                                    set_ahk_executable(value['family'],chosen))
                finally:
                    self.server.picker_lock.release()
                return self._json({'ok':True,'project':result})
            if action in ('settings/editor-reset','settings/ahk-reset') and self.server.picker_lock.locked():
                raise ProjectError('Executable selection is still in progress')
            activity = None
            activity_error = False
            apply_feedback = None  # Archive imports also reach the common success ACK.
            with self.server.project_lock:
                if self.server.shutdown_pending:
                    return self._json({'error':'The Map is shutting down'},409)
                if action=='projects/inspect-archive':
                    if self.headers.get('Content-Type')!='application/octet-stream':
                        raise ProjectError('Expected a .ahkproj archive')
                    return self._json({'ok': True, 'project': inspect_archive(content)})
                if action=='projects/import-archive':
                    if self.headers.get('Content-Type')!='application/octet-stream':
                        raise ProjectError('Expected a .ahkproj archive')
                    from urllib.parse import unquote
                    requested_name=self.headers.get('X-AHKMap-Import-Name')
                    result=import_archive(content, unquote(requested_name) if requested_name else None)
                else:
                    if self.headers.get('Content-Type')!='application/json':
                        raise ProjectError('Expected JSON request')
                    value=json.loads(content)
                    if not isinstance(value,dict):
                        raise ProjectError('Invalid request')
                    if action == 'projects/visual-layer-write':
                        from core.visual_layers import write_visual_layer
                        pid = value.pop('id', None)
                        result = write_visual_layer(pid, value)
                        # Pure metadata: no mark_committed_change, apply or restart.
                        return self._json({'ok': True, 'project': result})
                    # A2: project selection and managed process ownership remain
                    # independent. Writers may commit through their ORIGINAL
                    # authenticated staged transactions. NEVER restart on a
                    # rejected/uncertain write. Structural changes to the live
                    # project (rename/delete) remain forbidden.
                    running_id = self.server.process_manager.running_id()
                    read_actions = {'projects/select','projects/check-name','projects/analyze',
                        'projects/open-folder','projects/open-source','projects/context-apps',
                        'projects/include-scan','projects/v2-include-scan',
                        'projects/v2-hotkey-preview','projects/v2-hotstring-preview',
                        'projects/snapshot-create','projects/snapshot-list','projects/snapshot-verify','projects/snapshot-preview','projects/snapshot-open-file','projects/snapshot-delete','projects/snapshot-rename',
                        'projects/managed-start','projects/managed-stop','projects/managed-apply','projects/managed-restart','projects/managed-switch'}
                    if action == 'projects/delete':
                        startup_pref=read_preferences()
                        if startup_pref and startup_pref.get('windows_startup_project_id')==value.get('id'):
                            raise ProjectError('Remove Windows startup from this project before deleting it')
                    if running_id is not None and value.get('id') == running_id and action in ('projects/rename','projects/delete','projects/forget-unavailable'):
                        raise ProjectError('Stop the Map-managed project before renaming or deleting it')
                    committed_on_owned = (running_id is not None and value.get('id') == running_id
                        and action.startswith('projects/') and action not in read_actions
                        and action not in ('projects/rename','projects/delete','projects/settings'))

                    if action=='projects/managed-switch':
                        if set(value) != {'id','expected_running_id','acknowledged'} or value['acknowledged'] is not True or (value['expected_running_id'] is not None and not isinstance(value['expected_running_id'],str)):
                            raise ProjectError('Invalid explicit switch request')
                        result=self.server.process_manager.switch_to(value['id'],expected_running_id=value['expected_running_id'],acknowledged=True)
                    elif action=='projects/managed-start':
                        if set(value) != {'id','acknowledged'} or value['acknowledged'] is not True:
                            raise ProjectError('Invalid process start request')
                        result=self.server.process_manager.start(value['id'],acknowledged=True)
                    elif action=='projects/managed-stop':
                        if set(value) != {'id','acknowledged'} or value['acknowledged'] is not True:
                            raise ProjectError('Invalid process stop request')
                        result=self.server.process_manager.stop(value['id'],acknowledged=True)
                    elif action=='projects/managed-restart':
                        if set(value) != {'id','expected_pid','acknowledged'} or value['acknowledged'] is not True or type(value['expected_pid']) is not int or value['expected_pid'] <= 0:
                            raise ProjectError('Invalid explicit restart request')
                        result=self.server.process_manager.restart(value['id'],expected_pid=value['expected_pid'],acknowledged=True)
                    elif action=='projects/managed-apply':
                        if set(value) != {'id','acknowledged'} or value['acknowledged'] is not True:
                            raise ProjectError('Invalid apply-changes request')
                        result=self.server.process_manager.apply_changes(value['id'],acknowledged=True)
                    elif action=='settings/windows-startup':
                        if set(value) != {'id','enabled'} or type(value['enabled']) is not bool:
                            raise ProjectError('Invalid Windows startup setting')
                        result=set_windows_startup(value['id'],value['enabled'])
                    elif action=='settings/auto-restart':
                        if set(value) != {'enabled'} or type(value['enabled']) is not bool:
                            raise ProjectError('Invalid automatic-restart setting')
                        result=update_auto_restart_main(value['enabled'])
                    elif action=='settings/highlight-outputs':
                        if set(value)!={'enabled'} or type(value['enabled']) is not bool:
                            raise ProjectError('Invalid character output highlighting preference')
                        result=update_highlight_outputs(value['enabled'])
                    elif action=='settings/hotkey-view':
                        if set(value) != {'view'}:
                            raise ProjectError('Invalid hotkey view preference')
                        result = {'view': write_hotkey_view(value['view'])}
                    elif action=='settings/update':
                        result=update_preferences(value.get('language'),value.get('code_font'))
                    elif action=='settings/editor-reset':
                        if value:raise ProjectError('Editor reset takes no browser path')
                        result=set_editor_executable(None)
                    elif action=='settings/ahk-reset':
                        if set(value)!={'family'} or value['family'] not in ('v1','v2'):
                            raise ProjectError('Specify one AutoHotkey family; browser paths are prohibited')
                        result=set_ahk_executable(value['family'],None)
                    elif action=='settings/session':
                        toggle=value.get('restore_session')
                        pid=value.get('last_project_id')
                        view=value.get('last_view')
                        if view is not None and view not in ('home','project'):
                            raise ProjectError('Invalid session view')
                        if toggle is None and pid is None and view is None:
                            raise ProjectError('Missing session update')
                        if toggle is not None and type(toggle) is not bool:
                            raise ProjectError('Invalid restore-session value')
                        if pid is not None:
                            if not isinstance(pid,str) or not any(
                                p['id']==pid and p['state']=='ready' and p['family'] in ('v1','v2')
                                for p in list_projects()['projects']):
                                raise ProjectError('Cannot remember a missing or invalid project')
                        result=update_session(restore_session=toggle,last_project_id=pid,last_view=view)
                    elif action=='projects/snapshot-list':
                        if set(value) != {'id'}: raise ProjectError('Invalid snapshot list request')
                        result=list_snapshots(value['id'])
                    elif action=='projects/snapshot-create':
                        if set(value) != {'id','label'}: raise ProjectError('Invalid snapshot creation request')
                        result=create_snapshot(value['id'],value['label'])
                    elif action=='projects/snapshot-preview':
                        if set(value) != {'id','snapshot_id'}: raise ProjectError('Invalid snapshot preview request')
                        result=preview_snapshot(value['id'],value['snapshot_id'])
                    elif action=='projects/snapshot-open-file':
                        if set(value) != {'id','snapshot_id','file','change'}:
                            raise ProjectError('Invalid snapshot file-open request')
                        result=open_snapshot_comparison_file(value['id'],value['snapshot_id'],value['file'],value['change'])
                    elif action=='projects/snapshot-rename':
                        if set(value) != {'id','snapshot_id','expected_archive','label','acknowledged'} or value.get('acknowledged') is not True:
                            raise ProjectError('Snapshot rename requires explicit confirmation')
                        result=rename_snapshot(value['id'],value['snapshot_id'],value['expected_archive'],value['label'],acknowledged=True)
                    elif action=='projects/snapshot-delete':
                        if set(value) != {'id','snapshot_id','expected_archive','acknowledged'} or value.get('acknowledged') is not True:
                            raise ProjectError('Snapshot deletion requires explicit confirmation')
                        result=delete_snapshot(value['id'],value['snapshot_id'],value['expected_archive'],acknowledged=True)
                    elif action=='projects/snapshot-restore':
                        required = {'id','snapshot_id','expected_state','acknowledged'}
                        if (set(value) not in (required, required | {'stop_expected_pid'},
                                              required | {'stop_expected_pid','restart_after_restore'})
                            or value.get('acknowledged') is not True
                            or type(value.get('restart_after_restore',False)) is not bool):
                            raise ProjectError('Restore requires explicit confirmation and a matching preview')
                        if 'stop_expected_pid' in value:
                            expected_pid = value['stop_expected_pid']
                            if type(expected_pid) is not int or expected_pid <= 0:
                                raise ProjectError('Invalid explicit stop-and-restore request')
                            owned = self.server.process_manager.status()
                            if (owned['state'] != 'running' or owned['project_id'] != value['id']
                                or owned['pid'] != expected_pid):
                                raise ProjectError('The running project changed; review its status and try again')
                            # Check the exact archive/current-source token before stopping.
                            # The existing restore rechecks it AFTER stop, too (OnExit may write).
                            if preview_snapshot(value['id'],value['snapshot_id'])['restore_token'] != value['expected_state']:
                                raise ProjectError('Project or snapshot changed since preview; inspect again')
                            stopped = self.server.process_manager.stop(value['id'],acknowledged=True)
                            if stopped['state'] != 'stopped' or self.server.process_manager.running_id() is not None:
                                raise ProjectError('The managed Main did not stop; restore refused')
                        elif running_id == value['id']:
                            raise ProjectError('Stop the Map-managed Main before restoring this project')
                        # Stop + restore run under the SAME server project lock. Never
                        # trigger the writer auto-restart path for a successful restore.
                        committed_on_owned = False
                        # External AHK Main is never adopted or killed. Fail closed
                        # when a real Windows window can be identified.
                        if os.name == 'nt':
                            from project_process_manager import _safe_project, _windows_script_exists
                            _, _, _, main_path = _safe_project(value['id'],require_selected=False)
                            if _windows_script_exists(main_path):
                                raise ProjectError('An AutoHotkey Main appears to be running outside the Map; close it before restoring')
                        result=restore_snapshot(value['id'],value['snapshot_id'],value['expected_state'],acknowledged=True)
                        # Restore is already committed. A failed optional launch MUST NOT
                        # turn it into a failed restore ACK or invite a second restore.
                        if value.get('restart_after_restore') is True:
                            try:
                                started=self.server.process_manager.start(value['id'],acknowledged=True,
                                    require_selected=False, confirm_running=True)
                                if started['state'] != 'running' or started['project_id'] != value['id']:
                                    raise ProjectError('Restored Main exited immediately; check the script')
                                result['restart']={'state':'started'}
                            except (ProjectError, OSError, ValueError, RuntimeError) as exc:
                                _notify_launch_failure(exc)
                                result['restart']={'state':'failed','message':str(exc)[:2000]}
                    elif action=='projects/snapshot-verify':
                        if set(value) != {'id','snapshot_id'}: raise ProjectError('Invalid snapshot verification request')
                        result=verify_snapshot(value['id'],value['snapshot_id'])
                    elif action=='projects/check-name':
                        from project_store import check_project_name
                        result=check_project_name(value.get('name'))
                        return self._json({'ok': True, **result})
                    elif action=='projects/analyze':
                        result=analyze_project(value.get('id'))
                    elif action=='projects/context-apps':
                        if set(value) != {'id'}:
                            raise ProjectError('Invalid context inventory request')
                        result=list_context_apps(value['id'])
                    elif action=='projects/context-create':
                        if set(value) != {'id','exe','name','main_hash','acknowledged'} or value.get('acknowledged') is not True:
                            raise ProjectError('Invalid context creation request')
                        result=create_context(value['id'],exe=value['exe'],name=value['name'],
                                              main_hash=value['main_hash'],acknowledged=True)
                    elif action=='projects/include-scan':
                        result=include_inventory(value.get('id'))
                    elif action in ('projects/include-add','projects/include-sync'):
                        result=include_add(value.get('id'),main_hash=value.get('main_hash'),
                                           selected=value.get('files'),
                                           removed=value.get('removed') if action=='projects/include-sync' else None,
                                           acknowledged=value.get('acknowledged') is True,
                                           interpreter=resolve_v1_executable())
                    elif action=='projects/include-upload':
                        result=include_upload(value.get('id'), main_hash=value.get('main_hash'),
                                              uploads=value.get('files'), acknowledged=value.get('acknowledged') is True,
                                              interpreter=resolve_v1_executable())
                    elif action=='projects/v2-include-scan':
                        result=include_inventory_v2(value.get('id'))
                    elif action=='projects/v2-include-sync':
                        result=include_sync_v2(value.get('id'), main_hash=value.get('main_hash'),
                                               selected=value.get('files'), removed=value.get('removed'),
                                               acknowledged=value.get('acknowledged') is True)
                    elif action=='projects/v2-include-upload':
                        result=include_upload_v2(value.get('id'), main_hash=value.get('main_hash'),
                                                 uploads=value.get('files'),
                                                 acknowledged=value.get('acknowledged') is True)
                    elif action=='projects/hotkey-write':
                        # This is the only editable legacy operation exposed in
                        # Step 03. Every source range/hash is verified against
                        # the project under the global project lock before commit.
                        operation=value.get('op')
                        if operation == 'add':
                            result=add_static_hotkey(
                                value.get('id'), source=value.get('file'),
                                context=value.get('context'),
                                source_file_hash=value.get('source_file_hash'),
                                encoded_payload=value.get('payload'),
                                action_name=value.get('action_name'),
                                interpreter=resolve_v1_executable())
                        elif operation == 'add-new':
                            result=add_new_static_hotkey(
                                value.get('id'), folder=value.get('folder'),
                                filename=value.get('name'), context=value.get('context'),
                                include=value.get('include'),
                                main_source_hash=value.get('main_source_hash'),
                                encoded_payload=value.get('payload'),
                                action_name=value.get('action_name'),
                                interpreter=resolve_v1_executable())
                        elif operation in ('edit','delete'):
                            result=update_static_hotkey(
                                value.get('id'), op=operation,
                                source=value.get('file'),
                                start_line=value.get('start_line'),
                                end_line=value.get('end_line'),
                                source_hash=value.get('source_hash'),
                                source_file_hash=value.get('source_file_hash'),
                                encoded_payload=value.get('payload') if operation=='edit' else None,
                                action_name=value.get('action_name') if operation=='edit' else None,
                                interpreter=resolve_v1_executable())
                        else:
                            raise ProjectError('Unsupported hotkey operation')
                    elif action=='projects/native-remap-write':
                        from core.native_remaps import write
                        pid=value.get('id')
                        entry=next((e for e in _read_registry()['projects'] if e['id']==pid),None)
                        if entry is None:raise ProjectError('Project unavailable')
                        result=write(pid,{k:v for k,v in value.items() if k!='id'},interpreter=resolve_v1_executable() if _project(entry)['family']=='v1' else None)
                    elif action=='projects/visual-output-write':
                        from core.visual_custom_outputs import write
                        pid=value.get('id')
                        entry=next((e for e in _read_registry()['projects'] if e['id']==pid),None)
                        if entry is None:raise ProjectError('Project unavailable')
                        result=write(pid,{k:v for k,v in value.items() if k!='id'},interpreter=resolve_v1_executable() if _project(entry)['family']=='v1' else None)
                    elif action=='projects/keymap-output-write':
                        result=update_keymap_outputs(value.get('id'),
                            physical_id=value.get('physical_id'),
                            keyboard_id=value.get('keyboard_id'),
                            keyboard_layout_hash=value.get('keyboard_layout_hash'),
                            source_file_hash=value.get('source_file_hash'),
                            payload=value.get('payload'),
                            interpreter=resolve_v1_executable())
                    elif action=='projects/v2-keymap-output-write':
                        # C70: the new combined editor sends two extra pinned
                        # custom hashes. Keep the pre-C70 standard-only HTTP
                        # contract compatible, but the combined writer itself
                        # rejects missing custom source hashes on mixed writes.
                        base={'id','physical_id','keyboard_id','keyboard_layout_hash',
                              'source_file_hash','main_sha256','payload'}
                        if set(value) not in (base,base|{'custom_sha256','custom_layer_sha256'}):
                            raise ProjectError('Invalid AHK v2 output request')
                        result=write_v2_physical_outputs(value.get('id'),
                            physical_id=value.get('physical_id'),keyboard_id=value.get('keyboard_id'),
                            keyboard_layout_hash=value.get('keyboard_layout_hash'),
                            source_file_hash=value.get('source_file_hash'),
                            main_sha256=value.get('main_sha256'),payload=value.get('payload'),
                            custom_sha256=value.get('custom_sha256'),
                            custom_layer_sha256=value.get('custom_layer_sha256'))
                    elif action=='projects/v2-hotstring-preview':
                        # Backend contract only: never turn on an editor from
                        # presence of this endpoint alone. No AHK execution.
                        if set(value) != {'id'}:
                            raise ProjectError('Unexpected v2 hotstring preview parameters')
                        result=preview_v2_managed_hotstrings(value.get('id'))
                    elif action=='projects/v2-hotstring-write':
                        permitted={'id','op','main_sha256','abbreviation',
                                   'replacement','source_sha256','new_abbreviation','section','canonical_sha256','kind','require_ending'}
                        if set(value)-permitted or not {'id','op','main_sha256','abbreviation'} <= set(value):
                            raise ProjectError('Invalid managed v2 hotstring request')
                        result=change_v2_plain_hotstring(
                            value.get('id'),op=value.get('op'),
                            main_sha256=value.get('main_sha256'),
                            abbreviation=value.get('abbreviation'),
                            replacement=value.get('replacement'),
                            source_sha256=value.get('source_sha256'),
                            new_abbreviation=value.get('new_abbreviation'),
                            section=value.get('section', 'Senza sezione'), canonical_sha256=value.get('canonical_sha256'), kind=value.get('kind','text'), require_ending=value.get('require_ending'))
                    elif action=='projects/v1-file-create':
                        if set(value)!={'id','folder','name','include','main_sha256'}:
                            raise ProjectError('Invalid v1 standalone file creation request')
                        result=create_v1_user_file(value['id'],folder=value['folder'],
                            filename=value['name'],include=value['include'],
                            main_sha256=value['main_sha256'],interpreter=resolve_v1_executable())
                    elif action=='projects/v2-file-create':
                        if set(value)!={'id','folder','name','include','main_sha256'}:
                            raise ProjectError('Invalid v2 standalone file creation request')
                        result=create_v2_user_file(value['id'],folder=value['folder'],
                            filename=value['name'],include=value['include'],main_sha256=value['main_sha256'])
                    elif action=='projects/v2-static-hotkey-write':
                        if set(value)!={'id','op','file','line','main_sha256','source_sha256','block_sha256','code'}:
                            raise ProjectError('Invalid v2 static hotkey request')
                        result=write_static_hotkey(value['id'],op=value['op'],source=value['file'],
                            line=value['line'],main_sha256=value['main_sha256'],
                            source_sha256=value['source_sha256'],block_sha256=value['block_sha256'],code=value['code'])
                    elif action=='projects/v2-file-hotkey-write':
                        allowed={'id','op','main_sha256','file','source_sha256',
                                 'folder','name','include','context','code','action_name','old_trigger'}
                        if (set(value)-allowed or not {'id','op','main_sha256','include','context','code','action_name'}<=set(value)):
                            raise ProjectError('Invalid v2 file hotkey parameters')
                        result=write_file_hotkey(value.get('id'),op=value.get('op'),
                            main_sha256=value.get('main_sha256'),source=value.get('file'),
                            source_sha256=value.get('source_sha256'),folder=value.get('folder'),
                            filename=value.get('name'),include=value.get('include'),
                            context=value.get('context'),code=value.get('code'),
                            action_name=value.get('action_name'),old_trigger=value.get('old_trigger'))
                    elif action=='projects/v2-hotkey-preview':
                        if set(value) != {'id'}:
                            raise ProjectError('Unexpected v2 hotkey preview parameters')
                        result=preview_v2_managed_hotkeys(value.get('id'))
                    elif action=='projects/v2-hotkey-write':
                        allowed={'id','op','main_sha256','source_sha256','trigger','text','old_trigger','kind','code'}
                        if set(value)-allowed or not {'id','op','main_sha256','source_sha256'} <= set(value):
                            raise ProjectError('Invalid managed v2 hotkey request')
                        result=change_v2_managed_hotkey(value.get('id'),op=value.get('op'),
                            main_sha256=value.get('main_sha256'),source_sha256=value.get('source_sha256'),
                            trigger=value.get('trigger'),text=value.get('text'),
                            old_trigger=value.get('old_trigger'),
                            kind=value.get('kind','text'),code=value.get('code'))
                    elif action=='projects/snippet-write':
                        if 'source' in value:
                            from core.external_snippets import change_external
                            if set(value)-{'id','op','source','source_file_hash','main_sha256','old_trigger','trigger','kind','content','require_ending'}:
                                raise ProjectError('Invalid external snippet request')
                            pid=_id(value.get('id'))
                            entry=next((p for p in _read_registry()['projects'] if p['id']==pid),None)
                            if entry is None or _project(entry).get('state')!='ready':
                                raise ProjectError('Unknown or invalid project')
                            result=change_external(pid,source=value.get('source'),
                                source_file_hash=value.get('source_file_hash'),main_sha256=value.get('main_sha256'),
                                op=value.get('op'),old_trigger=value.get('old_trigger'),trigger=value.get('trigger'),
                                kind=value.get('kind'),content=value.get('content'),require_ending=value.get('require_ending'),
                                interpreter=resolve_v1_executable() if _project(entry)['family']=='v1' else None)
                        else:
                            result=update_snippet(value.get('id'), op=value.get('op'),
                                source_file_hash=value.get('source_file_hash'),
                                old_trigger=value.get('old_trigger'), section=value.get('section'),
                                trigger=value.get('trigger'),kind=value.get('kind'),
                                content=value.get('content'),options=value.get('options'),
                                interpreter=resolve_v1_executable())
                    elif action=='projects/device-select':
                        pid=_id(value.get('id'))
                        entry=next((p for p in _read_registry()['projects'] if p['id']==pid),None)
                        if entry is None or _project(entry).get('state')!='ready':
                            raise ProjectError('Unknown or invalid project')
                        selector=select_v2_hardware if _project(entry)['family']=='v2' else choose_active_device
                        result=selector(pid,kind=value.get('kind'),
                            layout_id=value.get('layout_id'),expected_id=value.get('expected_id'))
                    elif action=='projects/layout-write':
                        pid=_id(value.get('id'))
                        entry=next((p for p in _read_registry()['projects'] if p['id']==pid),None)
                        if entry is None or _project(entry).get('state')!='ready':
                            raise ProjectError('Unknown or invalid project')
                        if _project(entry)['family']=='v2':
                            if value.get('mode')=='save-as':
                                result=save_v2_hardware_as(pid,kind=value.get('kind'),
                                    source_id=value.get('source_id'),source_hash=value.get('source_hash'),
                                    payload=value.get('payload'))
                            else:
                                result=save_existing_v2_hardware(pid,kind=value.get('kind'),
                                    mode=value.get('mode'),source_id=value.get('source_id'),
                                    source_hash=value.get('source_hash'),payload=value.get('payload'))
                        elif value.get('mode')=='save-as':
                            result=save_layout_as(value.get('id'),
                                kind=value.get('kind'), source_id=value.get('source_id'),
                                source_hash=value.get('source_hash'),payload=value.get('payload'),
                                interpreter=resolve_v1_executable())
                        else:
                            result=save_existing_layout(value.get('id'),
                                kind=value.get('kind'),mode=value.get('mode'),
                                source_id=value.get('source_id'),source_hash=value.get('source_hash'),
                                payload=value.get('payload'),interpreter=resolve_v1_executable())
                    elif action=='projects/layout-remove':
                        pid=_id(value.get('id'))
                        entry=next((p for p in _read_registry()['projects'] if p['id']==pid),None)
                        if entry is None or _project(entry).get('state')!='ready':
                            raise ProjectError('Unknown or invalid project')
                        if _project(entry)['family']=='v2':
                            result=delete_v2_hardware(pid,kind=value.get('kind'),
                                layout_id=value.get('layout_id'),source_hash=value.get('source_hash'),
                                expected_active_id=value.get('expected_active_id'))
                        else:
                            result=delete_existing_layout(pid,
                                kind=value.get('kind'),layout_id=value.get('layout_id'),
                                source_hash=value.get('source_hash'),
                                expected_active_id=value.get('expected_active_id'),
                                interpreter=resolve_v1_executable())
                    elif action=='projects/layout-create':
                        # AHK language is immutable per project. Hardware JSON
                        # shares one original modal/geometry model, but the
                        # respective transaction validators MUST remain distinct.
                        pid=_id(value.get('id'))
                        entry=next((p for p in _read_registry()['projects'] if p['id']==pid),None)
                        if entry is None or _project(entry).get('state')!='ready':
                            raise ProjectError('Unknown or invalid project')
                        fields=dict(kind=value.get('kind'),template_id=value.get('template_id'),
                            template_hash=value.get('template_hash'),profile_id=value.get('profile_id'),
                            modifier_style=value.get('modifier_style','windows'),
                            name=value.get('name'),layout_id=value.get('layout_id'),payload=value.get('payload'))
                        if _project(entry)['family']=='v2':
                            result=create_first_v2_layout(pid,**fields)
                        else:
                            result=create_layout_from_template(pid,**fields,
                                interpreter=resolve_v1_executable())
                    elif action=='projects/forget-unavailable':
                        if set(value)!={'id','name'}:
                            raise ProjectError('Invalid forget request')
                        result=forget_unavailable_project(value['id'],value['name'])
                    elif action=='projects/delete':
                        result=delete_project(value.get('id'), value.get('name'))
                    elif action=='projects/open-folder':
                        result=open_project_folder(value.get('id'))
                    elif action=='projects/open-source':
                        if set(value) not in ({'id','file'}, {'id','file','line'}):
                            raise ProjectError('Invalid source-open request')
                        if 'line' in value and (type(value['line']) is not int or not 1<=value['line']<=2147483647):
                            raise ProjectError('Invalid source line')
                        result=open_project_source(value.get('id'),value.get('file'),value.get('line'))
                    elif action=='projects/settings':
                        from project_settings import save_content, startup_effect
                        from project_tray import settings
                        if 'tray_open_map' in value and type(value['tray_open_map']) is not bool:
                            raise ProjectError('Invalid tray menu setting')
                        if set(value)-{'tray_open_map'}!={'id','name','tray_tooltip','expected_token','startup_enabled','expected_startup_id','expected_pid','restart_confirmed'}:
                            raise ProjectError('Invalid project settings request')
                        if (value['startup_enabled'] is not None and type(value['startup_enabled']) is not bool or
                            type(value['restart_confirmed']) is not bool or
                            value['expected_pid'] is not None and (type(value['expected_pid']) is not int or value['expected_pid']<=0)):
                            raise ProjectError('Invalid project settings request')
                        pid=_id(value['id'])
                        entry=next((e for e in _read_registry()['projects'] if e['id']==pid),None)
                        if entry is None: raise ProjectError('Project not registered')
                        old=_project(entry)
                        if old.get('state')!='ready': raise ProjectError('Project not usable')
                        status=self.server.process_manager.status()
                        actual=status['pid'] if status.get('project_id')==pid and status['state']=='running' else None
                        if actual!=value['expected_pid']:
                            raise ProjectError('Managed process changed; reopen the dialog')
                        from project_store import _name
                        rename=old['name']!=_name(value['name'])
                        tooltip_changed=settings(value['tray_tooltip'])!=old['tray_tooltip']
                        menu_changed=value.get('tray_open_map',old['tray_open_map'])!=old['tray_open_map']
                        if actual and rename and value['restart_confirmed'] is not True:
                            raise ProjectError('Confirm the managed restart before renaming')
                        # Reject stale startup intent before source commit. The shortcut itself
                        # is still checked by the dedicated Windows ownership implementation.
                        if value['startup_enabled'] is not None and (read_preferences() or {}).get('windows_startup_project_id')!=value['expected_startup_id']:
                            raise ProjectError('Windows startup setting changed; reopen the dialog')
                        result=save_content(pid,value['name'],value['tray_tooltip'],value['expected_token'],tray_open_map=value.get('tray_open_map'))
                        # A committed source/metadata transaction must never return a false failed ACK.
                        if value['startup_enabled'] is not None:
                            try:
                                startup_effect(pid,value['startup_enabled'],value['expected_startup_id'])
                            except (ProjectError,OSError,RuntimeError) as exc:
                                result['startup_error']=str(exc)
                        if actual and (rename or tooltip_changed or menu_changed):
                            self.server.process_manager.mark_committed_change(pid)
                            try:
                                auto=rename or (read_preferences() or {}).get('auto_restart_main') is True
                                if auto:
                                    self.server.process_manager.restart(pid,expected_pid=actual,acknowledged=True)
                                    apply_feedback={'state':'restarted'}
                                else: apply_feedback={'state':'pending'}
                            except (ProjectError,OSError,RuntimeError) as exc:
                                _notify_launch_failure(exc)
                                apply_feedback={'state':'failed','message':str(exc)}
                    elif action=='projects/create':
                        from project_settings import startup_effect
                        if set(value)-{'name','family','tray_tooltip','tray_open_map','startup_enabled','expected_startup_id'} or ('startup_enabled' in value and type(value['startup_enabled']) is not bool):
                            raise ProjectError('Invalid project creation settings')
                        if value.get('startup_enabled') and (read_preferences() or {}).get('windows_startup_project_id')!=value.get('expected_startup_id'):
                            raise ProjectError('Windows startup setting changed; reopen the dialog')
                        result=create_project(value.get('name'),value.get('family'),tray_tooltip=value.get('tray_tooltip'),tray_open_map=value.get('tray_open_map',True))
                        if value.get('startup_enabled'):
                            try:
                                startup_effect(result['id'],True,value.get('expected_startup_id'))
                            except (ProjectError,OSError,RuntimeError) as exc:
                                result['startup_error']=str(exc)
                    elif action=='projects/select':
                        result=select_project(value.get('id'))
                    elif action=='projects/rename':
                        result=rename_project(value.get('id'),value.get('name'))
                    else:
                        result=import_legacy(value.get('path'),value.get('name'),value.get('family'))
                    # Only successful content writes, rename and restore advance the local timestamp.
                    # Never turn a committed writer into a failed ACK because metadata failed.
                    if (action.startswith('projects/') and action not in read_actions
                        and action not in ('projects/create','projects/delete','projects/forget-unavailable','projects/import-legacy') and value.get('id')):
                        try:
                            activity={'id':value['id'],'modified_at':record_project_change(value['id'])}
                        except (ProjectError, OSError, ValueError):
                            activity_error=True
                    if committed_on_owned:
                        self.server.process_manager.mark_committed_change(running_id)
                        try:
                            auto=(read_preferences() or {}).get('auto_restart_main') is True
                        except ProjectError as exc:
                            # Even a corrupted preferences file is NOT a failed
                            # writer commit. Preserve success and pending state.
                            apply_feedback={'state':'failed','message':str(exc)[:320]}
                        else:
                            if auto:
                                try:
                                    self.server.process_manager.apply_changes(running_id, acknowledged=True)
                                    apply_feedback={'state':'restarted'}
                                except ProjectError as exc:
                                    _notify_launch_failure(exc)
                                    # The WRITE was committed. Never retry
                                    # blindly or roll back a valid transaction.
                                    apply_feedback={'state':'failed','message':str(exc)[:320]}
                            else:
                                apply_feedback={'state':'pending'}
            # Never expose a private installed-program absolute path to browser JSON.
            if action in ('settings/update','settings/session','settings/auto-restart','settings/highlight-outputs','settings/windows-startup'):
                result={**result,'editor_name':PureWindowsPath(result['editor_executable']).stem if result.get('editor_executable') else None}
                result.pop('editor_executable',None)
                for key in ('ahk_v1_executable','ahk_v2_executable'):
                    result[key.replace('executable','name')]=PureWindowsPath(result[key]).name if result.get(key) else None
                    result.pop(key,None)
            response={'ok':True,'project':result}
            if activity is not None: response['activity']=activity
            if activity_error: response['activity_error']=True
            if apply_feedback is not None:
                response['apply']=apply_feedback
                response['process']=self.server.process_manager.status()
            self._json(response)
        except (ProjectError, ValueError, TypeError, KeyError, OSError, RuntimeError,
                json.JSONDecodeError, __import__('zipfile').BadZipFile) as e:
            if action == 'projects/snapshot-restore' and not isinstance(e, ProjectError):
                # Restore errors must be actionable inside the still-open modal.
                # The archive validation errors remain ProjectError; an OSError
                # here indicates a filesystem/locking failure, not bad input.
                if isinstance(e, OSError):
                    detail = getattr(e, 'strerror', None) or str(e)
                    error = 'Restore filesystem operation failed: ' + str(detail)
                else:
                    error = 'Restore failed (' + type(e).__name__ + '): ' + str(e)
            else:
                error = str(e) if isinstance(e, ProjectError) else 'Invalid request or project archive'
            response={'error':error}
            notified = _notify_launch_failure(e)
            if action == 'projects/managed-restart':
                if notified:
                    response['launch_notified'] = True
                elif getattr(e, 'ahk_diagnostic', None):
                    from core.ahk_validation_diagnostic import for_restart_client
                    response['ahk_diagnostic'] = for_restart_client(e.ahk_diagnostic)
            self._json(response,400)

    def _file(self, path, mime):
        try:
            content=path.read_bytes()
        except OSError:
            return self._send(500, b"Missing app resource", "text/plain; charset=utf-8")
        return self._send(200,content,mime)

    def _json(self, payload, status=200):
        return self._send(status,json.dumps(payload,ensure_ascii=False).encode("utf-8"),"application/json; charset=utf-8")

    def _send(self, status, content, mime, extra=None):
        self.send_response(status)
        self.send_header("Content-Type",mime)
        for header,value in (extra or {}).items():
            self.send_header(header,value)
        self.send_header("Content-Length",str(len(content)))
        if not extra or 'Cache-Control' not in extra:
            self.send_header("Cache-Control","no-store")
        if not extra or 'X-Content-Type-Options' not in extra:
            self.send_header("X-Content-Type-Options","nosniff")
        preview = bool(extra and extra.get('Content-Security-Policy','').startswith('sandbox allow-scripts;'))
        self.send_header("X-Frame-Options","SAMEORIGIN" if preview else "DENY")
        self.send_header("Referrer-Policy","no-referrer")
        if not preview:
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(content)


class LocalServer(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False
    def __init__(self, token):
        super().__init__(("127.0.0.1",0), ShellHandler)
        self.instance_token = token
        self.project_lock = threading.RLock()
        self.picker_lock = threading.Lock()  # All editor/v1/v2 pickers share one gate.
        self.shutdown_pending = False  # set only under project_lock; A6 ACK/start race guard
        self.process_manager = ManagedProjects()  # exact Popen handle, never a scanned PID


def _local_control_opener():
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())


def existing_instance_url():
    """Use only same-install, live, nonce-verified server. Never trust stale state."""
    try:
        info=json.loads((RUNTIME_STATE / "instance.json").read_text(encoding="utf-8"))
        if info.get("installation_digest") != ROOT_DIGEST:
            return None
        token=info.get("token")
        port=info.get("port")
        if not isinstance(token,str) or not re.fullmatch(r'[a-f0-9]{48}',token) or type(port) is not int or not (0<port<=65535):
            return None
        probe=f"http://127.0.0.1:{port}/health/{token}"
        with _local_control_opener().open(probe, timeout=0.8) as response:
            details=json.loads(response.read(1024))
        if details.get("installation_digest") != ROOT_DIGEST or not details.get("ready"):
            return None
        return f"http://127.0.0.1:{port}/app/{token}/"
    except (OSError, urllib.error.URLError, ValueError, KeyError, TypeError, AttributeError, TimeoutError):
        return None


def show_fatal_error(error, app_root=APP_ROOT):
    try:
        log=Path(app_root) / "data" / "logs" / "launcher.log"
        log.parent.mkdir(parents=True,exist_ok=True)
        with log.open("a",encoding="utf-8") as handle:
            handle.write("\n--- Startup error ---\n")
            traceback.print_exception(type(error),error,error.__traceback__,file=handle)
        message=f"AutoHotkey Map could not start.\n\n{error}\n\nDetails: {log}"
    except Exception:
        message=f"AutoHotkey Map could not start:\n{error}"
    if os.name == "nt" and "--windows-startup" not in sys.argv:
        ctypes.windll.user32.MessageBoxW(None, message, "AutoHotkey Map", 0x10)
    elif '--windows-startup' not in sys.argv:
        print(message,file=sys.stderr)
    elif isinstance(error, LaunchError) and _is_windows():
        # Login has no live server after a failed launch. Show before exiting.
        _show_launch_failure(error)
    # Other headless Windows login errors have been recorded in launcher.log.
    # pythonw.exe has no stderr handle; never spawn a console to report them.


def _start_windows_login_project(server):
    """Trusted headless login path only. Never accept a project ID from CLI/HTTP.

    The same shell that owns the HTTP server also owns the Popen handle; it
    continues running after this call and maintains Stop/Apply ownership.
    """
    if not _is_windows():
        raise RuntimeError('Windows startup is supported only on Windows')
    settings=read_preferences()
    status=startup_status(settings, verify_link=True)
    pid=status.get('project_id')
    if not pid:
        raise RuntimeError('No verified Windows startup entry is configured')
    with server.project_lock:
        server.process_manager.start(pid, acknowledged=True, require_selected=False)


def request_managed_restart(expected_pid: int):
    """One authenticated request to the existing same-installation shell only.

    Never start a shell, navigate, adopt a PID or retry a possibly committed POST.
    The server checks project identity and the retained Popen PID under its lock.
    """
    from urllib.parse import urlsplit
    if type(expected_pid) is not int or expected_pid <= 0:
        raise ProjectError('Invalid expected managed PID')
    url = existing_instance_url()
    if not url or not re.fullmatch(r'http://127\.0\.0\.1:[0-9]+/app/[a-f0-9]{48}/', url):
        raise ProjectError('No active Map session for this installation')
    opener = _local_control_opener()
    try:
        with opener.open(url+'status.json', timeout=15) as response:
            process=json.loads(response.read(2*1024*1024)).get('process',{})
        if process.get('state')!='running' or process.get('pid')!=expected_pid or not process.get('project_id'):
            raise ProjectError('No Map-owned process matches the requested PID')
        payload={'id':process['project_id'],'expected_pid':expected_pid,'acknowledged':True}
        origin='http://'+urlsplit(url).netloc
        req=urllib.request.Request(url+'projects/managed-restart',data=json.dumps(payload).encode('utf-8'),
            headers={'Content-Type':'application/json','Origin':origin,'X-AHKMap-Control':'close'},method='POST')
        with opener.open(req,timeout=120) as response:
            result=json.loads(response.read(1024*1024))
        fresh=result.get('project',{})
        if result.get('ok') is not True or fresh.get('state')!='running' or fresh.get('project_id')!=payload['id'] or fresh.get('pid')==expected_pid:
            raise ProjectError('Unverifiable restart result; check Map status before retrying')
    except urllib.error.HTTPError as exc:
        try:
            response=json.loads(exc.read(160*1024))
            detail=response.get('error','Restart rejected')
        except (ValueError,OSError,AttributeError):
            detail='Restart rejected';response={}
        error=ProjectError(str(detail)[:800])
        error.launch_notified = response.get('launch_notified') is True
        diagnostic=response.get('ahk_diagnostic')
        if isinstance(diagnostic,dict) and isinstance(diagnostic.get('text'),str) and type(diagnostic.get('exit_code')) is int:
            error.ahk_diagnostic=diagnostic
        raise error from None
    except ProjectError:
        raise
    except (OSError,ValueError,TypeError,AttributeError) as exc:
        raise ProjectError('Restart result unavailable; check Map status before retrying') from None


def _launch_message(error):
    try:
        language = (read_preferences() or {}).get('language', 'en-US')
        labels = json.loads((LOCALES / (language + '.json')).read_text('utf-8'))
    except (OSError, ProjectError, ValueError, TypeError):
        labels = {}
    title = 'AutoHotkey Map — ' + labels.get('launch_error_title', 'Main launch failed')
    diagnostic = getattr(error, 'ahk_diagnostic', None)
    if not diagnostic:
        return title, labels.get('launch_error_intro', 'Could not start Main. Check the project and interpreter.') + '\n\n' + str(error)
    intro = labels.get('launch_validation_intro', 'AutoHotkey reported a problem during validation. Main was not started.')
    detail = diagnostic['text'] or labels.get('launch_no_output', 'AutoHotkey returned no diagnostic text.')
    code = labels.get('launch_exit_code', 'Interpreter exit code') + ': ' + str(diagnostic['exit_code'])
    if diagnostic.get('truncated'):
        code += ' ' + labels.get('launch_truncated', '(output truncated)')
    return title, intro + '\n' + code + '\n\n' + detail


def _raise_launch_dialog(user, hwnd, title):
    """Match only the visible Windows dialog created by the reporting thread."""
    if not user.IsWindowVisible(hwnd):
        return False
    name = ctypes.create_unicode_buffer(32)
    user.GetClassNameW(hwnd, name, len(name))
    if name.value != '#32770':
        return False
    caption = ctypes.create_unicode_buffer(len(title) + 2)
    user.GetWindowTextW(hwnd, caption, len(caption))
    if caption.value != title:
        return False
    if user.GetForegroundWindow() != hwnd:
        # HWND_TOPMOST, no move/resize/activation, asynchronous across queues.
        user.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x4000 | 0x13)
        user.SetForegroundWindow(hwnd)  # Windows may decline keyboard focus.
    return True


def _request_dialog_front(thread_id, title, closed):
    """One bounded request after MessageBoxW creates the window. Never steal input."""
    from ctypes import wintypes as w
    try:
        user = ctypes.WinDLL('user32')
        callback = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        user.EnumThreadWindows.argtypes = [w.DWORD, callback, w.LPARAM]
        user.IsWindowVisible.argtypes = [w.HWND]
        user.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
        user.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
        user.GetForegroundWindow.restype = w.HWND
        user.SetWindowPos.argtypes = [w.HWND, w.HWND] + [ctypes.c_int] * 4 + [w.UINT]
        user.SetForegroundWindow.argtypes = [w.HWND]

        found = False

        @callback
        def visit(hwnd, unused):
            nonlocal found
            if closed.is_set():
                return False
            found = _raise_launch_dialog(user, hwnd, title)
            return not found

        for _ in range(4):
            if closed.wait(0.12):
                return
            user.EnumThreadWindows(thread_id, visit, 0)
            if found:
                return
    except (AttributeError, OSError):
        pass  # The standard message box flags still apply.


def _launch_dialog(title, message):
    closed = threading.Event()
    try:
        threading.Thread(target=_request_dialog_front,
                         args=(threading.get_native_id(), title, closed),
                         name='ahkmap-dialog-front', daemon=True).start()
    except RuntimeError:
        pass
    try:
        # MB_ICONERROR | MB_SETFOREGROUND | MB_TOPMOST
        ctypes.windll.user32.MessageBoxW(None, message, title, 0x10 | 0x10000 | 0x40000)
    finally:
        closed.set()


def _show_launch_failure(error):
    title, message = _launch_message(error)
    _launch_dialog(title, message)


def _notify_launch_failure(error):
    # Never hold the project lock or an HTTP response open for a modal dialog.
    if not isinstance(error, LaunchError) or not _is_windows():
        return False
    try:
        threading.Thread(target=_show_launch_failure, args=(error,),
                         name='ahkmap-launch-error', daemon=True).start()
    except RuntimeError:
        return False
    return True


def show_restart_error(error):
    if getattr(error, 'ahk_diagnostic', None):
        title, message = _launch_message(error)
    else:
        title='AutoHotkey Map'
        try:
            language=(read_preferences() or {}).get('language','en-US')
            label=json.loads((LOCALES / (language+'.json')).read_text('utf-8'))['process_restart_failed']
        except Exception:
            label='Could not restart the managed Main. Check Map status before retrying.'
        message=label+'\n\n'+str(error)
    if os.name=='nt':
        _launch_dialog(title, message)
    else:
        print(message,file=sys.stderr)


def show_restart_notification(error=None):
    """Always show the full failure dialog, independently of tray success."""
    try:
        language=(read_preferences() or {}).get('language','en-US')
        labels=json.loads((LOCALES / (language+'.json')).read_text('utf-8'))
        message=labels['process_restart_failed' if error is not None else 'process_manager_restarted']
    except Exception:
        message=('Could not restart the managed Main. Check Map status before retrying.'
                 if error is not None else 'Managed Main restarted.')
    def notify():
        try:
            from restart_notification import tray_notification
            tray_notification('AutoHotkey Map',message,error=error is not None)
        except Exception:
            pass
    if error is None:
        notify();return
    # Shell_NotifyIcon pumps messages for a short lifetime. Run it beside the
    # modal dialog so the latter is immediate, then join before client exit.
    worker=threading.Thread(target=notify,name='ahkmap-restart-notification')
    worker.start()
    try:show_restart_error(error)
    finally:worker.join()


def run(argv=None):
    parser=argparse.ArgumentParser(description="AutoHotkey Map Step 02 project shell")
    parser.add_argument("--no-browser",action="store_true",help="Headless smoke test")
    parser.add_argument("--windows-startup",action="store_true",help="Windows login start (headless; configured project only)")
    parser.add_argument("--restart-managed",action="store_true",help="Restart the already owned Main without opening a browser")
    parser.add_argument("--expected-pid",type=int,help="PID of the already owned Main; comparison only")
    parser.add_argument("--notify-restart",action="store_true",help="Show native tray feedback after the managed restart result")
    args=parser.parse_args(argv)
    if args.notify_restart and not args.restart_managed:
        parser.error('--notify-restart requires --restart-managed')
    if args.restart_managed:
        if args.no_browser or args.windows_startup or not args.expected_pid or args.expected_pid<=0:
            parser.error('--restart-managed requires --expected-pid and no startup flags')
        try:
            request_managed_restart(args.expected_pid)
            if args.notify_restart:
                show_restart_notification()
            return 0
        except ProjectError as exc:
            if getattr(exc, 'launch_notified', False):
                return 1
            if args.notify_restart:
                show_restart_notification(exc)
            else:
                show_restart_error(exc)
            return 1
    if args.expected_pid is not None:
        parser.error('--expected-pid requires --restart-managed')
    with InstallationLock(RUNTIME_STATE / "instance.lock") as lock:
        if not lock.acquired:
            import time
            for _ in range(25):
                url=existing_instance_url()
                if url:
                    if not (args.no_browser or args.windows_startup):
                        webbrowser.open(url)
                    return 0
                time.sleep(0.12)
            raise RuntimeError("Another instance holds this installation's lock but its server is not responding. Check data/logs/launcher.log")
        token=secrets.token_hex(24)
        server=LocalServer(token)
        info={"installation_digest":ROOT_DIGEST,"port":server.server_port,"token":token,"pid":os.getpid()}
        instance_file=RUNTIME_STATE / "instance.json"
        _atomic_json_write(instance_file, info)
        url=f"http://127.0.0.1:{server.server_port}/app/{token}/"
        try:
            if args.windows_startup:
                _start_windows_login_project(server)
            if not (args.no_browser or args.windows_startup):
                if not webbrowser.open(url):
                    raise RuntimeError("No browser could be launched. Install a supported browser or open the URL manually")
            server.serve_forever(poll_interval=0.25)
        except KeyboardInterrupt:
            return 0
        finally:
            server.server_close()
            try:
                current=json.loads(instance_file.read_text(encoding="utf-8"))
                if current.get("token")==token:
                    instance_file.unlink(missing_ok=True)
            except (OSError,ValueError):
                pass
    return 0
