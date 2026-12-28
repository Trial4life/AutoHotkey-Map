"""Step 06.A1: one explicitly launched and *owned* AutoHotkey Main per shell.

The selected project is navigation state, not process state.  No process is
started by selection, import, preview, BAT, or normal shell startup.
The explicitly configured Windows login shortcut may trigger a trusted,
headless managed launch; it retains the shell-owned Popen handle.  PIDs passed by
web clients are never used to signal processes; only the retained Popen handle
created by this shell is eligible for stop.  The registry is NEVER interpreted
as evidence that a process is running.
"""
from __future__ import annotations

import ctypes
import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile

from project_store import ProjectError, _id, _read_registry, _project, _folder


class ProcessManagerError(ProjectError):
    pass


class LaunchError(ProcessManagerError):
    """Eligible for a local alert, unlike rejected commands or ownership changes."""


def _launch_interpreter(family):
    try:
        if family == 'v1':
            from core.v1_interpreter import resolve_v1_executable
            return resolve_v1_executable()
        from core.v2_interpreter import resolve_v2_executable
        return resolve_v2_executable()
    except (ProjectError, OSError) as exc:
        raise LaunchError(str(exc)) from exc


def _safe_project(pid: str, *, require_selected: bool = True):
    pid = _id(pid)
    registry = _read_registry()
    record = next((entry for entry in registry['projects'] if entry['id'] == pid), None)
    if record is None:
        raise ProcessManagerError('Project is not registered')
    meta = _project(record)
    if meta.get('state') != 'ready' or meta.get('family') not in ('v1', 'v2'):
        raise ProcessManagerError('Only ready v1.1/v2 projects can be started')
    if require_selected and registry.get('last_opened_project_id') != pid:
        raise ProcessManagerError('Project selection changed; select the project again')
    root = _folder(record)
    main = root / 'AHK' / 'Main.ahk'
    if root.is_symlink() or main.is_symlink() or not main.is_file() or not stat.S_ISREG(main.stat().st_mode):
        raise LaunchError('Unsafe project Main path')
    if main.stat().st_size > 2 * 1024 * 1024:
        raise LaunchError('Main is too large to start safely')
    beginning = main.read_bytes()[:4096].decode('utf-8-sig', errors='replace')
    if meta['family'] == 'v1':
        # The approved legacy starter predates #Requires and is valid v1.1.
        # Do not add a directive to it merely to start the process.
        if not re.search(r'(?im)^\s*#NoEnv\s*$', beginning) or 'Keymaps_Init()' not in beginning:
            raise LaunchError('This v1 Main needs a manual compatibility review')
    elif not re.search(r'(?im)^\s*#Requires\s+AutoHotkey\s+v2(?:\.0)?\b', beginning):
        raise LaunchError('Main has no matching AutoHotkey v2 requirement')
    return pid, meta, root, main


def _windows_script_exists(main: Path) -> bool:
    """Fail closed if a second AHK Main already has a native script window.

    Prevent #SingleInstance Force from stopping an externally launched copy.
    This window enumeration is a conservative preflight, NOT ownership proof.
    We never send a message to any of the windows found here.
    """
    if os.name != 'nt':
        raise ProcessManagerError('Starting AHK projects requires Windows')
    user32 = ctypes.windll.user32
    if not user32.EnumWindows:
        raise ProcessManagerError('Cannot inspect existing AutoHotkey script windows')
    candidates = []
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_ssize_t)
    @callback_type
    def visit(hwnd, unused):
        cls = ctypes.create_unicode_buffer(128)
        title = ctypes.create_unicode_buffer(4096)
        user32.GetClassNameW(hwnd, cls, 128)
        if cls.value.casefold() == 'autohotkey':
            user32.GetWindowTextW(hwnd, title, 4096)
            candidates.append(title.value)
        return True
    if not user32.EnumWindows(visit, 0):
        raise ProcessManagerError('AHK script-window inspection failed; no process started')
    name = str(main.resolve()).casefold()
    return any(name in title.casefold() for title in candidates)


def _stage_for_validation(root: Path, stage: Path | None):
    """Copy only bounded project files; no symlinks, redirects or execution."""
    total = 0
    digests = {}
    for relative in ('AHK', 'Hardware/Layouts'):
        source = root / relative
        if not source.exists():
            continue
        for parent, dirs, files in os.walk(source, followlinks=False):
            here = Path(parent)
            if here.is_symlink() or getattr(here, 'is_junction', lambda: False)():
                raise ProcessManagerError('Symlinked project directories cannot be staged')
            if len(dirs) + len(files) > 2000:
                raise ProcessManagerError('Project tree exceeds launch preflight limits')
            for directory in dirs:
                path = here / directory
                if path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
                    raise ProcessManagerError('Symlinked project directories cannot be staged')
            target_dir = stage / here.relative_to(root) if stage is not None else None
            if target_dir is not None:
                target_dir.mkdir(parents=True, exist_ok=True)
            for filename in files:
                path = here / filename
                if path.is_symlink() or getattr(path, 'is_junction', lambda: False)() or not stat.S_ISREG(path.stat().st_mode):
                    raise ProcessManagerError('Unsafe project file in launch preflight')
                size = path.stat().st_size
                if size > 2 * 1024 * 1024:
                    raise ProcessManagerError('Project file exceeds launch preflight limits')
                total += size
                if total > 20 * 1024 * 1024:
                    raise ProcessManagerError('Project exceeds launch preflight limits')
                data = path.read_bytes()
                if len(data) != size:
                    raise ProcessManagerError("Source changed during preflight")
                digests[path.relative_to(root).as_posix()] = hashlib.sha256(data).hexdigest()
                if target_dir is not None:
                    (target_dir / filename).write_bytes(data)
    return digests


def _preflight(root: Path, family: str, exe: Path):
    with tempfile.TemporaryDirectory(prefix='ahkmap-process-preflight-') as temporary:
        stage = Path(temporary) / 'project'
        stage.mkdir()
        staged = _stage_for_validation(root, stage)
        try:
            from core.project_transactions import _refuse_retired_planner_sources
            _refuse_retired_planner_sources(stage, message=
                "Legacy managed layer configuration requires migration using C16 before starting Main")
            if family == 'v1':
                from core.project_write_adapter import validate_v1_stage
                validate_v1_stage(stage, exe, direct_main=True)
            else:
                from core.v2_interpreter import validate_v2_staged_main
                validate_v2_staged_main(stage)
        except (ProjectError, OSError, UnicodeError) as error:
            failure = LaunchError(str(error) if isinstance(error, ProjectError)
                                  else 'Could not validate the project sources')
            diagnostic = getattr(error, 'ahk_diagnostic', None)
            if diagnostic:
                from core.ahk_validation_diagnostic import for_project
                failure.ahk_diagnostic = for_project(diagnostic, root)
            raise failure from error
        if _stage_for_validation(root, None) != staged:
            raise ProcessManagerError("Project sources changed during preflight")


def _possible_unmanaged(selected: str | None) -> bool:
    """Conservative visible-window hint only, never proof of process ownership.

    After a shell crash a still-open AHK script must NOT be adopted from a
    PID or a stale registry record. The existing pre-launch check remains
    authoritative, even when this read-only probe cannot inspect a window.
    """
    if not selected or os.name != 'nt':
        return False
    try:
        _, _, _, main = _safe_project(selected, require_selected=False)
        return _windows_script_exists(main)
    except (ProjectError, OSError):
        return False


class ManagedProjects:
    """All public methods are called under LocalServer.project_lock."""
    def __init__(self):
        self._owned = None  # (Popen, project_id, name, family, main_digest)
        self._last_exit = None
        self._pending_changes = False

    def _refresh(self, *, cause='outside_map'):
        if self._owned is not None:
            process, pid, name, family, digest = self._owned
            code = process.poll()
            if code is not None:
                # Preserve a truthful, read-only termination event. A script
                # ending through its tray or by itself was NOT stopped by the
                # Map; that is not necessarily a crash. Never auto-respawn it.
                self._last_exit = {'project_id': pid, 'project_name': name,
                                   'exit_code': code, 'reason': cause}
                self._owned = None
                self._pending_changes = False

    def status(self, selected=None):
        self._refresh()
        if self._owned is None:
            unmanaged_candidate = _possible_unmanaged(selected)
            return {'state':'stopped', 'unmanaged_candidate':unmanaged_candidate,
                    'project_id':None, 'project_name':None,
                    'family':None, 'pid':None, 'selected_project_id':selected,
                    'selected_is_running':False, 'pending_changes':False, 'last_exit':self._last_exit}
        process, pid, name, family, digest = self._owned
        return {'state':'running', 'unmanaged_candidate':False, 'project_id':pid, 'project_name':name,
                'family':family, 'pid':process.pid, 'selected_project_id':selected,
                'selected_is_running':pid == selected, 'pending_changes':self._pending_changes, 'last_exit':self._last_exit}

    def running_id(self):
        self._refresh()
        return self._owned[1] if self._owned else None

    def _require_windows(self):
        if os.name != 'nt':
            raise ProcessManagerError('Managed AHK execution is available only on Windows')

    @staticmethod
    def _spawn(exe: Path, main: Path, cwd: Path):
        # Only the load-only validators redirect diagnostics. If a dependency
        # changes after validation, leave the real interpreter's dialogs enabled.
        return subprocess.Popen([str(exe), str(main)], cwd=str(cwd),
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))

    def start(self, project_id: str, *, acknowledged: bool, require_selected: bool = True, confirm_running: bool = False):
        if acknowledged is not True:
            raise ProcessManagerError('Explicit confirmation is required to launch project code')
        self._refresh()
        if self._owned is not None:
            raise ProcessManagerError('A Map-managed project is already running; stop it first')
        self._require_windows()
        pid, meta, root, main = _safe_project(project_id, require_selected=require_selected)
        if _windows_script_exists(main):
            raise ProcessManagerError('This Main appears to be running outside the Map; no new instance launched')
        exe = _launch_interpreter(meta['family'])
        original = hashlib.sha256(main.read_bytes()).hexdigest()
        _preflight(root, meta['family'], exe)
        if hashlib.sha256(main.read_bytes()).hexdigest() != original:
            raise ProcessManagerError('Main changed during launch preflight; no process started')
        if _windows_script_exists(main):
            raise ProcessManagerError('External project process appeared during preflight; no launch performed')
        try:
            # No shell association, no shell=True, no pid supplied by the client.
            proc = self._spawn(exe, main, root/'AHK')
        except OSError as exc:
            raise LaunchError('Verified AutoHotkey interpreter could not start') from exc
        self._owned = (proc, pid, meta['name'], meta['family'], original)
        self._last_exit = None
        self._pending_changes = False
        if confirm_running:
            # Optional restore relaunch uses the same bounded startup observation as Restart.
            try:
                proc.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                pass
        return self.status(selected=pid)

    def switch_to(self, project_id: str, *, expected_running_id: str | None, acknowledged: bool):
        """Tile Play: one authenticated, serialized, optimistic runtime transition.

        Validate the destination BEFORE stopping the owned Main. Never stop an
        external process, never force-kill, and never start alongside the old
        process. The HTTP handler holds project_lock throughout this operation.
        An uncertain exit/restart is reported as an error; no blind retry.
        """
        if acknowledged is not True:
            raise ProcessManagerError('Explicit confirmation is required to switch project runtime')
        pid = _id(project_id)
        expected = _id(expected_running_id) if expected_running_id is not None else None
        self._refresh()
        actual = self._owned[1] if self._owned is not None else None
        if expected != actual:
            raise ProcessManagerError('Managed process changed; refresh the Home before switching')
        if pid == actual:
            raise ProcessManagerError('The requested project is already running')
        self._require_windows()
        _, meta, root, main = _safe_project(pid, require_selected=False)
        if _windows_script_exists(main):
            raise ProcessManagerError('This Main appears to be running outside the Map; no new instance launched')
        exe = _launch_interpreter(meta['family'])
        original = hashlib.sha256(main.read_bytes()).hexdigest()
        _preflight(root, meta['family'], exe)
        if hashlib.sha256(main.read_bytes()).hexdigest() != original:
            raise ProcessManagerError('Main changed during switch preflight; existing runtime was left alone')
        if _windows_script_exists(main):
            raise ProcessManagerError('External project process appeared during preflight; no switch performed')
        if self._owned is not None:
            old = self._owned[0]
            if old.poll() is not None:
                self._refresh()
                raise ProcessManagerError('Managed project exited during switch; no other Main started')
            # Failure leaves ownership and the original Main in place.
            self._stop_owned(old)
            self._refresh(cause='managed_switch')
            if self._owned is not None:
                raise ProcessManagerError('Previous managed Main is still running; no switch performed')
        # No extra process can be spawned while project_lock remains held.
        if hashlib.sha256(main.read_bytes()).hexdigest() != original:
            raise ProcessManagerError('Main changed during graceful shutdown; no new Main started')
        if _windows_script_exists(main):
            raise ProcessManagerError('An external Main appeared during switch; no new Main started')
        try:
            fresh = self._spawn(exe, main, root/'AHK')
        except OSError as exc:
            raise LaunchError('Old Main stopped, but the destination Main could not start') from exc
        self._owned = (fresh, pid, meta['name'], meta['family'], original)
        self._pending_changes = False
        self._last_exit = None
        return self.status(selected=_read_registry().get('last_opened_project_id'))

    @staticmethod
    def _stop_owned(proc):
        """Ask the hidden AHK main window to close, preserving OnExit hooks.

        No force-kill fallback: a non-cooperative script remains owned and
        the UI advises an explicit manual tray exit.  Only the PID of the
        retained Popen handle can match a window; external windows are never
        signaled, regardless of title or executable filename.
        """
        if os.name != 'nt':
            raise ProcessManagerError('Managed AutoHotkey stop requires Windows')
        user32=ctypes.windll.user32
        callback_type=ctypes.WINFUNCTYPE(ctypes.c_int,ctypes.c_void_p,ctypes.c_ssize_t)
        closed=[False]
        @callback_type
        def visit(hwnd, unused):
            window_pid=ctypes.c_ulong(0)
            user32.GetWindowThreadProcessId(hwnd,ctypes.byref(window_pid))
            if window_pid.value!=proc.pid:
                return True
            classname=ctypes.create_unicode_buffer(128)
            user32.GetClassNameW(hwnd,classname,128)
            if classname.value.casefold()=='autohotkey':
                if user32.PostMessageW(hwnd,0x0010,0,0):  # WM_CLOSE
                    closed[0]=True
            return True
        if not user32.EnumWindows(visit,0) or not closed[0]:
            raise ProcessManagerError('No verified AutoHotkey Main window for graceful shutdown')
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired as exc:
            raise ProcessManagerError('The managed script did not close gracefully; use its tray icon') from exc

    def stop(self, project_id: str, *, acknowledged: bool):
        if acknowledged is not True:
            raise ProcessManagerError('Explicit confirmation is required to stop the managed project')
        self._refresh()
        pid = _id(project_id)
        if self._owned is None or self._owned[1] != pid:
            raise ProcessManagerError('No Map-owned process matches the requested project')
        proc = self._owned[0]
        # Graceful WM_CLOSE is addressed to the retained process handle's PID.
        # No TerminateProcess, taskkill, scanning or external-PID termination.
        if proc.poll() is None:
            try:
                self._stop_owned(proc)
            except OSError as exc:
                raise ProcessManagerError('Could not close the Map-owned process') from exc
        self._refresh(cause='managed_stop')
        return self.status(selected=None)

    def mark_committed_change(self, project_id: str) -> None:
        """Only AFTER a writer's successful transaction and ACK-ready result.

        No update is recorded for failed validation, stale SHA, rejected HTTP,
        or writes on unrelated projects. Unowned processes are never adopted.
        """
        self._refresh()
        if self._owned is not None and self._owned[1] == _id(project_id):
            self._pending_changes = True

    def apply_changes(self, project_id: str, *, acknowledged: bool):
        """Preflight the new sources, then gracefully restart ONLY our Popen.

        A failed preflight leaves the old process running. If the old process
        stops but the new launch fails, report failure honestly: do not adopt
        other PIDs or claim the project is running. No force-kill fallback.
        """
        return self._restart(project_id, acknowledged=acknowledged, require_pending=True)

    def restart(self, project_id: str, *, expected_pid: int, acknowledged: bool):
        """Explicit reload, even for externally edited or unchanged sources."""
        if type(expected_pid) is not int or expected_pid <= 0:
            raise ProcessManagerError("Invalid expected managed PID")
        return self._restart(project_id, acknowledged=acknowledged, require_pending=False, expected_pid=expected_pid)

    def _restart(self, project_id: str, *, acknowledged: bool, require_pending: bool, expected_pid=None):
        if acknowledged is not True:
            raise ProcessManagerError('Explicit confirmation is required to apply changes')
        self._refresh()
        pid = _id(project_id)
        if self._owned is None or self._owned[1] != pid:
            raise ProcessManagerError('No Map-owned process matches the requested project')
        if expected_pid is not None and self._owned[0].pid != expected_pid:
            raise ProcessManagerError("Managed process changed; refresh before restarting")
        if require_pending and not self._pending_changes:
            raise ProcessManagerError('No confirmed project changes are awaiting application')
        self._require_windows()
        proc, _, _, family, _ = self._owned
        _, meta, root, main = _safe_project(pid, require_selected=False)
        if meta['family'] != family:
            raise ProcessManagerError('Managed interpreter family has changed; no restart performed')
        exe = _launch_interpreter(family)
        original=hashlib.sha256(main.read_bytes()).hexdigest()
        source_tree = _stage_for_validation(root, None)
        _preflight(root, family, exe)
        if _stage_for_validation(root, None) != source_tree or hashlib.sha256(main.read_bytes()).hexdigest()!=original:
            raise ProcessManagerError('Project sources changed during apply preflight; running script was left alone')
        if proc.poll() is not None:
            self._refresh()
            raise ProcessManagerError('Managed project exited during apply; no new process started')
        self._stop_owned(proc)
        self._refresh(cause='managed_restart')
        if self._owned is not None:
            raise ProcessManagerError('The Map-owned process is still running; no new instance started')
        if _stage_for_validation(root, None) != source_tree or hashlib.sha256(main.read_bytes()).hexdigest()!=original:
            raise ProcessManagerError('Project sources changed during graceful shutdown; no new process started')
        if _windows_script_exists(main):
            raise ProcessManagerError('Another script instance appeared after shutdown; no restart performed')
        try:
            fresh=self._spawn(exe,main,root/'AHK')
        except OSError as exc:
            raise LaunchError('Validated Main could not restart; the original process has stopped') from exc
        self._owned=(fresh,pid,meta['name'],family,original)
        self._pending_changes=False
        self._last_exit=None
        # A successful Popen is not proof of a successful script load. Give
        # immediate load/auto-execute exits a bounded opportunity to surface.
        try:
            fresh.wait(timeout=1.0)
        except subprocess.TimeoutExpired:
            pass
        result = self.status(selected=_read_registry().get('last_opened_project_id'))
        if result["state"] != "running":
            raise ProcessManagerError("Restarted Main exited immediately; check the script")
        return result
