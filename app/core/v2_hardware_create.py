"""Step 05.C6: create a v2 keyboard/mouse with the ORIGINAL Map modals.

Hardware geometry is language-neutral; AHK v2 sources are never read by the
v1 scanner or written by the v1 writer. Only project-local layout JSON and
active.ini are changed, under SHA-256 pinning, journal/rollback, the unmodified
legacy layout geometry contract, and verified real v2 /Validate on Windows.
This narrow API does NOT enable arbitrary v2 layout editing or source editing.
"""
from __future__ import annotations
import copy
from core.keyboard_modifier_styles import apply_modifier_style
import json
from pathlib import Path

from project_store import _id, _read_registry, _project, _folder
from core.project_transactions import (TransactionError, commit_validated,
                                       sha256, _path, MAX_CHANGES)
from core.v1_layout_operations import _decode_layout_payload, ID_RE, HASH_RE
from core.v1_active_devices import ACTIVE_REL, _catalog, _previous_state
from core.project_write_adapter import _validate_layouts
from core.v2_interpreter import validate_v2_staged_main
from core.v2_source_analysis import analyze_v2_project

DEFAULTS = Path(__file__).resolve().parents[1] / 'defaults'


def _v2_root(pid: str) -> Path:
    pid = _id(pid)
    entry = next((r for r in _read_registry()['projects'] if r['id'] == pid), None)
    if not entry or _project(entry).get('state') != 'ready' or _project(entry).get('family') != 'v2':
        raise TransactionError('First-layout creation requires a ready AHK v2 project')
    return _folder(entry)


def _validate_v2_hardware(stage: Path) -> None:
    # The same original keyboard/mouse JSON geometry validator as v1, followed
    # by the actual v2 interpreter. The latter performs syntax checks only.
    _validate_layouts(stage)
    validate_v2_staged_main(stage)


def create_first_v2_layout(pid: str, *, kind: str, template_id: str,
                           template_hash: str | None = None,
                           profile_id: str | None = None,
                           name: str | None = None,
                           layout_id: str | None = None,
                           payload: str | None = None, modifier_style: str = "windows") -> dict:
    if kind not in ('keyboard', 'mouse') or not isinstance(template_id, str) or not ID_RE.fullmatch(template_id):
        raise TransactionError('Invalid device type or model ID')
    root = _v2_root(pid)
    category = 'Keyboards' if kind == 'keyboard' else 'Mice'
    model_root = DEFAULTS / 'layouts' / category
    model = raw = None
    for file in sorted(model_root.glob('*.json')):
        if file.is_symlink() or getattr(file, 'is_junction', lambda: False)():
            raise TransactionError('Unsafe bundled hardware model')
        content = file.read_bytes()
        candidate = json.loads(content.decode('utf-8-sig'))
        if candidate.get('id', '').casefold() == template_id.casefold():
            if model is not None or candidate.get('layout_schema') != 1 or candidate.get('type') != kind:
                raise TransactionError('Ambiguous or invalid bundled hardware model')
            model, raw = candidate, content
    if model is None:
        raise TransactionError('Unknown built-in hardware model; reopen the Map')
    if kind == 'mouse' and (not isinstance(template_hash, str) or not HASH_RE.fullmatch(template_hash)
                            or sha256(raw) != template_hash.casefold()):
        raise TransactionError('Mouse hardware model changed since preview')
    if payload is not None:
        data = _decode_layout_payload(payload)
        if (data.get('layout_schema') != 1 or data.get('type') != kind or
            str(data.get('created_from_template', '')).casefold() != template_id.casefold()):
            raise TransactionError('Customized layout does not match the selected model')
    else:
        if kind != 'keyboard':
            raise TransactionError('Mouse creation requires the original configurator payload')
        if (not isinstance(name, str) or not name.strip() or len(name) > 160 or
            not isinstance(layout_id, str) or not ID_RE.fullmatch(layout_id) or
            not isinstance(profile_id, str) or not ID_RE.fullmatch(profile_id)):
            raise TransactionError('Invalid first keyboard fields')
        known_profiles = []
        for path in (DEFAULTS / 'input_profiles').glob('*.json'):
            known_profiles.append(json.loads(path.read_text(encoding='utf-8-sig')).get('id', '').casefold())
        if profile_id.casefold() not in known_profiles:
            raise TransactionError('Unknown input profile')
        data = copy.deepcopy(model)
        data.update(id=layout_id, name=name.strip(), input_profile=profile_id,
                    created_from_template=template_id)
        for key in ('template', 'input_profile_mode', 'input_overrides'):
            data.pop(key, None)
        from core.keyboard_modifier_styles import initialize_english_template_role
        initialize_english_template_role(data)
        try: apply_modifier_style(data, modifier_style)
        except ValueError as exc: raise TransactionError(str(exc)) from exc
    new_id = data.get('id')
    if (not isinstance(new_id, str) or not ID_RE.fullmatch(new_id) or
        not isinstance(data.get('name'), str) or not data['name'].strip() or
        len(data['name']) > 160):
        raise TransactionError('Invalid layout ID or name')
    data.pop('template', None)
    folder = root / 'Hardware' / 'Layouts' / category
    # Multiple layouts share the original model modal and v2-only transaction.
    if new_id.casefold() in _catalog(root, kind):
        raise TransactionError("A layout with this ID already exists in this v2 project")
    filename = new_id + '.json'
    if any(item.name.casefold() == filename.casefold() for item in folder.iterdir()):
        raise TransactionError('Layout filename already occupied')
    rel = f'Hardware/Layouts/{category}/{filename}'
    if _path(root, rel).exists():
        raise TransactionError('Layout target already exists')
    active_path = _path(root, ACTIVE_REL)
    previous = active_path.read_bytes() if active_path.exists() else None
    selected = _previous_state(previous)
    for device in ('keyboard', 'mouse'):
        catalog = _catalog(root, device)
        if selected[device] and selected[device].casefold() not in catalog:
            raise TransactionError('Active hardware selection is stale')
    selected[kind] = new_id
    after_active = ('[Devices]\nkeyboard=' + selected['keyboard'] +
                    '\nmouse=' + selected['mouse'] + '\n').encode('utf-8')
    after_layout = (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    # Pin both layouts and linked v2 sources against concurrent external edits.
    # Full staged Main is checked by REAL AHK v2; v1 validation is never used.
    source_index = analyze_v2_project(pid)
    if source_index['truncated'] or source_index['diagnostics_truncated']:
        raise TransactionError('Truncated v2 source inventory: cannot pin validation inputs')
    deps = {}
    for source in source_index['sources']:
        deps[source] = sha256(_path(root, source).read_bytes())
    for device in ('keyboard', 'mouse'):
        for source in (root / 'Hardware' / 'Layouts' / ('Keyboards' if device == 'keyboard' else 'Mice')).glob('*.json'):
            source_rel = source.relative_to(root).as_posix()
            deps[source_rel] = sha256(_path(root, source_rel).read_bytes())
    if len(deps) > MAX_CHANGES:
        raise TransactionError('Too many files to pin in v2 first-device creation')
    result = commit_validated(pid, {rel: after_layout, ACTIVE_REL: after_active},
        {rel: None, ACTIVE_REL: sha256(previous) if previous is not None else None},
        _validate_v2_hardware, dependencies=deps)
    result['created_layout_id'] = new_id
    result['active_devices'] = selected
    return result
