"""Project-bound AHK v1.1 writer validation boundary (Step 03, not HTTP-exposed).

Only the verified static-hotkey edit/delete/add-existing paths is wired to this adapter;
other legacy editor actions remain disabled. This module provides a real validator and a single entry point
for fully-materialized file changes; it never accepts arbitrary browser URLs.
A missing/wrong interpreter or an ambiguous include fails closed. No AHK
script is executed during validation.
"""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import re
import shutil
import tempfile
import subprocess
import sys
from typing import Mapping

from core.project_transactions import commit_validated, TransactionError
from core.map_engine_stage import stage_engine
from project_store import _id, _read_registry, _project

ROOT = Path(__file__).resolve().parents[2]
LEGACY_BUILDER = ROOT / 'app' / 'map_engine' / 'build_hotkey_map.py'
MAX_VALIDATE_SECONDS = 35


class ProjectValidationError(TransactionError):
    pass


def _ensure_v1(pid: str) -> None:
    project_id = _id(pid)
    registry = _read_registry()
    record = next((e for e in registry['projects'] if e['id'] == project_id), None)
    if record is None:
        raise ProjectValidationError('Unknown project')
    info = _project(record)
    if info['state'] != 'ready' or info['family'] != 'v1':
        raise ProjectValidationError('Only registered AHK v1.1 projects can use the v1 writer')


def _check_includes(stage: Path) -> None:
    """Reject out-of-project source includes in a *candidate* before AHK loads it.

    The rule is deliberately narrower than the AHK language. Legacy imports
    requiring external include paths remain read-only until a safe importer
    can normalize those dependencies.
    """
    root = stage / 'AHK'
    if not (root / 'Main.ahk').is_file():
        raise ProjectValidationError('Staged Main.ahk is missing')
    for script in root.rglob('*'):
        if not script.is_file() or script.suffix.casefold() != '.ahk':
            continue
        if script.is_symlink() or getattr(script, 'is_junction', lambda: False)():
            raise ProjectValidationError('Symbolic links are not allowed')
        for line in script.read_text(encoding='utf-8-sig').splitlines():
            match = re.match(r'^\s*#Include(?:Again)?\b\s*,?\s*(.*?)\s*(?:;.*)?$', line, re.I)
            if not match:
                continue
            value = match.group(1).strip().strip('"')
            if value.lower().startswith('*i '):
                value = value[3:].lstrip()
            # The application can currently validate only project-contained
            # explicit includes. #Include <Name> and dynamic expressions
            # can resolve to directories outside this project.
            if not value or value.startswith('<') or '%' in value.replace('%A_ScriptDir%', '').replace('%a_scriptdir%', ''):
                raise ProjectValidationError('Dynamic or external #Include requires manual validation')
            value = re.sub(r'^%A_ScriptDir%[\\/]', '', value, flags=re.I)
            if re.match(r'^[a-zA-Z]:', value) or value.startswith(('\\', '/', '//')):
                raise ProjectValidationError('Absolute #Include is not permitted in staged validation')
            components = re.split(r'[\\/]+', value)
            if '..' in components or not any(part for part in components):
                raise ProjectValidationError('Out-of-project #Include is forbidden')


def _validate_layouts(stage: Path) -> None:
    """Apply the unmodified legacy geometry contract in a disposable import root.

    The old builder loads VERSION.ini relative to its own parent on import.
    Importing it straight from app/map_engine incorrectly expects
    app/VERSION.ini. Stage just the builder and its public version metadata;
    no user project file is copied into the builder's import root.
    """
    with tempfile.TemporaryDirectory(prefix='ahkmap-layout-validation-') as temp:
        workspace=Path(temp)
        parser=workspace/'Hotkey map'
        parser.mkdir()
        staged_builder=parser/'build_hotkey_map.py'
        stage_engine(LEGACY_BUILDER, parser)
        shutil.copyfile(ROOT/'VERSION.ini', workspace/'VERSION.ini')
        spec=importlib.util.spec_from_file_location('ahkmap_layout_contract',staged_builder)
        if spec is None or spec.loader is None:
            raise ProjectValidationError('Original layout contract unavailable')
        module=importlib.util.module_from_spec(spec)
        sys.modules[spec.name]=module
        try:
            spec.loader.exec_module(module)
            from core.character_output_keys import extend_character_parser
            extend_character_parser(module)
            for category,device_type in [('Keyboards','keyboard'),('Mice','mouse')]:
                folder=stage/'Hardware'/'Layouts'/category
                if folder.exists():
                    for path in folder.glob('*.json'):
                        try:
                            from core.keyboard_modifier_styles import validate_layout_style
                            validate_layout_style(module.load_device_layout(path,device_type))
                        except (RuntimeError,ValueError,OSError) as exc:
                            raise ProjectValidationError('Staged hardware layout is not valid') from exc
        finally:
            sys.modules.pop(spec.name,None)


def _path_from_ahk(source: str) -> str:
    if not isinstance(source, str) or not source.startswith('AHK/') or '..' in source.split('/') or '\\' in source or '%' in source:
        raise ProjectValidationError('Unsupported AHK source path for validation')
    return source[4:]


def _ahk_validation_diagnostic(result, stage: Path, source: str) -> str:
    """Present the *actual* load-only AHK parser error, never a guessed reason.

    The interpreter is invoked with /ErrorStdOut=UTF-8, but some releases may
    emit to stdout, stderr, or a legacy code page. Keep only a short, plain-text
    diagnostic and replace temporary validation-tree paths. In particular, do
    not leak a staging directory in the browser message or alter any source.
    """
    pieces = []
    for stream in (getattr(result, 'stderr', None), getattr(result, 'stdout', None)):
        if not stream:
            continue
        if isinstance(stream, bytes):
            try:
                message = stream.decode('utf-8-sig')
            except UnicodeDecodeError:
                message = stream.decode('cp1252', errors='replace')
        elif isinstance(stream, str):
            message = stream
        else:
            continue
        message = message.replace('\r\n', '\n').replace('\r', '\n')
        # The candidate is in a disposable, privately generated project copy.
        for candidate in (stage, stage / 'AHK'):
            prefix = str(candidate)
            message = message.replace(prefix + '\\', 'AHK/' if candidate.name == 'AHK' else '')
            message = message.replace(prefix + '/', 'AHK/' if candidate.name == 'AHK' else '')
            message = message.replace(prefix, 'AHK' if candidate.name == 'AHK' else 'staged project')
        # No terminal formatting or control characters in the browser view.
        message = ''.join(c for c in message if c == '\n' or c == '\t' or ord(c) >= 32)
        lines = [line.strip() for line in message.splitlines() if line.strip()]
        if lines:
            pieces.extend(lines[:7])
            break
    details = ' | '.join(pieces)
    # UI never needs unbounded source output. The path identifies the script
    # being validated, while an interpreter detail can identify an included one.
    if details:
        return ('AutoHotkey v1.1 rejected ' + source + ': ' + details)[:800]
    return 'AutoHotkey v1.1 rejected ' + source + '; no diagnostic text was returned (sources unchanged)'


def _direct_main_includes(ahk: Path) -> set[str]:
    """Identify only project-local, explicit AHK files included by Main.

    Main itself is validated first. A changed source directly included there must
    NOT be parsed again by itself: that loses functions #Included in Main or
    elsewhere in the project's valid load context. Unknown/dynamic includes do
    not qualify for this optimisation and still fail closed in _check_includes.
    """
    try:
        lines = (ahk / 'Main.ahk').read_text(encoding='utf-8-sig').splitlines()
    except (OSError, UnicodeError) as exc:
        raise ProjectValidationError('Staged Main is unreadable') from exc
    includes = set()
    for line in lines:
        match = re.match(r'^\s*#Include\s*,?\s*%A_ScriptDir%[\\/]([^;\r\n]+?)\s*(?:;.*)?$', line, re.I)
        if not match:
            continue
        name = match.group(1).strip().strip('"').replace('\\', '/')
        parts = name.split('/')
        if (len(parts) >= 2 and all(part and part not in ('.', '..') for part in parts)
            and name.casefold().endswith('.ahk') and ':' not in name and '%' not in name):
            includes.add(('AHK/' + name).casefold())
    return includes


def validate_v1_stage(stage: Path, interpreter: Path, modified_sources: tuple[str, ...] = (), *, direct_main: bool = False) -> None:
    """Check a staged v1 project without launching its auto-execute section.

    Requires a user-supplied/locally configured AHK v1.1 executable. v2 is
    rejected by #Requires. /iLib does a load-only check; /ErrorStdOut exposes
    parser errors. No shell=True, no arbitrary command-line argument injection.
    """
    interpreter = Path(interpreter)
    if os.name != 'nt':
        raise ProjectValidationError('AutoHotkey v1.1 validation requires Windows')
    if not interpreter.is_absolute() or not interpreter.is_file() or interpreter.suffix.casefold() != '.exe':
        raise ProjectValidationError('A real AutoHotkey v1.1 executable is required')
    _check_includes(stage)
    _validate_layouts(stage)
    ahk = stage / 'AHK'
    entry = ahk / '__ahkmap_validation__.ahk'
    report = stage / '__ahkmap_libraries__.txt'
    if entry.exists():
        raise ProjectValidationError('Validation wrapper collides with a project file')
    try:
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        # A project Main may not include scripts that are merely visible in the
        # Map scanner. Validate Main, then each changed AHK script separately.
        main_includes = _direct_main_includes(ahk)
        # Main validation already parses every direct include with the same
        # function definitions and conditional scopes as the real project.
        # Only validate unlinked modified sources separately.
        candidates = ['AHK/Main.ahk'] + [name for name in modified_sources
            if name.lower().endswith('.ahk') and name.casefold() != 'ahk/main.ahk'
            and name.casefold() not in main_includes]
        for name in dict.fromkeys(candidates):
            relative = _path_from_ahk(name)
            if not (ahk / Path(*relative.split('/'))).is_file():
                raise ProjectValidationError('Modified AHK source is missing in validation stage')
            ahk_include = relative.replace('/', chr(92))
            # Process preflight must load the actual staged Main, with the same
            # entrypoint identity as launch, not a synthetic #Include wrapper.
            candidate = ahk / 'Main.ahk' if direct_main and name == 'AHK/Main.ahk' else entry
            if candidate == entry:
                entry.write_text('#Requires AutoHotkey v1.1\n#Include %A_ScriptDir%' + chr(92) + ahk_include + '\n', encoding='utf-8')
            report.unlink(missing_ok=True)
            try:
                result = subprocess.run(
                    [str(interpreter), '/ErrorStdOut=UTF-8', '/iLib', str(report), str(candidate)],
                    cwd=str(ahk), stdin=subprocess.DEVNULL, capture_output=True,
                    timeout=MAX_VALIDATE_SECONDS, creationflags=flags, check=False)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise ProjectValidationError('AutoHotkey syntax validation could not finish') from exc
            if (result.returncode != 0 or (direct_main and
                    any((getattr(result, stream, None) or b'').strip() for stream in ('stderr', 'stdout')))):
                error=ProjectValidationError(_ahk_validation_diagnostic(result, stage, name))
                from core.ahk_validation_diagnostic import capture
                error.ahk_diagnostic=capture(result,stage)
                raise error
    finally:
        entry.unlink(missing_ok=True)
        report.unlink(missing_ok=True)


def commit_v1_changes(pid: str, changes: dict[str, bytes | None], expected: dict[str, str | None], *, interpreter: Path, dependencies: dict[str, str | None] | None = None, alias_mixed_targets: tuple[str, ...] = ()) -> dict:
    """Commit a checked v1 write; caller must hold the installation project lock.

    Called by the verified static-hotkey route and internal tests. Input is
    complete validated *file content*, not
    an AHK macro or an untrusted protocol command.
    """
    _ensure_v1(pid)
    return commit_validated(pid, changes, expected, lambda stage: validate_v1_stage(stage, interpreter, tuple(changes)), dependencies=dependencies, alias_mixed_targets=alias_mixed_targets)
