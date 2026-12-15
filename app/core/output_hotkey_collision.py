"""C30: fail-closed overlaps between managed keymap outputs and global hotkeys.

Source authority: real KeymapsData assignments and static AHK labels. This is
only the unambiguous static/global subset. Unknown dynamic constructs remain
outside the editable contract, never guessed from key labels or HTML state.
"""
from __future__ import annotations
import re
from pathlib import Path
from core.project_transactions import _path, TransactionError

MAP_MODS = {
    'BaseMap': frozenset(),
    'ShiftMap': frozenset({'Shift'}),
    'AltGrMap': frozenset({'AltGr'}),
    'ShiftAltGrMap': frozenset({'Shift','AltGr'}),
}


def canonical_v1_trigger(parser, lhs: str):
    """Return canonical static standard combination or None; never infer special prefixes."""
    if not isinstance(lhs, str) or re.search(r'\s+Up$', lhs, re.I):
        return None
    clean = lhs.strip().lstrip('~$*')
    if ' & ' in clean or not clean:
        return None
    mods, key, _ = parser.parse_hotkey_lhs(clean)
    normal = {'L-Shift':'Shift','R-Shift':'Shift','LShift':'Shift',
              'RShift':'Shift'}
    normalized=[normal.get(x,x) for x in mods]
    if any(x not in ('Shift','AltGr') for x in normalized):
        return None
    return frozenset(normalized),str(key).casefold()


def active_uk_aliases(root: Path):
    """Only the newly supported UK profile changes the legacy equivalence."""
    import json
    pins = v2_collision_pins(root)
    rel = next((name for name in pins if name.startswith('Hardware/Layouts/Keyboards/')), None)
    if rel and json.loads(_path(root,rel).read_text('utf-8-sig')).get('input_profile') == 'windows-uk':
        from core.v2_output_identity import active_hotkey_aliases
        return active_hotkey_aliases(root)
    return None


def _uk_identity(lhs, key, aliases):
    from core.v2_output_identity import hotkey_identity_set
    suffix = re.search(r'(?:vk[0-9a-f]{2}|sc[0-9a-f]{3})$', lhs.strip(), re.I)
    return hotkey_identity_set(suffix.group() if suffix else key, aliases)


def output_for_hotkey(parser, root: Path, lhs: str, context: str='Global') -> bool:
    """A global static hotkey shadows a writer-owned standard output."""
    from core.layer_trigger_conflicts import prefix_suffix, blocker_can_claim
    clean=re.sub(r'\s+Up$','',lhs.strip(),flags=re.I)
    prefix_match=re.match(r'^[~*$]*(F(?:1[3-9]|2[0-4]))\s*&',clean,re.I)
    info=canonical_v1_trigger(parser,lhs)
    if prefix_match is None and (context!='Global' or info is None):return False
    source=_path(root,'AHK/Features/KeymapsData.ahk')
    if not source.is_file():return False
    raw=source.read_bytes()
    if len(raw)>2*1024*1024:raise TransactionError('KeymapsData too large to inspect')
    lines=raw.decode('utf-8-sig').splitlines()
    outputs=parser._output_source_map(lines)
    if prefix_match:
        trigger=prefix_match[1].upper();suffix=prefix_suffix(clean,trigger)
        if not suffix:return False
        bindings=parser.parse_keymap_bindings(source)
        names=[name for name,rows in bindings.items() if any(p==trigger+' & ' for _,p in rows)]
        if not names:return False
        from core.v2_output_identity import hotkey_identity_set
        if any(hotkey_identity_set(suffix)&hotkey_identity_set(key) for name in names for key in outputs.get(name,{})):
            return True
        # The shared v1 blocker registers the same physical prefix dynamically.
        from core.v1_shared_layer_block import _setting,_tokens,_owned_rows
        from core.layer_trigger_conflicts import BLOCK_KEYS
        enabled,tokens,_=_setting(lines)
        # Static explicit hotkeys have priority over the unassigned blocker.
        # Their exact suffix will be reserved in the staged transaction.
        if trigger in _owned_rows(lines,parser) and suffix in BLOCK_KEYS:return False
        return bool(enabled and any(name.startswith('Keymaps_Custom_') for name in names)
                    and blocker_can_claim(suffix) and suffix not in {x.casefold() for x in _tokens(tokens)})
    mods,key=info
    aliases = active_uk_aliases(root)
    if aliases:
        identity = _uk_identity(lhs,key,aliases)
        return any(need==mods and any(identity & _uk_identity(k,k,aliases) for k in outputs.get(name,{}))
                   for name,need in MAP_MODS.items())
    return any(need==mods and any(k.casefold()==key for k in outputs.get(name,{}))
               for name,need in MAP_MODS.items())


def source_has_global_hotkey(parser, root: Path, layer: str, key: str, uk_aliases=None) -> bool:
    """Read project-local potential hotkey labels; reject ambiguous source paths.

    This checks both managed and manual AHK sources, since a manually written
    global label can also occupy the same runtime combination. Scope is reset
    on each file; known #If contexts are not mistaken for Global.
    """
    wanted=MAP_MODS.get(layer)
    if wanted is None:raise TransactionError('Unknown standard output layer')
    folder=root/'AHK'
    if folder.is_symlink() or getattr(folder,'is_junction',lambda:False)():
        raise TransactionError('AHK source directory is linked')
    for path in folder.rglob('*'):
        if path.suffix.casefold()!='.ahk':continue
        rel=path.relative_to(root).as_posix()
        if rel in ('AHK/Features/KeymapsData.ahk','AHK/_runtime/Keymaps.ahk'):
            continue
        safe=_path(root,rel)
        if not safe.is_file():continue
        if safe.stat().st_size>2*1024*1024:
            raise TransactionError('Source too large to inspect for output collision')
        scope='Global'
        for original in safe.read_text(encoding='utf-8-sig').splitlines():
            code=parser.strip_inline_comment(original).strip()
            if re.match(r'(?i)^#If(?:Win\w*|\b)',code):
                scope=parser.simple_hotkey_destination_context(code)
                continue
            match=parser._match_static_hotkey_label(code)
            if not match or scope!='Global':continue
            actual=canonical_v1_trigger(parser,match[0])
            if actual and actual[0]==wanted:
                if uk_aliases:
                    if _uk_identity(match[0],actual[1],uk_aliases) & _uk_identity(key,key,uk_aliases):return True
                elif actual[1]==key.casefold():return True
    return False


def v2_output_for_hotkey(pid: str, trigger: str) -> bool:
    """Source-aware v2 overlap: literal trigger, VK and verified physical sc alias.

    The layout's *profile-native* character, never the decorative key label,
    establishes the alias between a bare AHK key name and a physical scancode.
    """
    from core.v2_keymap_outputs import preview_v2_keymap_outputs, MAPS
    from core.v2_layer_inventory import classify
    from core.v2_output_identity import SCAN_CODES
    from core.v2_hardware_create import _v2_root
    from core.v1_active_devices import _previous_state, ACTIVE_REL
    from core.v1_hotkey_operations import _builder_contract
    from core.project_write_adapter import ROOT as APP_ROOT
    import json

    from core.v2_overlap import static_layer_key, hotkey_occupies_output
    parsed=static_layer_key(trigger)
    if parsed is None:return False
    layer,suffix,wildcard=parsed
    all_outputs=preview_v2_keymap_outputs(pid)['outputs']
    targets=(MAPS.values() if wildcard else (MAPS[layer],))
    outputs={key:value for map_name in targets
             for key,value in all_outputs.get(map_name,{}).items()}
    if not outputs:return False
    from core.v2_output_identity import active_hotkey_aliases,hotkey_identity_set
    root=_v2_root(pid)
    profile_aliases=active_hotkey_aliases(root)
    if len(suffix)==1 and any(str(k).casefold().startswith('sc') for k in outputs) and not profile_aliases:
        raise TransactionError('Active keyboard required to verify a scan-code output collision')
    identities=hotkey_identity_set(suffix,profile_aliases)
    return any(identities & hotkey_identity_set(key,profile_aliases) for key in outputs)


def v2_collision_pins(root: Path) -> dict[str,str | None]:
    """Pin source-derived physical-alias inputs while v2 hotkey is staged."""
    import hashlib, json
    from core.v1_active_devices import ACTIVE_REL, _previous_state
    active=_path(root,ACTIVE_REL)
    blob=active.read_bytes() if active.is_file() else None
    pins={ACTIVE_REL:hashlib.sha256(blob).hexdigest() if blob is not None else None}
    if blob is None:return pins
    chosen=_previous_state(blob).get('keyboard')
    if not chosen:return pins
    folder=root/'Hardware/Layouts/Keyboards'
    if folder.is_symlink() or getattr(folder,'is_junction',lambda:False)():
        raise TransactionError('Keyboard catalog directory is linked')
    found=[]
    for file in folder.glob('*.json'):
        rel=file.relative_to(root).as_posix()
        safe=_path(root,rel)
        info=json.loads(safe.read_text(encoding='utf-8-sig'))
        if str(info.get('id','')).casefold()==chosen.casefold():
            found.append((rel,safe))
    if len(found)!=1:
        raise TransactionError('Active keyboard cannot be pinned unambiguously')
    rel,path=found[0]
    pins[rel]=hashlib.sha256(path.read_bytes()).hexdigest()
    return pins
