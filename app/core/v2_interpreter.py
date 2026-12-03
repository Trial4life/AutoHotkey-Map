"""AHK v2-only interpreter discovery and load-only syntax verification.

Never use the system .ahk association, never run Main, and never accept a
v1 binary. A missing/unknown interpreter fails closed before a transaction.
"""
from __future__ import annotations
import os
from pathlib import Path
import subprocess
from project_store import ProjectError

class V2InterpreterError(ProjectError):
    pass


def resolve_v2_executable() -> Path:
    if os.name != 'nt':
        raise V2InterpreterError('Real AutoHotkey v2 validation requires Windows')
    # A verified interpreter pinned by the Windows BAT only. Reverify its
    # identity on every use; never execute Main during validation.
    from core.ahk_batch_pins import bat_pinned_executable
    pinned = bat_pinned_executable('v2')
    if pinned:
        path = Path(pinned)
        verify_v2_executable(path)
        return path.resolve()
    from app_preferences import read_preferences
    saved=(read_preferences() or {}).get('ahk_v2_executable')
    if saved:
        try:
            verify_v2_executable(Path(saved))
            return Path(saved).resolve()
        except V2InterpreterError as exc:
            raise V2InterpreterError('Configured AHK v2 executable is unavailable or invalid; review Settings') from exc
    override = os.environ.get('AHKMAP_AHK_V2_EXE','').strip()
    if override:
        p=Path(override)
        if not p.is_absolute() or not p.is_file():
            raise V2InterpreterError('AHKMAP_AHK_V2_EXE must be a full existing executable path')
        verify_v2_executable(p)
        return p.resolve()
    paths=[]
    for var in ('ProgramFiles','LOCALAPPDATA'):
        if os.environ.get(var):
            root=Path(os.environ[var])
            for rel in ('AutoHotkey/v2/AutoHotkey64.exe','AutoHotkey/v2/AutoHotkey.exe',
                        'Programs/AutoHotkey/v2/AutoHotkey64.exe',
                        'Programs/AutoHotkey/v2/AutoHotkey.exe'):
                paths.append(root/rel)
    for path in paths:
        if path.is_file():
            try:
                verify_v2_executable(path)
                return path.resolve()
            except V2InterpreterError:
                continue
    raise V2InterpreterError('AHK v2 not found; set AHKMAP_AHK_V2_EXE to a verified v2 executable')


def verify_v2_executable(path: Path) -> None:
    from core.ahk_binary_identity import checked_ahk_executable
    try:checked_ahk_executable(path,'v2')
    except ProjectError as exc:raise V2InterpreterError(str(exc)) from exc


def _validate_file(stage: Path, main: Path) -> None:
    """Real /Validate in a disposable tree, without pop-up #Warn dialogs.

    AHK v2's default #Warn mode is MsgBox even for /Validate. Append an
    ephemeral, *validation-only* warning policy after all user directives:
    warnings are captured via stdout and FAIL the transaction, not suppressed.
    Restore the staged bytes before the transaction performs its final audit.
    NEVER change the real project Main or run its hotkeys.
    """
    exe = resolve_v2_executable()
    if not main.is_file() or not main.is_relative_to(stage / 'AHK'):
        raise V2InterpreterError('Staged v2 validation source is missing or unsafe')
    original = main.read_bytes()
    eol = b'\r\n' if b'\r\n' in original else b'\n'
    separator = b'' if original.endswith((b'\n', b'\r')) else eol
    try:
        main.write_bytes(original + separator + b'#Warn All, StdOut' + eol)
        try:
            result = subprocess.run([str(exe), '/Validate', '/ErrorStdOut=UTF-8', str(main)],
                                    cwd=stage / 'AHK', stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    timeout=35, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), check=False)
        except subprocess.TimeoutExpired as exc:
            raise V2InterpreterError('AHK v2 load-only validation timed out; no files committed') from exc
        except OSError as exc:
            raise V2InterpreterError('AHK v2 load-only validation could not start') from exc
    finally:
        main.write_bytes(original)
    message = (result.stderr + result.stdout).decode('utf-8', errors='replace')[:800]
    message = message.replace(str(stage), 'staged project')
    if result.returncode:
        error=V2InterpreterError('AHK v2 syntax rejected the staged Main: ' + message)
        from core.ahk_validation_diagnostic import capture
        error.ahk_diagnostic=capture(result,stage)
        raise error
    # AHK treats a compile-time warning as exit code 0. That is not a clean
    # gate: a user otherwise has to press Continue and the suite falsely PASSES.
    if result.stdout.strip() or result.stderr.strip():
        error=V2InterpreterError('AHK v2 reported a warning in staged validation: ' + message)
        from core.ahk_validation_diagnostic import capture
        error.ahk_diagnostic=capture(result,stage)
        raise error


def validate_v2_staged_main(stage: Path) -> None:
    _validate_file(stage, stage / 'AHK' / 'Main.ahk')
