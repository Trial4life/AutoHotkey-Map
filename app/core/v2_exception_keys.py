"""Physical key vocabulary retained for canonical retired blocker inspection."""
from __future__ import annotations
import re
from core.v2_output_identity import SCAN_CODES

_FIXED = {
    'Escape':'Esc','Backspace':'Backspace','Tab':'Tab','Enter':'Enter',
    'Space':'Space','CapsLock':'CapsLock','NumLock':'NumLock',
    'ScrollLock':'ScrollLock','Pause':'Pause',
    'Insert':'Insert','Delete':'Delete','Home':'Home','End':'End',
    'PageUp':'PgUp','PageDown':'PgDn',
    'ArrowUp':'Up','ArrowDown':'Down','ArrowLeft':'Left','ArrowRight':'Right',
    'ShiftLeft':'LShift','ShiftRight':'RShift',
    'ControlLeft':'LCtrl','ControlRight':'RCtrl',
    'AltLeft':'LAlt','AltRight':'RAlt',
    'MetaLeft':'LWin','MetaRight':'RWin','ContextMenu':'AppsKey',
    'NumpadDivide':'NumpadDiv','NumpadMultiply':'NumpadMult',
    'NumpadSubtract':'NumpadSub','NumpadAdd':'NumpadAdd',
    'NumpadEnter':'NumpadEnter',
}
_NP_ALT={
    'Numpad0':'NumpadIns','Numpad1':'NumpadEnd','Numpad2':'NumpadDown',
    'Numpad3':'NumpadPgDn','Numpad4':'NumpadLeft','Numpad5':'NumpadClear',
    'Numpad6':'NumpadRight','Numpad7':'NumpadHome','Numpad8':'NumpadUp',
    'Numpad9':'NumpadPgUp','NumpadDecimal':'NumpadDel',
}
_FIXED['NumpadDecimal']='NumpadDot'
def key_pair(physical:str):
    """(primary AHK token, alternate NumLock-OFF token or None)."""
    if physical in SCAN_CODES:return ('sc'+SCAN_CODES[physical].lower(),None)
    if re.fullmatch(r'F(?:[1-9]|1[0-9]|2[0-4])',physical):return (physical,None)
    if physical in _NP_ALT:
        return ('NumpadDot' if physical=='NumpadDecimal' else physical,_NP_ALT[physical])
    token=_FIXED.get(physical)
    return (token,None) if token else None
