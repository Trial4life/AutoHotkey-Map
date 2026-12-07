"""Step 05.C6: v2-only project hardware lifecycle using the ORIGINAL Map dialogs.

No AHK writer/editor is exposed. Every operation is bound to the registered v2
project, an allowlisted layout JSON and active.ini, and staged real AHK v2
/Validate. The source index and all other layout JSON are pinned as dependencies.
"""
from __future__ import annotations
import json
from pathlib import Path
from core.project_transactions import TransactionError, commit_validated, sha256, _path, MAX_CHANGES
from core.v1_layout_operations import _decode_layout_payload, ID_RE, HASH_RE
from core.v1_active_devices import ACTIVE_REL, _catalog, _previous_state
from core.v2_hardware_create import _v2_root, _validate_v2_hardware
from core.v2_source_analysis import analyze_v2_project


def _records(root: Path, kind: str):
    if kind not in ('keyboard', 'mouse'):
        raise TransactionError('Invalid v2 hardware kind')
    category = 'Keyboards' if kind == 'keyboard' else 'Mice'
    catalog = _catalog(root, kind)
    records = []
    for file in (root / 'Hardware' / 'Layouts' / category).glob('*.json'):
        rel = f'Hardware/Layouts/{category}/{file.name}'
        path = _path(root, rel)
        data = json.loads(path.read_text(encoding='utf-8-sig'))
        if str(data.get('id', '')).casefold() not in catalog:
            raise TransactionError('Layout catalog changed; reopen Map')
        records.append((str(data.get('name') or data['id']), data['id'], rel, path))
    return sorted(records, key=lambda x: (x[0].casefold(), x[1].casefold()))


def _active(root: Path):
    p = _path(root, ACTIVE_REL)
    previous = p.read_bytes() if p.exists() else None
    selected = _previous_state(previous)
    for kind, ident in selected.items():
        if ident and ident.casefold() not in _catalog(root, kind):
            raise TransactionError('Active v2 device is stale; reopen Map')
    return previous, selected


def _current(root: Path, kind: str, selected: dict):
    records = _records(root, kind)
    if not records:
        return ''
    return selected[kind] or records[0][1]


def _dependencies(pid: str, root: Path, excluded: set[str]):
    index = analyze_v2_project(pid)
    if index['truncated'] or index['diagnostics_truncated']:
        raise TransactionError('Truncated v2 source inventory cannot be pinned')
    deps = {}
    for source in index['sources']:
        if source not in excluded:
            deps[source] = sha256(_path(root, source).read_bytes())
    for kind in ('keyboard', 'mouse'):
        for _, _, rel, path in _records(root, kind):
            if rel not in excluded:
                deps[rel] = sha256(path.read_bytes())
    if ACTIVE_REL not in excluded:
        p = _path(root, ACTIVE_REL)
        deps[ACTIVE_REL] = sha256(p.read_bytes()) if p.exists() else None
    if len(deps) > MAX_CHANGES:
        raise TransactionError('Too many project inputs to pin for v2 hardware change')
    return deps


def _encode_active(selected):
    return ('[Devices]\nkeyboard=' + selected['keyboard'] +
            '\nmouse=' + selected['mouse'] + '\n').encode('utf-8')


def save_v2_hardware_as(pid: str, *, kind: str, source_id: str,
                        source_hash: str, payload: str) -> dict:
    if (kind not in ('keyboard', 'mouse') or not isinstance(source_id, str) or
        not ID_RE.fullmatch(source_id) or not isinstance(source_hash, str) or
        not HASH_RE.fullmatch(source_hash)):
        raise TransactionError('Invalid v2 Save As identity or checksum')
    data = _decode_layout_payload(payload)
    new_id = data.get('id')
    if (data.get('layout_schema') != 1 or data.get('type') != kind or
        not isinstance(new_id, str) or not ID_RE.fullmatch(new_id) or
        not isinstance(data.get('name'), str) or not data['name'].strip() or
        len(data['name']) > 160 or new_id.casefold() == source_id.casefold()):
        raise TransactionError('Save As requires a new valid layout ID and name')
    root = _v2_root(pid)
    records = _records(root, kind)
    sources = [r for r in records if r[1].casefold() == source_id.casefold()]
    if len(sources) != 1:
        raise TransactionError('Source layout not uniquely available')
    source = sources[0]
    if sha256(source[3].read_bytes()) != source_hash.casefold():
        raise TransactionError('Source layout changed; reopen Map')
    if any(r[1].casefold() == new_id.casefold() for r in records):
        raise TransactionError('New layout ID is already in use')
    target_folder = root / 'Hardware' / 'Layouts' / ('Keyboards' if kind == 'keyboard' else 'Mice')
    target_name = new_id + '.json'
    if any(p.name.casefold() == target_name.casefold() for p in target_folder.iterdir()):
        raise TransactionError('Target filename already occupied')
    target_rel = f'Hardware/Layouts/{"Keyboards" if kind == "keyboard" else "Mice"}/{target_name}'
    if _path(root, target_rel).exists():
        raise TransactionError('Target already exists')
    previous, selected = _active(root)
    if _current(root, kind, selected).casefold() != source_id.casefold():
        raise TransactionError('Active layout changed; reopen Map')
    selected[kind] = new_id
    deps = _dependencies(pid, root, {target_rel, ACTIVE_REL})
    changes = {target_rel: (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode('utf-8'),
               ACTIVE_REL: _encode_active(selected)}
    result = commit_validated(pid, changes,
        {target_rel: None, ACTIVE_REL: sha256(previous) if previous is not None else None},
        _validate_v2_hardware, dependencies=deps)
    result.update(created_layout_id=new_id, active_devices=selected)
    return result


def select_v2_hardware(pid: str, *, kind: str, layout_id: str, expected_id: str) -> dict:
    if (kind not in ('keyboard', 'mouse') or not isinstance(layout_id, str) or
        not isinstance(expected_id, str) or not ID_RE.fullmatch(layout_id) or
        not ID_RE.fullmatch(expected_id)):
        raise TransactionError('Invalid v2 hardware selection')
    root = _v2_root(pid)
    catalog = _catalog(root, kind)
    if layout_id.casefold() not in catalog or expected_id.casefold() not in catalog:
        raise TransactionError('Device no longer available')
    previous, selected = _active(root)
    if _current(root, kind, selected).casefold() != expected_id.casefold():
        raise TransactionError('Active selection changed; reopen Map')
    selected[kind] = catalog[layout_id.casefold()]
    after = _encode_active(selected)
    if after == previous:
        return {'project_id': pid, 'updated': [], 'active_devices': selected}
    result = commit_validated(pid, {ACTIVE_REL: after},
        {ACTIVE_REL: sha256(previous) if previous is not None else None},
        _validate_v2_hardware, dependencies=_dependencies(pid, root, {ACTIVE_REL}))
    result['active_devices'] = selected
    return result


def delete_v2_hardware(pid: str, *, kind: str, layout_id: str, source_hash: str,
                       expected_active_id: str | None = None) -> dict:
    if (kind not in ('keyboard', 'mouse') or not isinstance(layout_id, str) or
        not ID_RE.fullmatch(layout_id) or not isinstance(source_hash, str) or
        not HASH_RE.fullmatch(source_hash)):
        raise TransactionError('Invalid v2 layout deletion')
    root = _v2_root(pid)
    records = _records(root, kind)
    targets = [r for r in records if r[1].casefold() == layout_id.casefold()]
    if len(targets) != 1:
        raise TransactionError('Layout no longer uniquely available')
    target = targets[0]
    if sha256(target[3].read_bytes()) != source_hash.casefold():
        raise TransactionError('Layout changed since Map was opened')
    previous, selected = _active(root)
    current = _current(root, kind, selected)
    if expected_active_id is None:
        if current.casefold() != layout_id.casefold():
            raise TransactionError('Current device changed; reopen Map')
    elif not ID_RE.fullmatch(expected_active_id) or current.casefold() != expected_active_id.casefold():
        raise TransactionError('Current device selection changed; reopen Map')
    remaining = [r for r in records if r[1].casefold() != layout_id.casefold()]
    if current.casefold() == layout_id.casefold():
        selected[kind] = remaining[0][1] if remaining else ''
    removing_active = current.casefold() == layout_id.casefold()
    excluded = {target[2], ACTIVE_REL} if removing_active else {target[2]}
    deps = _dependencies(pid, root, excluded)
    if kind in ('keyboard','mouse'):
        from core.native_remaps import guard_layout_delete, SOURCE
        deps[SOURCE]=guard_layout_delete(pid,'v2',layout_id,kind)
    changes = {target[2]: None}
    expected = {target[2]: source_hash.casefold()}
    if removing_active:
        changes[ACTIVE_REL] = _encode_active(selected)
        expected[ACTIVE_REL] = sha256(previous) if previous is not None else None
    result = commit_validated(pid, changes, expected,
        _validate_v2_hardware, dependencies=deps)
    result.update(deleted_layout_id=layout_id, active_devices=selected)
    return result
