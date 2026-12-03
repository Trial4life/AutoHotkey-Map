"""C71: source-owned AHK v2 custom layer lifecycle with atomic output cleanup.

Named, momentary layers bind to verified direct/virtual F13-F24 inputs.
On delete, every writer-owned output for that name and its blocker manifest are
updated in ONE transaction. Other named/standard outputs remain untouched.
Custom rename, trigger rebind and empty custom-to-standard conversion remain
atomic. No v1 source is read or mutated. Main is NEVER executed.
"""
from __future__ import annotations

import re

from core.project_transactions import TransactionError, sha256, _path, commit_validated, MAX_CHANGES
from core.v2_hardware_create import _v2_root
from core.v2_interpreter import validate_v2_staged_main
from core.v2_source_analysis import analyze_v2_project
from core.v1_keymap_outputs import _active_keyboard
from core.v2_virtual_inputs import _inspect as _virtual_inspect, SOURCE as VIRTUAL_SOURCE
from core.fkey_trigger_identity import resolve_held_fkey
from core.v2_standard_modifiers import (
    _inspect as _standard_inspect, _render as _render_standard,
    SOURCE as STANDARD_SOURCE, INCLUDE as STANDARD_INCLUDE, KINDS as STANDARD_KINDS)

SOURCE = 'AHK/Features/MapV2CustomLayers.ahk'
MAIN = 'AHK/Main.ahk'
INCLUDE = '#Include %A_ScriptDir%\\Features\\MapV2CustomLayers.ahk'
FKEY = re.compile(r'F(?:1[3-9]|2[0-4])\Z')
NAME = re.compile(r'[A-Za-z][A-Za-z0-9_]{0,30}\Z')
HEX = re.compile(r'[0-9a-fA-F]{64}\Z')
PHYSICAL = re.compile(r'[A-Za-z0-9_-]{1,80}\Z')
KBD = re.compile(r'[A-Za-z0-9_.-]{1,80}\Z')
RESERVED = frozenset({'base','shift','ctrl','win','altgr','shiftaltgr'})
HEADER = '; AutoHotkey Map v2 - managed empty custom layers (do not hand edit).\n'
PRELUDE = '''#InputLevel 0
AHKMapV2CustomHeld := Map()
AHKMapV2CustomDown(trigger, name) {
    global AHKMapV2CustomHeld
    if !AHKMapV2CustomHeld.Has(trigger)
        AHKMapV2CustomHeld[trigger] := name
}
AHKMapV2CustomUp(trigger, name) {
    global AHKMapV2CustomHeld
    if AHKMapV2CustomHeld.Has(trigger) && AHKMapV2CustomHeld[trigger] = name
        AHKMapV2CustomHeld.Delete(trigger)
}
AHKMapV2CustomIsActive(name) {
    global AHKMapV2CustomHeld
    for _, heldName in AHKMapV2CustomHeld {
        if heldName = name
            return true
    }
    return false
}
'''
MARK = re.compile(r'^; @AHKMAP-V2-CUSTOM-LAYER: (F(?:1[3-9]|2[0-4])) ([A-Za-z][A-Za-z0-9_]{0,30})$')


def _render(bindings: dict[str, str]) -> bytes:
    if len(bindings) > 12:
        raise TransactionError('Too many custom v2 layers')
    names = set()
    rows = [HEADER, PRELUDE]
    for trigger, name in sorted(bindings.items(), key=lambda item:int(item[0][1:])):
        if (not isinstance(trigger,str) or not FKEY.fullmatch(trigger)
                or not isinstance(name,str) or not NAME.fullmatch(name)
                or name.casefold() in RESERVED or name.casefold() in names):
            raise TransactionError('Invalid or duplicate custom v2 layer')
        names.add(name.casefold())
        rows.extend((f'; @AHKMAP-V2-CUSTOM-LAYER: {trigger} {name}\n',
                     f'*{trigger}::AHKMapV2CustomDown("{trigger}", "{name}")\n',
                     f'*{trigger} Up::AHKMapV2CustomUp("{trigger}", "{name}")\n'))
    return ''.join(rows).encode('utf-8')


def parse_v2_custom_layers(blob: bytes) -> dict[str,str]:
    if len(blob)>16384:
        raise TransactionError('Custom v2 source exceeds size limit')
    try:
        text = blob.decode('utf-8')
    except UnicodeError as exc:
        raise TransactionError('Custom v2 source must be UTF-8') from exc
    records = {}
    for line in text.splitlines():
        if '@AHKMAP-V2-CUSTOM-LAYER:' not in line:
            continue
        marker = MARK.fullmatch(line)
        if marker is None or marker[1] in records:
            raise TransactionError('Unrecognized or duplicate v2 custom layer marker')
        records[marker[1]] = marker[2]
    if _render(records)!=blob:
        raise TransactionError('Custom v2 source has noncanonical bytes')
    return records


def _inspect(pid: str) -> dict:
    root = _v2_root(pid)
    main = _path(root,MAIN).read_bytes()
    if len(main)>2*1024*1024:
        raise TransactionError('Oversized AHK v2 Main')
    try:
        main_text = main.decode('utf-8-sig')
    except UnicodeError as exc:
        raise TransactionError('Non-UTF-8 AHK v2 Main') from exc
    if not re.search(r'(?im)^#Requires\s+AutoHotkey\s+v2(?:\.\d+)?\s*$',main_text):
        raise TransactionError('AHK v2 Main marker missing')
    includes = re.findall(r'(?im)^\s*#Include\s+%A_ScriptDir%\\Features\\MapV2CustomLayers\.ahk\s*$',main_text)
    mentions = main_text.casefold().count('mapv2customlayers.ahk')
    if len(includes)>1 or mentions!=len(includes):
        raise TransactionError('Ambiguous custom v2 Main include')
    path = _path(root,SOURCE)
    blob = path.read_bytes() if path.exists() else None
    if bool(includes)!=bool(blob):
        raise TransactionError('Custom v2 source and include disagree')
    return {'root':root,'main':main,'source':blob,
            'bindings':parse_v2_custom_layers(blob) if blob is not None else {},
            'linked':bool(includes)}


def preview_v2_custom_layers(pid: str) -> dict:
    state = _inspect(pid)
    return {'writable':True, 'source':SOURCE,'bindings':state['bindings'],
            'main_sha256':sha256(state['main']),
            'source_sha256':sha256(state['source']) if state['source'] is not None else None}
