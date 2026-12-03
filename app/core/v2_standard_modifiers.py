"""C63: writer-owned v2 Shift/Ctrl/Win/AltGr/ShiftAltGr native triggers from F13–F24.

C59 Shift/Ctrl canonical sources remain byte-for-byte readable and writable.
Win and AltGr use additive engines only when needed. C62 adds atomic trigger
rebind plus destination retarget for an existing writer-owned modifier row.
Main.ahk is NEVER executed.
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

SOURCE = 'AHK/Features/MapV2Modifiers.ahk'
MAIN = 'AHK/Main.ahk'
INCLUDE = '#Include %A_ScriptDir%\\Features\\MapV2Modifiers.ahk'
FKEY = re.compile(r'F(?:1[3-9]|2[0-4])\Z')
HEX = re.compile(r'[a-fA-F0-9]{64}\Z')
PHYSICAL = re.compile(r'[A-Za-z0-9_-]{1,80}\Z')
KBD = re.compile(r'[A-Za-z0-9_.-]{1,80}\Z')
KINDS = ('Shift','Ctrl','Alt','Win','AltGr','ShiftAltGr')
HEADER = '; AutoHotkey Map v2 - managed standard modifier triggers (do not hand edit).\n'
# Only a bounded, deterministic file is writer-owned. No arbitrary source is adopted.
PRELUDE = '''#InputLevel 0
AHKMapV2ModifierActive := Map()
AHKMapV2ModifierCount := Map()
'''
ENGINE = '''
AHKMapV2ModifierDown(trigger, kind) {
    global AHKMapV2ModifierActive, AHKMapV2ModifierCount
    if AHKMapV2ModifierActive.Has(trigger)
        return
    AHKMapV2ModifierActive[trigger] := kind
    key := kind = "Shift" ? "LShift" : "LControl"
    count := AHKMapV2ModifierCount.Get(key, 0)
    AHKMapV2ModifierCount[key] := count + 1
    if count = 0
        SendEvent("{Blind}{" key " DownR}")
}
AHKMapV2ModifierUp(trigger, kind) {
    global AHKMapV2ModifierActive, AHKMapV2ModifierCount
    if !AHKMapV2ModifierActive.Has(trigger)
        return
    saved := AHKMapV2ModifierActive[trigger]
    if saved != kind
        return
    AHKMapV2ModifierActive.Delete(trigger)
    key := kind = "Shift" ? "LShift" : "LControl"
    count := AHKMapV2ModifierCount.Get(key, 0)
    if count <= 1 {
        if AHKMapV2ModifierCount.Has(key)
            AHKMapV2ModifierCount.Delete(key)
        SendEvent("{Blind}{" key " Up}")
    } else {
        AHKMapV2ModifierCount[key] := count - 1
    }
}
'''
# Preserve exact C59 source for projects that have only Shift and Ctrl.
WIN_ENGINE = '''
AHKMapV2WinDown(trigger, kind) {
    global AHKMapV2ModifierActive, AHKMapV2ModifierCount
    if AHKMapV2ModifierActive.Has(trigger)
        return
    AHKMapV2ModifierActive[trigger] := kind
    key := "LWin"
    count := AHKMapV2ModifierCount.Get(key, 0)
    AHKMapV2ModifierCount[key] := count + 1
    if count = 0
        SendEvent("{Blind}{LWin DownR}")
}
AHKMapV2WinUp(trigger, kind) {
    global AHKMapV2ModifierActive, AHKMapV2ModifierCount
    if !AHKMapV2ModifierActive.Has(trigger)
        return
    saved := AHKMapV2ModifierActive[trigger]
    if saved != kind
        return
    AHKMapV2ModifierActive.Delete(trigger)
    key := "LWin"
    count := AHKMapV2ModifierCount.Get(key, 0)
    if count <= 1 {
        if AHKMapV2ModifierCount.Has(key)
            AHKMapV2ModifierCount.Delete(key)
        SendEvent("{Blind}{LWin Up}")
    } else {
        AHKMapV2ModifierCount[key] := count - 1
    }
}
'''
# C61: Additive AltGr implementation: keep C59/C60 sources byte-identical
# unless a managed AltGr/ShiftAltGr binding is actually present.  RAlt is
# coupled to LControl on standard Windows AltGr layouts; the explicit pair
# follows the already approved v1 runtime contract.  All synthetic keys share
# the SAME count map as Shift/Ctrl to avoid early release across kinds.
ALTGR_ENGINE = '''
AHKMapV2AltGrKeys(kind) {
    return kind = "ShiftAltGr" ? ["LShift", "LControl", "RAlt"] : ["LControl", "RAlt"]
}
AHKMapV2AltGrDown(trigger, kind) {
    global AHKMapV2ModifierActive, AHKMapV2ModifierCount
    if AHKMapV2ModifierActive.Has(trigger)
        return
    keys := AHKMapV2AltGrKeys(kind)
    AHKMapV2ModifierActive[trigger] := kind
    for key in keys {
        count := AHKMapV2ModifierCount.Get(key, 0)
        AHKMapV2ModifierCount[key] := count + 1
        if count = 0
            SendEvent("{Blind}{" key " DownR}")
    }
}
AHKMapV2AltGrUp(trigger, kind) {
    global AHKMapV2ModifierActive, AHKMapV2ModifierCount
    if !AHKMapV2ModifierActive.Has(trigger)
        return
    if AHKMapV2ModifierActive[trigger] != kind
        return
    AHKMapV2ModifierActive.Delete(trigger)
    keys := AHKMapV2AltGrKeys(kind)
    Loop keys.Length {
        key := keys[keys.Length - A_Index + 1]
        count := AHKMapV2ModifierCount.Get(key, 0)
        if count <= 1 {
            if AHKMapV2ModifierCount.Has(key)
                AHKMapV2ModifierCount.Delete(key)
            SendEvent("{Blind}{" key " Up}")
        } else {
            AHKMapV2ModifierCount[key] := count - 1
        }
    }
}
'''

# Step 09.3: LAlt is independent from AltGr (RAlt + LControl).
ALT_ENGINE = '''
AHKMapV2AltDown(trigger, kind) {
    global AHKMapV2ModifierActive, AHKMapV2ModifierCount, AHKMapV2AltOwned
    if AHKMapV2ModifierActive.Has(trigger)
        return
    AHKMapV2ModifierActive[trigger] := kind
    key := "LAlt"
    count := AHKMapV2ModifierCount.Get(key, 0)
    if count = 0 {
        owned := !GetKeyState(key, "P")
        AHKMapV2AltOwned[key] := owned
        if owned
            SendEvent("{Blind}{LAlt DownR}")
    }
    AHKMapV2ModifierCount[key] := count + 1
}
AHKMapV2AltUp(trigger, kind) {
    global AHKMapV2ModifierActive, AHKMapV2ModifierCount, AHKMapV2AltOwned
    if !AHKMapV2ModifierActive.Has(trigger)
        return
    if AHKMapV2ModifierActive[trigger] != kind
        return
    AHKMapV2ModifierActive.Delete(trigger)
    key := "LAlt"
    count := AHKMapV2ModifierCount.Get(key, 0)
    if count <= 1 {
        AHKMapV2ModifierCount.Delete(key)
        if AHKMapV2AltOwned.Get(key, false) && !GetKeyState(key, "P")
            SendEvent("{Blind}{LAlt Up}")
        AHKMapV2AltOwned.Delete(key)
    } else {
        AHKMapV2ModifierCount[key] := count - 1
    }
}
'''

MARK = re.compile(r'^; @AHKMAP-V2-MODIFIER: (F(?:1[3-9]|2[0-4])) (Shift|Ctrl|Alt|Win|AltGr|ShiftAltGr)$')

def _render(bindings: dict[str,str]) -> bytes:
    if len(bindings)>12:
        raise TransactionError('Too many v2 managed modifier bindings')
    rows=[HEADER,PRELUDE]
    if 'Alt' in bindings.values():rows.append('AHKMapV2AltOwned := Map()\n')
    for trigger,kind in sorted(bindings.items(),key=lambda x:int(x[0][1:])):
        if not isinstance(trigger,str) or not FKEY.fullmatch(trigger) or kind not in KINDS:
            raise TransactionError('Invalid AHK v2 modifier record')
        fn=('AHKMapV2Win' if kind=='Win' else
            'AHKMapV2Alt' if kind=='Alt' else
            'AHKMapV2AltGr' if kind in ('AltGr','ShiftAltGr') else 'AHKMapV2Modifier')
        rows.extend((f'; @AHKMAP-V2-MODIFIER: {trigger} {kind}\n',
            f'*{trigger}::{fn}Down("{trigger}", "{kind}")\n',
            f'*{trigger} Up::{fn}Up("{trigger}", "{kind}")\n'))
    rows.append(ENGINE)
    if 'Win' in bindings.values():rows.append(WIN_ENGINE)
    if 'Alt' in bindings.values():rows.append(ALT_ENGINE)
    if any(k in ('AltGr','ShiftAltGr') for k in bindings.values()):rows.append(ALTGR_ENGINE)
    return ''.join(rows).encode('utf-8')

def parse_v2_modifiers(blob: bytes) -> dict[str,str]:
    if len(blob)>16384:
        raise TransactionError('Managed modifier source is oversized')
    try:text=blob.decode('utf-8')
    except UnicodeError as exc:raise TransactionError('Managed modifier source is not UTF-8') from exc
    pairs={}
    for line in text.splitlines():
        if '@AHKMAP-V2-MODIFIER:' not in line:
            continue
        m=MARK.fullmatch(line)
        if not m or m[1] in pairs:
            raise TransactionError('Malformed or duplicate managed modifier marker')
        pairs[m[1]]=m[2]
    if _render(pairs)!=blob:
        raise TransactionError('Noncanonical v2 managed modifier source')
    return pairs

def _inspect(pid: str) -> dict:
    root=_v2_root(pid)
    main=_path(root,MAIN).read_bytes()
    if len(main)>2*1024*1024:
        raise TransactionError('Oversized AHK v2 Main')
    try: main_text=main.decode('utf-8-sig')
    except UnicodeError as exc: raise TransactionError('Non-UTF-8 AHK v2 Main') from exc
    if not re.search(r'(?im)^#Requires\s+AutoHotkey\s+v2(?:\.\d+)?\s*$',main_text):
        raise TransactionError('AHK v2 Main version marker missing')
    include_matches=re.findall(r'(?im)^\s*#Include\s+%A_ScriptDir%\\Features\\MapV2Modifiers\.ahk\s*$',main_text)
    if len(include_matches)>1 or main_text.casefold().count('mapv2modifiers.ahk')!=len(include_matches):
        raise TransactionError('Ambiguous v2 modifier include')
    path=_path(root,SOURCE)
    blob=path.read_bytes() if path.exists() else None
    if bool(blob)!=bool(include_matches):
        raise TransactionError('V2 modifier source and include disagree')
    records=parse_v2_modifiers(blob) if blob is not None else {}
    return {'root':root,'main':main,'source':blob,'bindings':records,'linked':bool(include_matches)}

def preview_v2_standard_modifiers(pid: str) -> dict:
    state=_inspect(pid)
    return {'writable':True,'source':SOURCE,'bindings':state['bindings'],
            'main_sha256':sha256(state['main']),
            'source_sha256':sha256(state['source']) if state['source'] is not None else None}
