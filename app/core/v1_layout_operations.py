"""Project-bound updates and creation of v1 keyboard/mouse layout JSON.

The original configurators own the UI and payload formats. Saving an existing
layout requires a bound source hash. Creation resolves a trusted default model,
checks catalog IDs, and commits the new JSON and active.ini together.
Deletion removes the selected JSON and activates a safe fallback in one
crash-recoverable transaction. All changes use the shared staged validator.
"""
from __future__ import annotations

import base64
from hashlib import sha256
import json
from pathlib import Path
import re
import zlib

from core.project_transactions import TransactionError, _path
from core.keyboard_modifier_styles import validate_layout_style, apply_modifier_style
from core.project_write_adapter import commit_v1_changes
from core.v1_hotkey_operations import _project_root

MAX_PACKED = 100_000
MAX_RAW = 1_000_000
ID_RE = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}\Z')
HASH_RE = re.compile(r'[a-fA-F0-9]{64}\Z')

class LayoutOperationError(TransactionError):
    pass


def _decode_layout_payload(value: str) -> dict:
    if not isinstance(value, str) or not 1 <= len(value) <= MAX_PACKED * 2 or not re.fullmatch(r'[A-Za-z0-9_-]+',value):
        raise LayoutOperationError('Invalid layout payload')
    try:
        packed = base64.urlsafe_b64decode(value+'='*(-len(value)%4))
        if len(packed)>MAX_PACKED:
            raise ValueError('Compressed payload too large')
        decoder=zlib.decompressobj(wbits=16+zlib.MAX_WBITS)
        plain=decoder.decompress(packed, MAX_RAW + 1)
        if len(plain)>MAX_RAW or decoder.unconsumed_tail or not decoder.eof or decoder.unused_data:
            raise ValueError('Invalid or oversized compressed layout')
        plain+=decoder.flush(MAX_RAW+1-len(plain))
        if len(plain)>MAX_RAW:
            raise ValueError('Uncompressed layout too large')
        result=json.loads(plain.decode('utf-8'))
        if not isinstance(result,dict):
            raise ValueError('Layout must be an object')
        validate_layout_style(result)
        from core.character_output_keys import validate_character_metadata
        validate_character_metadata(result)
        if result.get('type')=='keyboard' and any(k.get('character_output') is True for k in result.get('keys',[])):
            from core.character_output_keys import custom_identity
            from core.v1_hotkey_operations import _builder_contract
            from core.project_write_adapter import ROOT
            with _builder_contract() as parser:
                profile=next((parser.load_input_profile(f) for f in (ROOT/'app/defaults/input_profiles').glob('*.json') if f.stem.casefold()==str(result.get('input_profile','')).casefold()),None)
                # Profile filenames need not equal catalog IDs.
                if profile is None:
                    for f in (ROOT/'app/defaults/input_profiles').glob('*.json'):
                        candidate=parser.load_input_profile(f)
                        if str(candidate.get('id','')).casefold()==str(result.get('input_profile','')).casefold():profile=candidate;break
                for item in result['keys']:
                    if item.get('character_output') is True and not custom_identity(item,result,profile,parser):
                        raise ValueError('Duplicate or unsupported explicit character input')
        # C35 common v1/v2 hardware payload guard: reject semantically
        # invalid flags before source hash/staging or any interpreter call.
        if result.get('type')=='keyboard' and isinstance(result.get('keys'),list):
            for key in result['keys']:
                if not isinstance(key,dict):
                    raise ValueError('Invalid keyboard key')
                input_name=str(key.get('input','')).strip().casefold()
                if 'alt_gr' in key and (type(key['alt_gr']) is not bool or input_name!='ralt'):
                    raise ValueError('Alt Gr is allowed only as a boolean on input RAlt')
                if key.get('iso_enter') is True and input_name!='enter':
                    raise ValueError('ISO Enter requires input Enter')
        return result
    except (ValueError, UnicodeError, zlib.error, json.JSONDecodeError) as e:
        raise LayoutOperationError('Invalid or oversized layout JSON') from e


def save_existing_layout(project_id: str, *, kind: str, mode: str, source_id: str,
                         source_hash: str, payload: str, interpreter: Path) -> dict:
    if mode!='save' or kind not in ('keyboard','mouse'):
        raise LayoutOperationError('Only saving an existing layout is enabled')
    if (not isinstance(source_id,str) or not ID_RE.fullmatch(source_id) or
        not isinstance(source_hash,str) or not HASH_RE.fullmatch(source_hash)):
        raise LayoutOperationError('Invalid layout identity or checksum; reopen the Map')
    data=_decode_layout_payload(payload)
    if (data.get('layout_schema')!=1 or data.get('type')!=kind or
        not isinstance(data.get('id'),str) or data['id'].casefold()!=source_id.casefold()):
        raise LayoutOperationError('Layout schema, type or source ID mismatch')
    if not isinstance(data.get('name'),str) or not data['name'].strip():
        raise LayoutOperationError('Layout name is required')
    root=_project_root(project_id)
    category='Keyboards' if kind=='keyboard' else 'Mice'
    folder=root/'Hardware'/'Layouts'/category
    if not folder.is_dir() or folder.is_symlink() or getattr(folder,'is_junction',lambda:False)():
        raise LayoutOperationError('Project layout folder unavailable')
    matches=[]
    ids=set()
    for candidate in folder.glob('*.json'):
        rel=f'Hardware/Layouts/{category}/{candidate.name}'
        path=_path(root,rel)
        try:
            old=json.loads(path.read_text(encoding='utf-8-sig'))
        except (OSError, ValueError, UnicodeError) as exc:
            raise LayoutOperationError('An existing layout is damaged; saving is disabled') from exc
        if not isinstance(old,dict) or old.get('type')!=kind or not isinstance(old.get('id'),str):
            raise LayoutOperationError('Invalid existing project layout')
        ident=old['id'].casefold()
        if ident in ids:
            raise LayoutOperationError('Duplicate layout IDs; saving is disabled')
        ids.add(ident)
        if ident==source_id.casefold():
            matches.append((rel,path))
    if len(matches)!=1:
        raise LayoutOperationError('Source layout not uniquely found in this project; reopen the Map')
    rel,path=matches[0]
    original=path.read_bytes()
    digest=sha256(original).hexdigest()
    if digest!=source_hash.casefold():
        raise LayoutOperationError('Layout changed since the Map was opened; reopen the Map')
    # Do not alter arbitrary file locations, active.ini, Main or other layouts.
    after=(json.dumps(data,ensure_ascii=False,indent=2)+'\n').encode('utf-8')
    if after==original:
        return {'project_id':project_id,'updated':[],'hashes':{rel:digest}}
    return commit_v1_changes(project_id,{rel:after},{rel:digest},interpreter=interpreter)



def save_layout_as(project_id: str, *, kind: str, source_id: str,
                   source_hash: str, payload: str, interpreter: Path) -> dict:
    """Save a distinct layout copy, activate it, and preserve the source.

    Source identity and checksum come from the rendered project Map; the
    browser never chooses filenames or arbitrary project-relative paths.
    A new JSON and project-local active.ini commit together or neither does.
    """
    from core.v1_active_devices import _catalog, _previous_state, ACTIVE_REL
    if kind not in ('keyboard','mouse') or not isinstance(source_id,str) or not ID_RE.fullmatch(source_id):
        raise LayoutOperationError('Invalid source layout identity')
    if not isinstance(source_hash,str) or not HASH_RE.fullmatch(source_hash):
        raise LayoutOperationError('Source layout checksum missing; reopen the Map')
    data=_decode_layout_payload(payload)
    new_id=data.get('id')
    if (data.get('layout_schema')!=1 or data.get('type')!=kind or
        not isinstance(new_id,str) or not ID_RE.fullmatch(new_id) or
        not isinstance(data.get('name'),str) or not data['name'].strip() or
        len(data['name'])>160):
        raise LayoutOperationError('Invalid new layout identity, type or name')
    if new_id.casefold()==source_id.casefold():
        raise LayoutOperationError('Save as requires a different layout ID')
    root=_project_root(project_id)
    category='Keyboards' if kind=='keyboard' else 'Mice'
    folder=root/'Hardware'/'Layouts'/category
    existing=_catalog(root,kind)  # catches invalid JSON, duplicated IDs and symlinks
    if source_id.casefold() not in existing:
        raise LayoutOperationError('Source layout is no longer available')
    if new_id.casefold() in existing:
        raise LayoutOperationError('The new layout ID is already in use')
    source_matches=[]
    for item in folder.glob('*.json'):
        rel=f'Hardware/Layouts/{category}/{item.name}'
        path=_path(root,rel)
        obj=json.loads(path.read_text(encoding='utf-8-sig'))
        if str(obj.get('id','')).casefold()==source_id.casefold():
            source_matches.append(path)
    if len(source_matches)!=1 or sha256(source_matches[0].read_bytes()).hexdigest()!=source_hash.casefold():
        raise LayoutOperationError('Source layout changed since the Map was opened; reopen the Map')
    # Enforce an unoccupied filename on Windows case-insensitive filesystems.
    filename=new_id+'.json'
    if any(item.name.casefold()==filename.casefold() for item in folder.iterdir()):
        raise LayoutOperationError('The new layout filename is already in use')
    rel=f'Hardware/Layouts/{category}/{filename}'
    target=_path(root,rel)
    if target.exists():
        raise LayoutOperationError('The new layout target already exists')
    active_path=_path(root,ACTIVE_REL)
    previous=active_path.read_bytes() if active_path.exists() else None
    selected=_previous_state(previous)
    for device in ('keyboard','mouse'):
        catalog=_catalog(root,device)
        if selected[device] and selected[device].casefold() not in catalog:
            raise LayoutOperationError('Active device references an unavailable layout')
    if selected[kind] and selected[kind].casefold()!=source_id.casefold():
        raise LayoutOperationError('Active device changed since the Map opened; reopen the Map')
    selected[kind]=new_id
    active=('[Devices]\nkeyboard='+selected['keyboard']+'\nmouse='+selected['mouse']+'\n').encode('utf-8')
    content=(json.dumps(data,ensure_ascii=False,indent=2)+'\n').encode('utf-8')
    result=commit_v1_changes(project_id, {rel:content, ACTIVE_REL:active},
        {rel:None, ACTIVE_REL:sha256(previous).hexdigest() if previous is not None else None},
        interpreter=interpreter)
    result['created_layout_id']=new_id
    result['active_devices']=selected
    return result


def create_layout_from_template(project_id: str, *, kind: str, template_id: str,
                                template_hash: str | None = None,
                                profile_id: str | None = None, name: str | None = None,
                                layout_id: str | None = None, payload: str | None = None,
                                interpreter: Path, modifier_style: str = "windows") -> dict:
    """Create and activate a v1 project layout in a single checked transaction.

    Two original legacy UI paths are supported: the direct 'Create from model'
    button (keyboard fields only), and the model-customization editor ('create'
    payload). The payload cannot choose project paths, template paths or an ID
    already present in either the catalog or directory.
    """
    import copy
    from core.v1_active_devices import _previous_state, _catalog, ACTIVE_REL
    from core.project_transactions import _path

    if kind not in ('keyboard', 'mouse') or not isinstance(template_id,str) or not ID_RE.fullmatch(template_id):
        raise LayoutOperationError('Invalid layout type or model ID')
    category = 'Keyboards' if kind == 'keyboard' else 'Mice'
    template_folder = Path(__file__).resolve().parents[1] / 'defaults' / 'layouts' / category
    if not template_folder.is_dir():
        raise LayoutOperationError('Default layout templates unavailable')
    template = None
    template_bytes = None
    for candidate in template_folder.glob('*.json'):
        if candidate.is_symlink() or getattr(candidate,'is_junction',lambda:False)():
            raise LayoutOperationError('Unsafe default layout template')
        content = candidate.read_bytes()
        info = json.loads(content.decode('utf-8-sig'))
        if info.get('id','').casefold() == template_id.casefold():
            if template is not None:
                raise LayoutOperationError('Ambiguous default layout template')
            if info.get('layout_schema') != 1 or info.get('type') != kind:
                raise LayoutOperationError('Invalid default layout model')
            template, template_bytes = info, content
    if template is None:
        raise LayoutOperationError('Default layout model was not found; reopen the Map')
    if kind == 'mouse':
        if not isinstance(template_hash,str) or not HASH_RE.fullmatch(template_hash) or sha256(template_bytes).hexdigest()!=template_hash.casefold():
            raise LayoutOperationError('Mouse model changed since the Map was opened; reopen the Map')
    if payload is not None:
        data = _decode_layout_payload(payload)
        if (data.get('layout_schema') != 1 or data.get('type') != kind or
            str(data.get('created_from_template','')).casefold() != template_id.casefold()):
            raise LayoutOperationError('New layout does not match its selected model')
    else:
        if kind!='keyboard':
            raise LayoutOperationError('Mouse creation requires the original editor payload')
        if (not isinstance(name,str) or not name.strip() or len(name)>160 or
            not isinstance(layout_id,str) or not ID_RE.fullmatch(layout_id) or
            not isinstance(profile_id,str) or not ID_RE.fullmatch(profile_id)):
            raise LayoutOperationError('Invalid keyboard creation fields')
        profile_dir=Path(__file__).resolve().parents[1] / 'defaults' / 'input_profiles'
        found=False
        for source in profile_dir.glob('*.json'):
            info=json.loads(source.read_text(encoding='utf-8-sig'))
            if info.get('id','').casefold() == profile_id.casefold():
                found=True
                break
        if not found:
            raise LayoutOperationError('Unknown keyboard input profile')
        data=copy.deepcopy(template)
        data.update({'id': layout_id, 'name': name.strip(), 'input_profile': profile_id,
                     'created_from_template': template['id']})
        data.pop('template', None)
        data.pop('input_profile_mode',None)
        data.pop('input_overrides',None)
        from core.keyboard_modifier_styles import initialize_english_template_role
        initialize_english_template_role(data)
        try: apply_modifier_style(data, modifier_style)
        except ValueError as exc: raise LayoutOperationError(str(exc)) from exc
    new_id=data.get('id')
    if (not isinstance(new_id,str) or not ID_RE.fullmatch(new_id) or
        not isinstance(data.get('name'),str) or not data['name'].strip() or
        len(data['name'])>160):
        raise LayoutOperationError('New layout must have a valid unique ID and name')
    data.pop('template', None)
    root=_project_root(project_id)
    # Fail closed on corrupt catalogs, repeated IDs, symlinked files, and
    # Windows case-insensitive filename collisions, even when a file has a
    # different internal ID.
    used=_catalog(root,kind)
    if new_id.casefold() in used:
        raise LayoutOperationError(f'The layout ID {new_id} is already in use in this project')
    folder=root/'Hardware'/'Layouts'/category
    target_name=f'{new_id}.json'
    if any(file.name.casefold() == target_name.casefold() for file in folder.iterdir()):
        raise LayoutOperationError('A layout file with this name already exists')
    rel=f'Hardware/Layouts/{category}/{target_name}'
    target=_path(root,rel)
    if target.exists():
        raise LayoutOperationError('New layout target is already occupied')
    active_path=_path(root,ACTIVE_REL)
    previous=active_path.read_bytes() if active_path.exists() else None
    selected=_previous_state(previous)
    # Do not silently preserve an active ID that is no longer in the catalog.
    # Valid empty values are accepted for projects without hardware yet.
    for device in ('keyboard','mouse'):
        if selected[device] and selected[device].casefold() not in _catalog(root,device):
            raise LayoutOperationError('Active device settings reference a missing layout')
    selected[kind]=new_id
    active=('[Devices]\nkeyboard='+selected['keyboard']+'\nmouse='+selected['mouse']+'\n').encode('utf-8')
    contents=(json.dumps(data,ensure_ascii=False,indent=2)+'\n').encode('utf-8')
    result=commit_v1_changes(project_id,{rel:contents, ACTIVE_REL:active},
                             {rel:None, ACTIVE_REL:sha256(previous).hexdigest() if previous is not None else None},
                             interpreter=interpreter)
    result['created_layout_id']=new_id
    result['active_devices']=selected
    return result


def delete_existing_layout(project_id: str, *, kind: str, layout_id: str,
                           source_hash: str, interpreter: Path, expected_active_id: str | None = None) -> dict:
    """Delete a project layout and switch to a deterministic fallback.

    Never accept a browser-supplied path or fallback. The original JSON's
    checksum comes from the rendered Map. Both the unlink and active.ini update
    belong to the same journaled, v1-validated transaction.
    """
    from core.v1_active_devices import _catalog, _previous_state, ACTIVE_REL

    if (kind not in ('keyboard', 'mouse') or not isinstance(layout_id, str)
            or not ID_RE.fullmatch(layout_id) or not isinstance(source_hash, str)
            or not HASH_RE.fullmatch(source_hash)):
        raise LayoutOperationError('Invalid layout deletion request; reopen the Map')
    root = _project_root(project_id)
    category = 'Keyboards' if kind == 'keyboard' else 'Mice'
    catalog = _catalog(root, kind)
    if layout_id.casefold() not in catalog:
        raise LayoutOperationError('Layout is no longer in this project; reopen the Map')
    folder = root / 'Hardware' / 'Layouts' / category
    records = []
    for file in sorted(folder.glob('*.json')):
        rel = f'Hardware/Layouts/{category}/{file.name}'
        src = _path(root, rel)
        data = json.loads(src.read_text(encoding='utf-8-sig'))
        records.append((str(data.get('name') or data['id']), data['id'], rel, src))
    matches = [row for row in records if row[1].casefold() == layout_id.casefold()]
    if len(matches) != 1:
        raise LayoutOperationError('Layout source is ambiguous; reopen the Map')
    original = matches[0][3].read_bytes()
    original_hash = sha256(original).hexdigest()
    if original_hash != source_hash.casefold():
        raise LayoutOperationError('Layout changed since the Map opened; reopen the Map')

    active_path = _path(root, ACTIVE_REL)
    before = active_path.read_bytes() if active_path.exists() else None
    selected = _previous_state(before)
    for device in ('keyboard', 'mouse'):
        present = _catalog(root, device)
        if selected[device] and selected[device].casefold() not in present:
            raise LayoutOperationError('Active device references an unavailable layout')
    # Legacy preview uses a display-name sorted fallback when active.ini has
    # no explicit selection. Only the layout visible in the editor is deletable.
    if selected[kind]:
        current = selected[kind]
    else:
        options = sorted(records, key=lambda row: (row[0].casefold(), row[1].casefold()))
        current = options[0][1]
    if expected_active_id is None:
        if current.casefold() != layout_id.casefold():
            raise LayoutOperationError('Active layout changed since the Map opened; reopen the Map')
    elif not ID_RE.fullmatch(expected_active_id) or current.casefold() != expected_active_id.casefold():
        raise LayoutOperationError('Active selection changed since the Map opened; reopen the Map')

    remaining = sorted((row for row in records if row[1].casefold() != layout_id.casefold()),
                       key=lambda row: (row[0].casefold(), row[1].casefold()))
    fallback_id = remaining[0][1] if remaining else ''
    if current.casefold() == layout_id.casefold():
        selected[kind] = fallback_id
    after = ('[Devices]\nkeyboard=' + selected['keyboard'] + '\nmouse=' + selected['mouse'] + '\n').encode('utf-8')
    relative = matches[0][2]
    removing_active = current.casefold() == layout_id.casefold()
    changes = {relative: None}
    expected = {relative: original_hash}
    dependencies = {}
    if kind in ('keyboard','mouse'):
        from core.native_remaps import guard_layout_delete, SOURCE
        dependencies[SOURCE]=guard_layout_delete(project_id,'v1',layout_id,kind)
    active_hash = sha256(before).hexdigest() if before is not None else None
    if removing_active:
        changes[ACTIVE_REL] = after
        expected[ACTIVE_REL] = active_hash
    else:
        # Deleting a non-active row must not rewrite even a byte of active.ini.
        dependencies[ACTIVE_REL] = active_hash
    result = commit_v1_changes(
        project_id, changes, expected,
        interpreter=interpreter, dependencies=dependencies,
    )
    result['deleted_layout_id'] = layout_id
    result['active_devices'] = selected
    return result
