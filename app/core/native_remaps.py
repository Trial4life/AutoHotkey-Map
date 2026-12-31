"""Independent, source-owned native AHK remaps, qualified by RemapGate02r2.
Legacy alias writers and runtime remain separate. One held source at a time.
"""
from __future__ import annotations
import json
import re
from core.project_transactions import TransactionError, _root_for_id, _path, sha256, commit_validated
from core.visual_layers import EXCLUDED
from core.v1_virtual_source_c53 import VIRTUAL_SOURCES
from core.layer_trigger_conflicts import v1_headers
from core.v1_hotkey_operations import _builder_contract
from core.v1_keymap_outputs import _active_keyboard
from core.v2_output_identity import SCAN_CODES, LEGACY_HOTKEY_VK
from pathlib import Path
import unicodedata
from itertools import permutations
from functools import lru_cache
from core.v1_active_devices import ID, ACTIVE_REL, _catalog, _previous_state

SOURCE='AHK/Features/MapNativeRemaps.ahk'
MAIN='AHK/Main.ahk'
INCLUDE=r'#Include %A_ScriptDir%\Features\MapNativeRemaps.ahk'
HEADER='; AutoHotkey Map - native remaps (managed, alternate sources only).\n'
# Scan identities retained for Numpad, conflict checking and old records.
NUMPAD_SC=dict(zip(('Numpad0','Numpad1','Numpad2','Numpad3','Numpad4','Numpad5','Numpad6','Numpad7','Numpad8','Numpad9','NumpadDot','NumpadDiv','NumpadMult','NumpadSub','NumpadAdd'),('052','04f','050','051','04b','04c','04d','047','048','049','053','135','037','04a','04e')))
NUMPAD_OFF=dict(zip(('Numpad0','Numpad1','Numpad2','Numpad3','Numpad4','Numpad5','Numpad6','Numpad7','Numpad8','Numpad9','NumpadDot'),('NumpadIns','NumpadEnd','NumpadDown','NumpadPgDn','NumpadLeft','NumpadClear','NumpadRight','NumpadHome','NumpadUp','NumpadPgUp','NumpadDel')))
CHAR_SC={p:'sc'+v.upper() for p,v in SCAN_CODES.items()}
NUMPAD_SOURCE={k:'sc'+v.upper() for k,v in NUMPAD_SC.items()}
NUMPAD_VK={**{f'Numpad{i}':f'{0x60+i:02x}' for i in range(10)},'NumpadDot':'6e','NumpadDiv':'6f','NumpadMult':'6a','NumpadSub':'6d','NumpadAdd':'6b'}
NUMPAD_OFF_VK=dict(zip(NUMPAD_OFF,('2d','23','28','22','25','0c','27','24','26','21','2e')))
def literal(value):
    return isinstance(value,str) and len(value)==1 and value.isprintable() and not value.isspace() and unicodedata.category(value)[0] in 'LNPS' and value not in '{}%:'

# The supported alphabet is derived from shipped input profiles, not a hardcoded punctuation list.
# Custom one-character profile inputs are admitted by the same validation rule.
def valid_source(value):
    return value in SOURCES.values() or literal(value) and value.casefold() not in EXCLUDED


def logical_source(value):
    """Canonical source name, independent of graphical device. Unknown code is never emitted."""
    value=str(value or '')
    token=value.casefold()
    if token in EXCLUDED or token in DESTINATION_EXCLUDED:return None
    numpad=next((k for k in NUMPAD_SOURCE if token in (k.casefold(),NUMPAD_OFF.get(k,k).casefold())),None)
    if numpad:return NUMPAD_SOURCE[numpad]
    token={'escape':'esc','bs':'backspace','del':'delete','ins':'insert','prior':'pgup','next':'pgdn'}.get(token,token)
    return SOURCES.get(token) or (value.lower() if literal(value.lower()) else None)

def valid_target(value):
    return value in TARGETS or value in MOUSE_BUTTONS or literal(value) or bool(compound_keys(value))

def ahk_glyph(value,source=False):
    if len(value)==1 and source and value in (';', '`'):
        return '`'+value
    return value

STANDARD_MODIFIER_TARGETS=('LCtrl','RCtrl','LShift','RShift','LAlt','RAlt','LWin','RWin')
# These are semantic destinations, not literal AHK key names. Their generated
# down/up declarations use only native SendEvent, with the same input level
# as the existing remaps. No dispatcher, timers, runtime or ownership state.
ALTGR_TARGETS={'AltGr':('LCtrl','RAlt'),'Shift+AltGr':('LShift','LCtrl','RAlt')}
MODIFIER_FAMILY={k:k[1:] for k in STANDARD_MODIFIER_TARGETS}
# Generic destinations are semantic choices. Windows needs a concrete key;
# use the already qualified left-hand event for a generic modifier.
GENERIC_TARGETS={'Ctrl':'LCtrl','Shift':'LShift','Alt':'LAlt','Win':'LWin'}
MODIFIER_FAMILY.update({k:k for k in GENERIC_TARGETS})
MODIFIER_FAMILY['AltGr']='AltGr'

def compound_keys(target):
    if target in ALTGR_TARGETS:return ALTGR_TARGETS[target]
    parts=target.split('+') if isinstance(target,str) else []
    if not 2<=len(parts)<=3 or any(k not in MODIFIER_FAMILY for k in parts):return ()
    families=[MODIFIER_FAMILY[k] for k in parts]
    # AltGr already owns Ctrl and Alt. Do not permit overlapping families.
    if len(set(families))!=len(families) or ('AltGr' in families and set(families)&{'Ctrl','Alt'}):return ()
    keys=tuple(key for part in parts for key in ALTGR_TARGETS.get(part,(GENERIC_TARGETS.get(part,part),)))
    return keys if len(keys)<=3 else ()

def compound_choices(choices):
    mods=[k for k in choices if k in MODIFIER_FAMILY]
    return list(dict.fromkeys('+'.join(parts)
      for n in (2,3) for parts in permutations(mods,n) if compound_keys('+'.join(parts))))

def remap_lines(src,target,family, *, legacy_fkeys=False, mouse=False, legacy_compound_delay=False):
    lhs=ahk_glyph(src,source=True)
    keys=compound_keys(target)
    # Only compound modifier sequences need this thread-local delay override.
    fast_compound=bool(keys) and not legacy_compound_delay
    # Function-key destinations may be prefixes of hook hotkeys. Native
    # shorthand inherits the Main's SendMode (Input can bypass that hook).
    # Use the same explicit event contract as compound modifier remaps.
    # Preserve the keyboard's native shorthand for arbitrary literal glyphs.
    # Explicit event pairs are used for named destinations and F-key prefixes.
    if not keys and ((src in MOUSE_SOURCES and not literal(target)) or target in MOUSE_BUTTONS or (not legacy_fkeys and re.fullmatch(r'F(?:[1-9]|1[0-9]|2[0-4])',target))):
        keys=(GENERIC_TARGETS.get(target,target),)
    if not keys:
        return [f'{lhs}::{ahk_glyph(GENERIC_TARGETS.get(target,target))}\n']
    down='{Blind}'+''.join('{'+k+' DownR}' for k in keys)
    up='{Blind}'+''.join('{'+k+' Up}' for k in reversed(keys))
    def line(header,sequence):
        if fast_compound:
            # Keep SendEvent (hook hotkeys) and the existing Blind/DownR/Up
            # order. AHK key delays belong to the current hotkey thread;
            # do not change Main's auto-execute defaults or SendMode.
            if family=='v1':return f'{header}::\n    SetKeyDelay, -1, -1\n    SendEvent, {sequence}\nreturn\n'
            return f'{header}::{{\n    SetKeyDelay(-1, -1)\n    SendEvent("{sequence}")\n}}\n'
        if family=='v1':return f'{header}::SendEvent, {sequence}\n'
        return f'{header}::SendEvent("{sequence}")\n'
    if src not in MOUSE_SOURCES and target in MOUSE_BUTTONS:
        # A keyboard auto-repeat must not generate repeated mouse clicks.
        if family=='v1':
            first=f'*{lhs}::\n    if not GetKeyState("{target}")\n        SendEvent, {down}\n    return\n'
        else:
            first=f'*{lhs}::{{\n    if not GetKeyState("{target}")\n        SendEvent("{down}")\n}}\n'
        return [first,line('*'+lhs+' Up',up)]
    return [line('*'+lhs,down),line('*'+lhs+' Up',up)]

def right_alt_is_altgr(data):
    # A profile with AltGr or a hardware role explicitly marked AltGr is not
    # equivalent to a single RAlt remap. Offer the explicit AltGr destination.
    profile=data.get('input_profile') or {}
    layout=data.get('keyboard_layout') or {}
    return any('altgr' in k or 'shift_altgr' in k for k in profile.get('keys',{}).values()) or any(
        str(k.get('input','')).casefold()=='ralt' and k.get('alt_gr') is True for k in layout.get('keys',[]))

TARGETS=tuple(dict.fromkeys([*STANDARD_MODIFIER_TARGETS,*GENERIC_TARGETS,*ALTGR_TARGETS,*(f'F{i}' for i in range(1,25)),*'abcdefghijklmnopqrstuvwxyz0123456789', 'Esc','Backspace','Tab','Space','Enter','NumpadEnter','Home','End','PgUp','PgDn','Insert','Delete','Up','Down','Left','Right','AppsKey','PrintScreen','CapsLock','NumLock','ScrollLock',*NUMPAD_SC,*NUMPAD_OFF.values(),*CHAR_SC.values()]))
# Literal keyboard inputs with an ordinary down/up contract. Character keys
# are admitted only after checking actual project hotkeys/outputs and layout.
SOURCES={s.casefold():s for s in (*VIRTUAL_SOURCES, 'Esc','Backspace', *'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789') if s.casefold() not in EXCLUDED}
SOURCES.update({s.casefold():s for s in (*CHAR_SC.values(),*NUMPAD_SOURCE.values(), 'Help','Sleep','RButton','MButton','XButton1','XButton2')})
# Physical aliases of the navigation and function keys (including VK forms).
NAMED_SC=dict(zip(('home','end','pgup','pgdn','insert','delete','up','down','left','right','esc','backspace','appskey'),('147','14f','149','151','152','153','148','150','14b','14d','001','00e','15d')))
NAMED_VK=dict(zip(('home','end','pgup','pgdn','insert','delete','up','down','left','right','esc','backspace','appskey'),('24','23','21','22','2d','2e','26','28','25','27','1b','08','5d')))
NAMED_SC.update({f'f{i}':f'{(0x3a+i if i<=10 else 0x57+i-11 if i<=12 else 0x64+i-13 if i<=23 else 0x76):03x}' for i in range(1,25)})
NAMED_VK.update({f'f{i}':f'{0x6f+i:02x}' for i in range(1,25)})
# Win32 VK identities of the remaining documented named input events.
NAMED_VK.update(dict(zip(('browser_back','browser_forward','browser_refresh','browser_stop','browser_search','browser_favorites','browser_home','volume_mute','volume_down','volume_up','media_next','media_prev','media_stop','media_play_pause','launch_mail','launch_media','launch_app1','launch_app2'),(f'{n:02x}' for n in range(0xa6,0xb8)))))

@lru_cache(maxsize=4096)
def equivalent(token):
    value=token.casefold();out={value}
    for name,sc in NUMPAD_SOURCE.items():
        group={name.casefold(),sc.casefold(),NUMPAD_OFF.get(name,name).casefold()}
        if value in group:out|=group
    for name,sc in NAMED_SC.items():
        if value in {name,'sc'+sc}:out|={name,'sc'+sc}
    return frozenset(out)

def source_identity(item,base=None):
    phys=item.get('physical_id');src=str(item.get('input') or '')
    if src.casefold() in EXCLUDED|DESTINATION_EXCLUDED or item.get('configurable') is False:return None
    numpad=next((k for k in NUMPAD_SOURCE if k.casefold()==src.casefold()),None)
    if numpad:return NUMPAD_SOURCE[numpad]
    if phys in CHAR_SC:
        value=str(base or src).lower()
        return value if literal(value) else None
    return logical_source(src)

def native_base(item,layout,profile):
    phys=item.get('physical_id');base=(profile.get('keys',{}).get(phys) or {}).get('base',item.get('input',''))
    if layout.get('input_profile_mode')=='custom':base=(layout.get('input_overrides',{}).get(phys) or {}).get('base',base)
    return str(base or '')

def target_keyboard(data):
    active=data.get('keyboard_layout') or {};profile=data.get('input_profile') or {}
    standard='104-ANSI-fullsize' if str(active.get('standard','')).upper()=='ANSI' else '105-ISO-fullsize'
    template=json.loads((Path(__file__).resolve().parents[1]/'defaults/layouts/Keyboards'/f'{standard}.json').read_text(encoding='utf-8-sig'))
    for item in template['keys']:
        phys=item['physical_id'];base=native_base(item,{},profile)
        if phys in CHAR_SC:
            item['scan_identity']=CHAR_SC[phys]
            item['target']=base.lower() if literal(base.lower()) else ''
            item['label']=base.upper() if base.isascii() and base.isalpha() else base
        else:item['target']=str(item.get('input',''))
        if phys=='AltRight':
            item['label']='Alt Gr' if right_alt_is_altgr(data) else 'Alt'
            if right_alt_is_altgr(data):item['target']='AltGr'
        # The current input profile supplies the displayed glyph; no project aliases are copied.
        item['target']=next((x for x in TARGETS if x.casefold()==item['target'].casefold()),item['target'])
    template['input_profile']=active.get('input_profile') or profile.get('id')
    return template

def target_label(target,data,keyboard):
    if target.lower().startswith('sc'):
        for item in keyboard['keys']:
            if item['target'].casefold()==target.casefold():
                return native_base(item,{},data.get('input_profile') or {}) or target
        phys=next((p for p,v in CHAR_SC.items() if v.casefold()==target.casefold()),None)
        return (data.get('input_profile') or {}).get('keys',{}).get(phys,{}).get('base') or target
    return target

# Primary click is never an interceptable mouse source. Wheel events have
# no ordinary release event. Use the same profile-derived target alphabet
# for both devices; keep older canonical records readable.
MOUSE_SOURCES = ('RButton', 'MButton', 'XButton1', 'XButton2')
MOUSE_BUTTONS = ('LButton', *MOUSE_SOURCES)
# Destination exclusions are separate from physical source exclusions:
# native modifiers remain valid destinations (including combinations).
DESTINATION_EXCLUDED = frozenset('lbutton wheelup wheeldown wheelleft wheelright'.split())
MOUSE_TARGETS = MOUSE_SOURCES
MOUSE_MARKER = '; @AHKMAP-NATIVE-MOUSE-REMAP: '
MOUSE_VK = dict(zip(MOUSE_BUTTONS, ('vk01', 'vk02', 'vk04', 'vk05', 'vk06')))


def valid_mouse_target(target):
    return valid_target(target)


@lru_cache(maxsize=4096)
def mouse_equivalent(token):
    """Direct named/VK/scan aliases for source-header conflict checks.

    A shared VK does not make two named physical inputs equivalent (e.g.
    End and NumpadEnd). A bare VK header can still match either input.
    Generic modifier aliases remain conservative.
    """
    parts=compound_keys(token)
    if parts:
        return frozenset().union(*(mouse_equivalent(part) for part in parts))
    aliases=[{name.casefold(),vk} for name,vk in MOUSE_VK.items()]
    aliases.extend({key, f'vk{ord(key.upper()):02x}'} for key in 'abcdefghijklmnopqrstuvwxyz0123456789')
    aliases.extend({CHAR_SC[phys].casefold(),vk.casefold()} for phys,vk in LEGACY_HOTKEY_VK.items())
    aliases.extend({name,'vk'+vk} for name,vk in NAMED_VK.items())
    aliases.extend({name,'sc'+scan,'vk'+NAMED_VK[name]} for name,scan in NAMED_SC.items() if name in NAMED_VK)
    aliases.extend({name.casefold(),'vk'+vk,'sc'+NUMPAD_SC[name]} for name,vk in NUMPAD_VK.items())
    aliases.extend({name.casefold(),NUMPAD_OFF[name].casefold(),'vk'+vk,'sc'+NUMPAD_SC[name]} for name,vk in NUMPAD_OFF_VK.items())
    aliases.extend(({'help','vk2f'}, {'sleep','vk5f','sc15f'}, {'esc','escape'}, {'pgup','prior'}, {'pgdn','next'}, {'delete','del'}, {'insert','ins'}, {'backspace','bs'},
                    {'space','vk20','sc039'}, {'tab','vk09','sc00f'}, {'enter','return','vk0d','sc01c'}, {'numpadenter','vk0d','sc11c'},
                    {'capslock','vk14','sc03a'}, {'numlock','vk90','sc145'}, {'scrolllock','vk91','sc046'}, {'printscreen','vk2c','sc137'},
                    {'ctrl','control','lctrl','rctrl','lcontrol','rcontrol','vk11','vka2','vka3','sc01d','sc11d'},
                    {'shift','lshift','rshift','vk10','vka0','vka1','sc02a','sc036'},
                    {'alt','lalt','ralt','vk12','vka4','vka5','sc038','sc138'},
                    {'win','lwin','rwin','vk5b','vk5c','sc15b','sc15c'}))
    result=equivalent(token)
    return result.union(*(group for group in aliases if result&group))


@lru_cache(maxsize=4096)
def record_tokens(token):
    # Canonical managed records do not contain raw VK sources/destinations.
    # Keep physical names/scans, not shared VKs, when comparing two records.
    return frozenset(t for t in mouse_equivalent(token) if not re.fullmatch(r'vk[0-9a-f]{2}',t))


def _exclusive_destination(target):
    # Keep the qualified native mouse-button output guard: held button
    # state and keyboard auto-repeat/click handling are not interchangeable.
    return target in MOUSE_BUTTONS


def _pair_conflict(a,b):
    if not overlaps(a,b):return None
    eq=record_tokens
    if eq(a['source'])&eq(b['source']):return 'Native remap sources overlap in a device layout'
    if eq(a['source'])&eq(b['target']) or eq(b['source'])&eq(a['target']):
        return 'Native remap chains or cycles are not supported'
    if (_exclusive_destination(a['target']) or _exclusive_destination(b['target'])) and eq(a['target'])&eq(b['target']):
        return 'Native mouse remap destination overlaps another remap'
    return None


def mouse_related(a):
    return device(a)=='mouse' or a.get('source') in MOUSE_BUTTONS or a.get('target') in MOUSE_BUTTONS

def device(a):
    return a.get('device', 'keyboard')


def scope(a):
    return a.get(device(a) + '_id', '').casefold()


def overlaps(a,b):
    # Independent keyboard and mouse selections can always coexist, even
    # when both IDs are non-empty and different (or spelled identically).
    return device(a)!=device(b) or not scope(a) or not scope(b) or scope(a)==scope(b)

def effective(a,selected):
    return not scope(a) or scope(a)==selected.casefold()

def _layout_condition(family, kind='keyboard'):
    # The only variant is the trusted device name, not project-supplied code.
    if kind not in ('keyboard', 'mouse'):
        raise TransactionError('Invalid remap device')
    return _keyboard_condition(family).replace('Keyboard', kind.title()).replace('keyboard', kind)

def _keyboard_condition(family):
    # One selection per Main session, so both Down and Up see the same scope.
    # v1 static initialization occurs before auto-execute; v2 static is lazy.
    if family=='v1':
        return ('AHKMapNativeRemapKeyboard() {\n'
                '    static selected := AHKMapNativeRemapReadKeyboard()\n'
                '    return selected\n}\n'
                'AHKMapNativeRemapReadKeyboard() {\n'
                r'    IniRead, selected, %A_ScriptDir%\..\Hardware\[Local]\active.ini, Devices, keyboard, %A_Space%'+'\n'
                '    StringLower, selected, selected\n    return Trim(selected)\n}\n')
    return ('AHKMapNativeRemapKeyboard() {\n'
            r'    static selected := AHKMapNativeRemapReadKeyboard()'+'\n'
            '    return selected\n}\n'
            'AHKMapNativeRemapReadKeyboard() {\n'
            r'    try return StrLower(Trim(IniRead(A_ScriptDir "\..\Hardware\[Local]\active.ini", "Devices", "keyboard", "")))'+'\n'
            '    catch\n        return ""\n}\n')

def render(records,family, *, legacy_fkeys=False, legacy_compound_delay=False):
    if family not in ('v1','v2') or len(records)>128:raise TransactionError('Invalid native remap family or size')
    directive='#If' if family=='v1' else '#HotIf'
    lines=[HEADER,directive+'\n','#InputLevel 1\n']
    for a in records:
        if not isinstance(a,dict):raise TransactionError('Invalid native remap record')
        kind=device(a)
        allowed={'physical','source','target','keyboard_id'} if kind=='keyboard' else {'physical','source','target','device','mouse_id'}
        if kind not in ('keyboard','mouse') or set(a)-allowed or not {'physical','source','target'}<=set(a):
            raise TransactionError('Invalid native remap identity')
        phys,src,target=(a[k] for k in ('physical','source','target'))
        ident=a.get(kind+'_id','')
        if not all(isinstance(v,str) for v in (phys,src,target,ident)) or (ident and not ID.fullmatch(ident)) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}',phys):
            raise TransactionError('Invalid native remap identity')
        if kind=='mouse':
            if not valid_source(src) or not valid_mouse_target(target):
                raise TransactionError('Unsupported native mouse remap')
        elif not valid_source(src) or not valid_target(target):
            raise TransactionError('Invalid native remap identity')
        if record_tokens(src)&record_tokens(target):raise TransactionError('Native remap chains or cycles are not supported')
    for i,a in enumerate(records):
        for b in records[i+1:]:
            conflict=_pair_conflict(a,b)
            if conflict:raise TransactionError(conflict)
    for kind in ('keyboard','mouse'):
        group=[a for a in records if device(a)==kind]
        if any(scope(a) for a in group):lines.append(_layout_condition(family,kind))
        last=''
        for a in sorted(group,key=lambda a:(scope(a),a['physical'].casefold(),a['source'].casefold())):
            phys,src,target=(a[k] for k in ('physical','source','target'))
            ident=a.get(kind+'_id','')
            if ident!=last:
                lines.append(directive+(f' ("layout:" . AHKMapNativeRemap{kind.title()}()) = "layout:{ident.casefold()}"' if ident else '')+'\n');last=ident
            marker=MOUSE_MARKER if kind=='mouse' else '; @AHKMAP-NATIVE-REMAP: '
            lines.append(f'{marker}{phys} {src} {target}'+(f' {ident}' if ident else '')+'\n')
            lines.extend(remap_lines(src,target,family,legacy_fkeys=legacy_fkeys and kind=='keyboard',mouse=kind=='mouse',legacy_compound_delay=legacy_compound_delay))
        if last:lines.append(directive+'\n')
    text=''.join(lines+['#InputLevel 0\n']);return text.encode('ascii' if text.isascii() else 'utf-8-sig')

def parse(blob,family):
    text=blob.decode('utf-8-sig')
    records=[]
    for m in re.finditer(r'(?m)^; @AHKMAP-NATIVE-(MOUSE-)?REMAP: ([A-Za-z0-9_.-]{1,80}) (\S+) (\S+)(?: ([A-Za-z0-9][A-Za-z0-9._-]{0,79}))?\n',text):
        mouse,physical,source,target,ident=m.groups()
        a={'physical':physical,'source':source,'target':target}
        if mouse:a['device']='mouse'
        if ident:a['mouse_id' if mouse else 'keyboard_id']=ident
        records.append(a)
    # Accept both complete canonical RC4 and current bodies, including the
    # historical F-key shorthand. Never accept arbitrary edits or a mixture
    # of compound delay formats within the same managed file.
    if not any(render(records,family,legacy_fkeys=old_fkeys,legacy_compound_delay=old_delay)==blob
               for old_fkeys,old_delay in ((False,False),(False,True),(True,False),(True,True))):
        raise TransactionError('MapNativeRemaps contains manual or unsupported code')
    return records

def guard_layout_delete(pid,family,layout_id,kind='keyboard'):
    # Keep scoped rules manageable: remove them in that layout before deletion.
    if kind not in ('keyboard','mouse'):raise TransactionError('Invalid remap device')
    if kind=='mouse':
        # Do not impose keyboard source ownership on legacy mouse deletion.
        # Still pin the source to prevent a concurrent scoped mouse creation.
        path=_path(_root_for_id(pid),SOURCE)
        blob=path.read_bytes() if path.exists() else None
        if blob is None or MOUSE_MARKER.encode('ascii') not in blob:
            return sha256(blob) if blob is not None else None
    root,main,blob,rows=inspect(pid,family)
    if any(device(a)==kind and scope(a)==layout_id.casefold() for a in rows):
        raise TransactionError('Remove layout-specific remaps before deleting this '+kind+' layout')
    return sha256(blob) if blob is not None else None

def inspect(pid,family):
    return _inspect_root(_root_for_id(pid),family)


def _inspect_root(root,family):
    main=_path(root,MAIN).read_bytes();path=_path(root,SOURCE)
    blob=path.read_bytes() if path.exists() else None
    matches=re.findall(r'(?im)^\s*#Include\s+%A_ScriptDir%\\Features\\MapNativeRemaps\.ahk[ \t]*$',main.decode('utf-8-sig'))
    if len(matches)>1 or bool(matches)!=(blob is not None) or main.lower().count(b'mapnativeremaps.ahk')!=len(matches):
        raise TransactionError('Native remap include is ambiguous or missing')
    for candidate in (root/'AHK').rglob('*'):
        if candidate.suffix.casefold()!='.ahk':continue
        rel=candidate.relative_to(root).as_posix()
        if rel.casefold() in (MAIN.casefold(),SOURCE.casefold()) or rel.casefold().startswith('ahk/_runtime/'):continue
        if re.search(rb'(?im)^\s*#Include(?:Again)?\b[^\r\n]*MapNativeRemaps\.ahk',_path(root,rel).read_bytes()):raise TransactionError('Native remap include already referenced elsewhere')
    return root,main,blob,parse(blob,family) if blob is not None else []

def key_tokens(item,base=None):
    src=str(item.get('input') or '').casefold();phys=item.get('physical_id');tokens={str(base).casefold() if phys in CHAR_SC and base else src}
    sc=SCAN_CODES.get(phys) or NAMED_SC.get(src) or NUMPAD_SC.get(str(item.get('input','')))
    identity=source_identity(item,base)
    if identity:tokens.update(equivalent(identity))
    if phys in LEGACY_HOTKEY_VK:tokens.add(LEGACY_HOTKEY_VK[phys].casefold())
    vk_key=str(base).casefold() if phys in CHAR_SC and base else src
    vk=NAMED_VK.get(vk_key) or (f'{ord(vk_key.upper()):02x}' if re.fullmatch(r'[a-z0-9]',vk_key) else None)
    if sc:tokens.add('sc'+sc.casefold())
    if vk:tokens.add('vk'+vk.casefold())
    if sc and vk:tokens.add('vk'+vk.casefold()+'sc'+sc.casefold())
    for name,scan in NUMPAD_SOURCE.items():
        if identity==scan:
            for code in filter(None,(NUMPAD_VK.get(name),NUMPAD_OFF_VK.get(name))):
                tokens.add('vk'+code+'sc'+scan[2:].casefold())
                # Plain navigation VKs may also match the NumLock-off position.
                tokens.add('vk'+code)
    # A named VK and the actual physical character may differ on custom layouts.
    if identity in ('Help','Sleep',*MOUSE_SOURCES):tokens.update(mouse_equivalent(identity))
    if src=='esc':tokens.add('escape')
    if src=='pgup':tokens.add('prior')
    if src=='pgdn':tokens.add('next')
    if src=='delete':tokens.add('del')
    if src=='insert':tokens.add('ins')
    if src=='backspace':tokens.add('bs')
    return tokens

def _uses(header,tokens):
    # Match actual keys, not the '+', '<' or '&' syntax of other hotkeys.
    header=str(header).strip()
    if not header:return False
    header=header.split('::',1)[0].strip()
    header=re.sub(r'(?i)\s+up$','',header)
    for key in re.split(r'\s+&\s+',header):
        key=key.strip()
        while len(key)>1 and key[0] in '~*$<>!^+#':key=key[1:]
        if key in ('`;', '``'):key=key[1:]
        key=key.casefold()
        aliases={key}
        m=re.fullmatch(r'vk([0-9a-f]{2})sc([0-9a-f]{3})',key)
        if m:aliases.update(('vk'+m[1],'sc'+m[2]))
        if tokens&aliases:return True
    return False

def _legacy_targets(data,legacy):
    editor=data.get('keymap_editor') or {}
    return {str(a.get('target','')).casefold() for a in legacy}|{str(b.get('trigger','')).casefold() for b in editor.get('custom_bindings',[])}|{str(b.get('trigger','')).casefold() for b in editor.get('standard_projections',[])}

def _remap_mouse_source(item,controls):
    ident=item.get('id')
    if not isinstance(ident,str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}',ident) or item.get('configurable') is False:
        return None
    if sum(str(c.get('id','')).casefold()==ident.casefold() for c in controls)!=1:return None
    return logical_source(item.get('input'))


def _record_for(kind,phys,source,prior,layout_id=None):
    # The owner device controls scope/serialization, never the clicked alias.
    # Preserve the physical marker of existing canonical records.
    if prior:
        kind=device(prior);phys=prior['physical'];source=prior['source']
    result={'physical':phys,'source':source}
    if kind=='mouse':result['device']='mouse'
    if layout_id:result[kind+'_id']=layout_id
    return result


def _owner_selection(kind,prior,selected,data):
    owner=device(prior) if prior else kind
    ident=str(data.get('active_devices',{}).get(owner,''))
    ready=bool(ident and ID.fullmatch(ident) and selected[owner].casefold()==ident.casefold())
    return owner,ident,ready


def _set_owner(info,prior,kind,selected,data):
    owner,ident,ready=_owner_selection(kind,prior,selected,data)
    if prior and owner!=kind:
        info.update(owner_record=prior,scope_kind=owner,scope_id=ident,scope_ready=ready)
    elif prior:
        info['owner_source']=prior['source']
    return ident,ready


def _prior_record(rows,info,kind,selected):
    if not info:return None
    if 'owner_record' in info:
        return next((a for a in rows if a==info['owner_record'] and effective(a,selected[device(a)])),None)
    return next((a for a in rows if device(a)==kind and a['source']==info.get('owner_source') and effective(a,selected[kind])),None)


def _reserved_destination_inputs(data,legacy):
    editor=data.get('keymap_editor') or {}
    values={str(a.get(k,'')) for a in legacy for k in ('source','target')}
    values.update(str(b.get('trigger','')) for b in editor.get('standard_projections',[]))
    values.update(str(b.get('trigger','')) for b in editor.get('custom_bindings',[]) if not str(b.get('map','')).startswith('Keymaps_Custom_'))
    return values


def _mouse_reserved(data,legacy):
    return set().union(*(record_tokens(t) for t in _reserved_destination_inputs(data,legacy)))


def _mouse_target_reserved(target,headers,reserved):
    tokens=record_tokens(target)
    # Like keyboard remaps, a native mouse remap can feed a logical prefix.
    # The source button itself must still be free of existing hotkeys.
    return bool(tokens&reserved)


def destination_choices(data, keyboard):
    choices=list(dict.fromkeys([*(f'F{i}' for i in range(13,25)),*(k['target'] for k in keyboard['keys'] if k['target']),*(['Shift+AltGr'] if right_alt_is_altgr(data) else []),*MOUSE_TARGETS]))
    return [t for t in choices if valid_target(t) and t.casefold() not in DESTINATION_EXCLUDED and not (t=='RAlt' and right_alt_is_altgr(data))]


def _profile_record_tokens(data):
    # The active profile links punctuation/character inputs to their old scan
    # records. Compare explicit logical identities, not transitive shared VKs.
    profile=data.get('input_profile') or {};active=data.get('keyboard_layout') or {}
    groups=[]
    for phys,scan in CHAR_SC.items():
        value=native_base({'physical_id':phys},active,profile)
        if value:groups.append(record_tokens(scan)|record_tokens(value))
    @lru_cache(maxsize=4096)
    def identities(token):
        result=record_tokens(token)
        return result.union(*(group for group in groups if result&group))
    return identities


def _target_catalog(data,keyboard,legacy,identities):
    # One destination alphabet and legacy ownership policy for both editors.
    reserved=set().union(*(identities(t) for t in _reserved_destination_inputs(data,legacy)))
    choices=destination_choices(data,keyboard)
    choices.extend(k for k,v in GENERIC_TARGETS.items() if v in choices)
    choices=list(dict.fromkeys([*choices,*compound_choices(choices)]))
    return [t for t in choices if not identities(t)&reserved]


def _project_targets(info,kind,physical,prior,selected,data,rows,choices,identities):
    owner_id,owner_ready=_set_owner(info,prior,kind,selected,data)
    source=identities(info['source']);source_available=info['can_set']
    for mode in ('global','scoped'):
        available=[]
        if source_available and (mode=='global' or owner_ready):
            record=_record_for(kind,physical,info['source'],prior,owner_id if mode=='scoped' else None)
            others=[a for a in rows if a is not prior and overlaps(record,a)]
            used=set().union(*(identities(a['source']) for a in others))
            incoming=set().union(*(identities(a['target']) for a in others))
            # Sources must be disjoint; no chains/cycles. Alternative sources
            # may emit the same keyboard-class destination, including modifiers.
            if not source&(used|incoming):
                exclusive=set().union(*(identities(a['target']) for a in others if _exclusive_destination(a['target'])))
                available=[t for t in choices if not identities(t)&(source|used|exclusive)]
        info[mode+'_targets']=available
        info[mode+'_can_set']=bool(available)
    info['targets']=list(dict.fromkeys(info['global_targets']+info['scoped_targets']))
    info['can_set']=bool(info['targets'])


def mouse_projection(root,data,rows,headers,legacy,choices,identities):
    state={'scope_ready':False,'targets':[], 'eligible':{},'active_rows':[], 'source_reasons':{}}
    ident=str(data.get('active_devices',{}).get('mouse',''))
    controls=(data.get('mouse_layout') or {}).get('controls',[])
    if not ident or not data.get('mouse_layout_hash'):return state
    try:
        actual,_=_active_mouse(root,ident,data['mouse_layout_hash'],False)
        if actual.get('controls')!=controls:
            # The worker may add presentation properties; only identities
            # from the real layout can make a control writable.
            actual_controls=actual.get('controls',[])
        else:actual_controls=controls
        path=_path(root,ACTIVE_REL)
        selected=_previous_state(path.read_bytes() if path.is_file() else None)
        state['scope_ready']=bool(selected['mouse'] and selected['mouse'].casefold()==ident.casefold())
        reserved=set().union(*(identities(t) for t in _reserved_destination_inputs(data,legacy)))
        source_reserved=reserved.union(*(identities(str(b.get('trigger',''))) for b in (data.get('keymap_editor') or {}).get('custom_bindings',[])))
        state['targets']=choices
        for item in actual_controls:
            control_id=item.get('id');src=_remap_mouse_source(item,actual_controls)
            if not src:
                value=str(item.get('input','')).casefold()
                if isinstance(control_id,str):
                    if item.get('configurable') is False or not value:reason='unavailable'
                    elif value=='lbutton':reason='primary'
                    elif value in ('wheelup','wheeldown','wheelleft','wheelright'):reason='wheel'
                    else:reason='protected' if value in EXCLUDED else 'unsupported'
                    state['source_reasons'][control_id]=reason
                continue
            matches=[a for a in rows if effective(a,selected[device(a)]) and equivalent(src)&equivalent(a['source'])]
            if len(matches)>1:
                state['source_reasons'][control_id]='duplicate';continue
            prior=matches[0] if matches else None
            if prior:
                state['active_rows'].append({**prior,'physical':control_id,'source':str(item.get('input','')),'target':target_label(prior['target'],data,target_keyboard(data)),'native_target':prior['target'],'display_source':item.get('label') or src})
            logical=identities(src)
            # Retain exact bare VK/header guards, without turning a shared VK
            # into a named-key alias. Also honor the active character profile.
            tokens=set().union(*(mouse_equivalent(t) for t in logical))
            editor=data.get('keymap_editor') or {}
            managed=set().union(*(identities(str(k)) for values in (editor.get('outputs') or {}).values() for k,v in values.items() if v))
            blocked='reserved' if logical&source_reserved else 'output' if logical&managed else 'hotkey' if any(_uses(h,tokens) for h in headers) else None
            if blocked:state['source_reasons'][control_id]=blocked
            info={'source':prior['source'] if prior else src,'can_set':not blocked}
            _project_targets(info,'mouse',control_id,prior,selected,data,rows,choices,identities)
            if info['can_set'] or prior:state['eligible'][control_id]=info
            else:state['source_reasons'].setdefault(control_id,'remap')
        return state
    except (OSError,ValueError,TypeError,KeyError,TransactionError):
        return {'scope_ready':False,'targets':[], 'eligible':{},'active_rows':[], 'source_reasons':{}}


def guard_mouse_stage(stage):
    """Reject reverse source/layout conflicts on the existing transaction path.

    Protect mouse-origin and shared logical inputs on the same path.
    Unrelated keyboard-only rules retain their existing contract. Return hashes of inspected files
    so the caller can pin them during validation and commit.
    """
    path=_path(stage,SOURCE)
    if not path.is_file():return {}
    raw=path.read_bytes()
    markers=re.findall(rb'(?m)^; @AHKMAP-NATIVE-(MOUSE-)?REMAP: \S+ (\S+) (\S+)',raw)
    if not markers:return {}
    layouts=[];layout_pins={}
    for path in (stage/'Hardware/Layouts/Mice').glob('*.json'):
        rel=path.relative_to(stage).as_posix();blob=_path(stage,rel).read_bytes();layout_pins[rel]=sha256(blob)
        layouts.append(json.loads(blob.decode('utf-8-sig')))
    shared=set().union(*(record_tokens(src) for layout in layouts for c in layout.get('controls',[])
                         if (src:=_remap_mouse_source(c,layout.get('controls',[])))))
    def guarded(a):
        return mouse_related(a) or bool(record_tokens(a['source'])&shared) or a['source'] in ('Help','Sleep')
    if not any(guarded({'device':'mouse' if mouse else 'keyboard','source':src.decode('utf-8'),'target':target.decode('utf-8')}) for mouse,src,target in markers):return {}
    main=_path(stage,MAIN).read_bytes()
    family='v2' if re.search(rb'(?im)^#Requires\s+AutoHotkey\s+v2(?:\.\d+)?\s*$',main.removeprefix(b'\xef\xbb\xbf')) else 'v1'
    _,_,blob,records=_inspect_root(stage,family)
    mouse_rows=[a for a in records if guarded(a)]
    if not mouse_rows:return {}
    with _builder_contract() as parser:
        headers,pins=v1_headers(stage,parser,exclude=(SOURCE,))
        reserved=set();custom_prefixes=set()
        v1_data=_path(stage,'AHK/Features/KeymapsData.ahk')
        if family=='v1' and v1_data.is_file():
            lines=v1_data.read_text(encoding='utf-8-sig').splitlines()
            for line in lines:
                if 'Keymaps_LayerBindings.Push(' not in line or line.lstrip().startswith(';'):continue
                match=parser.KEYMAP_CUSTOM_LINE_RE.fullmatch(line)
                if not match:raise TransactionError('Unrecognized layer binding')
                if match['prefix']==match['layer']+' & ':
                    destination=custom_prefixes if match['variable'].startswith('Keymaps_Custom_') else reserved
                    destination.update(record_tokens(match['layer']))
            for alias in parser.parse_virtual_inputs(lines):
                reserved.update(record_tokens(alias['source']));reserved.update(record_tokens(alias['target']))
        elif family=='v2':
            from core import v2_custom_layers, v2_standard_modifiers, v2_virtual_inputs
            for module,parse_fn in ((v2_custom_layers,v2_custom_layers.parse_v2_custom_layers),(v2_standard_modifiers,v2_standard_modifiers.parse_v2_modifiers)):
                owned=_path(stage,module.SOURCE)
                if owned.is_file():
                    for target in parse_fn(owned.read_bytes()):
                        (custom_prefixes if module is v2_custom_layers else reserved).update(record_tokens(target))
            owned=_path(stage,v2_virtual_inputs.SOURCE)
            if owned.is_file():
                for alias in v2_virtual_inputs.parse_v2_virtual_source(owned.read_bytes()):
                    reserved.update(record_tokens(alias['source']));reserved.update(record_tokens(alias['target']))
    pins.update(layout_pins)
    for record in mouse_rows:
        tokens=mouse_equivalent(record['source'])
        if record_tokens(record['source'])&(reserved|custom_prefixes) or any(_uses(h,tokens) for h in headers) or _mouse_target_reserved(record['target'],headers,reserved):
            raise TransactionError('Existing native mouse remap conflicts with proposed source changes')
        candidates=[layout for layout in layouts if not scope(record) or str(layout.get('id','')).casefold()==scope(record)]
        if device(record)=='mouse' and not any(any((_remap_mouse_source(c,layout.get('controls',[])) or '').casefold()==record['source'].casefold() for c in layout.get('controls',[])) for layout in candidates):
            raise TransactionError('Keep a configurable mouse source for each native remap; remove the remap first')
    pins[SOURCE]=sha256(blob)
    return pins


def projection(pid,data):
    """Return UI eligibility and authoritative records. Read errors fail closed."""
    editor=data.get('keymap_editor') or {};legacy=list(editor.get('virtual_inputs',[]))
    family='v2' if data.get('v2_index') else 'v1'
    empty={'writable':False,'rows':[],'eligible':{},'targets':[],'legacy_physical':[a['physical'] for a in legacy]}
    try:
        root,main,blob,rows=inspect(pid,family)
        # Both source families are inspected across the complete project,
        # including disconnected files, not only the currently selected scope.
        with _builder_contract() as parser:headers,_=v1_headers(root,parser,exclude=(SOURCE,))
        keys=(data.get('keyboard_layout') or {}).get('keys',[])
        active_path=_path(root,ACTIVE_REL)
        selected=_previous_state(active_path.read_bytes() if active_path.is_file() else None)
        layout_id=str(data.get('active_devices',{}).get('keyboard',''))
        scope_ready=bool(selected['keyboard'] and selected['keyboard'].casefold()==layout_id.casefold() and ID.fullmatch(layout_id))
        applicable=[a for a in rows if effective(a,selected[device(a)])]
        profile=data.get('input_profile') or {};native_keys=profile.get('keys') or {}
        active=data.get('keyboard_layout') or {}
        keyboard=target_keyboard(data)
        identities=_profile_record_tokens(data)
        choices=_target_catalog(data,keyboard,legacy,identities)
        legacy_sources=set().union(*(identities(a['source']) for a in legacy))
        source_ids={k.get('physical_id'):source_identity(k,native_base(k,active,profile)) for k in keys}
        # Resolve the saved source by AHK identity in the current layout, not
        # by the position where the remap was originally created. Old scans
        # remain physical; named/glyph sources follow the active profile.
        def matches_source(item,source):
            phys=item.get('physical_id'); identity=source_ids.get(phys)
            if item.get('configurable') is False:return False
            if source.casefold().startswith('sc'):
                return source.casefold() in key_tokens(item,native_base(item,active,profile))
            return bool(identity and equivalent(identity)&equivalent(source))
        mapped={};ambiguous=set()
        for a in applicable:
            candidates=[k for k in keys if matches_source(k,a['source'])]
            for candidate in candidates:
                phys=candidate['physical_id']
                if phys in ambiguous:continue
                if phys in mapped:
                    # A new input profile can make a saved literal and an old
                    # scan coincide. Preserve both records, but do not expose
                    # an ambiguous edit or erase unrelated projections.
                    ambiguous.add(phys);mapped.pop(phys);continue
                mapped[phys]=a
                if not source_ids.get(phys):source_ids[phys]=a['source']
        occupied=_legacy_targets(data,legacy)
        # Visual layers are metadata, not source ownership. A remap can
        # leave a visual layer without a physical source; its trigger and
        # metadata remain intact. Real hotkeys/outputs still reserve inputs.
        managed_keys={str(k).casefold() for values in (editor.get('outputs') or {}).values() for k,v in values.items() if v}
        entries=[e for e in data.get('entries',[]) if e.get('kind')=='hotkey' and str(e.get('source','')).replace('\\','/').casefold()!=SOURCE.casefold()]
        eligible={};source_reasons={};owned=mapped;legacy_phys={a['physical'] for a in legacy}
        for item in keys:
            phys=item.get('physical_id');src=str(item.get('input') or '').casefold();base=native_base(item,active,profile)
            tokens=key_tokens(item,base);identity=source_ids.get(phys)
            if base:tokens.add(base.casefold())
            if phys in CHAR_SC and identity:
                glyphs=dict(native_keys.get(phys) or {})
                if (data.get('keyboard_layout') or {}).get('input_profile_mode')=='custom':glyphs.update((data.get('keyboard_layout') or {}).get('input_overrides',{}).get(phys) or {})
                tokens.update(str(v).casefold() for v in glyphs.values() if isinstance(v,str) and len(v)==1)
            if not isinstance(phys,str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}',phys) or phys in legacy_phys or phys in ambiguous or item.get('configurable') is False:continue
            if not identity:
                if src=='lbutton':source_reasons[phys]='primary'
                elif src in DESTINATION_EXCLUDED:source_reasons[phys]='wheel'
                elif src:source_reasons[phys]='protected' if src in EXCLUDED else 'unsupported'
                continue
            if phys in owned:
                # Preserve old scan-based and uppercase records without rewriting.
                if matches_source(item,owned[phys]['source']):eligible[phys]={'source':owned[phys]['source'],'can_set':False,'owner_source':owned[phys]['source']}
                else:continue
            reason=None
            prior=owned.get(phys)
            if tokens&occupied or identities(identity)&legacy_sources:reason='reserved'
            elif tokens&managed_keys:reason='output'
            elif any(_uses(h,tokens) for h in headers) or any(tokens&{str(e.get('key','')).casefold(),*(str(m).casefold() for m in e.get('modifiers',[])),*(str(m).casefold() for m in e.get('held_keys',[]))} or _uses(e.get('raw',''),tokens) for e in entries):reason='hotkey'
            if reason:source_reasons[phys]=reason
            else:eligible[phys]={'source':owned[phys]['source'] if phys in owned else identity,'can_set':True,**({'owner_source':owned[phys]['source']} if phys in owned else {})}
        # Broad list used by the modal; the per-source, per-scope choices
        # from _project_targets are the authoritative write affordance.
        used=legacy_sources.union(*(identities(a['source']) for a in applicable))
        exclusive=set().union(*(identities(a['target']) for a in applicable if _exclusive_destination(a['target'])))
        targets=[t for t in choices if not identities(t)&(used|exclusive)]
        target_reasons={t:('remapped' if identities(t)&used else 'incompatible')
                        for t in destination_choices(data,keyboard) if t not in targets}
        for phys,info in list(eligible.items()):
            prior=owned.get(phys)
            _project_targets(info,'keyboard',phys,prior,selected,data,rows,choices,identities)
            if not info['can_set'] and not prior:
                source_reasons.setdefault(phys,'remap');del eligible[phys]
        active_rows=[]
        for phys,a in mapped.items():
            if phys in legacy_phys:continue
            item=next(k for k in keys if k.get('physical_id')==phys)
            active_rows.append({**a,'physical':phys,'source':str(item.get('input','')),'target':target_label(a['target'],data,keyboard),'native_target':a['target'],'display_source':native_base(item,active,profile) or str(item.get('input',''))})
        mouse_state=mouse_projection(root,data,rows,headers,legacy,choices,identities)
        # An existing rule is editable from every active graphical alias, with
        # precisely the same choices as its original scope (when represented).
        for local,owner,kind in ((eligible,mouse_state['eligible'],'mouse'),(mouse_state['eligible'],eligible,'keyboard')):
            for info in local.values():
                prior=info.get('owner_record')
                if prior and device(prior)==kind:
                    original=next((v for v in owner.values() if 'owner_record' not in v and v.get('owner_source')==prior['source']),None)
                    if original:
                        for field in ('can_set','global_can_set','scoped_can_set','global_targets','scoped_targets','targets'):
                            info[field]=original[field]
        # Destination explanations are derived after owner projection, never
        # inferred from a missing choice. They cannot change write eligibility.
        # Only the single destinations shown by the pickers need explanations.
        display_targets=destination_choices(data,keyboard)
        for kind,state in (('keyboard',{'eligible':eligible,'target_reasons':target_reasons}),('mouse',mouse_state)):
            for phys,info in state['eligible'].items():
                prior=_prior_record(rows,info,kind,selected)
                owner,owner_id,_=_owner_selection(kind,prior,selected,data)
                eq=identities
                # Direct identities include profile aliases, not transitive
                # shared VKs (Home and Numpad7 remain distinct).
                source_tokens=identities(info['source'])
                for mode,alternate in (('global','scoped'),('scoped','global')):
                    allowed=set(info[mode+'_targets']);other_allowed=set(info[alternate+'_targets'])
                    record=_record_for(kind,phys,info['source'],prior,owner_id if mode=='scoped' else None)
                    others=[a for a in rows if a is not prior and overlaps(record,a)]
                    reasons={}
                    for target in display_targets:
                        if target in allowed:continue
                        tokens=eq(target)
                        if tokens&source_tokens:reason='source_key'
                        else:
                            conflicts=[a for a in others if tokens&eq(a['source'])]
                            if conflicts:
                                reason='already_remapped_other_layout' if all(not effective(a,selected[device(a)]) for a in conflicts) else 'already_remapped'
                            elif any(_exclusive_destination(a['target']) and tokens&eq(a['target']) for a in others):
                                reason='destination_in_use'
                            elif target in other_allowed:reason='scope_conflict'
                            elif state.get('target_reasons',{}).get(target)=='remapped':reason='already_remapped'
                            else:reason='incompatible'
                        reasons[target]=reason
                    info[mode+'_target_reasons']=reasons
        return {'writable':True,'scope_ready':scope_ready,'rows':rows,'active_rows':active_rows,'ambiguous_physical':sorted(ambiguous),'eligible':eligible,'source_reasons':source_reasons,'targets':targets,'target_reasons':target_reasons,'target_keyboard':keyboard,'target_mouse':json.loads((Path(__file__).resolve().parents[1]/'defaults/layouts/Mice/standard-4-buttons.json').read_text(encoding='utf-8-sig')),'legacy_physical':list(legacy_phys),'main_hash':sha256(main),'source_hash':sha256(blob) if blob is not None else None,'mouse':mouse_state}
    except (OSError,ValueError,TypeError,KeyError,TransactionError):
        return empty

def write(pid,request,interpreter=None):
    if isinstance(request,dict) and 'control_id' in request:
        return write_mouse(pid,request,interpreter=interpreter)
    from core.project_analysis import render_project_preview
    if set(request) not in ({'physical_id','target','main_hash','source_hash','keyboard_id','keyboard_layout_hash'},{'physical_id','target','main_hash','source_hash','keyboard_id','keyboard_layout_hash','layout_only'}):raise TransactionError('Invalid native remap request')
    layout_only=request.get('layout_only',False)
    if type(layout_only) is not bool:raise TransactionError('Invalid remap scope')
    root=_root_for_id(pid)
    before=_source_pins(root)
    data=json.JSONDecoder().raw_decode(render_project_preview(pid).decode('utf-8').split('const DATA = ',1)[1])[0]
    state=data['native_remap_state'];family='v2' if data.get('v2_index') else 'v1'
    root,main,blob,rows=inspect(pid,family)
    if _source_pins(root)!=before or not state['writable'] or any(request[k]!=state[k] for k in ('main_hash','source_hash')):raise TransactionError('Native remap source changed; reopen Map')
    layout,layout_rel,active_hash=_active_keyboard(root,request['keyboard_id'],request['keyboard_layout_hash'])
    if request['keyboard_id']!=data.get('active_devices',{}).get('keyboard'):raise TransactionError('Active keyboard changed')
    phys=request['physical_id'];target=request['target']
    if not isinstance(phys,str) or not isinstance(target,str):raise TransactionError('Invalid native remap request')
    eligible=state['eligible'].get(phys)
    path=_path(root,ACTIVE_REL);selected=_previous_state(path.read_bytes() if path.is_file() else None)
    prior=_prior_record(rows,eligible,'keyboard',selected)
    if eligible and ('owner_record' in eligible or 'owner_source' in eligible) and not prior:raise TransactionError('Native remap changed; reopen Map')
    mode='scoped' if layout_only else 'global'
    if not eligible or (target and (not eligible[mode+'_can_set'] or target not in eligible[mode+'_targets'])) or (not target and not prior):raise TransactionError('Native remap source or target unavailable for this layout scope')
    new=[a for a in rows if a is not prior]
    if target:
        owner_id,ready=_owner_selection('keyboard',prior,selected,data)[1:]
        if layout_only and not ready:raise TransactionError('Native remap scope unavailable')
        record={**_record_for('keyboard',phys,eligible['source'],prior,owner_id if layout_only else None),'target':target}
        new.append(record)
    return _commit_remaps(pid,family,main,blob,rows,new,before,
                          _selection_pins(root,data,{layout_rel:request['keyboard_layout_hash'],ACTIVE_REL:active_hash},prior,'keyboard'),interpreter,preserve_legacy=bool(prior and device(prior)=='mouse'))


def _selection_pins(root,data,deps,prior,kind):
    path=_path(root,ACTIVE_REL);raw=path.read_bytes() if path.is_file() else None
    if (sha256(raw) if raw is not None else None)!=deps[ACTIVE_REL]:
        raise TransactionError('Active layout changed; reopen Map')
    if prior and device(prior)!=kind:
        owner=device(prior);ident=data.get('active_devices',{}).get(owner)
        if owner=='keyboard':
            digest=data.get('keymap_editor',{}).get('keyboard_layout_hash')
            _,rel,active_hash=_active_keyboard(root,ident,digest)
            deps[rel]=digest
        else:
            _,owner_deps=_active_mouse(root,ident,data.get('mouse_layout_hash'),False)
            active_hash=owner_deps.pop(ACTIVE_REL);deps.update(owner_deps)
        if active_hash!=deps[ACTIVE_REL]:raise TransactionError('Active layout changed; reopen Map')
    return deps


def _source_pins(root):
    return {p.relative_to(root).as_posix():sha256(_path(root,p.relative_to(root).as_posix()).read_bytes())
            for p in (root/'AHK').rglob('*') if p.suffix.casefold()=='.ahk' and not p.relative_to(root).as_posix().casefold().startswith('ahk/_runtime/')}


def _commit_remaps(pid,family,main,blob,rows,new,before,layout_deps,interpreter, *, preserve_legacy=False):
    # The mouse writer must not migrate old keyboard F-key shorthand just
    # because a new mouse record is added. Normal keyboard edits keep their
    # existing behavior. The mouse records always use explicit SendEvent.
    # Old compound timing alone must not be mistaken for old F-key shorthand.
    legacy=preserve_legacy and blob is not None and all(
        render(rows,family,legacy_compound_delay=old_delay)!=blob for old_delay in (False,True))
    result=render(new,family,legacy_fkeys=legacy)
    if result==blob:return {'hashes':{SOURCE:sha256(blob)},'updated':[]}
    changes={SOURCE:result};expected={SOURCE:sha256(blob) if blob is not None else None}
    if blob is None:
        nl=b'\r\n' if b'\r\n' in main else b'\n'
        changes[MAIN]=main+(b'' if main.endswith(b'\n') else nl)+INCLUDE.encode('ascii')+nl
        expected[MAIN]=sha256(main)
    deps={rel:digest for rel,digest in before.items() if rel not in changes}
    deps.update(layout_deps)
    # The shared transaction can derive legacy alias edits. Reject unexpected
    # staged changes, rather than allowing this independent writer to alter them.
    def validate(stage):
        after=_source_pins(stage)
        wanted=dict(before);wanted.update({rel:sha256(raw) for rel,raw in changes.items()})
        if after!=wanted:raise TransactionError('Native remap would modify legacy sources; conversion required')
        if family=='v1':
            from core.project_write_adapter import validate_v1_stage
            validate_v1_stage(stage,interpreter,tuple(changes))
        else:
            from core.v2_interpreter import validate_v2_staged_main
            validate_v2_staged_main(stage)
    return commit_validated(pid,changes,expected,validate,dependencies=deps)



def _active_mouse(root, requested_id, digest, layout_only):
    if not isinstance(requested_id,str) or not ID.fullmatch(requested_id) or not isinstance(digest,str) or not re.fullmatch(r'[0-9a-f]{64}',digest):
        raise TransactionError('Invalid active mouse identity or checksum')
    catalog=_catalog(root,'mouse')
    settings=_path(root,ACTIVE_REL)
    raw=settings.read_bytes() if settings.is_file() else None
    selected=_previous_state(raw)['mouse']
    layouts=[]
    for path in (root/'Hardware/Layouts/Mice').glob('*.json'):
        rel=path.relative_to(root).as_posix();blob=_path(root,rel).read_bytes()
        layout=json.loads(blob.decode('utf-8-sig'))
        layouts.append((str(layout.get('name') or layout['id']).casefold(),layout,rel,sha256(blob)))
    layouts.sort(key=lambda x:x[0])
    if not layouts or (selected and selected.casefold() not in catalog) or (layout_only and not selected):
        raise TransactionError('Active mouse must be selected for layout-specific remaps')
    active=selected or layouts[0][1]['id']
    if active.casefold()!=requested_id.casefold():raise TransactionError('Active mouse changed; reopen Map')
    matches=[(layout,rel,hash_) for _,layout,rel,hash_ in layouts if layout['id'].casefold()==active.casefold()]
    if len(matches)!=1 or matches[0][2]!=digest:raise TransactionError('Mouse layout changed; reopen Map')
    layout,rel,_=matches[0]
    return layout, {rel:digest,ACTIVE_REL:sha256(raw) if raw is not None else None}


def write_mouse(pid,request,interpreter=None):
    """Authenticated mouse transaction; caller serializes project writes."""
    from core.project_analysis import render_project_preview
    required={'control_id','target','main_hash','source_hash','mouse_id','mouse_layout_hash','layout_only'}
    if not isinstance(request,dict) or set(request)!=required or type(request['layout_only']) is not bool:
        raise TransactionError('Invalid native mouse remap request')
    control_id,target=request['control_id'],request['target']
    if not isinstance(control_id,str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}',control_id) or not isinstance(target,str) or (target and not valid_mouse_target(target)):
        raise TransactionError('Unsupported native mouse remap')
    root=_root_for_id(pid)
    layout,deps=_active_mouse(root,request['mouse_id'],request['mouse_layout_hash'],False)
    controls=layout.get('controls',[])
    matches=[c for c in controls if c.get('id')==control_id]
    if len(matches)!=1:raise TransactionError('Mouse control unavailable')
    item=matches[0];src=_remap_mouse_source(item,controls)
    if not src:
        raise TransactionError('Mouse control unavailable')
    before=_source_pins(root)
    if request['main_hash']!=before.get(MAIN) or request['source_hash']!=before.get(SOURCE):
        raise TransactionError('Native remap source changed; reopen Map')
    data=json.JSONDecoder().raw_decode(render_project_preview(pid).decode('utf-8').split('const DATA = ',1)[1])[0]
    family='v2' if data.get('v2_index') else 'v1'
    _,main,blob,rows=inspect(pid,family)
    if _source_pins(root)!=before or not data['native_remap_state']['writable'] or request['main_hash']!=sha256(main) or request['source_hash']!=(sha256(blob) if blob is not None else None):
        raise TransactionError('Native remap source changed; reopen Map')
    if request['mouse_id']!=data.get('active_devices',{}).get('mouse') or request['mouse_layout_hash']!=data.get('mouse_layout_hash'):
        raise TransactionError('Active mouse changed; reopen Map')
    state=data['native_remap_state'].get('mouse',{})
    info=state.get('eligible',{}).get(control_id)
    if target and not (info and info.get('scope_kind')=='keyboard'):
        legacy=[a for a in (data.get('keymap_editor') or {}).get('virtual_inputs',[]) if 'native_target' not in a]
        if record_tokens(target)&_mouse_reserved(data,legacy) or state.get('source_reasons',{}).get(control_id) in ('reserved','hotkey'):
            raise TransactionError('Mouse source or destination reserved by existing project inputs')
    selected=_previous_state(_path(root,ACTIVE_REL).read_bytes() if _path(root,ACTIVE_REL).is_file() else None)
    prior=_prior_record(rows,info,'mouse',selected)
    if info and ('owner_record' in info or 'owner_source' in info) and not prior:raise TransactionError('Native remap changed; reopen Map')
    mode='scoped' if request['layout_only'] else 'global'
    if not info or (target and (not info[mode+'_can_set'] or target not in info[mode+'_targets'])) or (not target and not prior):
        raise TransactionError('Native mouse remap source or target unavailable for this layout scope')
    new=[a for a in rows if a is not prior]
    if target:
        if _source_pins(root)!=before:raise TransactionError('Native remap source changed; reopen Map')
        owner_id,ready=_owner_selection('mouse',prior,selected,data)[1:]
        if request['layout_only'] and not ready:raise TransactionError('Native remap scope unavailable')
        record={**_record_for('mouse',control_id,info['source'],prior,owner_id if request['layout_only'] else None),'target':target}
        new.append(record)
    return _commit_remaps(pid,family,main,blob,rows,new,before,_selection_pins(root,data,deps,prior,'mouse'),interpreter,preserve_legacy=True)


def inject(html,pid):
    # Windows worker serializes HTML as CRLF; all asserted hooks use LF.
    source=html.decode('utf-8').replace('\r\n','\n');at=source.index('const DATA = ')+len('const DATA = ')
    data,end=json.JSONDecoder().raw_decode(source[at:]);state=projection(pid,data)
    data['native_remap_state']=state
    if state['writable']:
        editor=data['keymap_editor'];editor['virtual_inputs']=[*editor.get('virtual_inputs',[]),*state['active_rows']]
        editor['virtual_input_sources']=sorted(set(editor.get('virtual_input_sources',[]))|{x['source'] for x in state['eligible'].values()})
        if state['rows']:
            data['entries']=[e for e in data.get('entries',[]) if str(e.get('source','')).replace('\\','/').casefold()!=SOURCE.casefold()]
    source=source[:at]+json.dumps(data,ensure_ascii=False).replace('</','<\\/')+source[at+end:]
    def one(old,new):
        nonlocal source
        if source.count(old)!=1:raise RuntimeError('Native remap preview contract: '+old[:80])
        source=source.replace(old,new,1)
    one('function canReassignVirtualInput(item){', '''const nativeSingleModifiers=['LCtrl','RCtrl','LShift','RShift','LAlt','RAlt','LWin','RWin','AltGr','Ctrl','Shift','Alt','Win'];
function nativeCompoundParts(token){if(token==='Shift+AltGr')return ['Shift','AltGr'];return typeof token==='string'&&token.includes('+')&&token.split('+').every(x=>nativeSingleModifiers.includes(x))?token.split('+'):[];}
function nativeModifierParts(token){return nativeSingleModifiers.includes(token)?[token]:nativeCompoundParts(token);}
function renderPickerLegends(g,item,w,h,remapped,layoutObj){
  const native=profileKeycapNativeForItem(item,layoutObj);
  if(native&&isSingleProfileCharacter(native.base)){
    const add=(field,x,y,anchor)=>{
      if(!native[field])return;
      addCornerLegend(g,native[field],x,y,anchor);
      if(remapped)g.lastElementChild.dataset.nativeLegend=field;
    };
    // Keep the normal corners and typography. Only the lower-right
    // AltGr legend yields to a remap badge; never move it to another row.
    add('shift',8,17,'start');
    if(!isNormalLetterNative(native))add('base',8,h-8,'start');
    add('shift_altgr',w-8,17,'end');
    if(!remapped)add('altgr',w-8,h-8,'end');
    return;
  }
  const text=document.createElementNS(NS,'text');text.setAttribute('x','8');text.setAttribute('y','17');setTrimmedTextWithTooltip(g,text,String(item.label||item.input||item.target||''),Math.max(3,Math.floor(w/8)));g.append(text);
}
function fitNativeRemapBadge(badge,g,w,h){
  const ctx=document.createElement('canvas').getContext('2d');if(!ctx)return;
  const full=badge.textContent,base=g.querySelector('[data-native-legend="base"]');
  const pad=Math.min(5,w/8),right=w-pad;
  let left=pad;
  if(base){
    // The detached SVG uses the normal legend CSS (up to 12px, bold).
    // Measure conservatively in that same font family.
    ctx.font='700 12px Inter, Segoe UI, Arial, sans-serif';
    left=Number(base.getAttribute('x'))+ctx.measureText(base.textContent).width+Math.min(4,w/10);
  }
  const available=Math.max(0,right-left);
  let size=Math.min(10,h/4);
  const setFont=()=>{ctx.font='600 '+size+'px Inter, Segoe UI, Arial, sans-serif';};
  setFont();
  let display=full;
  if(ctx.measureText(full).width>available){
    const chars=Array.from(full);
    while(chars.length&&ctx.measureText(chars.join('').trimEnd()+'…').width>available)chars.pop();
    display=chars.join('').trimEnd()+'…';
    // Exception for very narrow custom keys: fit only the ellipsis,
    // never shrink the full assignment or displace the native legend.
    if(ctx.measureText(display).width>available){
      display='…';size*=available/ctx.measureText(display).width;setFont();
    }
  }
  badge.textContent=display;
  badge.style.fontSize=size+'px';badge.style.fontWeight='600';
  badge.style.fontFamily='Inter, Segoe UI, Arial, sans-serif';
  badge.setAttribute('x',String(right));badge.setAttribute('y',String(Math.max(0,h-Math.min(6,h/8))));
  badge.setAttribute('aria-label',full);
}
function nativeMouseItem(item){return Boolean(item&&DATA.mouse_layout?.controls?.includes(item));}
function nativeStateForItem(item){return nativeMouseItem(item)?DATA.native_remap_state?.mouse:DATA.native_remap_state;}
function nativeRemapItemId(item){return nativeMouseItem(item)?item.id:item?.physical_id;}
function nativeRemapForItem(item){return item&&nativeStateForItem(item)?.active_rows?.find(a=>a.physical===nativeRemapItemId(item)&&normKey(a.source)===normKey(item.input));}
function nativeRemapForKey(key){const item=currentMapTab==='mouse'?mouseLayoutItem(key)||keyboardLayoutItem(key):keyboardLayoutItem(key)||mouseLayoutItem(key);return nativeRemapForItem(item);}
function nativeRemapHotkeyTarget(key){const a=nativeRemapForKey(key);if(!a)return key;const target=a.native_target;return (target===';'||target==='`')?'`'+target:target;}
function nativeRemapIsTrigger(key){const item=currentMapTab==='mouse'?mouseLayoutItem(key)||keyboardLayoutItem(key):keyboardLayoutItem(key)||mouseLayoutItem(key);return Boolean(nativeRemapForItem(item)&&modifierDefForItem(item,key));}
function canReassignVirtualInput(item){
  if(nativeMouseItem(item))return Boolean(DATA.native_remap_state?.mouse?.eligible?.[item.id]);
  if(item&&!DATA.native_remap_state?.legacy_physical?.includes(item.physical_id))return Boolean(DATA.native_remap_state?.eligible?.[item.physical_id]);''')
    one('function virtualInputForItem(item){', '''function virtualInputForItem(item){
  if(nativeMouseItem(item))return nativeRemapForItem(item)||null;''')
    source=source.replace("/^F(?:1[3-9]|2[0-4])$/.test(softwareAlias.target)","(softwareAlias.native_target||/^F(?:1[3-9]|2[0-4])$/.test(softwareAlias.target))")
    source=source.replace("/^F(?:1[3-9]|2[0-4])$/.test(v.target)","(v.native_target||/^F(?:1[3-9]|2[0-4])$/.test(v.target))")
    one('    if(isStandardCharKey(item)||(historicalOutputInput(item)&&(previewHasStandardOutput(item)||namedOutputPreview!==null))){', '''    if(softwareAlias&&isStandardCharKey(item)){
      renderPickerLegends(g,item,w,h,true,KEYBOARD_LAYOUT);
    }else if(isStandardCharKey(item)||(historicalOutputInput(item)&&(previewHasStandardOutput(item)||namedOutputPreview!==null))){''')
    # Both selectors share native corner placement; no changes to unassigned main keys.
    start=source.index("    const text=document.createElementNS(NS,'text');",source.index('function openVisualLayerPicker(){'))
    stop=source.index('    const secondaryLabel=',start)
    source=source[:start]+"    renderPickerLegends(g,item,U*Number(item.w||1)-KEY_GAP_PX,U*Number(item.h||1)-KEY_GAP_PX,Boolean(softwareAlias),KEYBOARD_LAYOUT);\n"+source[stop:]
    # The same badge also occurs in the layer picker; fit both badges.
    pos=source.index("badge.textContent='→ '+softwareAlias.target;",source.index('function renderKeyboard('))
    end=pos+len("badge.textContent='→ '+softwareAlias.target;")
    source=source[:end]+"fitNativeRemapBadge(badge,g,w,h);"+source[end:]
    pos=source.index("badge.textContent='→ '+softwareAlias.target;",source.index('function openVisualLayerPicker('))
    end=pos+len("badge.textContent='→ '+softwareAlias.target;")
    source=source[:end]+"fitNativeRemapBadge(badge,g,w,h);"+source[end:]
    source=source.replace('detailKeycap(detailAliasRoute.source)', 'detailKeycap(detailAliasRoute.display_source||detailAliasRoute.source)')
    one("...(logical&&logical!==input?[logical]:[]),t(messages[status])", "...(logical&&logical!==input?[logical]:[]),...(softwareAlias?['→ '+softwareAlias.target]:[]),t(messages[status])")
    # Resolve new directional modifier remaps using the same native modifier
    # selection path as actual keys, not a synthetic custom layer. Existing
    # legacy aliases and ordinary keys retain their original logic.
    one("function modifierDefForItem(item,inputValue=''){", """function modifierDefForItem(item,inputValue=''){
  const nativeModifier=nativeRemapForItem(item)?.native_target;
  if(nativeModifierParts(nativeModifier).length)return {token:nativeModifier,label:nativeModifier.split('+').join(' + ')};""")
    # The combined replica selects the two existing native filters. Never
    # insert a synthetic compound token into activeModifiers or the writers.
    one('return [...new Set(layout.filter(item=>item.configurable!==false)', "return [...new Set([...layout,...(DATA.mouse_layout?.controls||[])].filter(item=>item.configurable!==false)")
    one('function modifierIsSelected(token){', """function modifierIsSelected(token){
  if(token==='Shift+AltGr')return activeModifiers.has('AltGr')&&modifierIsSelected('LShift');
  const parts=nativeCompoundParts(token);if(parts.length)return parts.every(modifierIsSelected);""")
    # Keep visual-layer filters logical, but remember the clicked physical
    # source independently of selectedKey (which is reserved for inspection).
    one("function toggleModifierKey(item,inputValue=''){", """const visualSelectionSources=new Map();
function toggleModifierKey(item,inputValue=''){""")
    one('function rerender(){', """function rerender(){
  for(const token of visualSelectionSources.keys())if(!activeModifiers.has(token))visualSelectionSources.delete(token);""")
    one('  if(!toggleFamilyModifier(def.token)){', """  if(visualLayerForInput(def.token)){
    const token=def.token,was=activeModifiers.has(token);
    // A rebuilt page may restore the logical filter without click history.
    // Prefer its restored inspected source, otherwise the direct source.
    const candidates=visualLayerItems(token);
    const inspected=selectedKey?keyboardLayoutItem(selectedKey):null;
    const prior=visualSelectionSources.get(token)||
      (candidates.includes(inspected)?inspected:candidates.find(k=>!virtualInputForItem(k))||candidates[0]);
    if(was&&prior===item){activeModifiers.delete(token);visualSelectionSources.delete(token);}
    else{activeModifiers.add(token);visualSelectionSources.set(token,item);}
  }else if(nativeCompoundParts(def.token).length){
    const parts=nativeCompoundParts(def.token),was=modifierIsSelected(def.token);
    for(const part of parts){const family=modifierFamily(part)||part;for(const token of [...activeModifiers])if(token===family||token===part||modifierFamily(token)===family)activeModifiers.delete(token);}
    if(!was)for(const part of parts)activeModifiers.add(part);
  }else if(!toggleFamilyModifier(def.token)){""")
    # Keep a remapped visual-layer source inspectable only while its layer
    # is selected. On toggle-off clear the physical selection too, just as
    # for a direct visual trigger; other active modifier filters stay intact.
    one('selectedKey=virtualInputForItem(item)?layoutItemInput(item):null;',
        'selectedKey=virtualInputForItem(item)&&!(nativeRemapForItem(item)&&visualLayerForInput(def.token)&&!modifierIsSelected(def.token))?layoutItemInput(item):null;')
    # Restore native selectors even if a compact keyboard lacks a physical
    # AltGr/Shift key but contains the compound remap.
    one("    for(const family of ['Ctrl','Shift','Alt','Win'])if(availableFamilySides(family).length)valid.add(family);", """    for(const family of ['Ctrl','Shift','Alt','Win'])if(availableFamilySides(family).length)valid.add(family);
    for(const token of [...valid])if(nativeCompoundParts(token).length){valid.delete(token);for(const part of nativeCompoundParts(token)){valid.add(part);if(modifierFamily(part))valid.add(modifierFamily(part));}}""")
    one("const visualLayerExcluded=new Set(['ctrl'", "const visualLayerExcluded=new Set(['shift+altgr','ctrl'")
    one('function visualLayerStatus(item){', 'function visualLayerBlockReason(item){')
    one("if(visualLayerExcluded.has(normalize(source))||visualLayerExcluded.has(normalize(logical)))return 'incompatible';", """const src=normalize(source);
  if(src==='lbutton')return 'primary';
  if(['wheelup','wheeldown','wheelleft','wheelright'].includes(src))return 'wheel';
  if(nativeMouseItem(item)){
    if(typeof item.id!=='string'||!/^[A-Za-z0-9_.-]{1,80}$/.test(item.id)||DATA.mouse_layout.controls.filter(c=>normKey(c.id)===normKey(item.id)).length!==1)return 'readonly';
  }else if(!item.physical_id)return 'readonly';
  if(nativeModifierParts(nativeRemapForItem(item)?.native_target).length||visualLayerExcluded.has(normalize(source))||visualLayerExcluded.has(normalize(logical)))return 'modifier';
  if(['lbutton','wheelup','wheeldown','wheelleft','wheelright'].includes(normalize(logical)))return 'incompatible';
  if(!logical||logical.length>80||/[\\x00-\\x1f\\x7f]/.test(logical)||logical!==logical.trim())return 'incompatible';""")
    one("  return 'available';\n}\nfunction visualLayerToggle", """  return '';
}
function visualLayerStatus(item){
  const reason=visualLayerBlockReason(item);
  return !reason?'available':reason==='readonly'?'readonly':reason==='inuse'?'inuse':'incompatible';
}
function visualLayerCreateReason(item){
  if(visualLayerPending)return 'pending';
  if(visualLayerUnknown||!DATA.visual_layer_state?.token)return 'not_writable';
  if(visualLayerRows().length>=256)return 'limit';
  if(!item)return 'no_selection';
  return visualLayerBlockReason(item);
}
function visualLayerCreateButton(item){
  const reason=visualLayerCreateReason(item),label='+ '+esc(t('ui.details.create_layer'));
  if(!reason)return `<button class="secondaryButton" id="detailCreateLayer" type="button">${label}</button>`;
  const hint=esc(t('ui.layer.create_disabled.'+reason));
  return `<span title="${hint}" tabindex="0" aria-label="${hint}" style="display:inline-flex;cursor:not-allowed"><button class="secondaryButton" id="detailCreateLayer" type="button" disabled style="pointer-events:none" title="${hint}">${label}</button></span>`;
}
function visualLayerToggle""")
    # The details button and its hint use the same eligibility result.
    one('html+=`<button class="secondaryButton" id="detailCreateLayer" type="button" ${item&&visualLayerWritable()&&visualLayerStatus(item)===\'available\'?\'\':\'disabled\'}>+ ${esc(t(\'ui.details.create_layer\'))}</button>`;', 'html+=visualLayerCreateButton(item);')
    # Keep the manager creation affordance in sync with the metadata row limit.
    one("add.disabled=!visualLayerWritable();add.removeAttribute('aria-disabled');", "add.disabled=!visualLayerWritable()||visualLayerRows().length>=256;add.removeAttribute('aria-disabled');add.title=add.disabled?t('ui.layer.create_disabled.'+(visualLayerPending?'pending':!visualLayerWritable()?'not_writable':'limit')):'';")
    one('if(layerManagerBusy||!visualLayerWritable())return;', 'if(layerManagerBusy||!visualLayerWritable()||(!existing&&visualLayerRows().length>=256))return;')
    # Generic family selection must keep the aliased physical key inspectable
    # and retain the restore button, including its first (generic) click.
    one('modifiers.includes(modifierDefForItem(selectedItem,selectedKey)?.token);',
        '(modifiers.includes(modifierDefForItem(selectedItem,selectedKey)?.token)||(nativeRemapForItem(selectedItem)&&modifierIsSelected(modifierDefForItem(selectedItem,selectedKey)?.token)));')
    one('modifierTokens.some(token=>normKey(token)===normKey(aliasToken))',
        'modifierTokens.some(token=>normKey(token)===normKey(aliasToken)||(nativeRemapForItem(item)&&modifierFamily(aliasToken)===token))')
    one('showAliasRoute&&normKey(token)===normKey(aliasToken)?route',
        'showAliasRoute&&(normKey(token)===normKey(aliasToken)||(nativeRemapForItem(item)&&modifierFamily(aliasToken)===token))?route')
    one("  const item=key?(keyboardLayoutItem(key)||mouseLayoutItem(key)):null;", "  const item=key?(currentMapTab==='mouse'?mouseLayoutItem(key)||keyboardLayoutItem(key):keyboardLayoutItem(key)||mouseLayoutItem(key)):null;")
    one("  let html=`<div class=\"detailHeader\"><div class=\"detailKeycaps\">${caps}</div>`;", """  const combinedRoute=nativeCompoundParts(detailAliasRoute?.native_target).length&&modifierView&&modifierIsSelected(detailAliasRoute.native_target);
  const compoundCaps=combinedRoute?[route,...modifierTokens.filter(token=>!nativeCompoundParts(detailAliasRoute.native_target).some(part=>token===part||modifierFamily(part)===token)).map(detailKeycap)].join(plus):caps;
  const scopedMouse=detailAliasRoute?.device==='mouse',scopedId=scopedMouse?detailAliasRoute?.mouse_id:detailAliasRoute?.keyboard_id;
  const scopeDetail=scopedId?`<div class="detailRemapScope">${esc(t(scopedMouse?'ui.native_remap.mouse_scope_detail':'ui.native_remap.keyboard_scope_detail'))}</div>`:'';
  let html=`<div class="detailHeader"><div class="detailKeycaps">${compoundCaps}</div>`;""")
    one("  const priorAlias=item?virtualInputForItem(item):null;", "  html+=scopeDetail;\n  const priorAlias=item?virtualInputForItem(item):null;")
    # A compound replica's route is shown only once in modifier detail.
    one('detailKeycap(detailAliasRoute.target)', "(nativeCompoundParts(detailAliasRoute.native_target).length?nativeCompoundParts(detailAliasRoute.native_target).map(detailKeycap).join(plus):detailKeycap(detailAliasRoute.target))")
    one("  const showAliasRoute=Boolean(detailAliasRoute&&(!modifierView||modifierTokens.some(token=>normKey(token)===normKey(aliasToken)||(nativeRemapForItem(item)&&modifierFamily(aliasToken)===token))));", "  const showAliasRoute=Boolean(detailAliasRoute&&(!modifierView||(nativeCompoundParts(aliasToken).length&&modifierIsSelected(aliasToken))||modifierTokens.some(token=>normKey(token)===normKey(aliasToken)||(nativeRemapForItem(item)&&modifierFamily(aliasToken)===token))));")
    # Protect the physical source from older editors. Read logical records.
    # Direct visual triggers used to discard the physical item for details.
    # Keep modifier-only selection semantics, but pass the physical item to
    # the detail renderer when exactly one visual layer is active. The same
    # existing output/remap editors can then enforce their normal gates.
    one('    renderDetail(detailModifierMatches(),bridged?selectedKey:null,modifiers);', """    const visualToken=!selectedKey&&modifiers.length===1&&visualLayerForInput(modifiers[0])?modifiers[0]:null;
    const candidates=visualToken?visualLayerItems(visualToken):[];
    const remembered=visualSelectionSources.get(visualToken);
    const direct=candidates.includes(remembered)?remembered:candidates.find(item=>!virtualInputForItem(item));
    renderDetail(detailModifierMatches(),bridged?selectedKey:direct?layoutItemInput(direct):null,modifiers);""")
    one('html+=`<button class="secondaryButton" type="button" disabled>${esc(t(\'ui.virtual_input.reassign\'))}</button>`;', """const reason=nativeStateForItem(item)?.source_reasons?.[nativeRemapItemId(item)]||'unavailable';
    const hint=t('ui.native_remap.source_disabled.'+reason);
    html+=`<span title="${esc(hint)}" tabindex="0" aria-label="${esc(hint)}" style="display:inline-flex;cursor:not-allowed"><button class="secondaryButton" type="button" disabled style="pointer-events:none" title="${esc(hint)}">${esc(t('ui.virtual_input.reassign'))}</button></span>`;""")
    one('    const matches=input?keyboardMatches(input,entries):[];', '''    const mouseAlias=nativeRemapForItem(item);
    const matches=input?(mouseAlias?entries.filter(e=>normKey(e.key)===normKey(mouseAlias.target)):keyboardMatches(input,entries)):[];''')
    one("    if(selectedKey===input)div.classList.add('selected');", '''    const mouseModifier=modifierDefForItem(item,input);
    if(mouseModifier&&!firmwareOnly){
      div.classList.remove('custom');div.classList.add('layerKey');
      if(!allLayersToggle.checked&&modifierIsSelected(mouseModifier.token))div.classList.add('layerOn');
    }else if(selectedKey===input)div.classList.add('selected');''')
    one('    div.appendChild(name);\n\n    const secondary=', '''    div.appendChild(name);
    if(mouseAlias){const badge=document.createElement('span');badge.className='mouseNativeRemapBadge';badge.textContent='→ '+mouseAlias.target;div.appendChild(badge);}

    const secondary=''')
    one('      selectedKey=(selectedKey===input)?null:input;\n      rerender();', '''      if(modifierDefForItem(item,input)){toggleModifierKey(item,input);return;}
      selectedKey=(selectedKey===input)?null:input;
      rerender();''')
    # Layer source inventory includes both active layouts. Hardware geometry stays separate.
    one('physical_id:unchanged?null:source?.physical_id,trigger', 'physical_id:unchanged?null:source?.physical_id||null,trigger,...(!unchanged&&nativeMouseItem(source)?{control_id:source.id}:{})')
    one("const item=keyboardLayoutItem(selectedKey);if(item&&visualLayerStatus(item)==='available')", "const item=currentMapTab==='mouse'?mouseLayoutItem(selectedKey):keyboardLayoutItem(selectedKey);if(item&&visualLayerStatus(item)==='available')")
    one('function visualLayerItems(trigger){return layout.filter(', "function visualLayerItems(trigger){return [...layout,...(DATA.mouse_layout?.controls||[])].filter(")
    one("function openVisualLayerPicker(){", """let visualLayerPickerDevice='keyboard';
function openVisualLayerPicker(){
  visualLayerPickerDevice='keyboard';visualLayerPickerView('keyboard');""")
    one("visualLayerUpdate();document.getElementById('visualLayerPick').focus();", "visualLayerUpdate();document.getElementById(visualLayerPickerDevice==='mouse'?'visualLayerMousePick':'visualLayerPick').focus();")
    one("get('visualLayerPick').addEventListener('click',openVisualLayerPicker);", "get('visualLayerPick').addEventListener('click',openVisualLayerPicker);get('visualLayerMousePick').addEventListener('click',()=>openVisualLayerMousePicker());")
    one("'visualLayerName','visualLayerPick','visualLayerCancel'", "'visualLayerName','visualLayerPick','visualLayerMousePick','visualLayerCancel'")
    one("  label.textContent=source?String(source.input):(visualLayerEditing?.trigger||t('ui.notice.91d70dd3f3'));route.replaceChildren();", """  const selected=source?String(source.input):(visualLayerEditing?.trigger||'');
  const mouse=source?nativeMouseItem(source):['rbutton','mbutton','xbutton1','xbutton2'].includes(normKey(selected));
  label.textContent=selected?(mouse?'':selected):t('ui.layer.choose_keyboard_button');
  document.getElementById('visualLayerMouseSourceLabel').textContent=selected?(mouse?selected:''):t('ui.layer.choose_mouse_button');route.replaceChildren();""")
    one('const aliases=DATA.native_remap_state?.active_rows||[];', 'const aliases=[...(DATA.native_remap_state?.active_rows||[]),...(DATA.native_remap_state?.mouse?.active_rows||[])];')
    one('const selectedItem=selectedKey?keyboardLayoutItem(selectedKey):null;', "const selectedItem=selectedKey?(currentMapTab==='mouse'?mouseLayoutItem(selectedKey)||keyboardLayoutItem(selectedKey):keyboardLayoutItem(selectedKey)):null;")
    one('const inspected=selectedKey?keyboardLayoutItem(selectedKey):null;', "const inspected=selectedKey?(currentMapTab==='mouse'?mouseLayoutItem(selectedKey)||keyboardLayoutItem(selectedKey):keyboardLayoutItem(selectedKey)):null;")
    one('const valid=new Set(layout.map(item=>modifierDefForItem(item,layoutItemInput(item))?.token).filter(Boolean));', "const valid=new Set([...layout,...(DATA.mouse_layout?.controls||[])].map(item=>modifierDefForItem(item,layoutItemInput(item))?.token).filter(Boolean));")
    one('function keyboardMatches(key, entries){', """function keyboardMatches(key, entries){
  const alias=nativeRemapForKey(key);if(alias)return entries.filter(e=>normKey(e.key)===normKey(alias.target));""")
    one('function entryUsesKey(e,key){', """function entryUsesKey(e,key){
  const alias=nativeRemapForKey(key);if(alias)return normKey(e.key)===normKey(alias.target)||(e.held_keys||[]).some(k=>normKey(k)===normKey(alias.target));""")
    one('function currentComboHotkeys(key){', """function currentComboHotkeys(key){
  const alias=nativeRemapForKey(key);if(alias)key=alias.target;""")
    one('function isOutputEditableKey(item,layoutObj=KEYBOARD_LAYOUT){', """function isOutputEditableKey(item,layoutObj=KEYBOARD_LAYOUT){
  if(nativeRemapForItem(item))return false;""")
    one('function currentAhkLhs(key){', """function currentAhkLhs(key){
  key=nativeRemapHotkeyTarget(key);""")
    one('concat([keyDisplayName(key)]);', 'concat([nativeRemapForKey(key)?.target||keyDisplayName(key)]);')
    one('function openAddHotkeyModal(key){', """function openAddHotkeyModal(key){
  if(key!==null&&nativeRemapIsTrigger(key))return;""")
    # The v2 wrapper calculates the suffix before calling the original modal.
    # Pass the AHK target directly, bypassing physical/profile translation.
    if data.get('v2_index'):
        one(' const suffixFor=(key,modified)=>{', """ const suffixFor=(key,modified)=>{
   if(nativeRemapIsTrigger(key))return null;
   const alias=nativeRemapForKey(key);
   if(alias){const target=alias.native_target;const candidate=target===';'?'`;':/^[a-z]$/i.test(target)?target.toUpperCase():target;return suffix.test(candidate)?candidate:null;}""")
    # The managed modal and C42 dispatcher already own the native routing.
    # Scoped modal, not an edit of the layer picker or existing legacy flow.
    # Reuse the mouse onboarding icon and the keyboard layer legend.
    mouse_icon=re.search(r'<div class="deviceEmptyIcon mouse"[^>]*>(<svg.*?</svg>)</div>',source,re.S).group(1)
    layer_legend=''.join(re.findall(r'<span><i class="dot" style="background:#(?:26324a|4a3b76);[^<]+</i> <span data-i18n="ui.modifier_(?:released|pressed)">[^<]+</span></span>',source))
    assert layer_legend.count('ui.modifier_')==2
    mouse_pane=source.index('id="mousePane"')
    legend_at=source.index('<span><i class="dot dashed">',mouse_pane)
    source=source[:legend_at]+layer_legend+source[legend_at:]
    one('<span id="visualLayerSourceLabel"></span></div>', '<span id="visualLayerSourceLabel"></span></div><div class="visualLayerInputPicker visualLayerMouseInputPicker"><button class="secondaryButton" id="visualLayerMousePick" type="button" data-i18n-title="ui.native_remap.mouse_destination" data-i18n-aria="ui.native_remap.mouse_destination">'+mouse_icon+'</button><span id="visualLayerMouseSourceLabel"></span></div>')
    one('<svg id="visualLayerPickerKeyboard" xmlns="http://www.w3.org/2000/svg" role="group" data-i18n-aria="ui.reviewed.choose_key"></svg>', '<div class="devicePickerFrame"><svg id="visualLayerPickerKeyboard" xmlns="http://www.w3.org/2000/svg" role="group" data-i18n-aria="ui.reviewed.choose_key"></svg><svg id="visualLayerPickerMouse" xmlns="http://www.w3.org/2000/svg" role="group" hidden></svg></div>')
    markup=r'''<div class="modalBackdrop" id="nativeRemapPickerModal" aria-hidden="true"><div class="modalBox modalBoxWide" role="dialog" aria-modal="true" aria-labelledby="nativeRemapPickerTitle"><div class="modalHead"><h2 id="nativeRemapPickerTitle" data-i18n="ui.native_remap.choose_destination">Select destination key</h2><button class="modalClose" id="nativeRemapPickerClose" type="button" aria-label="Chiudi" data-i18n-aria="ui.close">×</button></div><div class="newLayerLegend"><span><i></i><span data-i18n="ui.static.d7f701bdca">Disponibile</span></span><span><i class="selected"></i><span data-i18n="ui.static.1f90756000">Selezionato</span></span><span><i class="incompatible"></i><span data-i18n="ui.reviewed.incompatible">Non compatibile</span></span><span><i class="nativeRemapNeutral"></i><span data-i18n="ui.native_remap.source_key">Tasto sorgente</span></span></div><div class="newLayerKeyScroll"><svg id="nativeRemapKeyboard" xmlns="http://www.w3.org/2000/svg" role="group"></svg></div><div id="nativeRemapCompoundRow"><label class="inlineCheck" data-i18n-title="ui.native_remap.combination_hint"><input type="checkbox" id="nativeRemapMulti" data-i18n-title="ui.native_remap.combination_hint"> <span data-i18n="ui.native_remap.combination">Combinazione di tasti</span></label><div class="visualLayerRoute" id="nativeRemapPickerRoute" aria-live="polite"></div></div><div class="modalActions"><button class="secondaryButton" id="nativeRemapPickerCancel" type="button" data-i18n="ui.cancel">Annulla</button><button class="actionButton" id="nativeRemapPickerConfirm" type="button" data-i18n="ui.confirm" disabled>Conferma</button></div></div></div>'''
    markup+=r'''<div class="modalBackdrop" id="nativeRemapMousePickerModal" aria-hidden="true"><div class="modalBox" role="dialog" aria-modal="true" aria-labelledby="nativeRemapMousePickerTitle"><div class="modalHead"><h2 id="nativeRemapMousePickerTitle" data-i18n="ui.native_remap.choose_destination">Select destination key</h2><button class="modalClose" id="nativeRemapMousePickerClose" type="button" data-i18n-aria="ui.close">×</button></div><div class="newLayerLegend"><span><i></i><span data-i18n="ui.static.d7f701bdca">Available</span></span><span><i class="selected"></i><span data-i18n="ui.static.1f90756000">Selected</span></span><span><i class="incompatible"></i><span data-i18n="ui.reviewed.incompatible">Incompatible</span></span><span><i class="nativeRemapNeutral"></i><span data-i18n="ui.native_remap.source_key">Source key</span></span></div><div class="newLayerKeyScroll"><svg id="nativeRemapMouseGrid" xmlns="http://www.w3.org/2000/svg" role="group"></svg></div><div id="nativeRemapMouseRouteRow"><div class="visualLayerLabel" data-i18n="ui.reviewed.result">Result</div><div class="visualLayerRoute" id="nativeRemapMousePickerRoute" aria-live="polite"></div></div><div class="modalActions"><button class="secondaryButton" id="nativeRemapMousePickerCancel" type="button" data-i18n="ui.cancel">Cancel</button><button class="actionButton" id="nativeRemapMousePickerConfirm" type="button" data-i18n="ui.confirm" disabled>Confirm</button></div></div></div>'''
    one('<div class="modalBackdrop" id="virtualInputModal"',markup+'<div class="modalBackdrop" id="virtualInputModal"')
    controls=r'''<div id="nativeRemapControls" hidden><div class="modalField"><label id="nativeRemapPickCaption" for="nativeRemapFKeys" data-i18n="ui.native_remap.keyboard_buttons">Keyboard keys</label><div class="visualLayerInputPicker"><span id="nativeRemapFKeysTip" class="nativeRemapControlTip"><select id="nativeRemapFKeys"></select></span><span id="nativeRemapPickTip" class="nativeRemapControlTip"><button class="secondaryButton" id="nativeRemapPick" type="button" data-i18n-title="ui.reviewed.choose_keyboard" data-i18n-aria="ui.reviewed.choose_keyboard"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="2" y="5" width="20" height="14" rx="2"/><path d="M6 9h.01M10 9h.01M14 9h.01M18 9h.01M6 13h.01M10 13h.01M14 13h.01M18 13h.01M8 16h8"/></svg></button></span><span id="nativeRemapTargetLabel"></span></div></div><div id="nativeRemapMouseTargetRow" class="modalField" hidden><label for="nativeRemapMouseTarget" data-i18n="ui.native_remap.mouse_destination">Mouse button destination</label><div class="visualLayerInputPicker"><select id="nativeRemapMouseTarget"></select><button class="secondaryButton" id="nativeRemapMousePick" type="button" data-i18n-title="ui.native_remap.mouse_destination" data-i18n-aria="ui.native_remap.mouse_destination"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="5" y="2" width="14" height="20" rx="7"></rect><path d="M12 6v4"></path></svg></button><span id="nativeRemapMouseTargetLabel"></span></div></div><div class="modalField nativeRemapScope"><label class="settingsCheck" for="nativeRemapLayoutOnly" data-i18n-title="ui.native_remap.scope_restart"><input type="checkbox" id="nativeRemapLayoutOnly" data-i18n-title="ui.native_remap.scope_restart"><span data-i18n="ui.native_remap.layout_only">Limita al layout tastiera selezionato</span></label><div id="nativeRemapScopeDevice" hidden><span id="nativeRemapScopeName" data-i18n-title="ui.native_remap.scope_restart"></span><code id="nativeRemapScopeId" data-i18n-title="ui.native_remap.scope_restart"></code></div><div id="nativeRemapScopeConflict" class="nativeRemapScopeHint" hidden data-i18n="ui.native_remap.scope_conflict">Conflitto tra layout.</div><div id="nativeRemapScopeUnavailable" class="nativeRemapScopeHint" hidden data-i18n="ui.native_remap.scope_select">Seleziona esplicitamente una tastiera per usare questa opzione.</div></div><div class="visualLayerLabel" data-i18n="ui.reviewed.result">Configurazione risultante</div><div class="visualLayerRoute" id="nativeRemapRoute" aria-live="polite"></div></div>'''
    one('<select id="virtualInputTarget"></select></div>','<select id="virtualInputTarget"></select></div>'+controls)
    css='\n'.join(line.replace('#visualLayerCreateModal','#virtualInputModal #nativeRemapControls').replace('#visualLayerSourceLabel','#nativeRemapTargetLabel').replace('#visualLayerPickerModal','#nativeRemapPickerModal') for line in source.splitlines() if line.startswith(('#visualLayerCreateModal .visualLayer','#visualLayerCreateModal #visualLayerSourceLabel','#visualLayerPickerModal .newLayer')) )
    css+='\n'+'\n'.join(line.replace('#visualLayerCreateModal','#nativeRemapPickerModal') for line in source.splitlines() if line.startswith(('#visualLayerCreateModal .visualLayerRoute','#visualLayerCreateModal .visualLayerChip','#visualLayerCreateModal .visualLayerLabel')))
    css+='\n'+'\n'.join(line.replace('#nativeRemapPickerModal','#nativeRemapMousePickerModal').replace('#nativeRemapTargetLabel','#nativeRemapMouseTargetLabel') for line in css.splitlines() if '#nativeRemapPickerModal' in line or '#nativeRemapTargetLabel' in line)
    source=source.replace('</style>',css+'\n'+'''#nativeRemapKeyboard{display:block;width:100%;min-width:800px;height:auto}#nativeRemapPickerModal .modalActions{margin-top:14px}#nativeRemapPickerModal .newLayerLegend i.nativeRemapNeutral{background:#1c2935;border-color:#425467}#nativeRemapPickerModal .newLayerKey.neutral .shape{fill:#1c2935;stroke:#425467;stroke-width:1.1;stroke-dasharray:none} #nativeRemapPickerModal .modalBox{width:min(1010px,100%);max-height:94vh;overflow:auto}body:has(#nativeRemapPickerModal.on){overflow:hidden}#nativeRemapPickerModal .newLayerKeyScroll{overscroll-behavior:contain}#nativeRemapCompoundRow{border-top:1px solid var(--line);margin-top:12px;padding-top:12px}#nativeRemapCompoundRow[hidden]{display:none}#detail .detailRemapRoute{flex-wrap:wrap;max-width:100%}#detail .detailRemapScope{flex:1 0 100%;min-width:0;font-size:12px;color:var(--muted);overflow-wrap:anywhere;line-height:1.4}#detail .detailHeader:has(>.detailRemapScope){align-items:center}#nativeRemapMouseTarget,#nativeRemapFKeys{width:230px;max-width:100%}#nativeRemapControls .nativeRemapControlTip{display:inline-flex;align-self:flex-start;max-width:100%;min-width:0}#nativeRemapControls .nativeRemapControlTip.is-disabled{cursor:not-allowed}#nativeRemapControls .nativeRemapControlTip.is-disabled> :disabled{pointer-events:none}#nativeRemapFKeys:disabled,#nativeRemapMouseTarget:disabled{opacity:.45;cursor:not-allowed}#nativeRemapControls .nativeRemapScope{margin:6px 0 24px}#nativeRemapControls #nativeRemapScopeDevice{padding-left:24px;display:grid;gap:3px;font-size:12px;color:#cbd8e6}#nativeRemapScopeDevice[hidden],#nativeRemapScopeUnavailable[hidden],#nativeRemapScopeConflict[hidden]{display:none!important}#nativeRemapScopeName{min-width:0;overflow-wrap:anywhere}#nativeRemapScopeId{font-family:var(--code-font,monospace);font-size:11px;color:#91a3b7;overflow-wrap:anywhere}.nativeRemapScopeHint{font-size:11px;color:#91a3b7;line-height:1.4}#nativeRemapScopeConflict{color:var(--warn)}#nativeRemapControls[hidden],#virtualInputTarget[hidden],#nativeRemapMouseTargetRow[hidden]{display:none!important}#nativeRemapMouseGrid{display:block;width:100%;height:auto;max-width:440px;margin:auto}.devicePickerFrame{position:relative;min-width:800px;width:100%}.devicePickerFrame>svg.fittedMouse{position:absolute;inset:0;max-width:100%;max-height:100%;margin:auto;display:block}#nativeRemapMousePickerModal .modalBox{width:min(500px,100%);max-height:94vh;overflow:auto}#nativeRemapMousePickerModal .newLayerKeyScroll{overscroll-behavior:contain}#nativeRemapMousePickerModal .modalActions{margin-top:14px}#nativeRemapMouseRouteRow{border-top:1px solid var(--line);margin-top:12px;padding-top:12px}#nativeRemapMousePickerModal .newLayerLegend i.nativeRemapNeutral{background:#1c2935;border-color:#425467}#nativeRemapMousePickerModal .newLayerKey.neutral .shape{fill:#1c2935;stroke:#425467;stroke-width:1.1;stroke-dasharray:none}#visualLayerPickerMouse[hidden],#visualLayerPickerKeyboard[hidden]{display:none!important}#visualLayerMouseSourceLabel{font-size:13px;color:var(--text);overflow-wrap:anywhere;user-select:none}#visualLayerCreateModal .visualLayerMouseInputPicker{margin-top:8px}.mouseKey.layerKey{background:#26324a;border:2px solid #8a9cff;color:#dfe4ff}.mouseKey.layerKey.layerOn{background:#4a3b76;border:2.5px solid #c4a7ff;color:#fff}.mouseKey.layerKey .mouseNativeRemapBadge{color:var(--muted)}.mouseKey.layerKey.layerOn .mouseNativeRemapBadge{color:#c9c2df}body:has(#nativeRemapMousePickerModal.on){overflow:hidden}.mouseNativeRemapBadge{position:absolute;bottom:5px;right:6px;max-width:calc(100% - 12px);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:10px;pointer-events:none;color:#b9d8ef}</style>''',1)
    js=r'''<script>
let nativeRemapPending=null,nativeRemapTimer=null;

function nativeRemapItem(item){return nativeMouseItem(item)||Boolean(item&&!DATA.native_remap_state?.legacy_physical?.includes(item.physical_id));}
function nativeRemapControls(on){
  const select=document.getElementById('virtualInputTarget');select.hidden=on;
  const label=select.parentElement.querySelector('label');if(label)label.hidden=on;
  document.getElementById('nativeRemapControls').hidden=!on;
  const notice=document.querySelector('#virtualInputModal .virtualInputNotice span[data-i18n]');
  if(notice){notice.dataset.i18n=on?'ui.native_remap.warning':'ui.virtual_input.full_warning';notice.textContent=t(notice.dataset.i18n);}
  const title=document.getElementById('virtualInputTitle');title.dataset.i18n=on?'ui.native_remap.title':'ui.virtual_ahk_input';title.textContent=t(title.dataset.i18n);
}
function nativeRemapLabel(target){
  if(typeof target!=='string')return '';
  if(nativeCompoundParts(target).length)return target.split('+').join(' + ');
  const k=DATA.native_remap_state?.target_keyboard?.keys?.find(k=>k.target===target||k.scan_identity===target);
  const extra={'sc073':'IntlRo','sc07D':'IntlYen','sc056':'IntlBackslash'};
  return target.toLowerCase().startsWith('sc')?(k?.label||DATA.input_profile?.keys?.[extra[target]]?.base||target):target;
}
function nativeRemapLayer(target){
  const logical=nativeRemapLabel(target),visual=visualLayerForInput(logical);
  if(visual)return visual.name;
  const b=(DATA.keymap_editor?.custom_bindings||[]).find(b=>normKey(b.trigger)===normKey(logical));
  return b?((DATA.keymap_editor?.named_layers||[]).find(n=>n.map===b.map)?.name||layerOptionLabel(b.map)):'';
}
function nativeRemapInfo(){
  const info=nativeStateForItem(virtualInputItem)?.eligible?.[nativeRemapItemId(virtualInputItem)];if(!info)return null;
  const mode=document.getElementById('nativeRemapLayoutOnly').checked?'scoped':'global';
  return {...info,can_set:info[mode+'_can_set'],targets:info[mode+'_targets']||[],target_reasons:info[mode+'_target_reasons']||{}};
}
function nativeRemapScopeRefresh(){
  const info=nativeRemapInfo(),state=nativeStateForItem(virtualInputItem),flag=document.getElementById('nativeRemapLayoutOnly');
  document.getElementById('nativeRemapScopeDevice').hidden=!flag.checked;
  const scopeConflict=!flag.checked&&Boolean(state?.eligible?.[nativeRemapItemId(virtualInputItem)]?.can_set)&&!info?.can_set;
  document.getElementById('nativeRemapScopeConflict').hidden=!scopeConflict;
  const select=document.getElementById('virtualInputTarget');
  for(const opt of select.options)if(opt.value)opt.disabled=!info?.targets.includes(opt.value);
  const fkeys=document.getElementById('nativeRemapFKeys');
  fkeys.replaceChildren(new Option(t('ui.reviewed.choose_key'),''));
  for(let i=13;i<=24;i++){const key='F'+i,name=nativeRemapLayer(key),disabled=!info?.targets.includes(key),reason=disabled?nativeRemapReason(key,info):'',opt=new Option([key,name?t('ui.layer')+' '+name:'',reason].filter(Boolean).join(' · '),key);opt.disabled=disabled;if(reason)opt.title=reason;fkeys.add(opt);}
  const mouseSelect=document.getElementById('nativeRemapMouseTarget');
  mouseSelect.replaceChildren(new Option(t('ui.reviewed.choose_key'),''));
  for(const target of ['LButton','RButton','MButton','XButton1','XButton2']){const disabled=!info?.targets.includes(target),reason=disabled?nativeRemapReason(target,info):'',opt=new Option([target,reason].filter(Boolean).join(' · '),target);opt.disabled=disabled;if(reason)opt.title=reason;mouseSelect.add(opt);}
  mouseSelect.disabled=!info?.can_set;document.getElementById('nativeRemapMousePick').disabled=!info?.can_set;
  const blocked=!info?.can_set;
  for(const [control,wrapper] of [[fkeys,document.getElementById('nativeRemapFKeysTip')],[document.getElementById('nativeRemapPick'),document.getElementById('nativeRemapPickTip')]]){
    control.disabled=blocked;wrapper.classList.toggle('is-disabled',blocked);
    if(blocked){
      const key=scopeConflict?(nativeMouseItem(virtualInputItem)?'ui.native_remap.mouse_scope_blocked':'ui.native_remap.scope_blocked'):'ui.reviewed.incompatible';
      wrapper.dataset.i18nTitle=key;wrapper.title=t(key);wrapper.dataset.i18nAria=key;wrapper.setAttribute('aria-label',t(key));wrapper.tabIndex=0;
    }else{
      delete wrapper.dataset.i18nTitle;delete wrapper.dataset.i18nAria;wrapper.removeAttribute('title');wrapper.removeAttribute('aria-label');wrapper.removeAttribute('tabindex');
    }
  }
  document.getElementById('virtualInputAcknowledged').disabled=!info?.can_set;
  nativeRemapUpdate();
}
function nativeRemapUpdate(){
  const target=document.getElementById('virtualInputTarget').value,label=nativeRemapLabel(target),name=nativeRemapLayer(target);
  const mouseTarget=['LButton','RButton','MButton','XButton1','XButton2'].includes(target);
  document.getElementById('nativeRemapTargetLabel').textContent=target&&!mouseTarget?[label,name?t('ui.layer')+' '+name:''].filter(Boolean).join(' · '):'';
  document.getElementById('nativeRemapMouseTargetLabel').textContent=mouseTarget?label:'';
  const info=nativeRemapInfo();
  document.getElementById('virtualInputSave').disabled=virtualInputBusy||!info?.can_set||!info.targets.includes(target)||!document.getElementById('virtualInputAcknowledged').checked;
  const route=document.getElementById('nativeRemapRoute');route.replaceChildren();
  document.getElementById('nativeRemapFKeys').value=/^F(?:1[3-9]|2[0-4])$/.test(target)?target:'';
  document.getElementById('nativeRemapMouseTarget').value=['LButton','RButton','MButton','XButton1','XButton2'].includes(target)?target:'';
  const append=(value,cls)=>{const el=document.createElement('span');el.className=cls;el.textContent=value;route.append(el);};
  append(profileNativeForItem(virtualInputItem)?.base||virtualInputItem?.label||virtualInputItem?.input||'','visualLayerChip');append('→','muted');const parts=nativeCompoundParts(target);(parts.length?parts:[target]).forEach((part,i)=>{if(i)append('+','muted');append(nativeRemapLabel(part)||'—','visualLayerChip');});if(name){append('→','muted');append(name,'visualLayerChip layer');}
}
function nativeRemapPickerClose(){
  visualLayerToggle('nativeRemapPickerModal',false);visualLayerToggle('virtualInputModal',true);document.getElementById('nativeRemapPick').focus();
}
// Mouse selectors share the same SVG shapes, status classes and legend as keyboard pickers.
function renderMousePicker(svg,controls,statusFor,selectedFor,choose,labelFor,reasonFor=null){
  svg.replaceChildren();
  const minX=controls.length?Math.min(...controls.map(k=>Number(k.x)||0)):0,minY=controls.length?Math.min(...controls.map(k=>Number(k.y)||0)):0;
  const width=controls.length?Math.max(...controls.map(k=>Number(k.x)+Number(k.w)))-minX:100,height=controls.length?Math.max(...controls.map(k=>Number(k.y)+Number(k.h)))-minY:40;
  svg.setAttribute('viewBox',`-4 -4 ${width+8} ${height+8}`);
  // Active devices keep their map pixel sizes. Fit only when the drawing overflows.
  // The separate remap destination picker still uses its standard mouse template.
  const frame=svg.parentElement;
  if(frame.classList.contains('devicePickerFrame')){
    const [, , w, h]=KEYBOARD_LAYOUT.geometry.view_box;
    frame.style.aspectRatio=w+' / '+h;
    svg.classList.add('fittedMouse');
    svg.style.width=(width+8)+'px';
    svg.style.height=(height+8)+'px';
    svg.setAttribute('preserveAspectRatio','xMidYMid meet');
  }
  for(const item of controls){
    const target=String(item.input||''),status=statusFor(item),ok=status==='available',selected=selectedFor(item),w=Number(item.w),h=Number(item.h);
    const g=document.createElementNS(NS,'g');g.dataset.target=target;g.dataset.controlId=item.id;g.dataset.status=status;
    g.setAttribute('class','newLayerKey '+(status==='neutral'?'neutral':ok?'selectable':'blocked '+status)+(selected?' selected':''));
    g.setAttribute('transform',`translate(${Number(item.x)-minX},${Number(item.y)-minY})`);
    const rect=document.createElementNS(NS,'rect');rect.setAttribute('class','shape');rect.setAttribute('width',w);rect.setAttribute('height',h);rect.setAttribute('rx','9');g.append(rect);
    const text=document.createElementNS(NS,'text');text.setAttribute('x',w/2);text.setAttribute('y',h/2);text.setAttribute('text-anchor','middle');text.setAttribute('dominant-baseline','middle');text.textContent=labelFor(item);g.append(text);
    const messages={available:'ui.static.d7f701bdca',neutral:'ui.native_remap.source_key',incompatible:'ui.reviewed.incompatible',inuse:'ui.reviewed.occupied',readonly:'ui.not_configurable'};
    const title=document.createElementNS(NS,'title');title.textContent=[labelFor(item),status==='incompatible'&&reasonFor?reasonFor(item):t(messages[status])].join(' · ');g.append(title);g.setAttribute('role','button');g.setAttribute('aria-label',title.textContent);g.setAttribute('aria-disabled',String(!ok));g.setAttribute('aria-pressed',String(selected));
    if(ok){g.setAttribute('tabindex','0');g.onclick=()=>choose(item);g.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();choose(item);}};}
    svg.append(g);
  }
}
function visualLayerPickerView(device){
  const mouse=device==='mouse';
  document.getElementById('visualLayerPickerKeyboard').toggleAttribute('hidden',mouse);
  document.getElementById('visualLayerPickerMouse').toggleAttribute('hidden',!mouse);
}
function openVisualLayerMousePicker(){
  if(visualLayerPending)return;
  visualLayerPickerDevice='mouse';visualLayerPickerView('mouse');
  const svg=document.getElementById('visualLayerPickerMouse');
  renderMousePicker(svg,DATA.mouse_layout?.controls||[],visualLayerStatus,item=>visualLayerSelected===item,item=>{
    if(visualLayerStatus(item)!=='available')return;visualLayerSelected=item;closeVisualLayerPicker();
  },item=>[item.label||item.input,ahkInputForItem(item)!==item.input?'→ '+ahkInputForItem(item):''].filter(Boolean).join(' '));
  visualLayerToggle('visualLayerCreateModal',false);visualLayerToggle('visualLayerPickerModal',true);document.getElementById('visualLayerPickerClose').focus();
}
let nativeMouseDraft='';
function nativeRemapMousePickerClose(){
  visualLayerToggle('nativeRemapMousePickerModal',false);visualLayerToggle('virtualInputModal',true);document.getElementById('nativeRemapMousePick').focus();
}
function nativeRemapMousePickerOpen(){
  const info=nativeRemapInfo();if(!info?.can_set||virtualInputBusy)return;
  const selected=document.getElementById('virtualInputTarget').value;
  nativeMouseDraft=['RButton','MButton','XButton1','XButton2'].includes(selected)&&info.targets.includes(selected)?selected:'';
  const render=()=>{
    const grid=document.getElementById('nativeRemapMouseGrid'),controls=DATA.native_remap_state.target_mouse.controls;
    renderMousePicker(grid,controls,item=>info.target_reasons?.[item.input]==='source_key'?'neutral':info.targets.includes(item.input)?'available':'incompatible',item=>nativeMouseDraft===item.input,item=>{
      if(!info.targets.includes(item.input))return;nativeMouseDraft=item.input;render();[...grid.querySelectorAll('g[data-target]')].find(el=>el.dataset.target===item.input)?.focus();
    },item=>item.input.startsWith('XButton')?item.input:item.label||item.input,item=>nativeRemapReason(item.input,info));
    const route=document.getElementById('nativeRemapMousePickerRoute');route.replaceChildren();
    const append=(value,cls)=>{const el=document.createElement('span');el.className=cls;el.textContent=value;route.append(el);};
    append(profileNativeForItem(virtualInputItem)?.base||virtualInputItem?.label||virtualInputItem?.input||'','visualLayerChip');append('→','muted');append(nativeMouseDraft||'—',nativeMouseDraft?'visualLayerChip':'muted');
    const name=nativeRemapLayer(nativeMouseDraft);if(name){append('→','muted');append(name,'visualLayerChip layer');}
    document.getElementById('nativeRemapMousePickerConfirm').disabled=!nativeMouseDraft||!info.targets.includes(nativeMouseDraft);
  };
  document.getElementById('nativeRemapMousePickerConfirm').onclick=()=>{
    if(!info.targets.includes(nativeMouseDraft))return;
    document.getElementById('virtualInputTarget').value=nativeMouseDraft;nativeRemapUpdate();nativeRemapMousePickerClose();
  };
  render();visualLayerToggle('virtualInputModal',false);visualLayerToggle('nativeRemapMousePickerModal',true);document.getElementById('nativeRemapMousePickerClose').focus();
}
let nativePickerDraft=[],nativePickerMulti=false;
function nativePickerTarget(parts){return parts.join('+');}
function nativeRemapPickerOpen(){
  const state=DATA.native_remap_state,info=nativeRemapInfo();if(!info?.can_set||virtualInputBusy)return;
  const selected=document.getElementById('virtualInputTarget').value;
  nativePickerDraft=['LButton','RButton','MButton','XButton1','XButton2'].includes(selected)?[]:selected==='Shift+AltGr'?['Shift','AltGr']:nativeCompoundParts(selected).length?selected.split('+'):selected?[selected]:[];
  nativePickerMulti=nativePickerDraft.length>1;
  const flag=document.getElementById('nativeRemapMulti');flag.checked=nativePickerMulti;
  flag.onchange=()=>{nativePickerMulti=flag.checked;nativePickerDraft=[];nativeRemapPickerRender();};
  document.getElementById('nativeRemapPickerConfirm').onclick=()=>{
    const target=nativePickerTarget(nativePickerDraft);if(!info.targets.includes(target)||(nativePickerMulti&&nativePickerDraft.length<2))return;
    document.getElementById('virtualInputTarget').value=target;nativeRemapUpdate();nativeRemapPickerClose();
  };
  nativeRemapPickerRender();visualLayerToggle('virtualInputModal',false);visualLayerToggle('nativeRemapPickerModal',true);document.getElementById('nativeRemapPickerClose').focus();
}
function nativeRemapReason(target,info){
  const reason=info?.target_reasons?.[target];
  return t(reason&&reason!=='incompatible'?'ui.native_remap.'+reason:'ui.reviewed.incompatible');
}
function nativeRemapPickerRender(){
  const state=DATA.native_remap_state,info=nativeRemapInfo(),kb=state.target_keyboard,geo=kb.geometry,u=geo.unit_px,gap=geo.key_gap_px;
  const svg=document.getElementById('nativeRemapKeyboard');svg.replaceChildren();svg.setAttribute('viewBox',geo.view_box.join(' '));
  const allowed=target=>info.targets.includes(target);
  // Same family cycle as the main keyboard, retaining the order slot when
  // switching a generic modifier to the clicked side.
  const familyOf=target=>modifierFamily(target)||target;
  const isSelected=target=>nativePickerDraft.includes(target)||nativePickerDraft.includes(modifierFamily(target));
  const nextDraft=target=>{
    if(!allowed(target)||nativePickerMulti&&!nativeSingleModifiers.includes(target))return null;
    const family=modifierFamily(target);
    const i=nativePickerDraft.findIndex(part=>familyOf(part)===familyOf(target));
    const next=nativePickerMulti?[...nativePickerDraft]:[];
    let token=target;
    if(family&&i<0&&allowed(family))token=family;
    else if(i>=0){
      const old=nativePickerDraft[i];
      if(family&&old===family)token=target;
      else token=null;
    }
    if(nativePickerMulti){if(i>=0){if(token)next[i]=token;else next.splice(i,1);}else if(token)next.push(token);}
    else if(token)next.push(token);
    return !next.length||allowed(nativePickerTarget(next))?next:null;
  };
  const selectable=target=>nextDraft(target)!==null;
  const choose=target=>{const next=nextDraft(target);if(next===null)return;nativePickerDraft=next;nativeRemapPickerRender();svg.querySelectorAll('g[data-target]').forEach(g=>{if(g.dataset.target===target)g.focus();});};
  for(const item of kb.keys){
    const target=item.target,neutral=info.target_reasons?.[target]==='source_key',ok=!neutral&&selectable(target),w=u*Number(item.w||1)-gap,h=u*Number(item.h||1)-gap;
    const g=document.createElementNS(NS,'g');g.dataset.target=target;g.setAttribute('class','newLayerKey '+(neutral?'neutral':ok?'selectable':'blocked incompatible')+(isSelected(target)?' selected':''));
    g.setAttribute('transform',`translate(${geo.start_x_px+Number(item.x||0)*u},${geo.start_y_px+Number(item.y||0)*u})`);
    const shape=document.createElementNS(NS,layoutProp(item,'iso_enter','isoEnter')?'path':'rect');if(shape.tagName.toLowerCase()==='path')shape.setAttribute('d',isoEnterPathD(item,u,gap));else{shape.setAttribute('rx','6');shape.setAttribute('width',w);shape.setAttribute('height',h);}shape.setAttribute('class','shape');g.append(shape);
    renderPickerLegends(g,item,w,h,false,kb);
    const name=nativeRemapLayer(target),title=document.createElementNS(NS,'title');title.textContent=[target||item.input||item.label,name? t('ui.layer')+' '+name:'',neutral?t('ui.native_remap.source_key'):ok?t('ui.static.d7f701bdca'):nativeRemapReason(target,info)].filter(Boolean).join(' · ');g.append(title);g.setAttribute('role','button');g.setAttribute('aria-label',title.textContent);g.setAttribute('aria-disabled',String(!ok));g.setAttribute('aria-pressed',String(isSelected(target)));if(ok){g.setAttribute('tabindex','0');g.onclick=()=>choose(target);g.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();choose(target);}};}svg.append(g);
  }
  const target=nativePickerTarget(nativePickerDraft),route=document.getElementById('nativeRemapPickerRoute');route.replaceChildren();
  const append=(value,cls)=>{const el=document.createElement('span');el.className=cls;el.textContent=value;route.append(el);};
  append(profileNativeForItem(virtualInputItem)?.base||virtualInputItem?.label||virtualInputItem?.input||'','visualLayerChip');append('→','muted');
  if(!nativePickerDraft.length)append('—','muted');
  nativePickerDraft.forEach((part,i)=>{if(i)append('+','muted');append(nativeRemapLabel(part),'visualLayerChip');});
  const name=nativeRemapLayer(target);if(name){append('→','muted');append(name,'visualLayerChip layer');}
  document.getElementById('nativeRemapPickerConfirm').disabled=!allowed(target)||(nativePickerMulti&&nativePickerDraft.length<2);
}
function nativeRemapOpen(item,previous){
  const mouse=nativeMouseItem(item),state=nativeStateForItem(item),info=state?.eligible?.[nativeRemapItemId(item)],select=document.getElementById('virtualInputTarget');
  select.replaceChildren();select.add(new Option(t('ui.reviewed.choose_key'),''));
  for(const target of new Set([...state.targets,...(info?.targets||[])])){select.add(new Option(target,target));}
  const old=previous?.native_target||previous?.target||'';
  if(old&&!state.targets.includes(old))select.add(new Option(old,old));
  select.value=old;select.disabled=!info?.can_set;
  const flag=document.getElementById('nativeRemapLayoutOnly'),scopeMouse=(info?.scope_kind||(mouse?'mouse':'keyboard'))==='mouse',scopeReady=info?.scope_ready??state.scope_ready;
  flag.checked=Boolean(previous?.mouse_id||previous?.keyboard_id);if(mouse&&!previous&&info?.scoped_can_set&&!info?.global_can_set)flag.checked=true;flag.disabled=!scopeReady||!info?.can_set;
  document.getElementById('nativeRemapScopeUnavailable').hidden=!!scopeReady;
  const id=info?.scope_id||DATA.active_devices[scopeMouse?'mouse':'keyboard'];
  const device=DATA.device_catalog?.[scopeMouse?'mice':'keyboards']?.find(k=>k.id===id);
  document.getElementById('nativeRemapMouseTargetRow').hidden=false;
  const scopeLabel=document.querySelector('label[for="nativeRemapLayoutOnly"]'),scopeText=scopeLabel.querySelector('span');
  scopeText.dataset.i18n=scopeMouse?'ui.native_remap.mouse_layout_only':'ui.native_remap.layout_only';scopeText.textContent=t(scopeText.dataset.i18n);
  for(const el of [scopeLabel,flag,document.getElementById('nativeRemapScopeName'),document.getElementById('nativeRemapScopeId')]){el.dataset.i18nTitle=scopeMouse?'ui.native_remap.mouse_scope_restart':'ui.native_remap.scope_restart';el.title=t(el.dataset.i18nTitle);}
  const unavailable=document.getElementById('nativeRemapScopeUnavailable');unavailable.dataset.i18n=scopeMouse?'ui.native_remap.mouse_scope_select':'ui.native_remap.scope_select';unavailable.textContent=t(unavailable.dataset.i18n);
  if(mouse)document.getElementById('virtualInputSubtitle').textContent=t('ui.virtual_input.subtitle',{label:item.label||item.input,physical:item.id,source:item.input});
  document.getElementById('nativeRemapScopeName').textContent=device?.name||id;
  document.getElementById('nativeRemapScopeId').textContent=id;
  nativeRemapControls(true);nativeRemapScopeRefresh();
  document.getElementById('virtualInputRemove').hidden=!previous;
  document.getElementById('virtualInputRemove').disabled=false;
  setBackendMessage('virtualInputStatus','');
}
function nativeRemapRequest(remove){
  if(nativeRemapPending||virtualInputBusy)return;
  const state=DATA.native_remap_state,item=virtualInputItem,info=nativeRemapInfo(),target=remove?'':document.getElementById('virtualInputTarget').value;
  if(!info||(!remove&&(!info.can_set||!info.targets.includes(target))))return;
  if(!remove&&!document.getElementById('virtualInputAcknowledged').checked){setBackendMessage('virtualInputStatus',t('ui.layer.c42_ack'),'error');return;}
  const commit=()=>{
    const request_id=createActionRequestId();nativeRemapPending=request_id;virtualInputBusy=true;
    for(const id of ['virtualInputSave','virtualInputRemove','virtualInputTarget','virtualInputAcknowledged','virtualInputClose','virtualInputCancel','nativeRemapPick','nativeRemapFKeys','nativeRemapLayoutOnly','nativeRemapMouseTarget','nativeRemapMousePick'])document.getElementById(id).disabled=true;
    setBackendMessage('virtualInputStatus',t('ui.layer.c42_saving'));
    const identity=nativeMouseItem(item)?{control_id:item.id,mouse_id:DATA.active_devices.mouse,mouse_layout_hash:DATA.mouse_layout_hash}:{physical_id:item.physical_id,keyboard_id:DATA.active_devices.keyboard,keyboard_layout_hash:DATA.keymap_editor.keyboard_layout_hash};
    parent.postMessage({app:'AutoHotkeyMap',action:'native-remap-write',params:{request_id,...identity,target,main_hash:state.main_hash,source_hash:state.source_hash,layout_only:document.getElementById('nativeRemapLayoutOnly').checked}},'*');
    nativeRemapTimer=setTimeout(()=>{nativeRemapPending=null;virtualInputBusy=false;for(const id of ['virtualInputClose','virtualInputCancel'])document.getElementById(id).disabled=false;setBackendMessage('virtualInputStatus',t('ui.layer.c42_timeout'),'error');},90000);
  };
  // Saving and restoring use the same guarded direct request.
  commit();
}
document.getElementById('nativeRemapLayoutOnly').addEventListener('change',nativeRemapScopeRefresh);
document.getElementById('virtualInputAcknowledged').addEventListener('change',()=>{if(nativeRemapItem(virtualInputItem)&&!virtualInputBusy)nativeRemapUpdate();});
document.getElementById('nativeRemapFKeys').addEventListener('change',e=>{document.getElementById('virtualInputTarget').value=e.target.value;nativeRemapUpdate();});
document.getElementById('nativeRemapMouseTarget').addEventListener('change',e=>{document.getElementById('virtualInputTarget').value=e.target.value;nativeRemapUpdate();});
document.getElementById('nativeRemapPick').addEventListener('click',nativeRemapPickerOpen);
document.getElementById('nativeRemapMousePick').addEventListener('click',nativeRemapMousePickerOpen);
for(const id of ['nativeRemapMousePickerClose','nativeRemapMousePickerCancel'])document.getElementById(id).addEventListener('click',nativeRemapMousePickerClose);
document.getElementById('nativeRemapMousePickerModal').addEventListener('click',e=>{if(e.target.id==='nativeRemapMousePickerModal')nativeRemapMousePickerClose();});
document.getElementById('nativeRemapMousePickerModal').addEventListener('keydown',e=>{
  if(e.key!=='Tab')return;
  const nodes=[...e.currentTarget.querySelectorAll('button:not(:disabled),[tabindex="0"]')].filter(n=>n.getClientRects().length);
  if(!nodes.length)return;
  const first=nodes[0],last=nodes[nodes.length-1];
  if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus();}
  else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus();}
});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&document.getElementById('nativeRemapMousePickerModal').classList.contains('on')){e.preventDefault();e.stopImmediatePropagation();nativeRemapMousePickerClose();}},true);
for(const id of ['nativeRemapPickerClose','nativeRemapPickerCancel'])document.getElementById(id).addEventListener('click',nativeRemapPickerClose);
document.getElementById('nativeRemapPickerModal').addEventListener('click',e=>{if(e.target.id==='nativeRemapPickerModal')nativeRemapPickerClose();});
document.addEventListener('keydown',e=>{
  if(e.key!=='Escape')return;
  if(document.getElementById('nativeRemapPickerModal').classList.contains('on')){
    e.preventDefault();e.stopImmediatePropagation();nativeRemapPickerClose();
  }else if(document.getElementById('virtualInputModal').classList.contains('on')){
    e.preventDefault();e.stopImmediatePropagation();closeVirtualInputModal();
  }
},true);
window.addEventListener('message',e=>{if(e.source!==parent||e.data?.app!=='AutoHotkeyMap'||e.data.action!=='native-remap-result'||e.data.request_id!==nativeRemapPending)return;
  clearTimeout(nativeRemapTimer);nativeRemapPending=null;virtualInputBusy=false;
  if(e.data.ok){setBackendMessage('virtualInputStatus',t('ui.layer.c42_saved'),'success');window.location.reload();return;}
  for(const id of ['virtualInputClose','virtualInputCancel'])document.getElementById(id).disabled=false;
  setBackendMessage('virtualInputStatus',e.data.message||t('ui.layer.c42_failed'),'error');
});
</script>'''
    # Apply presentation after the native eligibility/tooltip projection.
    remap_icon = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 8h16l-4-4M20 16H4l4 4"/></svg>'
    layer_icon = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m12 3 9 5-9 5-9-5 9-5ZM3 12l9 5 9-5M3 16l9 5 9-5"/></svg>'
    remap_label = "${alias?esc(t('ui.virtual_input.edit_reassignment')):esc(t('ui.virtual_input.reassign'))}"
    output_label = "${t('ui.details.edit_output')}"
    one('id="openVirtualInput" type="button">'+remap_label, 'id="openVirtualInput" type="button" title="'+remap_label+'" aria-label="'+remap_label+'">'+remap_icon)
    one('title="${esc(hint)}">${esc(t(\'ui.virtual_input.reassign\'))}</button>', 'title="${esc(hint)}" aria-label="${esc(t(\'ui.virtual_input.reassign\'))}">'+remap_icon+'</button>')
    one('id="openOutputEditor" type="button">'+output_label, 'id="openOutputEditor" type="button" title="${esc(t(\'ui.details.edit_output\'))}" aria-label="${esc(t(\'ui.details.edit_output\'))}"><span class="detailOutputGlyph" aria-hidden="true">Aα</span>')
    one("label='+ '+esc(t('ui.details.create_layer'))", "label=esc(t('ui.details.create_layer'))")
    one('id="detailCreateLayer" type="button">${label}', 'id="detailCreateLayer" type="button" title="${label}" aria-label="${label}">'+layer_icon)
    one('title="${hint}">${label}</button>', 'title="${hint}" aria-label="${label}">'+layer_icon+'</button>')
    one('</head>', '''<style>
#detail .detailPhysicalActions{display:inline-flex;align-items:center;gap:8px;max-width:100%;flex-wrap:wrap}
#detail .detailHeaderButtons>:not(.detailPhysicalActions)+.detailPhysicalActions{border-left:1px solid var(--line);padding-left:8px}
#detail .detailPhysicalActions .secondaryButton{display:inline-grid;place-items:center;box-sizing:border-box;width:34px;height:34px;padding:0;border:0;border-radius:8px;background:transparent;color:#bcd7ec;flex:none;line-height:1;filter:none}
#detail .detailPhysicalActions .secondaryButton:hover:not(:disabled){background:rgba(103,168,221,.13);color:#eaf6ff;filter:none}
#detail .detailPhysicalActions .secondaryButton:active:not(:disabled){background:rgba(103,168,221,.23)}
#detail .detailPhysicalActions .secondaryButton:focus-visible{outline:2px solid #7eb9ee;outline-offset:2px}
#detail .detailPhysicalActions .secondaryButton:disabled{opacity:.32;cursor:not-allowed}
#detail .detailPhysicalActions svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;pointer-events:none}
#detail .detailOutputGlyph{font-family:Arial,sans-serif;font-size:15px;font-weight:400;line-height:1;pointer-events:none}
</style></head>''')
    one('</body>',js+'</body>')
    return source.encode('utf-8')
