"""Project-local AHK v1 character-output identities; no physical-key guessing.

Keep the original AHK character aliases where supported, so preexisting
KeymapsData assignments are not silently migrated.  Only a known printable
physical position with a *single* native base character may use a scan-code
fallback.  Scan codes describe hardware, not a locale's display glyph.

This module is shared by the isolated preview worker and the authenticated
server writer.  Unknown/special keys cannot acquire output-edit authority.
"""
from __future__ import annotations
from collections import Counter
import unicodedata

# Windows/PC Set-1 scan codes, three hex digits as accepted by AHK v1.1.
# Do NOT add F-keys, modifiers, navigation, Tab, Enter, Esc or Space.
PRINTABLE_SCAN_CODES = {
    **dict(zip(('Digit'+str(i) for i in '1234567890'),
               ('002','003','004','005','006','007','008','009','00A','00B'))),
    **dict(zip(('Key'+c for c in 'QWERTYUIOP'),
               ('010','011','012','013','014','015','016','017','018','019'))),
    **dict(zip(('Key'+c for c in 'ASDFGHJKL'),
               ('01E','01F','020','021','022','023','024','025','026'))),
    **dict(zip(('Key'+c for c in 'ZXCVBNM'),
               ('02C','02D','02E','02F','030','031','032'))),
    'Backquote':'029','Minus':'00C','Equal':'00D',
    'BracketLeft':'01A','BracketRight':'01B',
    'Semicolon':'027','Quote':'028','Backslash':'02B',
    'IntlBackslash':'056','Comma':'033','Period':'034','Slash':'035',
    # Standard Japanese JIS positions (physical, not generic IME controls).
    'IntlRo':'073','IntlYen':'07D',
}


def _single_printable(value: object) -> bool:
    return (isinstance(value,str) and len(unicodedata.normalize('NFC',value))==1
            and value.isprintable() and not value.isspace())


def output_key(physical_id: str, native_base: object, original_key_fn) -> str:
    """Use a legacy alias first; otherwise the known physical scan code."""
    if physical_id not in PRINTABLE_SCAN_CODES or not _single_printable(native_base):
        return ''
    original=original_key_fn(native_base,physical_id)
    return original or 'sc'+PRINTABLE_SCAN_CODES[physical_id]


def resolved_output_keys(layout: dict, profile: dict | None, parser,
                         source_outputs: dict | None = None) -> dict[str,str]:
    """Same authenticated per-key mapping in preview and backend.

    Existing physical scan-code outputs have priority after a profile switch:
    they still refer to the SAME physical key regardless of the new glyph.
    Do not migrate or silently overwrite legacy character-key assignments.
    If both physical and legacy identities have assigned outputs, the key is
    ambiguous and remains read-only until manually reconciled.
    Duplicate physical IDs and output identities are likewise rejected.
    """
    from core.character_output_keys import custom_identity
    if not isinstance(profile,dict):
        profile=None
    keys=layout.get('keys',[])
    if not isinstance(keys,list):return {}
    by_physical={}
    candidates=[]
    used=set()
    if isinstance(source_outputs,dict):
        used={key.casefold() for entries in source_outputs.values()
              if isinstance(entries,dict) for key,value in entries.items()
              if isinstance(key,str) and isinstance(value,str) and value}
    for item in keys:
        if not isinstance(item,dict) or item.get('configurable') is False:continue
        pid=item.get('physical_id')
        if not isinstance(pid,str):continue
        by_physical[pid]=by_physical.get(pid,0)+1
        if item.get('character_output') is False:continue
        if pid not in PRINTABLE_SCAN_CODES:
            key=custom_identity(item,layout,profile,parser)
            if key:
                key=parser.output_editor_key_for_input(key,pid) or key
                candidates.append((pid,key))
            continue
        native=parser._effective_input_layers_for_physical_id(layout,profile,pid)
        key=output_key(pid,native.get('base') if isinstance(native,dict) else None,
                       parser.output_editor_key_for_input)
        if not key:continue
        scan='sc'+PRINTABLE_SCAN_CODES[pid]
        if profile and profile.get('id')=='windows-uk' and pid=='IntlBackslash':
            # Keep an existing UK literal assignment; never migrate it.
            if native.get('base')=='\\' and '\\' in used:
                if scan.casefold() in used:continue
                key='\\'
            else:key=scan
        if scan.casefold() in used and key.casefold()!=scan.casefold():
            if key.casefold() in used:
                # Both key identities already own outputs in the same project.
                # Showing a single editable field would hide the other one.
                continue
            key=scan
        candidates.append((pid,key))
    counts=Counter(key.casefold() for _,key in candidates)
    return {pid:key for pid,key in candidates if by_physical[pid]==1
            and counts[key.casefold()]==1}
