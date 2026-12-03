"""Project-scoped AHK v1.1 KeymapsData output writer.

Reuses original editor mutations through a verified legacy contract. Resolves
physical keys against the selected project keyboard, checks stale layout/source
inputs, and validates staged sources before an atomic journaled commit. Other
legacy Keymaps actions remain disabled.
"""
from __future__ import annotations

import ast
from functools import lru_cache
from hashlib import sha256
import base64
import json
import zlib
from pathlib import Path
import re
from types import SimpleNamespace

from core.project_transactions import TransactionError, _path
from core.project_write_adapter import LEGACY_BUILDER, commit_v1_changes
from core.v1_hotkey_operations import _builder_contract, _project_root, _read_source
from core.v1_output_key_identity import resolved_output_keys
from core.v1_output_literals import encode_v1_output, decode_v1_output

REL = 'AHK/Features/KeymapsData.ahk'
HASH_RE = re.compile(r'[0-9a-fA-F]{64}\Z')
KEY_RE = re.compile(r'[a-zA-Z0-9]\Z')  # First slice: one unambiguous native output character.

class KeymapOutputError(TransactionError):
    pass

@lru_cache(maxsize=1)
def _legacy_edit_contract():
    original=ast.parse(LEGACY_BUILDER.read_text(encoding='utf-8-sig'))
    template=[n.value.value for n in ast.walk(original)
              if isinstance(n,ast.Assign)
              and any(isinstance(t,ast.Name) and t.id=='helper_template' for t in n.targets)
              and isinstance(n.value,ast.Constant) and isinstance(n.value.value,str)]
    if len(template)!=1:
        raise KeymapOutputError('Original Keymaps writer is unavailable')
    original_functions={'_keymap_encode_string','_keymap_edit_output_lines',
                        '_keymap_edit_named_output_lines','_keymap_literal_reserved_keys'}
    nodes=[n for n in ast.parse(template[0]).body
           if isinstance(n,ast.FunctionDef) and n.name in original_functions]
    if {n.name for n in nodes}!=original_functions:
        raise KeymapOutputError('Original Keymaps writer contract changed')
    namespace={'re':re}
    exec(compile(ast.fix_missing_locations(ast.Module(body=nodes,type_ignores=[])),
                 str(LEGACY_BUILDER),'exec'),namespace)
    # Override only the encoder used by the extracted, original output edits.
    namespace['_keymap_encode_string'] = encode_v1_output
    return SimpleNamespace(**{key:namespace[key] for key in original_functions})


class _ScopedLegacyOutputParser:
    """Let the unchanged original writer touch only requested map sections.

    The legacy helpers normally receive every output from the dialog. Even
    unchanged layers then get re-encoded (and an explicit empty assignment
    can be removed). Restricting the helpers' *iteration* leaves those source
    lines untouched, including literal Chr(...) and noncanonical escaping.
    The original parser still validates the complete source independently.
    """
    def __init__(self, original, standard: dict[str, str], named: set[str]):
        self._original = original
        self.KEYMAP_OUTPUT_LAYERS = standard
        self._named = named

    def __getattr__(self, name):
        return getattr(self._original, name)

    def decode_ahk_string(self, value):
        return decode_v1_output(value)

    def keymap_named_layer_definitions(self, lines):
        # The helper validates ownership against this scoped set; the parser's
        # _output_source_map always sees and validates ALL layer declarations.
        return [entry for entry in self._original.keymap_named_layer_definitions(lines)
                if entry['map'] in self._named]


def _edit_only_changed_outputs(parser, lines: list[str], key: str,
                               requested: dict[str, str]) -> list[str]:
    """Preserve every unchanged source assignment byte-for-byte.

    Keep the original legacy writer and its parser verification rather than
    reimplementing AHK syntax or doing a broad textual substitution.
    """
    source_map = parser._output_source_map(lines)
    standards = {layer: name for layer, name in parser.KEYMAP_OUTPUT_LAYERS.items()
                 if requested[name] != source_map[name].get(key, '')}
    named = {name for name in requested if name not in parser.KEYMAP_OUTPUT_LAYERS.values()
             and requested[name] != source_map[name].get(key, '')}
    if not standards and not named:
        return list(lines)
    edit = _legacy_edit_contract()
    result = list(lines)
    if standards:
        scope = _ScopedLegacyOutputParser(parser, standards, set())
        result = edit._keymap_edit_output_lines(scope, result, key,
                        {layer: requested[name] for layer, name in standards.items()})
    if named:
        scope = _ScopedLegacyOutputParser(parser, {}, named)
        result = edit._keymap_edit_named_output_lines(scope, result, key,
                                                      {name: requested[name] for name in named})
    return result


def update_native_output(project_id: str, *, key: str, layer: str, value: str,
                         source_file_hash: str, interpreter: Path) -> dict:
    """Stage one native output change, preserving comments and other layers.

    This internal API deliberately does not accept physical_id or an iframe.
    Browser writes use update_keymap_outputs(), which independently validates
    the active physical keyboard, profile and the project-local source hash.
    """
    if (not isinstance(key,str) or not KEY_RE.fullmatch(key) or
        not isinstance(layer,str) or
        not isinstance(value,str) or len(value)>64 or
        any(ord(ch)<32 or ord(ch)==127 for ch in value) or
        not isinstance(source_file_hash,str) or not HASH_RE.fullmatch(source_file_hash)):
        raise KeymapOutputError('Invalid or unsupported native output')
    root=_project_root(project_id)
    source=_path(root,REL)
    if not source.is_file():
        raise KeymapOutputError('Project KeymapsData.ahk is missing')
    raw, lines, _, bom, newline, final=_read_source(source)
    if sha256(raw).hexdigest()!=source_file_hash.casefold():
        raise KeymapOutputError('KeymapsData changed; reopen the Map')
    decoded=raw.decode('utf-8-sig')
    if ('\r\n' in decoded and '\n' in decoded.replace('\r\n','')) or '\r' in decoded.replace('\r\n',''):
        raise KeymapOutputError('Mixed line endings require manual editing')
    with _builder_contract() as parser:
        if layer not in parser.KEYMAP_OUTPUT_LAYERS:
            raise KeymapOutputError('Unknown output layer')
        original=parser._output_source_map(lines)
        map_name=parser.KEYMAP_OUTPUT_LAYERS[layer]
        updates={name:original[name].get(key,'') for name in parser.KEYMAP_OUTPUT_LAYERS.values()}
        updates[map_name]=value
        if value and value!=original[map_name].get(key,''):
            from core.output_hotkey_collision import source_has_global_hotkey
            if source_has_global_hotkey(parser,root,map_name,key):
                raise KeymapOutputError('A global hotkey already owns this combination; remove it before assigning an output')
        edited=_edit_only_changed_outputs(parser,lines,key,updates)
        after=parser._output_source_map(edited)
        # Native editor must never alter named custom maps or unrelated keys.
        for name in original:
            expected=dict(original[name])
            if name==map_name and original[name].get(key,'')!=value:
                if value:expected[key]=value
                else:expected.pop(key,None)
            if after[name]!=expected:
                raise KeymapOutputError('Keymaps output ownership changed')
        # Fail closed when custom and native layer share a trigger prefix and
        # a newly written key would collide with an existing named override.
        bindings=parser.parse_keymap_bindings(source)
        for other in original:
            if other==map_name or key not in after[other] or key not in after[map_name]:
                continue
            prefixes={p for _,p in bindings.get(map_name,())}
            if prefixes.intersection(p for _,p in bindings.get(other,())):
                raise KeymapOutputError('Layer output conflicts with another map')
    if edited==lines:
        return {'project_id':project_id,'updated':[],'hashes':{REL:sha256(raw).hexdigest()}}
    content=('\n'.join(edited)+('\n' if final else '')).replace('\n',newline).encode('utf-8')
    if bom:content=b'\xef\xbb\xbf'+content
    return commit_v1_changes(project_id,{REL:content},{REL:sha256(raw).hexdigest()},interpreter=interpreter)


def _decode_output_request(packed: str) -> dict:
    """Decode original editor's gzip JSON, bounded before and after inflate."""
    if not isinstance(packed,str) or not 1<=len(packed)<=24000 or not re.fullmatch('[A-Za-z0-9_-]+',packed):
        raise KeymapOutputError('Invalid Keymaps output payload')
    try:
        wire=base64.urlsafe_b64decode(packed+'='*(-len(packed)%4))
        if len(wire)>18000:raise ValueError('Oversized payload')
        decoder=zlib.decompressobj(16+zlib.MAX_WBITS)
        raw=decoder.decompress(wire, 16000+1)
        if len(raw)>16000 or decoder.unconsumed_tail or not decoder.eof or decoder.unused_data:
            raise ValueError('Invalid gzip payload')
        content=json.loads(raw.decode('utf-8'))
    except (ValueError, UnicodeError, zlib.error, json.JSONDecodeError) as exc:
        raise KeymapOutputError('Invalid Keymaps output payload') from exc
    if not isinstance(content,dict):
        raise KeymapOutputError('Keymaps output payload must be an object')
    return content


def _active_keyboard(root: Path, requested_id: str, digest: str) -> tuple[dict, str, str | None]:
    """Resolve the physical keyboard from on-disk project identity, not labels."""
    from core.v1_active_devices import _catalog, _previous_state, ACTIVE_REL
    if not isinstance(requested_id,str) or not 1<=len(requested_id)<=80:
        raise KeymapOutputError('Invalid active keyboard ID')
    if not isinstance(digest,str) or not HASH_RE.fullmatch(digest):
        raise KeymapOutputError('Missing keyboard checksum; reopen the Map')
    catalog=_catalog(root,'keyboard')
    if not catalog or requested_id.casefold() not in catalog:
        raise KeymapOutputError('The active project has no matching keyboard')
    settings=_path(root,ACTIVE_REL)
    settings_bytes=settings.read_bytes() if settings.is_file() else None
    selected=_previous_state(settings_bytes)['keyboard']
    candidates=[]
    folder=root/'Hardware'/'Layouts'/'Keyboards'
    for path in folder.glob('*.json'):
        path=_path(root,path.relative_to(root).as_posix())
        data=json.loads(path.read_text(encoding='utf-8-sig'))
        candidates.append((str(data.get('name') or data['id']).casefold(),data['id'],path,data))
    if not candidates:
        raise KeymapOutputError('No active keyboard')
    candidates.sort(key=lambda x:x[0])
    # The original parser uses the first name-sorted keyboard when no
    # explicit active.ini selection is available. A stale configured ID is
    # rejected (not silently healed by this writer).
    if selected and selected.casefold() not in catalog:
        raise KeymapOutputError('Active keyboard changed; reopen the Map')
    active=selected or candidates[0][1]
    if active.casefold()!=requested_id.casefold():
        raise KeymapOutputError('Active keyboard changed; reopen the Map')
    matches=[(path,data) for _,ident,path,data in candidates if ident.casefold()==active.casefold()]
    if len(matches)!=1:
        raise KeymapOutputError('Ambiguous active keyboard')
    path,layout=matches[0]
    if sha256(path.read_bytes()).hexdigest()!=digest.casefold():
        raise KeymapOutputError('Keyboard layout changed; reopen the Map')
    return layout, path.relative_to(root).as_posix(), sha256(settings_bytes).hexdigest() if settings_bytes is not None else None


def update_keymap_outputs(project_id: str, *, physical_id: str, keyboard_id: str,
                          keyboard_layout_hash: str, source_file_hash: str,
                          payload: str, interpreter: Path) -> dict:
    """Original output editor: four standard corners + existing custom layers.

    The caller holds the shell's project lock. Do not allow arbitrary source
    paths, map names, AHK expressions or interpreter selection from the frame.
    Every change commits through the v1 syntax preflight and rollback journal.
    """
    if (not isinstance(physical_id,str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}',physical_id)
        or not isinstance(source_file_hash,str) or not HASH_RE.fullmatch(source_file_hash)):
        raise KeymapOutputError('Invalid physical key or source checksum')
    values=_decode_output_request(payload)
    root=_project_root(project_id)  # registered ready v1, never a project path from JS
    source=_path(root,REL)
    if not source.is_file():
        raise KeymapOutputError('Project KeymapsData.ahk is missing')
    raw,lines,_,bom,newline,final=_read_source(source)
    if sha256(raw).hexdigest()!=source_file_hash.casefold():
        raise KeymapOutputError('KeymapsData changed since the Map opened; reopen the Map')
    decoded=raw.decode('utf-8-sig')
    if ('\r\n' in decoded and '\n' in decoded.replace('\r\n','')) or '\r' in decoded.replace('\r\n',''):
        raise KeymapOutputError('Mixed line endings require manual editing')
    layout,keyboard_rel,active_ini_hash=_active_keyboard(root,keyboard_id,keyboard_layout_hash)
    pins={keyboard_rel:keyboard_layout_hash.casefold(),'Hardware/[Local]/active.ini':active_ini_hash}
    matching=[item for item in layout.get('keys',[]) if isinstance(item,dict) and item.get('physical_id')==physical_id]
    if len(matching)!=1 or matching[0].get('configurable') is False:
        raise KeymapOutputError('Physical key is not uniquely configurable')
    profile_id=layout.get('input_profile')
    with _builder_contract() as parser:
        profiles=[]
        # APP_ROOT is the shipped product, independent of data/projects.
        from core.project_write_adapter import ROOT as APP_ROOT
        profiles=[parser.load_input_profile(path) for path in sorted((APP_ROOT/'app/defaults/input_profiles').glob('*.json'))]
        profile=next((prof for prof in profiles if prof['id'].casefold()==str(profile_id).casefold()),None)
        numpad=parser.NUMPAD_OUTPUT_KEYS.get(physical_id)
        if profile is not None:
            parser._validate_custom_input_overrides_against_profile(layout,profile,prefix='Active keyboard')
        native=parser._effective_input_layers_for_physical_id(layout,profile,physical_id)
        if not numpad:
            if matching[0].get("character_output") is False:
                raise KeymapOutputError("Character output disabled for this key")
            if matching[0].get("character_output") is True and physical_id not in parser.NUMPAD_OUTPUT_KEYS:
                key=resolved_output_keys(layout,profile,parser,parser._output_source_map(lines)).get(physical_id,'')
            elif profile is None:
                # Old project layouts sometimes predate profile selection.
                # The explicit AHK input is safe only when it is an ASCII key
                # uniquely owned by the selected physical key. Never guess
                # an OS keyboard layout or convert legacy key symbols.
                declared=matching[0].get('input')
                if (layout.get('input_profile') or not isinstance(declared,str)
                    or not re.fullmatch(r'[A-Za-z0-9]',declared)
                    or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]*',physical_id)):
                    raise KeymapOutputError('Assign an input profile to edit this physical key')
                owners=[k for k in layout.get('keys',[]) if isinstance(k,dict)
                    and k.get('configurable') is not False
                    and str(k.get('input','')).casefold()==declared.casefold()]
                if len(owners)!=1 or owners[0] is not matching[0]:
                    raise KeymapOutputError('Ambiguous legacy keyboard input; assign a profile')
                key=declared.lower()
                native={'base':declared}
            else:
                # Only a known printable physical position may use an AHK
                # scan-code fallback for punctuation/non-Latin native bases.
                # Exactly the same mapping is embedded in the Map preview.
                # Reject unknown/special keys or ambiguous identities, never
                # trusting a browser-supplied source key.
                key=resolved_output_keys(layout,profile,parser,
                                         parser._output_source_map(lines)).get(physical_id,'')
                if not key:
                    raise KeymapOutputError('Unsupported or ambiguous character input; edit the layout first')
        else:
            key=parser.output_editor_key_for_input(native.get('base','') if native else '',physical_id)
        if not key:
            raise KeymapOutputError('This physical key is not editable as Keymaps output')
        original=parser._output_source_map(lines)
        named=parser.keymap_named_layer_definitions(lines)
        named_names={entry['map'] for entry in named}
        if set(values)!=set(parser.KEYMAP_OUTPUT_LAYERS)|{'custom'} or not isinstance(values['custom'],dict) or set(values['custom'])!=named_names:
            raise KeymapOutputError('Output layers changed; reopen the Map')
        custom=values['custom']
        # An unchanged editor must not rewrite literal Chr(...) assignments,
        # comments or string escaping merely because the dialog was saved.
        requested={parser.KEYMAP_OUTPUT_LAYERS[layer]:values[layer]
                   for layer in parser.KEYMAP_OUTPUT_LAYERS}
        requested.update(custom)
        # Reject redundant blue overlays across all four standard positions.
        # Profile input (including custom input_overrides) is the authority,
        # not the displayed key label or an assumed OS keyboard layout.
        from core.native_output_guard import refuse_repeated_native
        refuse_repeated_native(values, native)
        if all(original[name].get(key,'')==val for name,val in requested.items()):
            return {'project_id':project_id,'updated':[],
                    'hashes':{REL:sha256(raw).hexdigest()}}
        # Unchanged Chr(...) and escaped literals stay in their original form:
        # only output map entries whose decoded values differ are rewritten.
        for val in [*(values[l] for l in parser.KEYMAP_OUTPUT_LAYERS),*custom.values()]:
            if not isinstance(val,str) or len(val)>64 or any(ord(c)<32 or ord(c)==127 for c in val):
                raise KeymapOutputError('Invalid output: max 64 characters, no controls or newline')
        if numpad and physical_id in parser.NUMPAD_NUMLOCK_DEPENDENT:
            for layer in ('Shift','Shift+AltGr'):
                if values[layer]!=original[parser.KEYMAP_OUTPUT_LAYERS[layer]].get(key,''):
                    raise KeymapOutputError('Num Lock dependent Shift output is read-only')
        from core.output_hotkey_collision import source_has_global_hotkey
        for map_name in parser.KEYMAP_OUTPUT_LAYERS.values():
            if (requested[map_name] and requested[map_name]!=original[map_name].get(key,'')):
                if source_has_global_hotkey(parser,root,map_name,key):
                    raise KeymapOutputError('A global hotkey already owns this combination; remove it before assigning an output')
        bindings=parser.parse_keymap_bindings(source)
        policies=parser.parse_keymap_block_policies(source)
        for map_name,val in custom.items():
            previous=original[map_name].get(key,'')
            if not val or val==previous:
                continue
            if not bindings.get(map_name):
                raise KeymapOutputError('Custom layer has no trigger; edit the source manually')
            for _,prefix in bindings[map_name]:
                trigger=prefix[:-3] if prefix.endswith(' & ') else ''
                if not trigger or trigger=='Home':
                    raise KeymapOutputError('This custom trigger requires manual editing')
                for policy in policies:
                    if policy['prefix']==prefix:
                        reserved=_legacy_edit_contract()._keymap_literal_reserved_keys(parser,lines,policy['reserved'])
                        if key.casefold() in reserved:
                            raise KeymapOutputError('This output key is reserved by the layer blocker')
                for other,assignments in original.items():
                    if other!=map_name and key in assignments and any(p==prefix for _,p in bindings.get(other,[])):
                        raise KeymapOutputError('Output conflicts with another layer sharing its prefix')
                from core.layer_trigger_conflicts import v1_headers, prefix_suffix
                from core.v2_output_identity import SCAN_CODES, hotkey_identity_set
                headers,manual_deps=v1_headers(root,parser)
                pins.update({rel:digest for rel,digest in manual_deps.items() if rel!=REL})
                identity={key.casefold(),str(native.get('base') or key).casefold()}
                if physical_id in SCAN_CODES:identity.add('sc'+SCAN_CODES[physical_id].lower())
                identities=set().union(*(hotkey_identity_set(x) for x in identity))
                for header in headers:
                    suffix=prefix_suffix(re.sub(r'\s+Up$','',header,flags=re.I),trigger)
                    if suffix and identities & hotkey_identity_set(suffix):
                        raise KeymapOutputError('An explicit AHK hotkey already owns this output')
        edited=_edit_only_changed_outputs(parser,lines,key,requested)
        after=parser._output_source_map(edited)
        expected={name:dict(assignments) for name,assignments in original.items()}
        for layer,map_name in parser.KEYMAP_OUTPUT_LAYERS.items():
            if values[layer]!=original[map_name].get(key,''):
                if values[layer]:expected[map_name][key]=values[layer]
                else:expected[map_name].pop(key,None)
        for name,val in custom.items():
            if val!=original[name].get(key,''):
                if val:expected[name][key]=val
                else:expected[name].pop(key,None)
        if after!=expected:
            raise KeymapOutputError('Keymaps output ownership changed unexpectedly')
        # Recheck shared prefixes in both directions after editing, including
        # existing custom outputs that become ambiguous after standard edits.
        for name,entries in bindings.items():
            for _,prefix in entries:
                for other,other_entries in bindings.items():
                    if other==name or not any(p==prefix for _,p in other_entries):continue
                    if set(after[name]).intersection(after[other]):
                        raise KeymapOutputError('Two output layers share an occupied trigger')
    if edited==lines:
        return {'project_id':project_id,'updated':[],'hashes':{REL:sha256(raw).hexdigest()}}
    content=('\n'.join(edited)+('\n' if final else '')).replace('\n',newline).encode('utf-8')
    if bom:content=b'\xef\xbb\xbf'+content
    return commit_v1_changes(project_id,{REL:content},{REL:sha256(raw).hexdigest()},
                             interpreter=interpreter,
                             dependencies=pins)
