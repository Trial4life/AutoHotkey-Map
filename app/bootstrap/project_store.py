"""Step 02: isolated project registry, starter creation and portable .ahkproj archives.

The legacy AutoHotkey parser / UI is deliberately not reimplemented here.
No AHK source in an imported legacy tree is executed or rewritten.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import shutil
import stat
import unicodedata
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / 'data'
PROJECTS = DATA / 'projects'
REGISTRY = DATA / 'projects.json'
TEMPLATES = ROOT / 'app' / 'templates' / 'projects'
ENGINE_V1 = ROOT / 'app' / 'runtime' / 'ahk' / 'v1' / 'Keymaps.ahk'
MAX_FILES = 2000
MAX_BYTES = 64 * 1024 * 1024
MAX_ARCHIVE = 32 * 1024 * 1024

class ProjectError(ValueError):
    pass


class UnsupportedArchiveCompression(ProjectError):
    pass


def require_archive_compression(z):
    """Check every entry's central-directory method before any payload read."""
    if any(info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
           for info in z.infolist()):
        raise UnsupportedArchiveCompression('Unsupported archive compression; use ZIP Stored or DEFLATE')

def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')

def atomic_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.' + secrets.token_hex(8) + '.tmp')
    try:
        with tmp.open('xb') as f:
            f.write((json.dumps(value, indent=2, ensure_ascii=False) + '\n').encode('utf-8'))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)

def _id(value):
    try:
        u = uuid.UUID(str(value))
        if str(u) == str(value):
            return str(u)
    except (ValueError, AttributeError):
        pass
    raise ProjectError('Invalid project identifier')

def _name(value):
    if not isinstance(value, str):
        raise ProjectError('A project name is required')
    value = value.strip()
    if not 1 <= len(value) <= 120 or any(ord(c) < 32 or c in '/\\<>:"|?*' for c in value) or value.endswith('.'):
        raise ProjectError('Use a project name of 1–120 characters without path characters')
    return value

def _family(value):
    if value not in ('v1', 'v2'):
        raise ProjectError('Choose AutoHotkey v1.1 or v2')
    return value

# Physical folder names keep the case of the user-provided project name.
# Spaces are replaced with underscores; UUIDs exist only in project.json.
def _windows_component(part):
    # Win32 names, including device aliases with an extension or a space
    # before the first dot. Check independently of the host filesystem.
    base = part.split('.')[0].rstrip(' ').upper()
    if (not part or part in ('.', '..') or part.endswith((' ', '.'))
        or any(ord(c) < 32 or c in '<>:"/\\|?*' or 0xD800 <= ord(c) <= 0xDFFF for c in part)
        or base in {'CON', 'PRN', 'AUX', 'NUL', 'CONIN$', 'CONOUT$'}
        or re.fullmatch(r'(?:COM|LPT)[1-9¹²³]', base)):
        raise ProjectError('Windows-reserved file name')
    return part


def _folder_name(name):
    value = unicodedata.normalize('NFC', _name(name))
    folder = re.sub(r'\s+', '_', value)
    try:
        _windows_component(folder)
        if folder.startswith('.'):
            raise ProjectError('Windows-reserved file name')
    except ProjectError as exc:
        raise ProjectError('Choose a project name that is not reserved by Windows') from exc
    return folder

def _check_name_available(name, registry, *, exclude_id=None):
    folder = _folder_name(name)
    # Compare case-insensitively even on a case-sensitive development system: Windows
    # is normally case-insensitive and user-facing names should not be ambiguous.
    key = folder.casefold()
    for entry in registry['projects']:
        if entry['id'] == exclude_id:
            continue
        if entry['relative_path'].casefold() == key:
            raise ProjectError('PROJECT_NAME_TAKEN')
        candidate = _project(entry)
        if candidate['state'] == 'ready' and candidate['name'].casefold() == name.casefold():
            raise ProjectError('PROJECT_NAME_TAKEN')
    if PROJECTS.exists():
        if any(child.name.casefold() == key for child in PROJECTS.iterdir()):
            raise ProjectError('PROJECT_NAME_TAKEN')
    return folder

def check_project_name(name):
    """Read-only check for UI feedback; final create/import rechecks under the server lock."""
    try:
        _check_name_available(name, _read_registry())
        return {'available': True}
    except ProjectError as exc:
        if str(exc) == 'PROJECT_NAME_TAKEN':
            return {'available': False, 'reason': 'taken'}
        return {'available': False, 'reason': 'invalid'}

def _check_display_name_available(name, registry, *, exclude_id):
    # Renaming changes metadata only, not the on-disk folder name.
    for entry in registry['projects']:
        if entry['id'] == exclude_id:
            continue
        candidate = _project(entry)
        if candidate['state'] == 'ready' and candidate['name'].casefold() == name.casefold():
            raise ProjectError('PROJECT_NAME_TAKEN')

def _regular_file(path: Path):
    try:
        info = path.lstat()
    except OSError as e:
        raise ProjectError('Missing file in project') from e
    if not stat.S_ISREG(info.st_mode) or path.is_symlink():
        raise ProjectError('Symlinks and nonregular project files are not supported')
    return info.st_size

def _read_registry():
    if DATA.is_symlink() or PROJECTS.is_symlink() or REGISTRY.is_symlink():
        raise ProjectError('Symlinked project registry locations are not supported')
    if not REGISTRY.exists():
        return {'schema_version': 1, 'last_opened_project_id': None, 'projects': []}
    try:
        value = json.loads(REGISTRY.read_text(encoding='utf-8'))
        if (not isinstance(value, dict) or value.get('schema_version') != 1 or not isinstance(value.get('projects'), list)):
            raise ValueError('Invalid registry structure')
        if len(value['projects']) > 1000:
            raise ValueError('Too many projects')
        ids = set()
        for item in value['projects']:
            ident = _id(item['id'])
            rel = item['relative_path']
            if not isinstance(rel, str) or len(rel) > 120 or rel != _folder_name(rel):
                raise ValueError('Unsafe registry path')
            if ident in ids:
                raise ValueError('Duplicate project ID')
            ids.add(ident)
        last = value.get('last_opened_project_id')
        if last is not None:
            _id(last)
        return value
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise ProjectError('Project registry is invalid. Restore data/projects.json from a backup; it has not been overwritten.') from e

def _folder(item):
    root = PROJECTS.resolve()
    dest = PROJECTS / item['relative_path']
    if dest.is_symlink() or not dest.resolve().is_relative_to(root):
        raise ProjectError('Unsafe project folder')
    return dest

def _activity_path(folder):
    directory = folder / '.map'
    path = directory / 'last_modified.json'
    for candidate in (folder, directory, path):
        if candidate.is_symlink() or getattr(candidate, 'is_junction', lambda: False)():
            raise ProjectError('Unsafe project activity location')
    if path.exists() and not path.is_file():
        raise ProjectError('Invalid project activity location')
    return path


def record_project_change(pid):
    """Record only a successful Map mutation; not an archive member."""
    pid = _id(pid)
    entry = next((p for p in _read_registry()['projects'] if p['id'] == pid), None)
    if entry is None:
        raise ProjectError('Unknown project')
    path = _activity_path(_folder(entry))
    stamp = utc_now()
    atomic_json(path, {'project_id': pid, 'modified_at': stamp})
    return stamp


def _last_modified(folder, pid, fallback):
    try:
        value = json.loads(_activity_path(folder).read_text('utf-8'))
        stamp = value['modified_at']
        if value['project_id'] == pid and datetime.fromisoformat(stamp).tzinfo is not None:
            return stamp
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return fallback


def _project(item):
    folder = _folder(item)
    if not folder.is_dir():
        return {'id':item['id'], 'name':item['relative_path'], 'folder':item['relative_path'], 'state':'missing'}
    p = folder / 'project.json'
    try:
        if p.is_symlink():
            raise ValueError('Symlink')
        metadata_bytes=p.read_bytes()
        value = json.loads(metadata_bytes.decode('utf-8'))
        if (value.get('schema_version') != 1 or _id(value['id']) != item['id']
            or value.get('entrypoint') != 'AHK/Main.ahk' or value.get('ahk_family') not in ('v1','v2')
            or not isinstance(value.get('engine'), dict)
            or value['engine'].get('state') not in ('installed','pending')
            or not (folder/'AHK/Main.ahk').is_file()):
            raise ValueError('Invalid metadata')
        if value['engine']['state']=='installed':
            engine=value['engine']
            runtime=folder/'AHK/_runtime/Keymaps.ahk'
            if (engine.get('relative_path')!='AHK/_runtime/Keymaps.ahk' or runtime.is_symlink() or not runtime.is_file()
                or hashlib.sha256(runtime.read_bytes()).hexdigest()!=engine.get('sha256')):
                raise ValueError('Managed engine differs from its recorded checksum')
        result = {'id':item['id'], 'name':_name(value['name']), 'folder':item['relative_path'],
                  'family':value['ahk_family'], 'engine':value['engine']['state'], 'state':'ready',
                  'created_at':value.get('created_at',''), 'modified_at':_last_modified(folder,item['id'],value.get('created_at','')), 'legacy_staged':(folder/'LegacySource').exists()}
        from project_tray import settings
        result['tray_tooltip']=settings(value.get('tray_tooltip'))
        main=folder/'AHK/Main.ahk'
        result['settings_token']=None
        result['tray_open_map']=False
        if not any(x.is_symlink() or getattr(x,'is_junction',lambda:False)() for x in (folder,p,main.parent,main)) and main.stat().st_size<=2*1024*1024:
            from project_tray import menu_enabled
            raw=main.read_bytes()
            result['tray_open_map']=menu_enabled(raw, result['family'])
            result['settings_token']=hashlib.sha256(metadata_bytes+b'\x00'+raw).hexdigest()
        return result
    except (OSError, ValueError, KeyError, TypeError):
        return {'id':item['id'], 'name':item['relative_path'], 'folder':item['relative_path'], 'state':'invalid'}

def list_projects():
    reg = _read_registry()
    projects = [_project(p) for p in reg['projects']]
    selected = next((p['id'] for p in projects if p['id']==reg.get('last_opened_project_id') and p['state']=='ready'), None)
    if selected is None:
        selected = next((p['id'] for p in projects if p['state']=='ready'), None)
    return {'projects': projects, 'selected':selected,
            'projects_detected': len(projects)}

def _create_base(name, family, *, archive_source=None, tray_tooltip=None, tray_open_map=False):
    name, family = _name(name), _family(family)
    reg = _read_registry()
    pid = str(uuid.uuid4())
    foldername = _check_name_available(name, reg)
    PROJECTS.mkdir(parents=True, exist_ok=True)
    stage = PROJECTS / ('.staging-' + pid)
    dest = PROJECTS / foldername
    if stage.exists():
        raise ProjectError('A staging directory already exists')
    stage.mkdir()
    try:
        for d in ('AHK/Apps','AHK/Hotkeys','AHK/Features','AHK/Lib','AHK/_runtime',
                  'Hardware/Layouts/Keyboards','Hardware/Layouts/Mice',
                  'Resources','.map/output','.map/state','.map/snapshots','.map/rollback'):
            (stage / d).mkdir(parents=True, exist_ok=True)
        for source, target in (('Main.ahk.template','AHK/Main.ahk'),
                               ('KeymapsData.ahk.template','AHK/Features/KeymapsData.ahk'),
                               ('Hotstrings.ahk.template','AHK/Features/Hotstrings.ahk')):
            raw = (TEMPLATES / family / source).read_bytes()
            (stage / target).write_bytes(raw)
        if family == 'v1':
            shutil.copyfile(ENGINE_V1, stage/'AHK/_runtime/Keymaps.ahk')
            value = {'state':'installed','relative_path':'AHK/_runtime/Keymaps.ahk',
                     'revision':'v1-native-output',
                     'sha256':hashlib.sha256(ENGINE_V1.read_bytes()).hexdigest()}
        else:
            value = {'state':'pending'}
        project = {'schema_version':1,'id':pid,'name':name,'ahk_family':family,'entrypoint':'AHK/Main.ahk',
                   'engine':value,'created_at':utc_now()}
        from project_tray import settings, update
        cfg=settings(tray_tooltip)
        if type(tray_open_map) is not bool:
            raise ProjectError('Invalid tray menu setting')
        if tray_open_map:
            from project_tray import update_menu
            main=stage/'AHK/Main.ahk'
            main.write_bytes(update_menu(main.read_bytes(),family,True))
        if cfg['mode']!='default':
            main=stage/'AHK/Main.ahk'
            main.write_bytes(update(main.read_bytes(),family,name,None,name,cfg))
            project['tray_tooltip']=cfg
            from project_settings import validate_stage
            validate_stage(stage,family)
        atomic_json(stage/'project.json', project)
        if archive_source is not None:
            legacy_dir=stage/'LegacySource'
            legacy_dir.mkdir()
            _copy_legacy(archive_source, legacy_dir)
        # Claim the destination exclusively, then populate it from staging.
        # mkdir(exist_ok=False) cannot silently overwrite an external folder.
        _check_name_available(name, reg)
        try:
            dest.mkdir()
        except FileExistsError as exc:
            raise ProjectError('PROJECT_NAME_TAKEN') from exc
        try:
            shutil.copytree(stage, dest, dirs_exist_ok=True)
        except Exception:
            shutil.rmtree(dest)
            raise
        reg['projects'].append({'id':pid,'relative_path':foldername,'added_at':utc_now()})
        reg['last_opened_project_id'] = pid
        try:
            atomic_json(REGISTRY, reg)
        except Exception:
            shutil.rmtree(dest)
            raise
        return _project(reg['projects'][-1])
    finally:
        if stage.exists():
            shutil.rmtree(stage)

def create_project(name, family, *, tray_tooltip=None, tray_open_map=True):
    return _create_base(name,family,tray_tooltip=tray_tooltip,tray_open_map=tray_open_map)

def select_project(pid):
    pid=_id(pid)
    reg=_read_registry()
    entry=next((item for item in reg['projects'] if item['id']==pid),None)
    if not entry:
        raise ProjectError('Project not registered')
    result=_project(entry)
    if result['state']!='ready':
        raise ProjectError('Cannot select a missing or invalid project')
    reg['last_opened_project_id']=pid
    atomic_json(REGISTRY,reg)
    return result

def rename_project(pid, name):
    pid, name = _id(pid), _name(name)
    reg=_read_registry()
    entry=next((e for e in reg['projects'] if e['id']==pid),None)
    if not entry:
        raise ProjectError('Project not registered')
    project=_project(entry)
    if project['state']!='ready':
        raise ProjectError('Project not usable')
    path=_folder(entry)/'project.json'
    meta=json.loads(path.read_text(encoding='utf-8'))
    _check_display_name_available(name, reg, exclude_id=pid)
    if meta.get('tray_tooltip',{}).get('mode')=='project':
        from project_settings import save_content
        return save_content(pid,name,meta['tray_tooltip'],project['settings_token'])
    meta['name']=name
    atomic_json(path,meta)
    return _project(entry)

def open_project_folder(pid):
    """Open only the registered project root on Windows, never an URL-supplied path."""
    pid = _id(pid)
    reg = _read_registry()
    entry = next((x for x in reg['projects'] if x['id'] == pid), None)
    if not entry or _project(entry)['state'] != 'ready':
        raise ProjectError('Project is not available')
    folder = _folder(entry)
    if os.name != 'nt':
        raise ProjectError('Opening project folders is available only on Windows')
    os.startfile(str(folder))
    return {'opened': True}

def forget_unavailable_project(pid, typed_name):
    """Forget an unavailable registry entry, never touch its directory or shortcuts."""
    pid = _id(pid)
    registry = _read_registry()
    entry = next((item for item in registry['projects'] if item['id'] == pid), None)
    if entry is None:
        raise ProjectError('Unknown project')
    info = _project(entry)
    if info['state'] not in ('missing', 'invalid'):
        raise ProjectError('Project is now available; refresh before removing it')
    if typed_name != info['name']:
        raise ProjectError('PROJECT_DELETE_CONFIRMATION_MISMATCH')
    from app_preferences import read_preferences, SETTINGS, _safe_location, _verify
    prefs = read_preferences()
    updated = {**registry, 'projects': [r for r in registry['projects'] if r['id'] != pid]}
    if updated.get('last_opened_project_id') == pid:
        updated['last_opened_project_id'] = next((r['id'] for r in updated['projects'] if _project(r)['state'] == 'ready'), None)
    changed = None
    if prefs and pid in (prefs.get('last_project_id'), prefs.get('windows_startup_project_id')):
        changed = dict(prefs)
        if changed.get('last_project_id') == pid:
            changed.update(last_project_id=None, last_view='home')
        if changed.get('windows_startup_project_id') == pid:
            changed['windows_startup_project_id'] = None
        _safe_location()
        atomic_json(SETTINGS, _verify(changed))
    try:
        # Recheck after settings write; never forget a now-readable project.
        if _project(entry)['state'] == 'ready':
            raise ProjectError('Project is now available; refresh before removing it')
        atomic_json(REGISTRY, updated)
    except Exception:
        if changed is not None:
            atomic_json(SETTINGS, prefs)
        raise
    return {'forgotten': True}


def delete_project(pid, typed_name):
    """Remove exactly one registered, valid project after explicit name confirmation.

    The directory is first renamed inside ignored data/ so registry failures can
    restore it. After the registry commit it is destroyed; any cleanup failure is
    surfaced and retained as a quarantined local folder for manual recovery.
    """
    pid = _id(pid)
    registry = _read_registry()
    entry = next((item for item in registry['projects'] if item['id'] == pid), None)
    if entry is None:
        raise ProjectError('Unknown project')
    info = _project(entry)
    if info['state'] != 'ready':
        raise ProjectError('Only a valid, accessible project can be deleted')
    if not isinstance(typed_name, str) or typed_name != info['name']:
        raise ProjectError('PROJECT_DELETE_CONFIRMATION_MISMATCH')
    source = _folder(entry)
    if source.is_symlink() or getattr(source, 'is_junction', lambda: False)():
        raise ProjectError('Cannot delete a linked project folder')
    # Reject traversable reparse points anywhere in the project tree; Windows
    # junctions may otherwise refer to unrelated personal data.
    for folder, subdirs, files in os.walk(source, followlinks=False):
        for name in subdirs + files:
            item = Path(folder) / name
            if item.is_symlink() or getattr(item, 'is_junction', lambda: False)():
                raise ProjectError('Delete cancelled: project contains a link or junction')
    quarantine = PROJECTS / ('.pending-delete-' + pid)
    if quarantine.exists():
        raise ProjectError('A previous deletion requires manual recovery')
    source.rename(quarantine)
    updated = dict(registry)
    updated['projects'] = [item for item in registry['projects'] if item['id'] != pid]
    if updated.get('last_opened_project_id') == pid:
        updated['last_opened_project_id'] = next((p['id'] for p in updated['projects'] if _project(p)['state']=='ready'), None)
    try:
        atomic_json(REGISTRY, updated)
    except Exception:
        quarantine.rename(source)
        raise
    try:
        shutil.rmtree(quarantine)
    except OSError:
        # Registry is committed: do not silently put an apparently deleted
        # project back into the selection list; report where recovery lives.
        return {'deleted': True, 'cleanup_pending': True}
    return {'deleted': True, 'cleanup_pending': False}


# Canonical directories created by import/restore, even when empty.
_ARCHIVE_DIRS = ('AHK/Apps','AHK/Hotkeys','AHK/Features','AHK/Lib','AHK/_runtime',
                 'Hardware/Layouts/Keyboards','Hardware/Layouts/Mice','Resources')


def _checked_relative(name):
    if not isinstance(name, str) or not name or '\\' in name or '\x00' in name:
        raise ProjectError('Unsafe archive file name')
    pos=PurePosixPath(name)
    if pos.is_absolute() or any(p in ('','.','..') for p in name.split('/')) or len(pos.parts)>24:
        raise ProjectError('Unsafe archive path')
    for part in pos.parts:
        _windows_component(part)
    # Exports have always excluded .map trees. Reserve them at all depths,
    # regardless of case; manifest.json is reserved only at the archive root.
    if any(p.casefold()=='.map' for p in pos.parts) or pos.parts[0].casefold()=='manifest.json':
        raise ProjectError('Archive contains internal or reserved paths')
    return name


def _checked_tree(files, directories=(), *, canonical=True):
    """Reject duplicates, file/directory collisions and inconsistent casing.

    Directory prefixes are compared as well as complete file paths; checking
    only the latter misses e.g. Resources/Foo/a and Resources/foo/b on NTFS.
    """
    nodes={}
    def add(name, directory):
        parts=_checked_relative(name).split('/')
        for i in range(1,len(parts)+1):
            path='/'.join(parts[:i]); key=path.casefold()
            is_dir=directory or i<len(parts)
            if key in nodes:
                if nodes[key]!=(path, is_dir) or not is_dir:
                    raise ProjectError('Archive contains conflicting file or directory paths')
            else:
                nodes[key]=(path,is_dir)
    if canonical:
        for name in _ARCHIVE_DIRS:
            add(name,True)
    for name in directories:
        add(name,True)
    for name in files:
        add(name,False)


def _check_staged_inventory(stage, expected):
    # Exclusive writes prevent file alias overwrites. The walk additionally
    # catches directory aliases (e.g. Windows 8.3 names) resolved by the OS.
    if {rel for rel,_ in _project_files(stage)} != set(expected):
        raise ProjectError('Staged archive paths differ from the declared inventory')


def _project_files(folder):
    collected=[]
    directories=[]
    count=0
    total=0
    for current, dirs, filenames in os.walk(folder, followlinks=False):
        current=Path(current)
        dirs[:] = sorted(d for d in dirs if d.casefold() != '.map')
        for d in dirs:
            if (current/d).is_symlink() or getattr(current/d,'is_junction',lambda:False)():
                raise ProjectError('Cannot export a project containing symlinks')
            directories.append((current/d).relative_to(folder).as_posix())
        for n in sorted(filenames):
            f=current/n
            rel=f.relative_to(folder).as_posix()
            _checked_relative(rel)
            size=_regular_file(f)
            count+=1;total+=size
            if count>MAX_FILES or total>MAX_BYTES:
                raise ProjectError('Project too large for a portable archive')
            collected.append((rel, f))
    _checked_tree((rel for rel,_ in collected),directories)
    return collected

def export_project(pid, *, kind='export', label=None):
    if kind not in ('export','snapshot'):
        raise ProjectError('Invalid archive kind')
    if kind == 'snapshot' and (not isinstance(label,str) or len(label)>80 or any(ord(c)<32 for c in label)):
        raise ProjectError('Invalid snapshot label')
    pid=_id(pid)
    reg=_read_registry()
    entry=next((x for x in reg['projects'] if x['id']==pid),None)
    if not entry or _project(entry)['state']!='ready':
        raise ProjectError('Project is not available')
    folder=_folder(entry)
    meta=json.loads((folder/'project.json').read_text(encoding='utf-8'))
    files=_project_files(folder)
    manifests=[]
    output=io.BytesIO()
    with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=False) as z:
        for name,p in files:
            data=p.read_bytes()
            manifests.append({'path':name,'sha256':hashlib.sha256(data).hexdigest(),'size':len(data)})
            z.writestr(name,data)
        manifest={'archive_schema':1,'kind':kind,'created_at':utc_now(),
                  'project':{'id':pid,'name':meta['name'],'ahk_family':meta['ahk_family']},'files':manifests}
        if kind=='snapshot':
            manifest['snapshot']={'label':label}

        z.writestr('manifest.json',json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    payload=output.getvalue()
    if len(payload)>MAX_ARCHIVE:
        raise ProjectError('Compressed archive too large')
    return payload, _folder_name(meta['name']) + '.ahkproj'

def _validated_archive(payload):
    if len(payload)>MAX_ARCHIVE:
        raise ProjectError('Archive too large')
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        require_archive_compression(z)
        infos=z.infolist()
        if len(infos)>MAX_FILES+1:
            raise ProjectError('Too many archive entries')
        seen=set(); total=0
        for info in infos:
            if info.is_dir():
                raise ProjectError('Unexpected directory entry')
            name=info.filename
            if info.orig_filename != name or info.flag_bits & 1:
                raise ProjectError('Invalid archive entry')
            if name!='manifest.json':
                _checked_relative(name)
            if name.casefold() in seen:
                raise ProjectError('Duplicate archive entry')
            seen.add(name.casefold())
            if (info.external_attr >>16) & 0o170000 == 0o120000:
                raise ProjectError('Archive symlinks are forbidden')
            total+=info.file_size
            if total>MAX_BYTES or info.file_size>MAX_BYTES:
                raise ProjectError('Archive exceeds size limit')
        _checked_tree(info.filename for info in infos if info.filename!='manifest.json')
        if 'manifest.json' not in seen:
            raise ProjectError('Missing archive manifest')
        manifest=json.loads(z.read('manifest.json'))
        if (not isinstance(manifest,dict) or manifest.get('archive_schema')!=1 or manifest.get('kind') not in ('export','snapshot')
            or not isinstance(manifest.get('files'),list)):
            raise ProjectError('Invalid archive manifest')
        spec=manifest.get('project')
        if not isinstance(spec,dict):
            raise ProjectError('Invalid project description')
        _id(spec.get('id')); original_name=_name(spec.get('name')); family=_family(spec.get('ahk_family'))
        declared={}
        for f in manifest['files']:
            if not isinstance(f,dict) or not isinstance(f.get('path'),str):
                raise ProjectError('Invalid manifest file entry')
            path=_checked_relative(f['path'])
            if path.casefold() in declared or not isinstance(f.get('size'),int) or f['size']<0 or not re.fullmatch('[0-9a-f]{64}',str(f.get('sha256',''))):
                raise ProjectError('Invalid manifest file entry')
            declared[path.casefold()]=(path,f)
        if set(declared.keys()) != (seen-{'manifest.json'}):
            raise ProjectError('Archive file list differs from its manifest')
        _checked_tree(path for path,_ in declared.values())
        if declared.get('project.json', (None,))[0] != 'project.json':
            raise ProjectError('Missing project.json')
        decoded={}
        for key,(path,f) in declared.items():
            info=z.getinfo(path)
            if info.file_size!=f['size']:
                raise ProjectError('File size mismatch')
            content=z.read(path)
            if hashlib.sha256(content).hexdigest()!=f['sha256']:
                raise ProjectError('File checksum mismatch')
            decoded[path]=content
        project=json.loads(decoded['project.json'])
        if (not isinstance(project,dict) or not isinstance(project.get('engine'),dict) or project.get('schema_version')!=1 or _id(project.get('id'))!=spec['id']
            or project.get('name')!=original_name or project.get('ahk_family')!=family
            or project.get('entrypoint')!='AHK/Main.ahk'):
            raise ProjectError('Project metadata mismatch')
        if 'AHK/Main.ahk' not in decoded:
            raise ProjectError('Missing Main.ahk')
        if project.get('engine',{}).get('state')=='installed':
            engine=project['engine']
            filename=engine.get('relative_path')
            if filename!='AHK/_runtime/Keymaps.ahk' or filename not in decoded or hashlib.sha256(decoded[filename]).hexdigest()!=engine.get('sha256'):
                raise ProjectError('Invalid AHK engine checksum')
        elif project.get('engine',{}).get('state')!='pending':
            raise ProjectError('Invalid AHK engine state')
        return original_name, family, project, decoded

def inspect_archive(payload):
    """Read-only, fully validated project identity; never extract or execute."""
    name, family, _, _ = _validated_archive(payload)
    return {"name": name, "family": family}

def import_archive(payload, name_override=None):
    original_name, family, project, decoded = _validated_archive(payload)
    name = _name(name_override) if name_override is not None else original_name
    # Imported projects receive a new ID; never overwrite an existing project.
    pid=str(uuid.uuid4()); newname=name
    reg=_read_registry()
    PROJECTS.mkdir(parents=True, exist_ok=True)
    foldername=_check_name_available(name, reg)
    stage=PROJECTS/('.staging-'+pid)
    target=PROJECTS/foldername
    stage.mkdir()
    try:
        for rel, data in decoded.items():
            path=stage.joinpath(*rel.split('/'))
            path.parent.mkdir(parents=True,exist_ok=True)
            with path.open('xb') as output:
                output.write(data)
        _check_staged_inventory(stage, decoded)
        from project_tray import settings, update
        cfg=settings(project.get('tray_tooltip'))
        if cfg['mode']=='project' and name!=original_name:
            main=stage/'AHK/Main.ahk'
            main.write_bytes(update(main.read_bytes(),family,original_name,cfg,name,cfg))
            from project_settings import validate_stage
            validate_stage(stage,family)
        project['id']=pid; project['name']=name; project['created_at']=utc_now()
        atomic_json(stage/'project.json',project)
        for d in ('AHK/Apps','AHK/Hotkeys','AHK/Features','AHK/Lib','AHK/_runtime',
                  'Hardware/Layouts/Keyboards','Hardware/Layouts/Mice','Resources',
                  '.map/output','.map/state','.map/snapshots','.map/rollback'):
            (stage/d).mkdir(parents=True,exist_ok=True)
        _check_staged_inventory(stage, decoded)
        _check_name_available(name, reg)
        try:
            target.mkdir()
        except FileExistsError as exc:
            raise ProjectError('PROJECT_NAME_TAKEN') from exc
        try:
            shutil.copytree(stage, target, dirs_exist_ok=True)
        except Exception:
            shutil.rmtree(target)
            raise
        reg['projects'].append({'id':pid,'relative_path':foldername,'added_at':utc_now()})
        reg['last_opened_project_id']=pid
        try:
            atomic_json(REGISTRY,reg)
        except Exception:
            shutil.rmtree(target); raise
        return _project(reg['projects'][-1])
    finally:
        if stage.exists():
            shutil.rmtree(stage)

def _copy_legacy(source, destination):
    source=Path(source).expanduser()
    if not source.is_absolute() or not source.is_dir():
        raise ProjectError('Provide the absolute path to an existing AHK directory')
    source=source.resolve()
    if source.is_relative_to(ROOT.resolve()) or ROOT.resolve().is_relative_to(source):
        raise ProjectError('Import from a separate directory, not from the AutoHotkey Map installation')
    if not any(source.rglob('*.ahk')) and not any(source.rglob('*.AHK')):
        raise ProjectError('No AHK source files were found')
    total=count=0
    excluded={'.git','__pycache__','.map','node_modules'}
    paths=[]; directories=[]
    for base,dirs,names in os.walk(source,followlinks=False):
        base=Path(base)
        dirs[:]=sorted(x for x in dirs if x.casefold() not in excluded)
        for d in dirs:
            if (base/d).is_symlink() or getattr(base/d,'is_junction',lambda:False)():
                raise ProjectError('Legacy source contains symlinks/junctions')
            directories.append('LegacySource/'+(base/d).relative_to(source).as_posix())
        for n in sorted(names):
            if n.endswith(('.pyc','.lock','.tmp')):
                continue
            f=base/n
            size=_regular_file(f)
            count+=1; total+=size
            if count>MAX_FILES or total>MAX_BYTES:
                raise ProjectError('Legacy source exceeds supported size limit')
            rel=f.relative_to(source)
            paths.append(_checked_relative('LegacySource/'+rel.as_posix()))
            target=destination/rel
            target.parent.mkdir(parents=True,exist_ok=True)
            with f.open('rb') as input_file, target.open('xb') as output:
                shutil.copyfileobj(input_file,output)
    _checked_tree(paths,directories,canonical=False)
    actual={'LegacySource/'+p.relative_to(destination).as_posix() for p in destination.rglob('*') if p.is_file()}
    if actual!=set(paths):
        raise ProjectError('Staged legacy paths differ from the source inventory')

def import_legacy(source, name, family):
    return _create_base(name,family,archive_source=source)
