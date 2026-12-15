"""Step 05.C21: separate, conservative AHK v2 native four-layer output engine.

The v1 KeymapsData runtime/parser is NEVER applied to v2 source. This first
slice owns only a canonical appended region in the v2 KeymapsData.ahk template,
uses static v2 hotkeys with SendText, and validates the staged entire Main with
an actual version-checked v2 interpreter before a journaled commit. The Map's
original four-corner display can consume the read-only projection; editing
remains gated pending integration of physical-key ownership into the v2 API.
"""
from __future__ import annotations

import re
from pathlib import Path

from core.project_transactions import MAX_CHANGES, TransactionError, _path, commit_validated, sha256
from core.v2_hardware_create import _v2_root
from core.v2_source_analysis import analyze_v2_project, MAX_BINDINGS
from core import v2_static_writer as static_writer
from core.v2_output_literal import BODY, encode, decode

APP = Path(__file__).resolve().parents[2]
TEMPLATE = (APP/'app/templates/projects/v2/KeymapsData.ahk.template').read_bytes()
MAIN = 'AHK/Main.ahk'
SOURCE = 'AHK/Features/KeymapsData.ahk'
INCLUDE = '#Include %A_ScriptDir%\\Features\\KeymapsData.ahk'
BEGIN = '; @AHKMAP-V2-OUTPUTS-BEGIN\n'
END = '; @AHKMAP-V2-OUTPUTS-END\n'
LAYERS = ('Base','Shift','AltGr','Shift+AltGr')
MAPS = {'Base':'BaseMap','Shift':'ShiftMap','AltGr':'AltGrMap','Shift+AltGr':'ShiftAltGrMap'}
PREFIXES = {'Base':'$', 'Shift':'$+', 'AltGr':'$<^>!', 'Shift+AltGr':'$+<^>!'}
# Physical identities, without guessing punctuation or language-dependent glyphs.
from core.character_output_keys import CUSTOM_INPUT
KEY = re.compile(r'(?:'+CUSTOM_INPUT+r'|vk[0-9a-f]{2}|sc[0-9a-f]{3}|Numpad[0-9])\Z', re.I)
HEX = re.compile('[0-9a-f]{64}\\Z')
LINE = re.compile(r'^\$(?P<mod>\+<\^>!|<\^>!|\+|)(?P<key>'+CUSTOM_INPUT+r'|vk[0-9a-f]{2}|sc[0-9a-f]{3}|Numpad[0-9])::SendText\("(?P<text>'+BODY+r')"\)\n$', re.I)
REQUIRES = re.compile(r'(?im)^#Requires\s+AutoHotkey\s+v2(?:\.\d+)?\s*$')
INCLUDE_LINE = re.compile(r'(?im)^\s*#Include\s+%A_ScriptDir%\\Features\\KeymapsData\.ahk\s*$')


def _key(key: str) -> str:
    if not isinstance(key,str) or not KEY.fullmatch(key):
        raise TransactionError('Unsupported native AHK v2 output key')
    return key.lower()


def _value(value: str) -> str:
    if (not isinstance(value,str) or len(value)>64 or
        any(ord(c)<32 or ord(c)==127 or 0xD800<=ord(c)<=0xDFFF or c in '\u0085\u2028\u2029' for c in value)):
        raise TransactionError('V2 output supports up to 64 literal characters without controls or line breaks')
    return value


def _render(entries: dict[tuple[str,str], str]) -> bytes:
    lines=[]
    for key,layer in sorted(entries, key=lambda x:(x[0],LAYERS.index(x[1]))):
        value=_value(entries[(key,layer)])
        if not value:
            raise TransactionError('Empty v2 output entry')
        lines.append(f'{PREFIXES[layer]}{key}::SendText("{encode(value)}")\n')
    if len(lines)>256:
        raise TransactionError('Too many managed v2 outputs')
    return TEMPLATE + BEGIN.encode() + ''.join(lines).encode('utf-8') + END.encode()


def _parse(source: bytes) -> dict[tuple[str,str],str]:
    if source==TEMPLATE:
        return {}
    try: text=source.decode('utf-8')
    except UnicodeError as e:raise TransactionError('V2 KeymapsData source is not UTF-8') from e
    base=TEMPLATE.decode('utf-8')+BEGIN
    if not text.startswith(base) or not text.endswith(END):
        raise TransactionError('V2 KeymapsData differs from the canonical template or managed region')
    body=text[len(base):-len(END)]
    entries={}
    for row in body.splitlines(keepends=True):
        m=LINE.fullmatch(row)
        if not m:raise TransactionError('Unrecognized or hand-edited v2 KeymapsData binding')
        key=_key(m['key'])
        layer=next((l for l,p in PREFIXES.items() if p=='$'+m['mod']),None)
        if layer is None:raise TransactionError('Unsupported v2 output modifier')
        pair=(key,layer)
        if pair in entries:raise TransactionError('Duplicate v2 output key/layer')
        entries[pair]=_value(decode(m['text']))
    if _render(entries)!=source:
        raise TransactionError('Managed v2 output block is noncanonical')
    return entries


def _read(pid: str):
    root=_v2_root(pid)
    main=_path(root,MAIN).read_bytes()
    if len(main)>2*1024*1024 or not REQUIRES.search(main.decode('utf-8-sig')):
        raise TransactionError('A canonical v2 Main is required')
    path=_path(root,SOURCE)
    if path.exists() and path.stat().st_size>2*1024*1024:
        raise TransactionError('V2 KeymapsData exceeds the source limit')
    original=path.read_bytes() if path.exists() else None
    if original is None:
        raise TransactionError('V2 KeymapsData template is missing')
    entries=_parse(original)
    main_text=main.decode('utf-8-sig')
    # A hand-added include is never silently adopted: first controlled write
    # must establish both the canonical block and the exact include itself.
    linked=bool(INCLUDE_LINE.search(main_text))
    if entries and not linked:
        raise TransactionError('Managed v2 KeymapsData has no canonical Main include')
    if not entries and original!=TEMPLATE and not linked:
        raise TransactionError('Unlinked managed v2 output source')
    if len(INCLUDE_LINE.findall(main_text))!=int(linked) or main_text.lower().count('keymapsdata.ahk') != (1 if linked else 0):
        # The unmodified v2 Main template mentions "Keymaps v2 engine" but
        # does not mention this file, so any duplicate named include fails.
        raise TransactionError('Ambiguous v2 KeymapsData references in Main')
    return root,main,original,entries,linked


def preview_v2_keymap_outputs(pid: str) -> dict:
    root,main,source,entries,linked=_read(pid)
    outputs={name:{} for name in MAPS.values()}
    for (key,layer),val in entries.items():outputs[MAPS[layer]][key]=val
    return {'source':SOURCE, 'main_sha256':sha256(main),'source_sha256':sha256(source),
            'writable':True,'linked':linked,'count':len(entries),'outputs':outputs,
            'layers':MAPS.copy(),'prefixes':PREFIXES.copy()}


def write_v2_native_output(pid: str, *, key: str, layer: str, value: str,
                            main_sha256: str, source_sha256: str) -> dict:
    """Authenticated project-scoped backend foundation, not yet a browser API.

    Source key names are supplied by trusted Python callers for C21; before an
    iframe editor is enabled they must be independently resolved from the
    active keyboard JSON, never trusted as a user-selected browser key.
    """
    key=_key(key)
    if layer not in LAYERS:raise TransactionError('Unsupported v2 output layer')
    value=_value(value)
    if (not isinstance(main_sha256,str) or not HEX.fullmatch(main_sha256) or
        not isinstance(source_sha256,str) or not HEX.fullmatch(source_sha256)):
        raise TransactionError('V2 output source checksums are required')
    root,main,source,original,linked=_read(pid)
    if sha256(main)!=main_sha256 or sha256(source)!=source_sha256:
        raise TransactionError('V2 output source changed since inspection')
    index=analyze_v2_project(pid)
    if (index['project']['not_indexed'] or index['truncated'] or index['diagnostics_truncated']):
        raise TransactionError('Unindexed v2 source requires manual review')
    if linked != (SOURCE in index['sources']):
        raise TransactionError('V2 source linkage changed or is ambiguous')
    # Direct-key backend callers have no verified physical-key identity;
    # check exact supported key names and explicit modifier variants only.
    # Do not substitute the user's keyboard label for an unverified scan code.
    from core.v2_overlap import hotkey_occupies_output
    if value and value!=original.get((key,layer)):
        for item in index['bindings']:
            if (item['kind']=='hotkey' and item['file']!=SOURCE and
                not item.get('context') and
                hotkey_occupies_output(item['trigger'],layer,{key})):
                raise TransactionError('A separate v2 source already owns this output hotkey')
    after=dict(original)
    if value and (key,layer) not in original and len(index['bindings'])>=MAX_BINDINGS:
        # The v2 static source inventory sends a bounded number of binding details to
        # its clients. Do not create an entry beyond that bound and then strand the writer behind
        # its own fail-closed truncated-inventory gate.
        raise TransactionError('V2 static binding index is full; new outputs require an extended source index')
    if value:after[(key,layer)]=value
    else:after.pop((key,layer),None)
    # If no override was configured, do not rewrite Main or source.
    if after==original:
        return {'project_id':pid,'updated':[], 'hashes':{SOURCE:sha256(source)}}
    updated=_render(after)
    new_main=main
    if not linked:
        # Never inherit #HotIf context when linking a global output collection.
        new_main=(main.decode('utf-8-sig').rstrip('\r\n')+'\n#HotIf\n'+INCLUDE+'\n').encode('utf-8')
    changes={SOURCE:updated};expected={SOURCE:source_sha256}
    if new_main!=main:
        changes[MAIN]=new_main;expected[MAIN]=main_sha256
    dependencies={}
    for rel in index['sources']:
        if rel not in changes:
            dependencies[rel]=sha256(_path(root,rel).read_bytes())
    if MAIN not in changes:dependencies[MAIN]=main_sha256
    if len(dependencies)>MAX_CHANGES:
        raise TransactionError('Too many linked v2 dependencies to pin')
    return commit_validated(pid,changes,expected,
                            static_writer.validate_v2_staged_main,dependencies=dependencies)


def write_v2_physical_outputs(pid: str, *, physical_id: str, keyboard_id: str,
                              keyboard_layout_hash: str, source_file_hash: str,
                              main_sha256: str, payload: str,
                              custom_sha256: str|None=None,
                              custom_layer_sha256: str|None=None) -> dict:
    """One transaction for four original Map corners, no browser-chosen AHK key.

    The v1 dialog supplies only an opaque physical ID and four values. The
    project-scoped *v2* backend resolves the active layout and scan code from
    disk, verifies hashes and pins all dependencies before staged /Validate.
    Its physical identity is the same pure helper used by the preview worker.
    """
    from core.v1_keymap_outputs import _decode_output_request, _active_keyboard
    from core.v1_hotkey_operations import _builder_contract
    from core.v2_output_identity import physical_v2_output_keys, SCAN_CODES
    from core.project_write_adapter import ROOT as APP_ROOT
    from core.v1_active_devices import ACTIVE_REL

    if (not isinstance(physical_id,str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}',physical_id)
        or not isinstance(keyboard_id,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',keyboard_id)
        or not isinstance(keyboard_layout_hash,str) or not HEX.fullmatch(keyboard_layout_hash.lower())
        or not isinstance(source_file_hash,str) or not HEX.fullmatch(source_file_hash.lower())
        or not isinstance(main_sha256,str) or not HEX.fullmatch(main_sha256.lower())):
        raise TransactionError('Invalid v2 physical output identity or source checksums')
    values=_decode_output_request(payload)  # Original v1 dialog wire format, never a v1 writer.
    if (not isinstance(values,dict) or set(values)!=set(LAYERS)|{'custom'} or
        not isinstance(values['custom'],dict)):
        raise TransactionError('Invalid four-corner/custom AHK v2 output payload')
    for layer in LAYERS:_value(values[layer])
    # Legacy functional custom outputs are no longer writable. Visual layer
    # outputs have their own native CustomOutputs writer.
    if values['custom']:
        raise TransactionError('Legacy managed layer configuration requires migration using C16 before editing AHK sources')
    root,main,source,previous,linked=_read(pid)
    if sha256(main)!=main_sha256.lower() or sha256(source)!=source_file_hash.lower():
        raise TransactionError('V2 output source changed since the Map opened')
    # Independently check the selected physical key, source layout and active.ini.
    layout,keyboard_rel,active_hash=_active_keyboard(root,keyboard_id,keyboard_layout_hash)
    if not active_hash:
        raise TransactionError('Select an active v2 keyboard before editing outputs')
    with _builder_contract() as parser:
        profile=None
        profile_id=layout.get('input_profile')
        if profile_id:
            for path in sorted((APP_ROOT/'app/defaults/input_profiles').glob('*.json')):
                item=parser.load_input_profile(path)
                if str(item.get('id','')).casefold()==str(profile_id).casefold():
                    profile=item;break
            if profile is None:
                raise TransactionError('Active v2 keyboard input profile is unknown')
            parser._validate_custom_input_overrides_against_profile(
                layout,profile,prefix='Active keyboard')
        data={name:{} for name in MAPS.values()}
        for (source_key,layer),text in previous.items():data[MAPS[layer]][source_key]=text
        approved=physical_v2_output_keys(layout,profile,parser,data)
        source_key=approved.get(physical_id)
        if not source_key:
            raise TransactionError('Unsupported or ambiguous v2 physical character key')
        # No takeover of manually created aliases for this physical key.
        selected_key=next((k for k in layout.get('keys',[]) if isinstance(k,dict)
                           and k.get('physical_id')==physical_id),None)
        if profile is not None:
            native=parser._effective_input_layers_for_physical_id(layout,profile,physical_id)
            base=str(native.get('base','') if isinstance(native,dict) else '')
        else:
            base=str(selected_key.get('input','') if selected_key else '')
        alias=base.lower() if re.fullmatch('[a-zA-Z0-9]',base) else ''
        # Trust the selected project's profile and optional custom overrides;
        # do not accept a blue override identical to the native layer glyph.
        from core.native_output_guard import refuse_repeated_native
        refuse_repeated_native(values, native if profile is not None else {'base':base})
    index=analyze_v2_project(pid)
    if (index['project']['not_indexed'] or index['truncated'] or index['diagnostics_truncated']):
        raise TransactionError('Unindexed v2 source requires manual review')
    if linked != (SOURCE in index['sources']):
        raise TransactionError('V2 KeymapsData source linkage changed or is ambiguous')
    new=dict(previous)
    for layer in LAYERS:
        text=values[layer]
        if text:new[source_key,layer]=text
        else:new.pop((source_key,layer),None)
    if new==previous:
        return {'project_id':pid,'updated':[], 'hashes':{SOURCE:sha256(source)}}
    # C31: compare physical/source aliases AND standard modifiers, not the
    # spelling of the AHK label. Directional Shift and vk/sc aliases can be
    # semantically equal, while Base+H and Shift+H are distinct bindings.
    from core.v2_overlap import physical_aliases, hotkey_occupies_output
    candidates=physical_aliases(source_key,physical_id,base)
    from core.v2_output_identity import uk_profile, uk_vk_aliases
    vk_aliases = uk_vk_aliases() if uk_profile(profile) else None
    for layer in LAYERS:
        if not values[layer] or previous.get((source_key,layer))==values[layer]:
            continue  # Existing collision may still be deleted or repaired.
        if any(item['kind']=='hotkey' and item['file']!=SOURCE and
               not item.get('context') and
               hotkey_occupies_output(item['trigger'],layer,candidates,vk_aliases)
               for item in index['bindings']):
            raise TransactionError('A separate v2 source already owns this physical output')
    added=sum(1 for pair in new if pair not in previous)
    if added and len(index['bindings'])+added>MAX_BINDINGS:
        raise TransactionError('V2 static binding index is full; new outputs require an extended source index')
    after=_render(new)
    new_main=main
    if not linked:
        new_main=(main.decode('utf-8-sig').rstrip('\r\n')+'\n#HotIf\n'+INCLUDE+'\n').encode('utf-8')
    changes={SOURCE:after};expected={SOURCE:source_file_hash.lower()}
    if new_main!=main:
        changes[MAIN]=new_main;expected[MAIN]=main_sha256.lower()
    dependencies={ACTIVE_REL:active_hash,keyboard_rel:keyboard_layout_hash.lower()}
    for rel in index['sources']:
        if rel not in changes:dependencies[rel]=sha256(_path(root,rel).read_bytes())
    if MAIN not in changes:dependencies[MAIN]=main_sha256.lower()
    # Pin other hardware as well: concurrent layout switching/replacement must
    # not reassign a physical output while the interpreter is validating.
    for folder in ('Keyboards','Mice'):
        for path in (root/'Hardware/Layouts'/folder).glob('*.json'):
            rel=path.relative_to(root).as_posix()
            if rel not in changes and rel not in dependencies:
                dependencies[rel]=sha256(_path(root,rel).read_bytes())
    if len(dependencies)>MAX_CHANGES:
        raise TransactionError('Too many v2 output dependencies to pin')
    return commit_validated(pid,changes,expected,
                            static_writer.validate_v2_staged_main,dependencies=dependencies)
