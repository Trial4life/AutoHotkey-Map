"""Step 07.A1: bounded, internal .ahkproj snapshots with immutable captured files.

Uses the existing project_store exporter and archive schema. Never runs scripts,
changes Main, imports, restores, or touches global application preferences.
"""
from __future__ import annotations
import hashlib
import io
import shutil
import json
import os
from pathlib import Path
import re
import stat
import uuid
import zipfile

import project_store as store

MAX_SNAPSHOTS = 100
RESTORE_BACKUP_MARKER = "__AHKMAP_BACKUP_PRE_RESTORE__"
MAX_MANIFEST_BYTES = 1024 * 1024


def _project_root(project_id):
    pid = store._id(project_id)
    reg = store._read_registry()
    entry = next((p for p in reg['projects'] if p['id'] == pid), None)
    if entry is None or store._project(entry)['state'] != 'ready':
        raise store.ProjectError('Snapshot project is missing or invalid')
    return pid, store._folder(entry)


def _no_link(path):
    if path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
        raise store.ProjectError('Snapshot location must not contain links or junctions')
    if path.exists() and not path.is_dir():
        raise store.ProjectError('Snapshot location is not a directory')


def _snap_dir(root, *, create=False):
    internal = root / '.map'
    snapshots = internal / 'snapshots'
    for path in (root, internal, snapshots):
        _no_link(path)
        if create and path != root:
            path.mkdir(exist_ok=True)
    return snapshots


def _snapshot_file(directory, snapshot_id):
    ident = store._id(snapshot_id)
    path = directory / (ident + '.ahkproj')
    if path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
        raise store.ProjectError('Snapshot is not a regular file')
    return path


def _label(value):
    if value is None:
        return ''
    if not isinstance(value, str):
        raise store.ProjectError('Snapshot label must be text')
    value = value.strip()
    if len(value) > 80 or any(ord(c) < 32 or ord(c)==127 for c in value):
        raise store.ProjectError('Snapshot label is invalid (maximum 80 characters)')
    return value


def _manifest_from_zip(z):
    store.require_archive_compression(z)
    info = next((x for x in z.infolist() if x.filename == 'manifest.json'), None)
    if info is None or info.file_size > MAX_MANIFEST_BYTES:
        raise store.ProjectError('Snapshot manifest missing or too large')
    try:
        manifest = json.loads(z.read(info))
    except (json.JSONDecodeError, UnicodeError, KeyError, RuntimeError, zipfile.BadZipFile) as exc:
        raise store.ProjectError('Snapshot manifest cannot be read') from exc
    if not isinstance(manifest, dict) or manifest.get('archive_schema') != 1 or manifest.get('kind') != 'snapshot':
        raise store.ProjectError('Invalid snapshot manifest')
    spec=manifest.get('project')
    snap=manifest.get('snapshot')
    if not isinstance(spec, dict) or not isinstance(snap, dict):
        raise store.ProjectError('Missing snapshot metadata')
    store._id(spec.get('id'))
    store._family(spec.get('ahk_family'))
    store._name(spec.get('name'))
    _label(snap.get('label'))
    if not isinstance(manifest.get('created_at'), str) or len(manifest['created_at']) > 48:
        raise store.ProjectError('Invalid snapshot date')
    return manifest


def _verify_bytes(blob, expected_id, expected_family):
    if len(blob) > store.MAX_ARCHIVE:
        raise store.ProjectError('Snapshot exceeds archive size limit')
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            infos=z.infolist()
            if len(infos) > store.MAX_FILES + 1:
                raise store.ProjectError('Too many snapshot entries')
            manifest=_manifest_from_zip(z)
            spec=manifest['project']
            if spec['id'] != expected_id or spec['ahk_family'] != expected_family:
                raise store.ProjectError('Snapshot belongs to a different project or AHK family')
            seen=set(); total=0
            for info in infos:
                if info.is_dir() or info.flag_bits & 1 or info.orig_filename != info.filename:
                    raise store.ProjectError('Invalid snapshot archive entry')
                if info.filename != 'manifest.json':
                    store._checked_relative(info.filename)
                if info.filename.casefold() in seen:
                    raise store.ProjectError('Duplicate snapshot archive entry')
                seen.add(info.filename.casefold())
                if ((info.external_attr >> 16) & 0o170000) == 0o120000:
                    raise store.ProjectError('Snapshot contains a link')
                total += info.file_size
                if info.file_size > store.MAX_BYTES or total > store.MAX_BYTES + MAX_MANIFEST_BYTES:
                    raise store.ProjectError('Snapshot uncompressed size exceeds limit')
            store._checked_tree(info.filename for info in infos if info.filename!='manifest.json')
            declared={}
            files=manifest.get('files')
            if not isinstance(files, list) or len(files) > store.MAX_FILES:
                raise store.ProjectError('Invalid snapshot file index')
            for f in files:
                if not isinstance(f, dict):
                    raise store.ProjectError('Invalid snapshot file metadata')
                path=store._checked_relative(f.get('path'))
                key=path.casefold()
                if key in declared or type(f.get('size')) is not int or f['size'] < 0 or not isinstance(f.get('sha256'),str) or not re.fullmatch('[0-9a-f]{64}',f['sha256']):
                    raise store.ProjectError('Invalid snapshot checksums')
                declared[key]=(path,f)
            if set(declared) != (seen - {'manifest.json'}) or 'project.json' not in declared or 'AHK/main.ahk'.casefold() not in declared:
                raise store.ProjectError('Snapshot file index is inconsistent')
            store._checked_tree(path for path,_ in declared.values())
            if declared['project.json'][0]!='project.json' or declared['ahk/main.ahk'][0]!='AHK/Main.ahk':
                raise store.ProjectError('Snapshot required paths must use canonical spelling')
            decoded_project=None
            for path,f in declared.values():
                info=z.getinfo(path)
                if info.file_size != f['size']:
                    raise store.ProjectError('Snapshot file size mismatch')
                data=z.read(info)
                if hashlib.sha256(data).hexdigest() != f['sha256']:
                    raise store.ProjectError('Snapshot checksum mismatch')
                if path=='project.json':
                    decoded_project=json.loads(data)
            if not isinstance(decoded_project,dict) or decoded_project.get('id') != expected_id or decoded_project.get('ahk_family') != expected_family or decoded_project.get('entrypoint') != 'AHK/Main.ahk' or decoded_project.get('schema_version') != 1 or decoded_project.get('name') != spec.get('name'):
                raise store.ProjectError('Snapshot project metadata mismatch')
            engine=decoded_project.get('engine')
            if not isinstance(engine, dict) or engine.get('state') not in ('pending','installed'):
                raise store.ProjectError('Snapshot engine metadata is invalid')
            if engine['state']=='installed':
                filename=engine.get('relative_path')
                if filename!='AHK/_runtime/Keymaps.ahk' or filename.casefold() not in declared:
                    raise store.ProjectError('Snapshot engine is missing')
                data=z.read(filename)
                if hashlib.sha256(data).hexdigest()!=engine.get('sha256'):
                    raise store.ProjectError('Snapshot runtime checksum mismatch')
            return {'verified':True,'files':len(files),'uncompressed_bytes':sum(f['size'] for f in files),
                    'created_at':manifest['created_at'],'label':_label(manifest['snapshot'].get('label'))}
    except (zipfile.BadZipFile, UnicodeError, OSError, KeyError, TypeError, ValueError) as exc:
        if isinstance(exc, store.ProjectError):
            raise
        raise store.ProjectError('Snapshot is corrupt or unsupported') from exc


def create_snapshot(project_id, label='', *, _recovery_backup=False):
    pid, root=_project_root(project_id)
    label=_label(label)
    if label == RESTORE_BACKUP_MARKER and not _recovery_backup:
        raise store.ProjectError('Reserved backup label cannot be used for an ordinary snapshot')
    directory=_snap_dir(root, create=True)
    if sum(1 for p in directory.iterdir() if p.name.endswith('.ahkproj')) >= MAX_SNAPSHOTS:
        raise store.ProjectError('Snapshot limit reached (100 per project)')
    # The canonical export writer excludes the entire .map tree: no recursion,
    # private rollback journals, snapshots or UI runtime state are distributed.
    payload, _ = store.export_project(pid, kind='snapshot', label=label)
    family=store._project(next(p for p in store._read_registry()['projects'] if p['id']==pid))['family']
    details=_verify_bytes(payload,pid,family)
    ident=str(uuid.uuid4())
    destination=_snapshot_file(directory,ident)
    temp=directory/('.creating-' + ident + '.tmp')
    try:
        with temp.open('xb') as file:
            file.write(payload)
            file.flush()
            os.fsync(file.fileno())
        if destination.exists():
            raise store.ProjectError('Snapshot ID collision')
        os.replace(temp,destination)
    finally:
        temp.unlink(missing_ok=True)
    return {'id':ident,'created_at':details['created_at'],'label':label,'size_bytes':len(payload),'files':details['files'],'integrity':'verified'}


def list_snapshots(project_id):
    pid,root=_project_root(project_id)
    directory=_snap_dir(root)
    if not directory.is_dir():
        return {'project_id':pid,'snapshots':[]}
    entries=[]
    for path in directory.iterdir():
        if not path.name.endswith('.ahkproj'):
            continue
        if len(entries)>=MAX_SNAPSHOTS:
            raise store.ProjectError('Snapshot directory exceeds listing limit')
        ident=path.name[:-8]
        store._id(ident)
        if path.is_symlink() or getattr(path,'is_junction',lambda:False)():
            raise store.ProjectError('Unsafe snapshot entry')
        st=path.lstat()
        if not stat.S_ISREG(st.st_mode):
            raise store.ProjectError('Unsafe snapshot entry')
        item={'id':ident,'size_bytes':st.st_size,'integrity':'unchecked','created_at':'','label':''}
        if st.st_size > store.MAX_ARCHIVE:
            item['integrity']='unreadable'
        else:
            try:
                with zipfile.ZipFile(path) as z:
                    m=_manifest_from_zip(z)
                    if m['project']['id']!=pid:
                        raise store.ProjectError('Snapshot ID mismatch')
                    item['created_at']=m['created_at'];item['label']=_label(m['snapshot'].get('label'))
            except store.UnsupportedArchiveCompression:
                item['integrity']='unreadable'
                item['unsupported_compression']=True
            except (OSError, ValueError, RuntimeError, zipfile.BadZipFile, store.ProjectError):
                item['integrity']='unreadable'
        entries.append(item)
    entries.sort(key=lambda x:(x['created_at'],x['id']), reverse=True)
    return {'project_id':pid,'snapshots':entries}


def verify_snapshot(project_id, snapshot_id):
    pid,root=_project_root(project_id)
    directory=_snap_dir(root)
    path=_snapshot_file(directory,snapshot_id)
    if not path.is_file():
        raise store.ProjectError('Snapshot not found')
    size=store._regular_file(path)
    if size>store.MAX_ARCHIVE:
        raise store.ProjectError('Snapshot exceeds archive size limit')
    family=store._project(next(p for p in store._read_registry()['projects'] if p['id']==pid))['family']
    details=_verify_bytes(path.read_bytes(), pid, family)
    return {'id':store._id(snapshot_id), **details,'size_bytes':size}


# Step 07.A2: immutable, authenticated preview. Only compare the canonical
# .ahkproj content; do not touch the project, registry, snapshot or runtime.
def preview_snapshot(project_id, snapshot_id):
    pid, root = _project_root(project_id)
    directory = _snap_dir(root)
    archive = _snapshot_file(directory, snapshot_id)
    if not archive.is_file():
        raise store.ProjectError('Snapshot not found')
    if store._regular_file(archive) > store.MAX_ARCHIVE:
        raise store.ProjectError('Snapshot exceeds archive size limit')
    entry = next((p for p in store._read_registry()['projects'] if p['id'] == pid), None)
    if entry is None:
        raise store.ProjectError('Unknown project')
    family = store._project(entry)['family']
    # A damaged snapshot must never produce a plausible-looking comparison.
    payload = archive.read_bytes()
    verified = _verify_bytes(payload, pid, family)
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        manifest = _manifest_from_zip(z)
    archived = {f['path'].casefold(): (f['path'], f['sha256'], f['size']) for f in manifest['files']}
    # Same export scope as the snapshot, including the canonical exclusions.
    live = {}
    total = 0
    for name, path in store._project_files(root):
        key = name.casefold()
        if key in live:
            raise store.ProjectError('Case-insensitive project path collision')
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode) or path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
            raise store.ProjectError('Unsafe current project file')
        digest = hashlib.sha256()
        size = 0
        # Use no-follow on platforms that provide it and pin the file identity
        # against a concurrent rename/junction swap before reading bytes.
        flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
        descriptor = os.open(path, flags)
        with os.fdopen(descriptor, 'rb') as source:
            current = os.fstat(source.fileno())
            if (current.st_dev, current.st_ino) != (before.st_dev, before.st_ino) or not stat.S_ISREG(current.st_mode):
                raise store.ProjectError('Project file changed during comparison; retry')
            while True:
                chunk = source.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                total += len(chunk)
                if size > store.MAX_BYTES or total > store.MAX_BYTES:
                    raise store.ProjectError('Project exceeds comparison size limit')
                digest.update(chunk)
        after = path.lstat()
        # Detect the most common external-editor races; never present an
        # uncertain read as a reliable diff for a later restore.
        if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) or after.st_size != size:
            raise store.ProjectError('Project file changed during comparison; retry')
        live[key] = (name, digest.hexdigest(), size)
    changes = []
    unchanged_files = []
    counts = {'added': 0, 'modified': 0, 'removed': 0, 'unchanged': 0}
    for key in sorted(set(archived) | set(live)):
        old, now = archived.get(key), live.get(key)
        # Changes refer to the CURRENT project relative to the SNAPSHOT.
        change = ('added' if old is None else 'removed' if now is None else
                  'unchanged' if old[1:] == now[1:] else 'modified')
        counts[change] += 1
        if change != 'unchanged':
            changes.append({'path': now[0] if now else old[0], 'change': change})
        else:
            unchanged_files.append(now[0])
    # A3: bind a future restore to the exact verified archive and CURRENT file state.
    # No trust in client-side change counts or a previous preview after edits.
    token_input={'archive':hashlib.sha256(payload).hexdigest(),
                 'live':[(key,*live[key]) for key in sorted(live)]}
    restore_token=hashlib.sha256(json.dumps(token_input,ensure_ascii=False,separators=(',',':')).encode('utf-8')).hexdigest()
    return {'id': store._id(snapshot_id), 'created_at': verified['created_at'],
            'label': verified['label'], 'counts': counts, 'changes': changes,
            'unchanged_files': unchanged_files,
            'files_compared': len(archived), 'read_only': True, 'restore_token': restore_token,
            'delete_token': hashlib.sha256(payload).hexdigest()}


# Step 07.A3 — stop-only, verified, project-scoped restore. Called under
# LocalServer.project_lock. NEVER run/stop/restart Main as part of restoration.
# The project's private .map tree stays outside the archive and is preserved.
def restore_snapshot(project_id, snapshot_id, expected_state, *, acknowledged=False):
    if acknowledged is not True:
        raise store.ProjectError('Explicit restore confirmation is required')
    if not isinstance(expected_state, str) or not re.fullmatch(r'[0-9a-f]{64}', expected_state):
        raise store.ProjectError('Restore requires a valid current preview token')
    pid, root = _project_root(project_id)
    current = preview_snapshot(pid, snapshot_id)
    if current['restore_token'] != expected_state:
        raise store.ProjectError('Project or snapshot changed since preview; inspect again')
    path = _snapshot_file(_snap_dir(root), snapshot_id)
    family = store._project(next(e for e in store._read_registry()['projects'] if e['id'] == pid))['family']
    payload = path.read_bytes()
    _verify_bytes(payload, pid, family)
    # Ensure the complete tree, including the otherwise excluded internal .map,
    # contains no junctions, symlinks or special files before moving anything.
    for parent, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            item = Path(parent) / name
            if item.is_symlink() or getattr(item,'is_junction',lambda:False)():
                raise store.ProjectError('Restore refused: project contains a link or junction')
            mode = item.lstat().st_mode
            if not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
                raise store.ProjectError('Restore refused: unsafe project entry')
    # Stage a full replacement, without extracting .map from the untrusted zip.
    # A fixed id-scoped transaction name is intentionally used: an interrupted
    # earlier restore must be inspected, never overwritten or deleted blindly.
    tx = str(uuid.uuid4())
    stage = store.PROJECTS / ('.restore-stage-' + tx)
    old = store.PROJECTS / ('.restore-original-' + tx)
    if stage.exists() or old.exists():
        raise store.ProjectError('Restore transaction directory already exists')
    # Stale quarantines from earlier crashes require manual recovery.
    for item in store.PROJECTS.iterdir():
        if item.name.startswith(('.restore-stage-', '.restore-original-')):
            raise store.ProjectError('An interrupted restore needs manual review before continuing')
    stage.mkdir()
    for directory in ('AHK/Apps','AHK/Hotkeys','AHK/Features','AHK/Lib','AHK/_runtime',
                      'Hardware/Layouts/Keyboards','Hardware/Layouts/Mice','Resources'):
        (stage / directory).mkdir(parents=True,exist_ok=True)
    # Windows cannot reliably rename an entire project directory when a file
    # explorer, editor or another process has a handle to that directory.
    # Swap ONLY archive-scope files, keeping the root directory, its identity,
    # every .map snapshot, and its open directory handles unchanged.
    committed = False
    rollback_clean = False
    moved_original = []
    moved_new = []
    backup = None
    old.mkdir()
    try:
        with zipfile.ZipFile(io.BytesIO(payload)) as z:
            manifest = _manifest_from_zip(z)
            for item in manifest['files']:
                relative = store._checked_relative(item['path'])
                target = stage.joinpath(*relative.split('/'))
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open('xb') as output:
                    output.write(z.read(relative))
                    output.flush()
                    os.fsync(output.fileno())
        # Validate full stage and project ID before touching any live files.
        store._check_staged_inventory(stage, (item['path'] for item in manifest['files']))
        staged_files = store._project_files(stage)
        # An existing NTFS short-name alias must not route a staged file into
        # the live private .map directory. Check before backup or any move.
        internal = (root/'.map').resolve()
        for relative,_ in staged_files:
            target = root.joinpath(*relative.split('/'))
            if target.resolve().is_relative_to(internal):
                raise store.ProjectError('Restore would target internal project state')
        if staged_files and (stage/'project.json').is_file():
            metadata = json.loads((stage/'project.json').read_text(encoding='utf-8'))
            if metadata.get('id') != pid or metadata.get('ahk_family') != family:
                raise store.ProjectError('Staged snapshot project identity mismatch')
            store._check_display_name_available(metadata.get('name'),store._read_registry(),exclude_id=pid)
        else:
            raise store.ProjectError('Incomplete staged snapshot')
        if preview_snapshot(pid, snapshot_id)['restore_token'] != expected_state:
            raise store.ProjectError('Current project changed during restore staging; inspect again')
        # Backup before committing; a failed restore retains this checkpoint.
        backup = create_snapshot(pid, RESTORE_BACKUP_MARKER, _recovery_backup=True)
        if preview_snapshot(pid, snapshot_id)['restore_token'] != expected_state:
            raise store.ProjectError('Project changed during backup; inspect again')
        live_files = store._project_files(root)
        # 1. Quarantine original files, including files absent from the archive.
        # 2. Move staged files into the same project directory. A failed move
        #    rolls back both groups without moving the entire project root.
        for relative, source in live_files:
            target = old.joinpath(*relative.split('/'))
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                source.rename(target)
            except OSError as exc:
                raise store.ProjectError('Restore could not move a project file; close editors or file viewers and retry: '+relative) from exc
            moved_original.append((source, target))
        for relative, source in staged_files:
            target = root.joinpath(*relative.split('/'))
            target.parent.mkdir(parents=True,exist_ok=True)
            try:
                if target.exists() or target.is_symlink() or target.resolve().is_relative_to(internal):
                    raise OSError('Restore destination already exists or is internal')
                source.rename(target)
            except OSError as exc:
                raise store.ProjectError('Restore could not install a snapshot file: '+relative) from exc
            moved_new.append((target, source))
        committed=True
    except Exception:
        try:
            for live, staged in reversed(moved_new):
                if live.exists():
                    staged.parent.mkdir(parents=True,exist_ok=True)
                    live.rename(staged)
            for live, quarantined in reversed(moved_original):
                live.parent.mkdir(parents=True,exist_ok=True)
                quarantined.rename(live)
            rollback_clean=True
        except OSError as rollback_error:
            raise store.ProjectError('Restore rollback needs manual recovery; retained restore transaction directories') from rollback_error
        raise
    finally:
        if committed or rollback_clean or (not moved_original and not moved_new):
            # If rollback was incomplete, retain both directories for recovery.
            try:
                shutil.rmtree(stage)
            except OSError:
                if not committed:
                    raise store.ProjectError('Restore staging cleanup failed; inspect transaction directories')
            if not committed:
                shutil.rmtree(old)
    cleanup_pending=False
    try:
        shutil.rmtree(old)
    except OSError:
        cleanup_pending=True
    return {'restored':True,'id':store._id(snapshot_id),
            'backup_snapshot_id': backup['id'], 'cleanup_pending':cleanup_pending,
            'files':current['files_compared']}


def delete_snapshot(project_id, snapshot_id, expected_archive, *, acknowledged=False):
    """Delete exactly one verified snapshot under the server project lock."""
    if acknowledged is not True or not isinstance(expected_archive, str) or not re.fullmatch(r'[0-9a-f]{64}', expected_archive):
        raise store.ProjectError('Snapshot deletion requires explicit confirmation and a matching preview')
    pid, root = _project_root(project_id)
    directory = _snap_dir(root)
    path = _snapshot_file(directory, snapshot_id)
    if not path.is_file() or store._regular_file(path) > store.MAX_ARCHIVE:
        raise store.ProjectError('Snapshot not found or invalid')
    before = path.lstat()
    payload = path.read_bytes()
    if hashlib.sha256(payload).hexdigest() != expected_archive:
        raise store.ProjectError('Snapshot changed since preview; select it again')
    family = store._project(next(p for p in store._read_registry()['projects'] if p['id'] == pid))['family']
    _verify_bytes(payload, pid, family)
    current = _snapshot_file(_snap_dir(root), snapshot_id).lstat()
    if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns):
        raise store.ProjectError('Snapshot changed since preview; select it again')
    path.unlink()
    return {'id': store._id(snapshot_id), 'deleted': True}


def rename_snapshot(project_id, snapshot_id, expected_archive, label, *, acknowledged=False):
    """Change only the label of a verified ordinary snapshot, atomically."""
    if acknowledged is not True or not isinstance(expected_archive,str) or not re.fullmatch(r'[0-9a-f]{64}',expected_archive):
        raise store.ProjectError('Snapshot rename requires confirmation and a matching preview')
    label=_label(label)
    if label in (RESTORE_BACKUP_MARKER,'Pre-ripristino automatico'):
        raise store.ProjectError('Reserved backup label cannot be used for an ordinary snapshot')
    pid,root=_project_root(project_id)
    path=_snapshot_file(_snap_dir(root),snapshot_id)
    if not path.is_file() or store._regular_file(path)>store.MAX_ARCHIVE:
        raise store.ProjectError('Snapshot not found or invalid')
    before=path.lstat();payload=path.read_bytes()
    if hashlib.sha256(payload).hexdigest()!=expected_archive:
        raise store.ProjectError('Snapshot changed since preview; select it again')
    family=store._project(next(p for p in store._read_registry()['projects'] if p['id']==pid))['family']
    details=_verify_bytes(payload,pid,family)
    if details['label'] in (RESTORE_BACKUP_MARKER,'Pre-ripristino automatico'):
        raise store.ProjectError('Automatic recovery backup names are reserved')
    if details['label']==label:
        return {'id':store._id(snapshot_id),'renamed':True,'label':label}
    output=io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(payload)) as original,zipfile.ZipFile(output,'w') as updated:
        manifest=_manifest_from_zip(original)
        manifest['snapshot']['label']=label
        for info in original.infolist():
            data=(json.dumps(manifest,ensure_ascii=False,indent=2).encode('utf-8') if info.filename=='manifest.json' else original.read(info))
            updated.writestr(info,data)
    replacement=output.getvalue()
    _verify_bytes(replacement,pid,family)
    temp=path.parent/('.renaming-'+str(uuid.uuid4())+'.tmp')
    try:
        with temp.open('xb') as stream:
            stream.write(replacement);stream.flush();os.fsync(stream.fileno())
        current=_snapshot_file(_snap_dir(root),snapshot_id).lstat()
        if (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)!=(current.st_dev,current.st_ino,current.st_size,current.st_mtime_ns) or hashlib.sha256(path.read_bytes()).hexdigest()!=expected_archive:
            raise store.ProjectError('Snapshot changed since preview; select it again')
        os.replace(temp,path)
    finally:
        temp.unlink(missing_ok=True)
    return {'id':store._id(snapshot_id),'renamed':True,'label':label}
