"""Step 05.C5: project-scoped Save of an EXISTING AHK-v2 hardware layout.

Uses the exact original Map configurator and JSON geometry contract, but never
calls any v1 writer. No Save As, deletion, switching, layer writes or AHK source
editing. The source file is chosen solely by a validated project-local catalog,
not a browser-supplied path. Hash, active identity, linked AHK sources and all
hardware JSON are pinned through the same journal/rollback as other writers.
"""
from __future__ import annotations
import json
from core.project_transactions import (TransactionError, commit_validated, sha256, _path, MAX_CHANGES,
    _refuse_retired_planner_sources, _RETIRED_PLANNER_FILES, _RETIRED_PLANNER_MARKERS)
from core.v1_layout_operations import _decode_layout_payload, ID_RE, HASH_RE
from core.v1_active_devices import ACTIVE_REL, _catalog, _previous_state
from core.v2_hardware_create import _v2_root, _validate_v2_hardware
from core.v2_source_analysis import analyze_v2_project


def save_existing_v2_hardware(pid: str, *, kind: str, mode: str, source_id: str,
                              source_hash: str, payload: str) -> dict:
    if mode != 'save' or kind not in ('keyboard', 'mouse'):
        raise TransactionError('Only Save of existing AHK v2 hardware is supported')
    if (not isinstance(source_id, str) or not ID_RE.fullmatch(source_id) or
        not isinstance(source_hash, str) or not HASH_RE.fullmatch(source_hash)):
        raise TransactionError('Invalid v2 hardware identity or checksum')
    data = _decode_layout_payload(payload)
    if (data.get('layout_schema') != 1 or data.get('type') != kind or
        not isinstance(data.get('id'), str) or
        data['id'].casefold() != source_id.casefold() or
        not isinstance(data.get('name'), str) or not data['name'].strip() or
        len(data['name']) > 160):
        raise TransactionError('Hardware schema, identity, type or name differs from source')
    root = _v2_root(pid)
    if kind == "keyboard":
        _refuse_retired_planner_sources(root)
    category = 'Keyboards' if kind == 'keyboard' else 'Mice'
    folder = root / 'Hardware' / 'Layouts' / category
    catalog = _catalog(root, kind)  # Fail closed on duplicates, invalid JSON/links
    if source_id.casefold() not in catalog:
        raise TransactionError('AHK v2 hardware is no longer present')
    matches = []
    for file in folder.glob('*.json'):
        rel = f'Hardware/Layouts/{category}/{file.name}'
        path = _path(root, rel)
        existing = json.loads(path.read_text(encoding='utf-8-sig'))
        if existing.get('id', '').casefold() == source_id.casefold():
            matches.append((rel, path))
    if len(matches) != 1:
        raise TransactionError('AHK v2 hardware ID is ambiguous')
    rel, path = matches[0]
    previous = path.read_bytes()
    if sha256(previous) != source_hash.casefold():
        raise TransactionError('AHK v2 hardware changed since Map opened; reopen')
    # Only a layout actually selected in this project may be saved. The
    # read-only Map may have picked a fallback when active.ini was absent;
    # require an explicit active choice to avoid modifying the wrong layout.
    active = _path(root, ACTIVE_REL)
    selected = _previous_state(active.read_bytes() if active.exists() else None)
    if selected[kind].casefold() != source_id.casefold():
        raise TransactionError('Active AHK v2 hardware is no longer the displayed layout')
    for device, ident in selected.items():
        if ident and ident.casefold() not in _catalog(root, device):
            raise TransactionError('Other active hardware is missing; reopen Map')
    # Source inventory is bounded and tracked throughout staged validation.
    source_index = analyze_v2_project(pid)
    if source_index['truncated'] or source_index['diagnostics_truncated']:
        raise TransactionError('AHK v2 source inventory truncated; cannot pin')
    dependencies = {ACTIVE_REL: sha256(active.read_bytes())}
    for source in source_index['sources']:
        dependencies[source] = sha256(_path(root, source).read_bytes())
    for device in ('keyboard', 'mouse'):
        directory = root / 'Hardware' / 'Layouts' / ('Keyboards' if device == 'keyboard' else 'Mice')
        for file in directory.glob('*.json'):
            dependency = file.relative_to(root).as_posix()
            if dependency != rel:
                dependencies[dependency] = sha256(_path(root, dependency).read_bytes())
    if len(dependencies) >= MAX_CHANGES:
        raise TransactionError('Too many validation dependencies for v2 layout Save')
    after = (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    changes=({rel:after} if after!=previous else {})
    expected=({rel:source_hash.lower()} if changes else {})
    if not changes:
        dependencies[rel]=source_hash.lower()
    # Preserve the pre-existing inventory budget; the additional absence
    # pins use the transaction's separate read-dependency budget.
    if changes and len(dependencies)+len(changes)>MAX_CHANGES:
        raise TransactionError('Too many layout dependencies')
    if kind == 'keyboard':
        # The retired blocker cannot be rebuilt as a layout side effect.
        # Pin its activation paths, including absent files, during validation.
        for name in (*_RETIRED_PLANNER_FILES, *_RETIRED_PLANNER_MARKERS):
            path = _path(root, name)
            digest = sha256(path.read_bytes()) if path.is_file() else None
            if name in dependencies and dependencies[name] != digest:
                raise TransactionError('Project dependency changed during staging')
            dependencies[name] = digest
    def validate(stage):
        if kind == 'keyboard':
            _refuse_retired_planner_sources(stage)
        _validate_v2_hardware(stage)
    if not changes:
        return {'project_id':pid,'updated':[],'hashes':{rel:source_hash.lower()}}
    return commit_validated(pid,changes,expected,
                            validate,dependencies=dependencies)
