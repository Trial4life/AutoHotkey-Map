"""C56: strictly writer-owned, independent AHK v2 virtual F13--F24 aliases.

This is NOT the v1 KeymapsData grammar. No arbitrary code is adopted, and no
existing project Main/runtime is executed. AHK v2 /Validate checks staged Main.
"""
from __future__ import annotations

import re
import json
from pathlib import Path
from core.project_transactions import TransactionError, _path, sha256, commit_validated, MAX_READ_DEPENDENCIES
from core.v2_hardware_create import _v2_root
from core.v2_interpreter import validate_v2_staged_main
from core.v2_source_analysis import analyze_v2_project
from core.v1_keymap_outputs import _active_keyboard

SOURCE = 'AHK/Features/MapV2VirtualInputs.ahk'
MAIN = 'AHK/Main.ahk'
INCLUDE = '#Include %A_ScriptDir%\\Features\\MapV2VirtualInputs.ahk'
HEADER = '; AutoHotkey Map v2 - managed virtual inputs (do not hand edit).\n'
MARK = re.compile(r'; @AHKMAP-V2-ALIAS: ([A-Za-z0-9_]{1,80}) (\w{1,80}) (F(?:1[3-9]|2[0-4]))\n')
HASH = re.compile('[a-fA-F0-9]{64}\\Z')
PHYSICAL = re.compile('[A-Za-z0-9_]{1,80}\\Z')
LAYOUT_ID = re.compile('[A-Za-z0-9_.-]{1,80}\\Z')
FKEY = re.compile('F(?:1[3-9]|2[0-4])\\Z')
# Non-character v1-equivalent sources, including PrtSc and ScrLk.
# Pause is excluded (one-shot: no dependable Up event).
from core.v1_virtual_source_c53 import VIRTUAL_SOURCES as SOURCES

def _render(aliases: list[dict]) -> bytes:
    if {a['source'].casefold() for a in aliases}&{a['target'].casefold() for a in aliases}:
        raise TransactionError('Virtual input chains or self-remapping are not supported')
    rows=[HEADER]
    for entry in sorted(aliases, key=lambda a:(a['physical'].casefold(),a['source'].casefold())):
        phys,src,target=(entry[k] for k in ('physical','source','target'))
        if (not PHYSICAL.fullmatch(phys) or src not in SOURCES or not FKEY.fullmatch(target)):
            raise TransactionError('Invalid managed v2 virtual input')
        rows.extend((f'; @AHKMAP-V2-ALIAS: {phys} {src} {target}\n',
            f'*{src}:: {{\n', '    SendLevel(1)\n',
            f'    SendEvent("{{Blind}}{{{target} DownR}}")\n', '}\n',
            f'*{src} Up:: {{\n', '    SendLevel(1)\n',
            f'    SendEvent("{{Blind}}{{{target} Up}}")\n', '}\n'))
    return ''.join(rows).encode('utf-8')

def parse_v2_virtual_source(blob: bytes) -> list[dict]:
    """Byte-exact own-source validation; safe for calling from source index."""
    try:text=blob.decode('utf-8')
    except UnicodeError as exc:raise TransactionError('Managed v2 virtual source is not UTF-8') from exc
    if len(blob)>32768 or not text.startswith(HEADER):
        raise TransactionError('Unrecognized or oversized v2 virtual source')
    records=[]
    for found in MARK.finditer(text):
        records.append({'physical':found[1], 'source':found[2], 'target':found[3]})
    if len(records)>12 or len(set(a['physical'].casefold() for a in records))!=len(records) or \
       len(set(a['source'].casefold() for a in records))!=len(records) or \
       len(set(a['target'] for a in records))!=len(records) or _render(records)!=blob:
        raise TransactionError('Noncanonical or duplicate v2 virtual aliases')
    return records

def _inspect(pid: str) -> dict:
    root=_v2_root(pid)
    main=_path(root,MAIN).read_bytes()
    if len(main)>2*1024*1024 or not re.search(rb'(?im)^#Requires\s+AutoHotkey\s+v2(?:\.\d+)?\s*$',main.removeprefix(b'\xef\xbb\xbf')):
        raise TransactionError('A canonical AHK v2 Main is required')
    main_text=main.decode('utf-8-sig')
    mentions=re.findall(r'(?im)^\s*#Include\s+%A_ScriptDir%\\Features\\MapV2VirtualInputs\.ahk\s*$',main_text)
    any_mentions=main_text.lower().count('mapv2virtualinputs.ahk')
    if any_mentions!=len(mentions) or len(mentions)>1:
        raise TransactionError('Ambiguous v2 virtual source include')
    path=_path(root,SOURCE)
    blob=path.read_bytes() if path.exists() else None
    if bool(mentions)!=bool(blob):
        raise TransactionError('V2 virtual source and Main include are inconsistent')
    records=parse_v2_virtual_source(blob) if blob is not None else []
    return {'root':root,'main':main,'source':blob,'aliases':records,'linked':bool(mentions)}

def preview_v2_virtual_inputs(pid: str) -> dict:
    state=_inspect(pid)
    return {'writable':True, 'main_sha256':sha256(state['main']),
            'source_sha256':sha256(state['source']) if state['source'] is not None else None,
            'aliases':state['aliases'], 'source':SOURCE}
