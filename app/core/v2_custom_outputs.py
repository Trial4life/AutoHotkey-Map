"""C68: bounded AHK v2 source-owned literal text outputs for named custom layers.

Backend foundation only: the original graphical output editor remains gated.
Only known character positions of the active keyboard may be used. A single
output is changed in one staged /Validate transaction; Main.ahk is NEVER run.
"""
from __future__ import annotations
import re

from core.project_transactions import TransactionError, sha256, _path, commit_validated, MAX_CHANGES
from core.v2_interpreter import validate_v2_staged_main
from core.v2_custom_layers import _inspect as custom_inspect, SOURCE as CUSTOM_SOURCE, NAME
from core.v2_source_analysis import analyze_v2_project, MAX_BINDINGS
from core.v1_keymap_outputs import _active_keyboard
from core.v2_output_identity import SCAN_CODES
from core.v2_output_literal import BODY, encode, decode

SOURCE='AHK/Features/MapV2CustomOutputs.ahk'
MAIN='AHK/Main.ahk'
INCLUDE='#Include %A_ScriptDir%\\Features\\MapV2CustomOutputs.ahk'
HEADER='; AutoHotkey Map v2 - managed custom text outputs (do not hand edit).\n#InputLevel 0\n'
from core.character_output_keys import CUSTOM_INPUT, TOKEN
CUSTOM_KEY=r'(?:sc[0-9a-f]{3}|'+CUSTOM_INPUT+r')'
KEY=re.compile(CUSTOM_KEY+r'\Z')
HEX=re.compile(r'[0-9a-fA-F]{64}\Z')
KBD=re.compile(r'[A-Za-z0-9_.-]{1,80}\Z')
PHYSICAL=re.compile(r'[A-Za-z0-9_.-]{1,80}\Z')
MARK=re.compile(r'; @AHKMAP-V2-CUSTOM-OUTPUT: ([A-Za-z][A-Za-z0-9_]{0,30}) ('+CUSTOM_KEY+r')\n\Z')
HOTKEY=re.compile(r'\$('+CUSTOM_KEY+r')::SendText\("('+BODY+r')"\)\n\Z')


def _text(value: str) -> str:
    if not isinstance(value,str) or len(value)>64 or any(
        not c.isprintable() or c in '\u2028\u2029' for c in value):
        raise TransactionError('Custom v2 output must be at most 64 printable characters without line breaks')
    return value


def _render(entries: dict[tuple[str,str],str]) -> bytes:
    if len(entries)>40:
        raise TransactionError('Too many custom output entries for the source index')
    rows=[HEADER]
    for (name,key),value in sorted(entries.items(),key=lambda row:(row[0][0].casefold(),row[0][1])):
        if not isinstance(name,str) or not NAME.fullmatch(name) or not isinstance(key,str) or not KEY.fullmatch(key):
            raise TransactionError('Invalid custom v2 text output identity')
        value=_text(value)
        if not value:
            raise TransactionError('Empty custom v2 output in writer-owned source')
        rows.extend([f'; @AHKMAP-V2-CUSTOM-OUTPUT: {name} {key}\n',
                     f'#HotIf AHKMapV2CustomIsActive("{name}")\n',
                     f'${key}::SendText("{encode(value)}")\n',
                     '#HotIf\n'])
    return ''.join(rows).encode('utf-8')


def parse_v2_custom_outputs(blob: bytes) -> dict[tuple[str,str],str]:
    if len(blob)>32*1024:
        raise TransactionError('Managed custom output source is oversized')
    try: text=blob.decode('utf-8')
    except UnicodeError as exc:raise TransactionError('Custom output source is not UTF-8') from exc
    if not text.startswith(HEADER):
        raise TransactionError('Unrecognized custom output source header')
    lines=text[len(HEADER):].splitlines(keepends=True)
    if len(lines)%4:
        raise TransactionError('Incomplete custom output block')
    result={}
    for offset in range(0,len(lines),4):
        marker,context,hotkey,reset=lines[offset:offset+4]
        m=MARK.fullmatch(marker)
        h=HOTKEY.fullmatch(hotkey)
        if not m or not h or m[2]!=h[1] or context!=f'#HotIf AHKMapV2CustomIsActive("{m[1]}")\n' or reset!='#HotIf\n':
            raise TransactionError('Unrecognized custom output block')
        pair=(m[1],m[2])
        if pair in result:
            raise TransactionError('Duplicate custom output block')
        result[pair]=_text(decode(h[2]))
    if _render(result)!=blob:
        raise TransactionError('Noncanonical custom output source')
    return result


def _inspect(pid: str) -> dict:
    custom=custom_inspect(pid)
    main=custom['main'];root=custom['root']
    text=main.decode('utf-8-sig')
    includes=re.findall(r'(?im)^\s*#Include\s+%A_ScriptDir%\\Features\\MapV2CustomOutputs\.ahk\s*$',text)
    if len(includes)>1 or text.casefold().count('mapv2customoutputs.ahk')!=len(includes):
        raise TransactionError('Ambiguous v2 custom output include')
    path=_path(root,SOURCE)
    source=path.read_bytes() if path.exists() else None
    if bool(includes)!=(source is not None):
        raise TransactionError('Custom output source and Main include disagree')
    entries=parse_v2_custom_outputs(source) if source is not None else {}
    if any(name not in custom['bindings'].values() for name,_ in entries):
        raise TransactionError('Custom output refers to a missing writer-owned layer')
    return {'root':root,'main':main,'custom':custom,'source':source,
            'entries':entries,'linked':bool(includes)}


def preview_v2_custom_outputs(pid: str) -> dict:
    state=_inspect(pid)
    rows=[{'name':name,'key':key,'value':value} for (name,key),value in sorted(state['entries'].items())]
    return {'writable':True,'source':SOURCE,'outputs':rows,
            'main_sha256':sha256(state['main']),
            'source_sha256':sha256(state['source']) if state['source'] is not None else None}
