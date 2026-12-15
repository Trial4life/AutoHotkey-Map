"""Shared read-only physical-key -> AHK v2 output identity contract.

Only known character positions in a validated project layout can be output
writers. Scan codes are fixed physical identities, NOT locale-dependent glyphs.
Existing C21 letter aliases are preserved when already present in the source.
This helper is loaded by absolute filename in the isolated preview worker.
"""
from collections import Counter
import re
import unicodedata

# Physical Set-1 identities reused from the approved v1 display mapping.
SCAN_CODES = {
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
    'IntlRo':'073','IntlYen':'07D',
}


# Historic v2 hotkey scaffolds used US OEM VKs regardless of active profile.
# Preserve their *intended* physical position for display/editing; a VK's
# actual Windows behavior is layout-dependent. New punctuation uses scans.
LEGACY_HOTKEY_VK = {
    'Backquote':'vkC0','Minus':'vkBD','Equal':'vkBB','BracketLeft':'vkDB',
    'BracketRight':'vkDD','Backslash':'vkDC','Semicolon':'vkBA','Quote':'vkDE',
    'Comma':'vkBC','Period':'vkBE','Slash':'vkBF','IntlBackslash':'vkE2',
}
UK_HOTKEY_VK = {**LEGACY_HOTKEY_VK, 'Backquote':'vkDF', 'Quote':'vkC0',
                'Backslash':'vkDE', 'IntlBackslash':'vkDC'}


def uk_profile(profile):
    return isinstance(profile,dict) and profile.get('id') == 'windows-uk'


def uk_vk_aliases():
    result = {vk.casefold():'sc'+SCAN_CODES[physical].lower()
              for physical,vk in UK_HOTKEY_VK.items()}
    result['vke2'] = 'vke2'  # OEM_102 is not the UK ISO extra key.
    return result


HOTKEY_PUNCTUATION_SCANS = {physical:'sc'+SCAN_CODES[physical].lower()
    for physical in (*LEGACY_HOTKEY_VK, 'IntlRo', 'IntlYen')}
HOTKEY_SCAN_EXPR = r'sc(?:'+'|'.join(sorted(code.lower() for code in SCAN_CODES.values()))+')'
HOTKEY_LITERAL_EXPR = '(?:\\u0060\\u003b|[\\u003b\\u0060\\u003a\\u0024\\u002a\\u007e\\u0021\\u0022\\u0023\\u0025\\u0026\\u0027\\u0028\\u0029\\u002b\\u002c\\u002d\\u002e\\u002f\\u003c\\u003d\\u003e\\u003f\\u0040\\u005b\\u005c\\u005d\\u005e\\u005f\\u007c\\u00a1\\u00a5\\u00b2\\u00b4\\u00ba\\u00df\\u00e0\\u00e4\\u00e7\\u00e8\\u00e9\\u00ec\\u00f1\\u00f2\\u00f6\\u00f9\\u00fc\\u0430\\u0431\\u0432\\u0433\\u0434\\u0435\\u0436\\u0437\\u0438\\u0439\\u043a\\u043b\\u043c\\u043d\\u043e\\u043f\\u0440\\u0441\\u0442\\u0443\\u0444\\u0445\\u0446\\u0447\\u0448\\u0449\\u044a\\u044b\\u044c\\u044d\\u044e\\u044f\\u0451])'
HOTKEY_LITERAL = re.compile(HOTKEY_LITERAL_EXPR, re.I)


def literal_hotkey_key(value):
    return isinstance(value,str) and HOTKEY_LITERAL.fullmatch(value) is not None


LEGACY_VK_TO_SCAN = {vk.lower():HOTKEY_PUNCTUATION_SCANS[physical]
    for physical,vk in LEGACY_HOTKEY_VK.items()}


def hotkey_punctuation_identity(key, aliases=None):
    """Conservative equivalence with the old scaffold, for duplicate guards."""
    value=str(key).casefold().removeprefix("`") if str(key).startswith("`;") else str(key).casefold()
    return (aliases or {}).get(value, LEGACY_VK_TO_SCAN.get(value,value))


def hotkey_duplicate_physical_keys(layout, profile, parser):
    """Keep distinct punctuation positions distinct even if legends coincide.

    E.g. US input profile on an ISO keyboard has two backslash keys. The
    scan identity is internal to the Map; the profile still supplies legends.
    """
    if not isinstance(layout,dict):return {}
    candidates=[]
    for item in layout.get('keys') or []:
        if not isinstance(item,dict) or item.get('configurable') is False:continue
        physical=item.get('physical_id')
        native=parser._effective_input_layers_for_physical_id(layout,profile,physical) if profile else {}
        value=native.get('base',item.get('input'))
        if isinstance(value,str) and value:candidates.append((physical,value.casefold()))
    counts=Counter(value for _,value in candidates)
    positions=Counter(physical for physical,_ in candidates)
    return {physical:('sc056' if uk_profile(profile) else 'vkE2') for physical,value in candidates
        if physical=='IntlBackslash' and counts[value]>1 and positions[physical]==1}


def hotkey_display_aliases(layout, profile, parser, identities=None):
    """Map source VK/SC identifiers onto actual active layout input labels."""
    if not isinstance(layout,dict):return {}
    aliases={}
    keys=layout.get('keys') or []
    counts=Counter(k.get('physical_id') for k in keys if isinstance(k,dict))
    for item in keys:
        if not isinstance(item,dict) or item.get('configurable') is False:continue
        physical=item.get('physical_id')
        if physical not in SCAN_CODES or counts[physical]!=1:continue
        native=parser._effective_input_layers_for_physical_id(layout,profile,physical) if profile else {}
        value=native.get('base',item.get('input'))
        if not isinstance(value,str) or not value:continue
        key=(identities or {}).get(physical,value)
        aliases["sc"+SCAN_CODES[physical].lower()]=key
        virtual_keys = UK_HOTKEY_VK if uk_profile(profile) else LEGACY_HOTKEY_VK
        if physical in virtual_keys:aliases[virtual_keys[physical].lower()]=key
    # French legacy AZERTY: colon is VK_OEM_2 (BF), not US Slash.
    if isinstance(profile,dict) and str(profile.get('id','')).lower()=='windows-fr-fr':
        aliases['vkbf']=':'
    return aliases


def active_hotkey_aliases(root):
    """Profile-native literal -> all relevant physical identities, for overlap.

    Use the same validated active keyboard resolution as the output writer.
    Values are sets because a profile can contain duplicate physical glyphs.
    """
    import json
    from core.output_hotkey_collision import v2_collision_pins
    from core.v1_hotkey_operations import _builder_contract
    from core.project_transactions import _path, TransactionError
    from core.project_write_adapter import ROOT as APP_ROOT
    pins=v2_collision_pins(root)
    layout_rel=next((p for p in pins if p.startswith('Hardware/Layouts/Keyboards/')),None)
    if not layout_rel:return {}
    layout=json.loads(_path(root,layout_rel).read_text(encoding='utf-8-sig'))
    with _builder_contract() as parser:
        profile=None
        profile_id=layout.get('input_profile')
        if profile_id:
            for path in sorted((APP_ROOT/'app/defaults/input_profiles').glob('*.json')):
                item=parser.load_input_profile(path)
                if str(item.get('id','')).casefold()==str(profile_id).casefold():
                    profile=item;break
            if profile is None:raise TransactionError('Unknown keyboard profile')
            parser._validate_custom_input_overrides_against_profile(layout,profile,prefix='Active keyboard')
        result={}
        duplicates=hotkey_duplicate_physical_keys(layout,profile,parser)
        for item in layout.get('keys',[]):
            if not isinstance(item,dict) or item.get('configurable') is False:continue
            physical=item.get('physical_id')
            if physical not in SCAN_CODES:continue
            native=parser._effective_input_layers_for_physical_id(layout,profile,physical) if profile else {}
            value=native.get('base',item.get('input'))
            if isinstance(value,str) and len(value)==1 and physical not in duplicates:
                result.setdefault(value.casefold(),set()).add('sc'+SCAN_CODES[physical].lower())
        if uk_profile(profile):
            result.update({vk:{scan} for vk,scan in uk_vk_aliases().items()})
        if isinstance(profile,dict) and str(profile.get('id','')).lower()=='windows-fr-fr':
            result['vkbf']={'sc034'}
        return result


def hotkey_identity_set(key, aliases=None):
    value=str(key).casefold().removeprefix("`") if str(key).startswith("`;") else str(key).casefold()
    return (set(aliases[value]) if value.startswith("vk") and aliases and value in aliases else {hotkey_punctuation_identity(value)}) | set((aliases or {}).get(value,()))


def physical_v2_output_keys(layout, profile, parser, outputs):
    if not isinstance(layout,dict):return {}
    keys=layout.get('keys') or []
    if not isinstance(keys,list):return {}
    occurrences=Counter(k.get('physical_id') for k in keys if isinstance(k,dict)
                        and isinstance(k.get('physical_id'),str))
    used={k.lower() for entries in (outputs or {}).values() if isinstance(entries,dict)
          for k,v in entries.items() if isinstance(k,str) and isinstance(v,str) and v}
    from core.character_output_keys import custom_identity
    proposed=[]
    for item in keys:
        if not isinstance(item,dict) or item.get('configurable') is False:continue
        physical=item.get('physical_id')
        if occurrences[physical]!=1 or item.get('character_output') is False:continue
        if physical not in SCAN_CODES:
            key=custom_identity(item,layout,profile,parser)
            if key:proposed.append((physical,key))
            continue
        # A profiled keyboard's *actual native character* wins over the
        # decorative visible label. Unprofiled historical layouts use their
        # explicit stored character, never the host Windows keyboard locale.
        if isinstance(profile,dict):
            native=parser._effective_input_layers_for_physical_id(layout,profile,physical)
            char=native.get('base') if isinstance(native,dict) else None
        else:
            char=item.get('input')
        if not (isinstance(char,str) and len(unicodedata.normalize('NFC',char))==1
                and char.isprintable() and not char.isspace()):continue
        scan='sc'+SCAN_CODES[physical].lower()
        alias=char.lower() if re.fullmatch('[a-zA-Z0-9]',char) else ''
        # A C21 writer-owned key under the original ASCII alias must remain
        # visible/editable, but two aliases for the same physical key are
        # ambiguous and MUST NOT be silently merged or rewritten.
        if alias and alias in used and scan in used:continue
        chosen=alias if alias and alias in used else scan
        proposed.append((physical,chosen))
    duplicates=Counter(key for _,key in proposed)
    return {physical:key for physical,key in proposed if duplicates[key]==1}
