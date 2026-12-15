"""C31: conservative AHK v2 standard-output versus global hotkey overlap.

The keys and layers come from verified project data and the v2 static parser.
No Main execution or adoption of manual source blocks. An unrecognized
complex/dynamic trigger is not represented as an editable static definition.
"""
from __future__ import annotations
import re
from core.v2_layer_inventory import classify


def static_layer_key(trigger: str):
    """Return (standard layer, key suffix, wildcard) for the supported subset."""
    if not isinstance(trigger,str):return None
    raw=trigger.strip()
    wildcard=False
    while len(raw)>1 and raw.startswith(('~','$','*')):
        wildcard=wildcard or raw[0]=='*'
        raw=raw[1:]
    category=classify(raw)
    if category is None or category[0]!='standard':return None
    layer=category[1]
    for flag in ('+<^>!','<^>!','<+','>+','+'):
        if raw.startswith(flag) and len(raw)>len(flag):raw=raw[len(flag):];break
    if not raw:return None
    return layer,raw.casefold().removeprefix('`') if raw.startswith('`;') else raw.casefold(),wildcard


def hotkey_occupies_output(trigger: str, layer: str, aliases, vk_aliases=None) -> bool:
    """A left-only Shift hotkey occupies its normal Shift layer, not Base."""
    parsed=static_layer_key(trigger)
    if parsed is None:return False
    actual,key,wildcard=parsed
    if not wildcard and actual!=layer:return False
    from core.v2_output_identity import hotkey_punctuation_identity
    return hotkey_punctuation_identity(key, vk_aliases) in {hotkey_punctuation_identity(item, vk_aliases) for item in aliases}


def physical_aliases(source_key: str, physical_id: str, native_base: str='') -> set[str]:
    from core.v2_output_identity import SCAN_CODES
    result={str(source_key).casefold()}
    if physical_id in SCAN_CODES:result.add('sc'+SCAN_CODES[physical_id].casefold())
    if isinstance(native_base,str) and len(native_base)==1:
        base=native_base.casefold()
        result.add(base)
        if re.fullmatch('[a-z0-9]',native_base,re.I):
            result.add('vk'+format(ord(native_base.upper()),'02x'))
    return result
