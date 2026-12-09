"""Project-local visual metadata. No AHK writer or process-management dependency."""
from __future__ import annotations
import hashlib
import json
import re
import uuid
from project_store import ProjectError, _id, _read_registry, _folder, _project, atomic_json

EXCLUDED = frozenset('ctrl lctrl rctrl control lcontrol rcontrol shift lshift rshift alt lalt ralt altgr shift+altgr win lwin rwin capslock numlock scrolllock enter return numpadenter space tab pause ctrlbreak break'.split())


def _metadata(pid):
    pid = _id(pid)
    entry = next((e for e in _read_registry()['projects'] if e['id'] == pid), None)
    if entry is None or _project(entry)['state'] != 'ready':
        raise ProjectError('Project not usable')
    folder = _folder(entry)
    path = folder / 'project.json'
    if any(p.is_symlink() or getattr(p, 'is_junction', lambda: False)() for p in (folder, path)):
        raise ProjectError('Unsafe project metadata path')
    raw = path.read_bytes()
    meta = json.loads(raw.decode('utf-8'))
    rows = meta.get('visual_layers', [])
    if not isinstance(rows, list) or len(rows) > 256:
        raise ProjectError('Invalid visual layer metadata')
    seen_ids, seen_names, seen_triggers = set(), set(), set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {'id','name','trigger'}:
            raise ProjectError('Invalid visual layer record')
        if not all(isinstance(row[k], str) for k in row):
            raise ProjectError('Invalid visual layer record')
        _id(row['id'])
        if not _valid_name(row['name']) or not _valid_trigger(row['trigger']) or row['trigger'].casefold() in EXCLUDED:
            raise ProjectError('Invalid visual layer record')
        n, k = row['name'].casefold(), row['trigger'].casefold()
        if row['id'] in seen_ids or n in seen_names or k in seen_triggers:
            raise ProjectError('Duplicate visual layer record')
        seen_ids.add(row['id']); seen_names.add(n); seen_triggers.add(k)
    return path, raw, meta, rows


def _valid_name(value):
    return isinstance(value, str) and 1 <= len(value) <= 60 and value == value.strip() and all(ord(c) >= 32 and ord(c) != 127 for c in value)


def _valid_trigger(value):
    # Literal input identity, not an expression, code fragment or combo.
    return isinstance(value, str) and 1 <= len(value) <= 80 and value == value.strip() and all(ord(c)>=32 and ord(c)!=127 for c in value)


def _token(rows):
    return hashlib.sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


def read_visual_layers(pid):
    _, _, _, rows = _metadata(pid)
    return {'rows': rows, 'token': _token(rows)}


def inject_visual_layers(html, pid):
    # Only metadata is added to the existing parsed DATA payload. A damaged
    # extension must not render an otherwise usable project inaccessible.
    try:
        state = read_visual_layers(pid)
    except (ProjectError, OSError, ValueError, TypeError):
        state = {'rows': [], 'token': None}
    marker = b'const DATA = '
    if html.count(marker) != 1:
        raise ProjectError('Visual layer projection missing')
    at = html.index(marker) + len(marker)
    if html[at:at+1] != b'{':
        raise ProjectError('Visual layer projection invalid')
    payload = json.dumps(state, ensure_ascii=False).replace('</', '<\\/').encode('utf-8')
    html = html[:at+1] + b'"visual_layer_state":' + payload + b',' + html[at+1:]
    # The historical C35/C44 adapters own the final native modifier identity.
    # Extend that completed renderer, without changing their match contract.
    marker = b"function modifierDefForItem(item,inputValue=''){"
    if html.count(marker) != 1:
        raise ProjectError('Visual layer modifier projection missing')
    html=html.replace(marker, marker + b"\n  const visual=visualLayerForInput(ahkInputForItem(item));\n  if(visual&&item?.configurable!==false)return {token:visual.trigger,label:visual.name};", 1)
    from core.visual_custom_outputs import inject_outputs
    from core.native_remaps import inject
    return inject_outputs(inject(html,pid),pid)


def _eligible(data, physical_id, current, rows, *, control_id=None):
    editor = data.get('keymap_editor') or {}
    if control_id is not None:
        controls = (data.get('mouse_layout') or {}).get('controls', [])
        # A layer is keyed by its effective logical input, not a physical
        # control. Only the graphical selection ID must be unambiguous.
        matches = [c for c in controls if str(c.get('id', '')).casefold() == control_id.casefold()]
        if not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}', control_id) or len(matches) != 1 or matches[0].get('id') != control_id:
            raise ProjectError('Visual layer key unavailable')
        item = matches[0]
        source = item.get('input') or ''
        alias = next((a for a in (data.get('native_remap_state') or {}).get('mouse', {}).get('active_rows', []) if a.get('physical') == control_id and a.get('source','').casefold() == source.casefold()), {})
    else:
        keys = (data.get('keyboard_layout') or {}).get('keys', [])
        matches = [k for k in keys if k.get('physical_id') == physical_id]
        if len(matches) != 1:
            raise ProjectError('Visual layer key unavailable')
        item = matches[0]
        source = item.get('input') or ''
        alias = next((a for a in editor.get('virtual_inputs', []) if a.get('physical') == physical_id), {})
    trigger = alias.get('target') or source
    if (alias.get('native_target') and '+' in alias['native_target'] and len(alias['native_target'])>1) or item.get('configurable') is False or not _valid_trigger(trigger) or not source or {source.casefold(), trigger.casefold()} & (EXCLUDED | {'lbutton','wheelup','wheeldown','wheelleft','wheelright'}):
        raise ProjectError('Visual layer key unavailable')
    occupied = {str(b.get('trigger','')).casefold() for b in editor.get('custom_bindings', [])}
    occupied |= {r['trigger'].casefold() for r in rows if r['id'] != current}
    if {source.casefold(), trigger.casefold()} & occupied:
        raise ProjectError('Visual layer key occupied')
    # Visual metadata does not change input behavior. Existing hotkeys, whether
    # direct, suffix or prefix, are not a conflict for this operation.
    return trigger


def write_visual_layer(pid, request):
    """Called under the shell project lock. CAS, fresh preview validation,
    atomic metadata-only commit. No runtime restart or AHK mutation."""
    if not isinstance(request, dict):
        raise ProjectError('Invalid visual layer request')
    op = request.get('op')
    expected = {'op','token','layer_id'} | ({'name','physical_id','trigger'} if op in ('create','edit') else set())
    mouse_request = op in ('create','edit') and set(request) == expected | {'control_id'}
    if op not in ('create','edit','delete') or (set(request) != expected and not mouse_request) or (mouse_request and (request['physical_id'] is not None or not isinstance(request['control_id'],str) or not request['control_id'])):
        raise ProjectError('Invalid visual layer request')
    path, raw, meta, rows = _metadata(pid)
    if request['token'] != _token(rows):
        raise ProjectError('Visual layers changed; reopen the Map')
    layer_id = request['layer_id']
    old = next((r for r in rows if r['id'] == layer_id), None)
    if op == 'create':
        if layer_id is not None or len(rows) >= 256:
            raise ProjectError('Invalid visual layer request')
    elif old is None:
        raise ProjectError('Visual layer not found')
    if op == 'delete':
        updated = [r for r in rows if r['id'] != layer_id]
    else:
        name = request['name']
        if not _valid_name(name) or any(r['id'] != layer_id and r['name'].casefold() == name.casefold() for r in rows):
            raise ProjectError('Invalid or duplicate visual layer name')
        from core.project_analysis import render_project_preview
        html = render_project_preview(pid).decode('utf-8')
        data = json.JSONDecoder().raw_decode(html.split('const DATA = ', 1)[1])[0]
        # Renaming an orphaned layer preserves its identity, not a new binding.
        if not mouse_request and op == 'edit' and request['physical_id'] is None and request['trigger'] == old['trigger']:
            trigger = old['trigger']
        else:
            if not mouse_request and (not isinstance(request['physical_id'], str) or not request['physical_id']):
                raise ProjectError('Visual layer key unavailable')
            trigger = _eligible(data, request['physical_id'], layer_id, rows, control_id=request.get('control_id'))
            if trigger.casefold() != str(request['trigger']).casefold():
                raise ProjectError('Visual layer key changed; reopen the Map')
        if any(r['id'] != layer_id and r['trigger'].casefold() == trigger.casefold() for r in rows):
            raise ProjectError('Visual layer key occupied')
        new = {'id': layer_id or str(uuid.uuid4()), 'name': name, 'trigger': trigger}
        updated = [new if r['id'] == layer_id else r for r in rows] if old else [*rows, new]
    if path.read_bytes() != raw:
        raise ProjectError('Project metadata changed; reopen the Map')
    meta['visual_layers'] = updated
    atomic_json(path, meta)
    return {'rows': updated, 'token': _token(updated)}
