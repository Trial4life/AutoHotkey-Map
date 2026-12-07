"""Step 03 project-scoped staged transactions with recovery journal.

This is the shared checked-write layer, not the legacy editor parser.
The allowlisted v1 writers and local-device selection invoke it. The caller must validate a
complete staged candidate before any write. A missing validator fails closed.

The staged transaction validates and modifies only explicit allowlisted project
sources, never the shared builder, other projects or runtime. The dedicated project
settings transaction may change only name and tray tooltip in project metadata.
It uses expected full-file hashes, same-directory atomic replacements, and
rollback of completed replacements if the commit fails. The project journal supports creation, replacement and deletion with explicit recovery.
"""
from __future__ import annotations
import hashlib
import json
import os
import re
from pathlib import Path, PurePosixPath
import shutil
import stat
import tempfile
import uuid
from typing import Callable

from project_store import ProjectError, _id, _folder, _project, _read_registry

MAX_CHANGES = 20
MAX_READ_DEPENDENCIES = 1100
MAX_SOURCE_BYTES = 2 * 1024 * 1024

class TransactionError(ProjectError):
    pass

def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def _path(root: Path, name: str, *, settings_metadata=False) -> Path:
    if not isinstance(name,str) or not name or '\\' in name or '\x00' in name:
        raise TransactionError('Invalid project-relative path')
    rel = PurePosixPath(name)
    if rel.is_absolute() or any(part in ('..', '.', '') for part in name.split('/')):
        raise TransactionError('Traversal or empty path segment rejected')
    parts = rel.parts
    permitted = (settings_metadata and parts==('project.json',) or len(parts)>=2 and parts[0]=='AHK' and parts[-1].lower().endswith('.ahk')
                 or len(parts)==4 and parts[:2]==('Hardware','Layouts') and parts[2] in ('Keyboards','Mice')
                 and parts[-1].lower().endswith('.json')
                 or parts==('Hardware','[Local]','active.ini')
                 or (len(parts)==2 and parts[0]=='Resources'
                     and parts[1].rsplit('.',1)[-1].lower() in {'png','jpg','jpeg','gif','bmp','ico','txt','ini','json'}))
    reserved={'CON','PRN','AUX','NUL', *(f'COM{i}' for i in range(1,10)), *(f'LPT{i}' for i in range(1,10))}
    if not permitted or any(p.endswith(('.', ' ')) or any(c in p for c in '<>\"|?*') or any(ord(c)<32 for c in p) or ':' in p or p.split('.')[0].upper() in reserved for p in parts):
        raise TransactionError('Only AHK scripts, layout JSON and project-local device selection are editable')
    if len(parts)>1 and tuple(p.casefold() for p in parts[:2])==('ahk','_runtime'):
        raise TransactionError('Managed Keymaps runtime is immutable')
    cur=root
    for part in parts[:-1]:
        cur=cur/part
        if cur.is_symlink() or getattr(cur,'is_junction',lambda:False)():
            raise TransactionError('Symlinked project paths are forbidden')
    out=root.joinpath(*parts)
    if out.is_symlink() or getattr(out,'is_junction',lambda:False)():
        raise TransactionError('Symlinked project files are forbidden')
    if out.exists() and not stat.S_ISREG(out.stat().st_mode):
        raise TransactionError('Target is not a regular file')
    return out

HOTSTRING_BASE = 'AHK/Features/Hotstrings.ahk'
LEGACY_HOTSTRING_BASE = 'AHK/Features/Snippets.ahk'
HOTSTRING_BASES = (HOTSTRING_BASE, LEGACY_HOTSTRING_BASE)
HOTSTRING_CUSTOM_DIR = 'AHK/Features/CustomHotstrings/'
LEGACY_HOTSTRING_CUSTOM_DIR = 'AHK/Features/CustomSnippets/'
HOTSTRING_CUSTOM_DIRS = (HOTSTRING_CUSTOM_DIR, LEGACY_HOTSTRING_CUSTOM_DIR)


def hotstring_termination_options(options: str, required: bool | None) -> str:
    """Change only the native * option; None retains the caller's prior default."""
    if required is None:
        return options
    if type(required) is not bool:
        raise TransactionError('Invalid hotstring termination setting')
    body = options[1:-1]
    # *0 explicitly resets the immediate option. Preserve unchanged spelling.
    stars = list(re.finditer(r'\*0?', body))
    current = not stars or stars[-1].group() == '*0'
    if current == required:
        return options
    body = re.sub(r'\*0?', '', body)
    return ':' + (body if required else '*' + body) + ':'


def hotstring_base(root: Path) -> str:
    """Existing projects retain their original paths; never guess between two Base files."""
    current, legacy = (_path(root, name).exists() for name in HOTSTRING_BASES)
    if current and legacy:
        raise TransactionError('Both Hotstrings.ahk and Snippets.ahk exist; resolve the ambiguous Base manually')
    return LEGACY_HOTSTRING_BASE if legacy else HOTSTRING_BASE


def hotstring_custom_dir(root: Path) -> str:
    return LEGACY_HOTSTRING_CUSTOM_DIR if hotstring_base(root) == LEGACY_HOTSTRING_BASE else HOTSTRING_CUSTOM_DIR


def _root_for_id(pid: str) -> Path:
    pid=_id(pid)
    registry=_read_registry()
    entry=next((e for e in registry['projects'] if e['id']==pid),None)
    if entry is None or _project(entry).get('state')!='ready':
        raise TransactionError('Project does not exist or is invalid')
    folder=_folder(entry)
    if folder.is_symlink() or getattr(folder,'is_junction',lambda:False)():
        raise TransactionError('Project symlinks are not supported')
    return folder


def _journal_home(root: Path) -> Path:
    # Rollback data is private per-project. A symlink must not redirect backups
    # or recoveries into another project or an unrelated user directory.
    for part in (root / '.map', root / '.map' / 'rollback'):
        if part.is_symlink() or getattr(part, 'is_junction', lambda: False)():
            raise TransactionError('Unsafe rollback directory')
        part.mkdir(exist_ok=True)
    return root / '.map' / 'rollback'


def _pending(home: Path) -> list[Path]:
    return sorted(p for p in home.iterdir() if p.name.startswith('pending-'))


def _durable_file(path: Path, content: bytes) -> None:
    with path.open('xb') as f:
        f.write(content)
        f.flush()
        os.fsync(f.fileno())


def _write_journal(root: Path, records: dict, *, settings_metadata=False) -> Path:
    home = _journal_home(root)
    if _pending(home):
        raise TransactionError('An interrupted transaction must be recovered before editing')
    journal = home / ('pending-' + uuid.uuid4().hex)
    journal.mkdir()
    entries=[]
    try:
        for i, (name, (_, old, new)) in enumerate(records.items()):
            backup = f'original-{i:03d}.bin' if old is not None else None
            if backup:
                _durable_file(journal / backup, old)
            entries.append({'path': name, 'before': sha256(old) if old is not None else None,
                            'after': sha256(new) if new is not None else None, 'backup': backup})
        _durable_file(journal / 'manifest.json', (json.dumps({'schema': 1, 'entries':entries, **({'settings_metadata':True} if settings_metadata else {})},
                                           ensure_ascii=False, indent=2)+'\n').encode('utf-8'))
    except BaseException:
        shutil.rmtree(journal)
        raise
    return journal


def recover_interrupted(pid: str) -> list[str]:
    """Recover a previous interrupted multi-file commit; never run implicitly.

    Validate ALL backups, allowed project paths and current file hashes before
    restoring anything. A file externally changed after the interruption causes
    recovery to fail closed rather than overwriting that change. Requires caller
    to hold the project's writer lock and the project to be stopped.
    """
    root = _root_for_id(pid)
    journals = _pending(_journal_home(root))
    if not journals:
        return []
    if len(journals) != 1 or not journals[0].is_dir() or journals[0].is_symlink():
        raise TransactionError('Ambiguous or unsafe recovery journal')
    journal = journals[0]
    try:
        if (journal / 'manifest.json').is_symlink():
            raise TransactionError('Unsafe recovery manifest')
        meta=json.loads((journal / 'manifest.json').read_text(encoding='utf-8'))
        entries=meta['entries']
        if meta['schema']!=1 or not isinstance(entries,list) or not 1<=len(entries)<=MAX_CHANGES:
            raise ValueError('Invalid recovery schema')
        restore=[]
        seen=set()
        for entry in entries:
            name=entry['path']
            if name.casefold() in seen:
                raise TransactionError('Duplicate recovery target')
            seen.add(name.casefold())
            target=_path(root,name,settings_metadata=meta.get("settings_metadata") is True)
            before=entry['before']
            after=entry['after']
            backup=entry['backup']
            if after is not None and (not isinstance(after,str) or len(after)!=64):
                raise ValueError('Invalid after hash')
            if before is None:
                if backup is not None:
                    raise ValueError('Unexpected backup')
                original=None
            else:
                if (not isinstance(before,str) or len(before)!=64 or
                    not isinstance(backup,str) or backup not in {f'original-{i:03d}.bin' for i in range(MAX_CHANGES)}):
                    raise ValueError('Invalid backup reference')
                back=journal/backup
                if back.is_symlink() or not back.is_file():
                    raise ValueError('Missing or unsafe backup')
                original=back.read_bytes()
                if sha256(original)!=before:
                    raise ValueError('Backup checksum mismatch')
            current=target.read_bytes() if target.exists() else None
            h=sha256(current) if current is not None else None
            if h not in (before,after):
                raise TransactionError('Project changed externally after interruption; recovery aborted')
            if name=="project.json":
                _check_settings_metadata(current,original)
            restore.append((target,original))
    except (OSError, KeyError, ValueError, TypeError, json.JSONDecodeError) as e:
        raise TransactionError('Invalid or damaged recovery journal; no files changed') from e
    for target,original in reversed(restore):
        if original is None:
            target.unlink(missing_ok=True)
        else:
            fd,tmp=tempfile.mkstemp(prefix='.ahkmap-recovery-',suffix='.tmp',dir=target.parent)
            try:
                with os.fdopen(fd,'wb') as f:
                    f.write(original);f.flush();os.fsync(f.fileno())
                os.replace(tmp,target)
            finally:
                if os.path.exists(tmp):os.unlink(tmp)
    shutil.rmtree(journal)
    return [target.relative_to(root).as_posix() for target,_ in restore]


def _check_settings_metadata(old, new):
    if old is None or new is None:
        raise TransactionError('Project settings cannot create or delete metadata')
    before=json.loads(old); after=json.loads(new)
    if {k:v for k,v in before.items() if k not in ('name','tray_tooltip')} != {k:v for k,v in after.items() if k not in ('name','tray_tooltip')}:
        raise TransactionError('Project settings cannot modify project identity or engine')
    from project_store import _name
    from project_tray import settings
    _name(after['name']); settings(after.get('tray_tooltip'))


# These are the old planner activation markers and generated source paths,
# not arbitrary F-key hotkeys or the modern native-remap file. Read-only
# inspection/import/export and recovery are deliberately unaffected.
_RETIRED_PLANNER_FILES = (
    'AHK/Features/MapPhysicalAliases.ahk',
    'AHK/Features/MapV2VirtualInputs.ahk',
    'AHK/Features/MapV2Modifiers.ahk',
    'AHK/Features/MapV2CustomLayers.ahk',
    'AHK/Features/MapV2CustomOutputs.ahk',
    'AHK/Features/MapV2CustomBlock.ahk',
)
_RETIRED_PLANNER_MARKERS = {
    'AHK/Main.ahk': (b'@AHKMAP-PHYSICAL-ALIASES',),
    'AHK/Features/KeymapsData.ahk': (
        b'@keymaps-virtual-inputs:start', b'@keymaps-extra-modifiers:start',
        b'@keymaps-standard-shift-trigger:', b'@keymaps-owned-block-policy:',
    ),
}
_RETIRED_PLANNER_MESSAGE = (
    'Legacy managed layer configuration requires migration using C16 before editing AHK sources'
)


def _refuse_retired_planner_sources(stage: Path, *, message: str = _RETIRED_PLANNER_MESSAGE) -> None:
    if any((stage / name).is_file() for name in _RETIRED_PLANNER_FILES):
        raise TransactionError(message)
    for name, markers in _RETIRED_PLANNER_MARKERS.items():
        source = stage / name
        if source.is_file() and any(marker in source.read_bytes() for marker in markers):
            raise TransactionError(message)


def commit_validated(pid: str, changes: dict[str, bytes | None], expected: dict[str, str | None],
                     validator: Callable[[Path], None] | None = None,
                     *, dependencies: dict[str, str | None] | None = None,
                     settings_metadata: bool = False,
                     alias_mixed_targets: tuple[str, ...] = (),
                     _test_commit_failure_after: int | None = None,
                     _test_interrupt_after: int | None = None) -> dict:
    """Apply complete validated files to a registered project, or roll back.

    expected[path] must match SHA-256 of existing bytes; None means file must
    not exist. A None new value means delete an existing, hash-matched file. Validator receives a staging copy with changes applied and MUST
    raise if invalid (including absent required AutoHotkey interpreter). Caller
    must serialize writes with the shell's per-installation project lock.
    This low-level API intentionally is NOT exposed to HTTP in Step 03.
    """
    if validator is None or not callable(validator):
        raise TransactionError('An explicit staged-project validator is required')
    if not isinstance(changes,dict) or not 1<=len(changes)<=MAX_CHANGES or set(changes)!=set(expected):
        raise TransactionError('Invalid write set or missing file hashes')
    if settings_metadata and (set(changes)-{'project.json','AHK/Main.ahk'} or 'project.json' not in changes):
        raise TransactionError('Invalid project settings write set')
    if len({name.casefold() for name in changes})!=len(changes):
        raise TransactionError('Case-insensitive duplicate write targets')
    root=_root_for_id(pid)
    if _pending(_journal_home(root)):
        raise TransactionError('Interrupted transaction requires explicit recovery')
    # Read-only dependencies of a derived edit (e.g. active keyboard and
    # device selection) must remain unchanged throughout staged validation.
    # They are never journaled or written.
    dependencies = {} if dependencies is None else dependencies
    if (not isinstance(dependencies,dict) or len(dependencies)>MAX_READ_DEPENDENCIES
        or any(not isinstance(name,str) for name in dependencies)
        or any(name.casefold() in {part.casefold() for part in changes} for name in dependencies)
        or len({name.casefold() for name in dependencies})!=len(dependencies)):
        raise TransactionError('Invalid read-only source dependencies')
    observed={}
    for name,digest in dependencies.items():
        if digest is not None and (not isinstance(digest,str) or len(digest)!=64
                                   or any(c not in '0123456789abcdef' for c in digest)):
            raise TransactionError('Invalid dependency checksum')
        path=_path(root,name)
        if path.exists() and path.stat().st_size>MAX_SOURCE_BYTES:
            raise TransactionError('Read-only source dependency exceeds size limit')
        initial=sha256(path.read_bytes()) if path.exists() else None
        if initial!=digest:
            raise TransactionError('Project dependency changed since the Map opened')
        observed[name]=(path,initial)
    records={}
    for name,new in changes.items():
        if new is not None and (not isinstance(new,bytes) or len(new)>MAX_SOURCE_BYTES):
            raise TransactionError('File content must be bytes, None for deletion, below size limit')
        path=_path(root,name,settings_metadata=settings_metadata)
        original=path.read_bytes() if path.exists() else None
        if original is not None and len(original)>MAX_SOURCE_BYTES:
            raise TransactionError('Original source exceeds size limit')
        if expected[name] != (sha256(original) if original is not None else None):
            raise TransactionError('Source file has changed since it was read')
        if new is None and original is None:
            raise TransactionError('Cannot delete a missing project file')
        if name=="project.json":
            _check_settings_metadata(original,new)
        records[name]=(path,original,new)
    source_write = not settings_metadata and any(name.startswith('AHK/') for name in changes)
    if alias_mixed_targets:
        raise TransactionError(_RETIRED_PLANNER_MESSAGE)
    # Build a disposable validation tree. Copy only project AHK sources, layouts
    # and metadata; reject directory links rather than following them.
    with tempfile.TemporaryDirectory(prefix='ahkmap-transaction-') as tmp:
        stage=Path(tmp)/'project'
        stage.mkdir()
        for section in ('AHK','Hardware/Layouts'):
            origin=root/section
            target=stage/section
            if not origin.exists():
                continue
            for d, dirs, files in os.walk(origin,followlinks=False):
                dpath=Path(d)
                for item in [dpath]+[dpath/x for x in dirs]+[dpath/x for x in files]:
                    if item.is_symlink() or getattr(item,'is_junction',lambda:False)():
                        raise TransactionError('Project tree contains symbolic links')
                rel=dpath.relative_to(root)
                (stage/rel).mkdir(parents=True,exist_ok=True)
                for f in files:
                    src=dpath/f
                    if not stat.S_ISREG(src.stat().st_mode):
                        raise TransactionError('Nonregular source in project')
                    if src.stat().st_size > MAX_SOURCE_BYTES:
                        raise TransactionError('Source exceeds size limit')
                    shutil.copyfile(src,stage/rel/f)
        if source_write:
            # Refuse legacy configurations both before and after the edit.
            # Pin the inspected files (including absent ones) against external
            # edits while the existing staged validator is running.
            _refuse_retired_planner_sources(stage)
            changed_names = {name.casefold() for name in records}
            for name in (*_RETIRED_PLANNER_FILES, *_RETIRED_PLANNER_MARKERS):
                if name.casefold() in changed_names:
                    continue
                candidate = stage / name
                digest = sha256(candidate.read_bytes()) if candidate.is_file() else None
                path = _path(root, name)
                if path.exists() and path.stat().st_size > MAX_SOURCE_BYTES:
                    raise TransactionError('Read-only source dependency exceeds size limit')
                if (sha256(path.read_bytes()) if path.exists() else None) != digest:
                    raise TransactionError('Project dependency changed during staging')
                observed.setdefault(name, (path, digest))
            if len(observed) > MAX_READ_DEPENDENCIES:
                raise TransactionError('Too many read-only source dependencies')
        for name,(_,_,new) in records.items():
            dest=stage/name
            dest.parent.mkdir(parents=True,exist_ok=True)
            if new is None:
                if not dest.is_file():
                    raise TransactionError('Deletion target missing from staged project')
                dest.unlink()
            else:
                dest.write_bytes(new)
        # Legacy planners are retired from checked AHK writes. The guard
        # above also checks the candidate: never generate a bridge or mutate
        # reservation data as a side effect of a modern writer.
        if source_write:
            _refuse_retired_planner_sources(stage)
        validator(stage)
        # Once a project owns native mouse remaps, every staged source or
        # hardware edit must preserve their source and recovery layout. The
        # guard returns the actual inspected hashes for the existing pin check.
        candidate_remaps=stage/'AHK/Features/MapNativeRemaps.ahk'
        if candidate_remaps.is_file() and re.search(rb'(?m)^; @AHKMAP-NATIVE-(?:MOUSE-REMAP: |REMAP: \S+ \S+ (?:LButton|RButton|MButton|XButton1|XButton2)(?: |$))', candidate_remaps.read_bytes()):
            from core.native_remaps import guard_mouse_stage
            for name,digest in guard_mouse_stage(stage).items():
                if name in records:continue
                path=_path(root,name)
                if not path.is_file() or sha256(path.read_bytes())!=digest:
                    raise TransactionError('Project dependency changed during mouse remap validation')
                observed.setdefault(name,(path,digest))
            if len(observed)>MAX_READ_DEPENDENCIES:raise TransactionError('Too many read-only source dependencies')
        for name,(path,initial) in observed.items():
            _path(root,name)
            if path.exists() and path.stat().st_size>MAX_SOURCE_BYTES:
                raise TransactionError('Read-only source dependency exceeds size limit')
            current=sha256(path.read_bytes()) if path.exists() else None
            if current!=initial:
                raise TransactionError('Concurrent external dependency edit detected; no changes applied')
        # Hashes are checked again immediately before commit. The shell lock
        # serializes all in-app writers; external editors are not cooperative.
        for name,(path,old,_) in records.items():
            _path(root,name,settings_metadata=settings_metadata)
            current=path.read_bytes() if path.exists() else None
            if current!=old:
                raise TransactionError('Concurrent external edit detected; no changes applied')
        journal = _write_journal(root, records,settings_metadata=settings_metadata)
        done=[]
        try:
            for idx,(name,(path,old,new)) in enumerate(records.items()):
                if _test_commit_failure_after is not None and idx>=_test_commit_failure_after:
                    raise OSError('Injected commit failure')
                path.parent.mkdir(parents=True,exist_ok=True)
                if new is None:
                    path.unlink()
                else:
                    fd,temp=tempfile.mkstemp(prefix='.ahkmap-',suffix='.tmp',dir=path.parent)
                    try:
                        with os.fdopen(fd,'wb') as stream:
                            stream.write(new);stream.flush();os.fsync(stream.fileno())
                        os.replace(temp,path)
                    finally:
                        if os.path.exists(temp): os.unlink(temp)
                done.append((path,old))
                if _test_interrupt_after is not None and idx>=_test_interrupt_after-1:
                    raise SystemExit('Simulated abrupt termination; recovery journal retained')
        except Exception as error:
            recovery_errors=[]
            for path,old in reversed(done):
                try:
                    if old is None: path.unlink(missing_ok=True)
                    else:
                        fd,temp=tempfile.mkstemp(prefix='.ahkmap-restore-',suffix='.tmp',dir=path.parent)
                        try:
                            with os.fdopen(fd,'wb') as stream:
                                stream.write(old);stream.flush();os.fsync(stream.fileno())
                            os.replace(temp,path)
                        finally:
                            if os.path.exists(temp): os.unlink(temp)
                except Exception as e:
                    recovery_errors.append(str(e))
            if recovery_errors:
                raise TransactionError('Write failed and rollback requires manual recovery') from error
            shutil.rmtree(journal)
            raise TransactionError('Write failed; prior files restored') from error
        shutil.rmtree(journal)
        return {'project_id':pid,'updated':sorted(records),'hashes':{name:sha256(new) if new is not None else None for name,(_,_,new) in records.items()}}
