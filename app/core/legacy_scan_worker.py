"""Run the unchanged v1 parser on an isolated, disposable legacy-shaped tree.

Reads source into a disposable workspace and builds summary / original HTML.
Never calls main(), write_outputs(), write_source_launcher(), or registrar.
The HTML has narrow project-bound bridges for verified hotkey, snippet, layout and device writes,
not arbitrary source writes or navigation to the legacy protocol.
"""
from __future__ import annotations
import importlib.util
import hashlib
from html import escape
import json
import re
from pathlib import Path
import sys


# The legacy parser indexes every AHK source even when it is not loaded by
# Main. For the *counters only*, resolve a conservative read-only set of files
# reached through local #Include directives. Do not execute script expressions
# or follow absolute, external, environment-dependent or traversal paths.
_MAIN_INCLUDE = re.compile(r'^\s*#Include\s*,?\s*(.*?)\s*$', re.I)


def _main_reachable_sources(project_root: Path) -> set[str]:
    ahk_root = project_root / 'AHK'
    main = project_root / 'AutoHotkey_Main.AHK'  # staged Main.ahk
    known = {p.relative_to(project_root).as_posix().casefold(): p
             for p in ahk_root.rglob('*.ahk') if p.is_file() and not p.is_symlink()}
    visited: set[str] = set()
    pending = [(main, ahk_root)]
    while pending and len(visited) <= 2000:
        source, local_dir = pending.pop()
        try:
            raw = source.read_text(encoding='utf-8-sig')
        except (OSError, UnicodeError):
            continue
        in_comment = False
        for line in raw.splitlines():
            stripped = line.strip()
            if stripped == '/*':
                in_comment = True
                continue
            if in_comment:
                if stripped == '*/':
                    in_comment = False
                continue
            if not stripped or stripped.startswith(';'):
                continue
            match = _MAIN_INCLUDE.fullmatch(line)
            if not match:
                continue
            value = re.split(r'\s+;', match.group(1), maxsplit=1)[0].strip().strip('"')
            # Only simple, literal project-local paths. Unknown forms are not
            # treated as connected, rather than inventing active shortcuts.
            script_dir = re.match(r'^%A_ScriptDir%[\\/]', value, re.I)
            base = ahk_root if script_dir else local_dir
            if script_dir:
                value = value[script_dir.end():]
            value = value.replace('\\', '/')
            parts = value.split('/')
            if (not parts or len(parts) > 6 or any(not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_. -]*', x) or x in ('.','..') for x in parts)
                or not value.casefold().endswith('.ahk')):
                continue
            candidate = base.joinpath(*parts)
            try:
                relative = candidate.relative_to(project_root).as_posix().casefold()
            except ValueError:
                continue
            target = known.get(relative)
            if target is None or relative in visited:
                continue
            visited.add(relative)
            pending.append((target, target.parent))
    return visited


def _external_hotstring_group(source: str, canonical: str) -> str:
    """A linked, noncanonical hotstring belongs to its source file, not an invented section."""
    if source.casefold() == canonical.casefold():
        return ''
    return Path(source).name


def _add_external_v1_hotstrings(mod, data: dict, reachable: set[str]):
    """Inventory of linked external files, independent of write eligibility."""
    canonical = str(data.get('snippets_file') or 'AHK/Features/Hotstrings.ahk')
    linked = {p.relative_to(mod.PROJECT_ROOT).as_posix().casefold(): p
              for p in (mod.PROJECT_ROOT/'AHK').rglob('*.ahk')
              if p.is_file() and not p.is_symlink()}
    for rel in sorted(reachable):
        if rel == canonical.casefold() or not rel.startswith('ahk/'):
            continue
        source = linked.get(rel)
        if source is None or not source.is_file() or source.is_symlink():
            continue
        # This is a linked .ahk already copied into the disposable analysis
        # directory. Parsing does not execute or change the user's source.
        additional, _sections = mod.parse_snippets_file(source)
        for row in additional:
            group = _external_hotstring_group(row.source, canonical)
            row.section = group
            row.id = f'{row.trigger}@{row.start_line}:{row.source}'
            data['snippets'].append(mod.asdict(row))
            if group not in data['snippet_sections']:
                data['snippet_sections'].append(group)


def main(argv: list[str]) -> int:
    if len(argv) != 6 or argv[3] not in ("summary", "preview"):
        return 2
    builder, result = (Path(a).resolve() for a in argv[1:3])
    sys.dont_write_bytecode = True
    try:
        spec = importlib.util.spec_from_file_location('ahkmap_staged_v1_builder', builder)
        if not spec or not spec.loader:
            raise RuntimeError('Cannot load the unchanged legacy parser')
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod
        spec.loader.exec_module(mod)
        # C53: extend only the *staged parser instance*. The original
        # builder stays byte-identical; no project file is modified.
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
        from core.v1_virtual_source_c53 import preview_extend_sources
        preview_extend_sources(mod)
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"bootstrap"))
        from core.v1_virtual_source_c53 import extend_shared_alias_parser
        extend_shared_alias_parser(mod)
        from core.v1_output_literals import extend_v1_output_literals
        extend_v1_output_literals(mod)
        from core.character_output_keys import extend_character_parser
        extend_character_parser(mod)
        from core.v1_structured_hotkeys import extend_structured_hotkeys
        extend_structured_hotkeys(mod)
        from core.v1_conditional_hotkeys import extend_conditional_hotkeys
        extend_conditional_hotkeys(mod)
        data = mod.build_data()
        # C46: read-only ownership metadata for source-backed extra Shift
        # bindings; never infer edit permission from the variable name alone.
        shift_source=mod.KEYMAPS_DATA_PATH
        shift_lines=shift_source.read_text(encoding='utf-8-sig').splitlines()
        shift_owned=[]
        for i,shift_line in enumerate(shift_lines):
            marker=re.fullmatch(r'\s*;\s*@keymaps-standard-shift-trigger:\s*(F(?:1[3-9]|2[0-4]))\s*',shift_line)
            if '@keymaps-standard-shift-trigger:' in shift_line and marker is None:
                raise RuntimeError('Malformed extra Shift owner marker')
            if marker:
                if i+1>=len(shift_lines):raise RuntimeError('Missing extra Shift binding')
                decl=mod.KEYMAP_CUSTOM_LINE_RE.fullmatch(shift_lines[i+1])
                expected=("ShiftMap","ShiftMap",marker.group(1)+" & ",marker.group(1))
                if not decl or tuple(decl.group(x) for x in ('name','variable','prefix','layer'))!=expected:
                    raise RuntimeError('Unrecognized owned Shift binding')
                shift_owned.append(marker.group(1))
        if len(shift_owned)!=len(set(shift_owned)):
            raise RuntimeError('Duplicate owned Shift trigger')
        data['keymap_editor']['standard_shift_owned']=shift_owned
        # C52: only literal, source-owned additional native modifier records.
        # These are not arbitrary custom maps, and the original builder remains
        # unchanged. Ctrl/Win have no output-map dictionary by design.
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"bootstrap"))
        from core.v1_extra_standard_modifier import inspect_extra
        extra_owned=inspect_extra(shift_lines)
        from core.v1_legacy_projection import inspect_projections
        data['keymap_editor']['standard_projections']=[{'trigger':k,'map':v['map']} for k,v in inspect_projections(shift_lines,mod).items()]
        _engine_current=(Path(__file__).resolve().parents[1]/'runtime/ahk/v1/Keymaps.ahk')
        _engine_project=(mod.PROJECT_ROOT/'AHK/_runtime/Keymaps.ahk')
        from core.v1_modifier_runtime_identity import LEGACY_APPROVED_SHA256, PRE_ALT_APPROVED_SHA256
        _runtime_sha=(hashlib.sha256(_engine_project.read_bytes()).hexdigest()
                      if _engine_project.is_file() and not _engine_project.is_symlink() else '')
        _runtime_current=(hashlib.sha256(_engine_current.read_bytes()).hexdigest()==_runtime_sha)
        data['keymap_editor']['extra_runtime_ready']=(
            _runtime_current or _runtime_sha in (LEGACY_APPROVED_SHA256, PRE_ALT_APPROVED_SHA256))
        data['keymap_editor']['direct_runtime_ready']=_runtime_current or _runtime_sha==PRE_ALT_APPROVED_SHA256
        data['keymap_editor']['alt_runtime_ready']=_runtime_current
        data['keymap_editor']['standard_extra_owned']=[
            {'trigger':trigger,'kind':kind} for trigger,kind in extra_owned.items()]
        for trigger,kind in extra_owned.items():
            map_name={'Ctrl':'CtrlMap','Win':'WinMap','Alt':'AltMap',
                      'AltGr':'AltGrMap','ShiftAltGr':'ShiftAltGrMap'}[kind]
            data['keymap_editor']['custom_bindings'].append({'map':map_name,'trigger':trigger})
            data['keymap_editor']['bindings'].setdefault(map_name,[])
        # Include the two semantic-only maps as choices even when unused.
        for map_name in ('CtrlMap','WinMap','AltMap'):
            data['keymap_editor']['bindings'].setdefault(map_name,[])

        # C47: an owned blocker is identified by a strict marker adjacent to
        # its literal reservation and policy. Only these are offered a Delete.
        owned_block_policies=[]
        for i,line in enumerate(shift_lines):
            marker=re.fullmatch(r'    ; @keymaps-owned-block-policy: (F(?:1[3-9]|2[0-4]))',line)
            if '@keymaps-owned-block-policy:' in line and marker is None:
                raise RuntimeError('Malformed source-owned blocker marker')
            if marker:
                trigger=marker.group(1)
                variable='Keymaps_Reserved'+trigger
                if i+2>=len(shift_lines):raise RuntimeError('Unpaired owned blocker marker')
                assign=mod._KEYMAP_RESERVE_ASSIGNMENT_RE.fullmatch(shift_lines[i+1])
                policy=mod.KEYMAP_BLOCK_POLICY_RE.fullmatch(shift_lines[i+2])
                if (not assign or assign.group('var')!=variable or assign.group('op')!=':=' or
                    assign.group('tail') or not policy or policy.group('reserved')!=variable or
                    policy.group('prefix')!=trigger+' & '):
                    raise RuntimeError('Invalid source-owned blocker record')
                owned_block_policies.append(trigger)
        if len(owned_block_policies)!=len(set(owned_block_policies)):
            raise RuntimeError('Duplicate owned blocker marker')
        data['keymap_editor']['owned_block_policies']=owned_block_policies
        # Retired blocker controls and shared-bridge creation are no longer
        # projected. Keep canonical ownership inspection above (and the parser
        # for legacy source identity), not the obsolete editing capability scan.
        from core.project_transactions import TransactionError
        projection_file = mod.PROJECT_ROOT / 'v2_map_projection.json'
        v2_projection = None
        if projection_file.is_file():
            v2_projection = json.loads(projection_file.read_text(encoding='utf-8'))
            if v2_projection.get('project', {}).get('family') != 'v2':
                raise RuntimeError('Invalid v2 parser output family')
            # AHK v2 entries are *already parsed* by the dedicated v2 reader.
            # Project only representable hotkeys into the SAME view model that
            # the historical v1 renderer uses. No v2 code is parsed as v1.
            native = [e for e in data['entries'] if e.get('kind') == 'system']
            projected = []
            # C56: actual v2-owned alias records, never the staged v1 source.
            from core.v2_virtual_inputs import SOURCES as v2_virtual_sources
            data['keymap_editor']['virtual_input_sources']=sorted(v2_virtual_sources)
            virtual_v2=v2_projection.get('managed_virtual_inputs')
            if virtual_v2 and virtual_v2.get('writable'):
                data['keymap_editor']['virtual_inputs']=list(virtual_v2['aliases'])
                data['v2_managed_virtual_inputs']=virtual_v2
            # C58: separate verified source-owned v2 modifier registry.
            # UI intentionally stays read-only until the native row editor is
            # integrated; the staged v1 template is never treated as v2 state.
            data['v2_managed_standard_modifiers']=v2_projection.get('managed_standard_modifiers')
            # C65: canonical v2 empty custom layer inventory. Only its owned
            # create/delete lifecycle is editable, not outputs or policies.
            data['v2_managed_custom_layers']=v2_projection.get('managed_custom_layers')
            data['v2_managed_custom_outputs']=v2_projection.get('managed_custom_outputs')
            # C60: the original modifier-key renderer colors physical keys
            # based on keymap_editor.custom_bindings. Project v2 owns NO v1
            # KeymapsData rows: derive these READ-ONLY display records only
            # from the independently parsed, canonical v2 writer source.
            verified_modifiers=data['v2_managed_standard_modifiers']
            bindings=(verified_modifiers.get('bindings') or {}) if (
                isinstance(verified_modifiers,dict) and verified_modifiers.get('writable') is True) else {}
            valid_kinds={'Shift','Ctrl','Win','AltGr','ShiftAltGr','Alt'}
            data['keymap_editor']['custom_bindings']=[
                {'map':kind+'Map','trigger':trigger}
                for trigger,kind in sorted(bindings.items())
                if re.fullmatch(r'F(?:1[3-9]|2[0-4])',trigger) and kind in valid_kinds]
            verified_custom=data['v2_managed_custom_layers']
            custom_bindings=(verified_custom.get('bindings') or {}) if (
                isinstance(verified_custom,dict) and verified_custom.get('writable') is True) else {}
            # C65: original layer-key coloring for saved *canonical* custom v2
            # triggers. UI-only projection: no adoption of v1 writers or output.
            data['keymap_editor']['custom_bindings'].extend(
                {'map':'Keymaps_Custom_'+name,'trigger':trigger}
                for trigger,name in sorted(custom_bindings.items())
                if re.fullmatch(r'F(?:1[3-9]|2[0-4])',trigger) and
                   re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,30}',name))
            # The existing C52 overlay translates the selected native
            # modifier back to AHK syntax (^/#/+), never F19 & key.
            data['keymap_editor']['standard_extra_owned']=[
                {'trigger':trigger,'kind':kind}
                for trigger,kind in sorted(bindings.items())
                if re.fullmatch(r'F(?:1[3-9]|2[0-4])',trigger) and kind in valid_kinds]
            managed_hotkeys=v2_projection.get('managed_hotkeys')
            owned_hotkeys={x['trigger']:x for x in managed_hotkeys['entries']} if managed_hotkeys else {}
            v2_outputs=v2_projection.get('managed_outputs')
            if v2_outputs and v2_outputs.get('writable'):
                # Four-corner view only: do not parse or write v2 using the v1
                # Keymaps grammar. The dedicated v2 reader supplied canonical
                # output data and SHA-256; the ORIGINAL layout SVG is reused.
                data['keymap_editor']['outputs']=v2_outputs['outputs']
                data['keymap_editor']['file_hash']=v2_outputs['source_sha256']
                data['keymap_editor']['named_layers']=[]
                data['v2_managed_outputs']={'source':v2_outputs['source'],
                    'count':v2_outputs['count'], 'writable':True,
                    'main_sha256':v2_outputs['main_sha256'],
                    'source_sha256':v2_outputs['source_sha256'],
                    # Read-only render data are sourced solely from the v2
                    # parser/writer, not from staged v1 KeymapsData bindings.
                    'outputs':v2_outputs['outputs'],
                    'prefixes':v2_outputs['prefixes']}
            # C69: read-only *count* projection for the ORIGINAL custom rows.
            # Only the canonical v2 custom-output parser can populate it; the
            # legacy/v1 output writer never receives or owns these records.
            custom_output_view=data.get('v2_managed_custom_outputs')
            if (isinstance(custom_output_view,dict) and custom_output_view.get('writable') is True
                    and isinstance(verified_custom,dict) and verified_custom.get('writable') is True):
                owned_names=set(custom_bindings.values())
                for output in custom_output_view.get('outputs',[]):
                    if (isinstance(output,dict) and output.get('name') in owned_names and
                            (re.fullmatch(r'sc[0-9a-f]{3}',str(output.get('key',''))) or __import__('core.character_output_keys',fromlist=['TOKEN']).TOKEN.fullmatch(str(output.get('key','')))) and
                            isinstance(output.get('value'),str) and output.get('value')):
                        data['keymap_editor'].setdefault('outputs',{}).setdefault(
                            'Keymaps_Custom_'+output['name'],{})[output['key']]=output['value']
            # C29: static AHK v2 hotkey counts are independently classified
            # across the FULL v2 source index (not its first 50 preview rows).
            # Managed KeymapsData output hotkeys are not explicit user hotkeys.
            # If v2 ownership is unverified, do not silently hide any file.
            indexed=v2_projection.get('layer_inventory') or {}
            generated_source=(v2_outputs['source'] if v2_outputs and v2_outputs.get('linked')
                              and v2_outputs.get('writable') else None)
            def count_by_source(by_file):
                return sum(count for source,count in by_file.items()
                           if source != generated_source)
            data['v2_layer_inventory']={
                'standard':{layer:count_by_source(sources)
                    for layer,sources in indexed.get('standard_by_source',{}).items()},
                'static_prefixes':{prefix:count_by_source(sources)
                    for prefix,sources in indexed.get('prefixes_by_source',{}).items()
                    if count_by_source(sources)>0},
                'incomplete':bool(v2_projection.get('diagnostics') or
                                  v2_projection.get('diagnostics_truncated')),
            }
            data['v2_file_hotkey_state']=v2_projection.get('v2_file_hotkey_state',{'writable':False,'main_sha256':None})
            data['v2_managed_hotkeys'] = {
                'writable':bool(managed_hotkeys and managed_hotkeys.get('writable')),
                'source':managed_hotkeys['source'] if managed_hotkeys else 'AHK/Hotkeys/MapV2Static.ahk',
                'main_sha256':managed_hotkeys.get('main_sha256') if managed_hotkeys else None,
                'source_sha256':managed_hotkeys.get('source_sha256') if managed_hotkeys else None,
                'entries':managed_hotkeys['entries'] if managed_hotkeys else []
            }
            from core.v2_output_identity import hotkey_display_aliases,hotkey_duplicate_physical_keys,literal_hotkey_key,HOTKEY_LITERAL_EXPR
            keyboard_model=data.get('keyboard_layout') or {}
            profile=data.get('input_profile')
            duplicate_keys=hotkey_duplicate_physical_keys(keyboard_model,profile,mod)
            data['v2_hotkey_physical_keys']=duplicate_keys
            display_aliases=hotkey_display_aliases(keyboard_model,profile,mod,duplicate_keys)
            if duplicate_keys:
                # The legacy system inventory is keyed by base glyph, which
                # may collapse two physical positions. Rebuild only the
                # duplicate native rows from their actual profile layers.
                native_by_base={}
                for k in keyboard_model.get('keys',[]):
                    if k.get('configurable') is False:continue
                    physical=k.get('physical_id')
                    values=mod._effective_input_layers_for_physical_id(keyboard_model,profile,physical) if profile else {}
                    base=values.get('base',k.get('input'))
                    if isinstance(base,str) and base:native_by_base.setdefault(base.casefold(),[]).append((physical,values))
                revised=[]
                for e in native:
                    positions=native_by_base.get(str(e.get('key','')).casefold(),[])
                    affected=[(p,v) for p,v in positions if p in duplicate_keys]
                    if not affected or any(p not in duplicate_keys for p,_ in positions):revised.append(e)
                    field={'Shift':'shift','AltGr':'altgr','Shift+AltGr':'shift_altgr'}.get(e.get('layer'))
                    for physical,values in affected:
                        value=values.get(field)
                        if not isinstance(value,str) or not value:continue
                        key=duplicate_keys[physical]
                        revised.append(dict(e,key=key,output=value,combo='+'.join([*e.get('modifiers',[]),key])))
                native=revised
            def parse_v2_display(lhs):
                # Native chords are indexed with or without spaces. Map a
                # suffix alias while retaining the logical layer input.
                chord=CHORD.fullmatch(lhs.lstrip('~*$'))
                if chord:
                    prefix,suffix=chord.groups()
                    suffix=display_aliases.get(suffix.casefold(),suffix)
                    prefix=';' if prefix=='`;' else prefix
                    suffix=';' if suffix=='`;' else suffix
                    mods,key,layer=mod.parse_hotkey_lhs(prefix+' & '+suffix)
                    return mods,key,layer
                # Parse AltGr as a single modifier, including Win and directional Shift.
                if altgr_trigger(lhs):
                    modifiers,key,_=parse_v2_display(lhs.replace('<^>!','',1))
                    modifiers.append('AltGr')
                    return modifiers,key,'+'.join(modifiers)
                # Last symbol is the key, even if it also denotes a modifier.
                if lhs.endswith('`;'):
                    modifiers,_,layer=mod.parse_hotkey_lhs(lhs[:-2]+'a')
                    key=';'
                elif lhs and literal_hotkey_key(lhs[-1]):
                    modifiers,_,layer=mod.parse_hotkey_lhs(lhs[:-1]+'a')
                    key=lhs[-1]
                else:
                    modifiers,key,layer=mod.parse_hotkey_lhs(lhs)
                suffix=re.search(r'(?:vk[0-9a-f]{2}|sc[0-9a-f]{3})$',lhs,re.I)
                if suffix:
                    key=display_aliases.get(suffix.group().casefold(),key)
                return modifiers,key,layer
            from core.v2_conditional_hotkeys import project_scope, CHORD, altgr_trigger
            from core.v1_conditional_hotkeys import term_key
            def conditional_display(lhs, expression):
                mods,key,_=parse_v2_display(lhs)
                context,held,named=project_scope(expression,custom_bindings)
                names={'LCtrl':'L-Ctrl','RCtrl':'R-Ctrl','LShift':'L-Shift','RShift':'R-Shift',
                       'LAlt':'L-Alt','RAlt':'R-Alt','LWin':'L-Win','RWin':'R-Win'}
                mods=list(dict.fromkeys(([named] if named else [])+mods+[names.get(x,x) for x in held]))
                return mods,key,'+'.join(mods) if mods else 'Base',context
            v2_trigger = re.compile(r'^(?:[~*$<>^!+#]*)(?:[A-Za-z0-9_]+|'+HOTKEY_LITERAL_EXPR+r')(?:\s*&\s*(?:[A-Za-z0-9_]+|'+HOTKEY_LITERAL_EXPR+r'))?$',re.I)
            e3_targets=v2_projection.get('v2_file_targets') or {}
            static_targets=v2_projection.get('v2_static_editable') or {}
            for item in v2_projection['bindings']:
                owned=e3_targets.get(item['file'])
                if owned and (item['line'] in owned.get('native_lines',[]) or (owned.get('managed_start') and item['line']>owned['managed_start'])):
                    # The E3 tail can contain a private #HotIf custom predicate.
                    # It is NOT an application context; project it below using
                    # the verified logical trigger instead of its runtime code.
                    continue
                if item['kind'] != 'hotkey' or not v2_trigger.fullmatch(item['trigger']):
                    continue
                if v2_outputs and v2_outputs.get('linked') and item['file']==v2_outputs['source']:
                    # Native four-corner mappings are blue outputs, not orange
                    # user Hotkeys. Only the separately verified managed file
                    # can be excluded; manual v2 code is never silently hidden.
                    continue
                custom_output_source = v2_projection.get('managed_custom_outputs') or {}
                if (custom_output_source.get('writable') is True and
                    item['file'] == custom_output_source.get('source')):
                    # E2: canonical custom text outputs are Map-internal hotkeys.
                    # Their #HotIf AHKMapV2CustomIsActive(...) is NOT an
                    # application context. Keep source-index inventory intact.
                    continue
                modifiers, key, layer,context = conditional_display(item['trigger'],item['context'])
                if not key:
                    continue
                record = mod.Entry(source=item['file'], line=item['line'],
                    raw=item['trigger'], key=key, modifiers=modifiers,
                    layer=layer, context=context, action='AHK v2', output='',
                    kind='hotkey', edit_mode='read_only',
                    edit_reason='AHK v2: source editing not yet enabled.')
                if (item['file']==data['v2_managed_hotkeys']['source'] and not item['context'] and
                    item['trigger'] in owned_hotkeys):
                    # Same original edit/delete controls for writer-owned text AND
                    # explicitly marked bounded v2 code blocks; manual remains read-only.
                    owned=owned_hotkeys[item['trigger']]
                    if owned.get('kind')=='code':
                        content=owned['code']
                        code=(f'{item["trigger"]}::{{\n'+
                              ''.join('    '+line+'\n' for line in content.split('\n'))+'}\n')
                        record.action='AHK v2 code'
                        record.source_end_line=item['line']+len(content.split('\n'))+1
                    else:
                        text=owned['text']
                        code=f'{item["trigger"]}::{{\n    SendText("{text}")\n}}\n'
                        record.action='SendText'
                        record.source_end_line=item['line']+2
                    record.edit_mode='static_block'
                    record.edit_reason=''
                    record.source_start_line=item['line']
                    record.source_code=code
                    record.source_hash=hashlib.sha256(code.encode('utf-8')).hexdigest()
                    record.source_file_hash=managed_hotkeys['source_sha256'] or ''
                static_item=static_targets.get(f'{item["file"]}:{item["line"]}')
                if static_item and record.edit_mode=='read_only':
                    record.edit_mode='static_block'
                    record.edit_reason=''
                    record.source_start_line=static_item['line']
                    record.source_end_line=static_item['end_line']
                    record.source_code=static_item['code']
                    record.source_hash=static_item['block_sha256']
                    record.source_file_hash=static_item['source_sha256']
                projected.append(mod.asdict(record) | {'combo':record.combo,
                    'v2_static_source':bool(static_item and record.source_hash==static_item['block_sha256'])})
            for rel,info in e3_targets.items():
                for row_index,row in enumerate(info.get('entries',[])):
                    logical=row['trigger']
                    modifiers,key,layer,display_context=conditional_display(logical,row['context'])
                    if not key:continue
                    record=mod.Entry(source=rel,line=(info.get('native_lines') or [info.get('managed_start') or 0]*len(info['entries']))[row_index],
                        raw=logical,key=key,modifiers=modifiers,layer=layer,
                        context=display_context,action='AHK v2 code',output='',
                        kind='hotkey',edit_mode='static_block',
                        edit_reason='')
                    record.source_code=(logical+'::{\n'+''.join('    '+line+'\n' for line in row['body'].split('\n'))+'}')
                    record.source_file_hash=info['hash']
                    record.source_hash=hashlib.sha256(record.source_code.encode('utf-8')).hexdigest()
                    record.action=row.get('name') or 'AHK v2 code'
                    record.e3_owned=True
                    record.e3_context=row['context']
                    record.e3_trigger=row['trigger']
                    record.e3_name=row.get('name','')
                    projected.append(mod.asdict(record)|{'combo':record.combo,'e3_owned':True, 'e3_context':row['context'], 'e3_trigger':row['trigger'], 'e3_name':row.get('name','')})
            # C31: the C30 v2 bridge replaced the original entry list with
            # explicit hotkeys and accidentally discarded the four standard
            # managed output entries. Restore the *v2-writer-sourced* outputs
            # as ordinary generated Map display records. Never parse v2 source
            # with the v1 parser or infer values from hotkey titles.
            output_entries=[]
            if v2_outputs and v2_outputs.get('writable'):
                import importlib.util as _importlib_util
                identity_file=Path(__file__).with_name('v2_output_identity.py')
                identity_spec=_importlib_util.spec_from_file_location('ahkmap_v2_display_identity', identity_file)
                identity_module=_importlib_util.module_from_spec(identity_spec)
                identity_spec.loader.exec_module(identity_module)
                physical_by_scan={('sc'+value).casefold():physical
                    for physical,value in identity_module.SCAN_CODES.items()}
                active_layout=data.get('keyboard_layout') or {}
                active_profile=data.get('input_profile')
                physical_inputs={}
                for layout_key in active_layout.get('keys',[]):
                    if not isinstance(layout_key,dict):continue
                    physical=layout_key.get('physical_id')
                    if not physical or physical in physical_inputs:continue
                    if isinstance(active_profile,dict):
                        native_layers=mod._effective_input_layers_for_physical_id(active_layout,active_profile,physical)
                        native_base=native_layers.get('base') if isinstance(native_layers,dict) else None
                    else:native_base=layout_key.get('input')
                    if isinstance(native_base,str) and native_base:
                        physical_inputs[physical]=duplicate_keys.get(physical,native_base)
                def display_output_key(source_key):
                    source_key=str(source_key)
                    physical=physical_by_scan.get(source_key.casefold())
                    if physical:return physical_inputs.get(physical,source_key)
                    if re.fullmatch(r'vk[0-9a-f]{2}',source_key,re.I):
                        number=int(source_key[2:],16)
                        if 0x30<=number<=0x39 or 0x41<=number<=0x5a:
                            return chr(number).lower()
                    return source_key
                names={'BaseMap':('Base',[]),'ShiftMap':('Shift',['Shift']),
                    'AltGrMap':('AltGr',['AltGr']),
                    'ShiftAltGrMap':('Shift+AltGr',['Shift','AltGr'])}
                source=v2_outputs['source']
                positions={(str(e['trigger']).casefold(),e['file']):int(e['line'])
                    for e in v2_projection['bindings'] if e['kind']=='hotkey' and e['file']==source}
                for name,(layer,mods) in names.items():
                    prefix=v2_outputs['prefixes'].get(layer)
                    if not isinstance(prefix,str):continue
                    for source_key,value in v2_outputs['outputs'].get(name,{}).items():
                        raw=prefix+str(source_key)
                        record=mod.Entry(source=source,
                            line=positions.get((raw.casefold(),source),0),
                            raw=raw,key=display_output_key(source_key),
                            modifiers=list(mods) if mods else ['Base'],layer=layer,
                            context='Global',action='Output',output=value,
                            generated_from=name)
                        output_entries.append(mod.asdict(record)|{'combo':record.combo})
            data['entries'] = native + output_entries + projected
            data['conflicts'] = []  # Never apply v1 duplicate semantics to v2.
            data['files'] = v2_projection['sources']
            data['v2_readonly'] = True
            data['v2_index'] = v2_projection
            data['active_hotkey_sources'] = sorted({e['file'] for e in v2_projection['bindings']})
            # v1 output policy and snippets files are *not* v2 mappings.
            managed = v2_projection.get('managed_hotstrings')
            base_path=v2_projection.get('hotstrings_base') or 'AHK/Features/Hotstrings.ahk'
            managed_details = {(e['abbreviation'], managed['source']):e
                               for e in managed['entries']} if managed else {}
            data['snippets'] = [dict(id=f"{e['trigger']}@{e['line']}:{e['file']}",
                section=('Senza sezione' if managed_details[(e['trigger'],e['file'])]['section']=='AHK v2' else managed_details[(e['trigger'],e['file'])]['section'])
                    if (e['trigger'], e['file']) in managed_details else
                    ('Senza sezione' if e['file'].casefold() == base_path.casefold() else Path(e['file']).name),
                trigger=e['trigger'], options=':'+e.get('options','')+':',
                kind=managed_details[(e['trigger'],e['file'])].get('kind','text') if (e['trigger'],e['file']) in managed_details else
                    ('text' if e.get('rhs','') and e.get('rhs','')!='{' else 'script'),
                content=managed_details[(e['trigger'],e['file'])].get('content',managed_details[(e['trigger'],e['file'])].get('replacement','')) if (e['trigger'],e['file']) in managed_details else e.get('rhs',''),
                source=e['file'], start_line=e['line'], end_line=e['line'])
                for e in v2_projection['bindings'] if e['kind']=='hotstring']
            data['snippet_sections'] = list(dict.fromkeys(
                [e['section'] for e in data['snippets']]))
            # The same historical Snippets tab/editor is used for both
            # families. Only the separately parsed/writer-owned v2 subset is
            # writable, never an arbitrary hotstring from a user source.
            data['v2_managed_hotstrings'] = {
                'writable': bool(managed and managed.get('writable')),
                'main_sha256': managed.get('main_sha256') if managed else None,
                'source_sha256': managed.get('source_sha256') if managed else None,
                'source': managed['source'] if managed else base_path,
                'canonical_sha256': managed['canonical_sha256'] if managed else None,
                'owned': [x['abbreviation'] for x in managed['entries']] if managed else [],
            }
            data['snippets_file'] = managed['source'] if managed else base_path
            data['snippets_file_exists'] = True
            # E3: the v2 source analyzer, NOT the v1 parser, determines
            # which linked user Hotkeys/Apps files are safe write targets.
            e3_targets=v2_projection.get('v2_file_targets') or {}
            data['hotkey_destination_contexts'] = {
                rel:info['contexts'] for rel,info in e3_targets.items()}
            data['hotkey_new_file_contexts'] = ['Global']+sorted({scope for info in e3_targets.values() for scope in info['contexts'] if scope!='Global'},key=str.casefold)
            data['v2_file_hotkey_targets'] = e3_targets
            data['v2_app_contexts'] = sorted({scope for info in e3_targets.values()
                 for scope in info['contexts'] if scope!='Global'} | {base for rel,scopes in v2_projection.get('source_contexts',{}).items() if not rel.startswith(('AHK/Features/MapV2','AHK/_runtime/')) for scope in scopes if scope and not scope.startswith('AHKMapV2') for base in [project_scope(scope,custom_bindings)[0]] if base!='Global'},key=str.casefold)
        # E3-R1: an empty but linked Apps source has a valid context even
        # without a first hotkey. Keep logical context VALUES unchanged for
        # the writer; only the SELECT labels become friendly process names.
        if v2_projection is None:
            linked=_main_reachable_sources(mod.PROJECT_ROOT)
            sources=[mod.PROJECT_ROOT/rel for rel in data.get('files',[]) if rel.casefold() in linked and rel.startswith(('AHK/Apps/','AHK/Hotkeys/'))]
            data['hotkey_new_file_contexts']=mod.hotkey_new_file_contexts(sources)
            data['v1_app_contexts']=sorted({scope for rel,scopes in (data.get('hotkey_destination_contexts') or {}).items()
                if rel.casefold() in linked and rel.startswith(('AHK/Apps/','AHK/Hotkeys/'))
                for scope in scopes if scope not in ('Global','*') and not scope.startswith('Condizione interna:')},key=str.casefold)
        # Executable -> exact reusable context, only when unambiguous. This
        # lets the process picker reuse a linked scope instead of adding it twice.
        exe_choices={}
        if v2_projection is not None:
            for scope in data['hotkey_new_file_contexts']:
                match=re.fullmatch(r'''WinActive\s*\(\s*["']ahk_exe\s+([^"'\r\n]+\.exe)["']\s*\)''',scope,re.I)
                if match:exe_choices.setdefault(match[1].casefold(),set()).add(scope)
        else:
            for path in sources:
                for code in mod._hotkey_code_lines(path.read_text(encoding='utf-8-sig').splitlines()):
                    scope=mod.simple_hotkey_destination_context(code)
                    if scope not in data['hotkey_new_file_contexts'] or scope=='Global':continue
                    match=re.fullmatch(r'''#IfWinActive\s+ahk_exe\s+(.+\.exe)|#If\s+WinActive\s*\(\s*["']ahk_exe\s+([^"'\r\n]+\.exe)["']\s*\)''',code,re.I)
                    if match:exe_choices.setdefault((match[1] or match[2]).casefold(),set()).add(scope)
        data['hotkey_context_exes']={exe:next(iter(scopes)) for exe,scopes in exe_choices.items() if len(scopes)==1}
        labels={}
        # Presentation only: keep the original context identity for filtering,
        # conflict detection and source writes, including arbitrary conditions.
        entry_contexts={e.get('context') for e in data.get('entries',[]) if e.get('context')}
        if v2_projection is not None:
            for val in set(data.get('v2_app_contexts') or []) | entry_contexts:
                m=re.fullmatch(r'''WinActive\s*\(\s*["']ahk_exe\s+([^"'\r\n]+\.exe)["']\s*\)''',val,re.I)
                if m:
                    name=m.group(1)[:-4]
                    labels[val]=name[:1].upper()+name[1:]
                elif re.fullmatch(r'''WinActive\s*\(\s*["']ahk_class CabinetWClass["']\s*\)''',val,re.I):
                    labels[val]='Explorer'
        else:
            for val in set(data.get('v1_app_contexts') or []) | entry_contexts:
                if val not in ('Global','*') and not val.startswith('Condizione interna:'):
                    labels[val]=val[:1].upper()+val[1:]
        data['ahkmap_context_labels']=labels
        # Single physical-key identity contract shared with the authenticated
        # backend. This only enriches the disposable preview; the unchanged
        # legacy builder, source layouts and KeymapsData remain untouched.
        # Windows uses the official embedded Python runtime with an ._pth file.
        # Its isolated sys.path does NOT contain this worker's own directory:
        # a normal sibling-module import works in development but fails in the
        # distributed application, preventing *every* project Map from opening.
        # Load only the trusted, release-bundled sibling by its absolute path.
        identity_path = Path(__file__).resolve().with_name('v1_output_key_identity.py')
        identity_spec = importlib.util.spec_from_file_location('ahkmap_physical_output_identity', identity_path)
        if not identity_spec or not identity_spec.loader:
            raise RuntimeError('Project-local character identity module unavailable')
        identity_mod = importlib.util.module_from_spec(identity_spec)
        identity_spec.loader.exec_module(identity_mod)
        if v2_projection is not None:
            identity_path_v2=Path(__file__).resolve().with_name('v2_output_identity.py')
            spec_v2=importlib.util.spec_from_file_location('ahkmap_physical_v2_output_identity',identity_path_v2)
            if not spec_v2 or not spec_v2.loader:
                raise RuntimeError('AHK v2 physical output identity module unavailable')
            identity_v2=importlib.util.module_from_spec(spec_v2)
            spec_v2.loader.exec_module(identity_v2)
            data['keymap_editor']['physical_output_keys'] = identity_v2.physical_v2_output_keys(
                data['keyboard_layout'], data.get('input_profile'), mod,
                data['keymap_editor']['outputs'])
        else:
            data['keymap_editor']['physical_output_keys'] = identity_mod.resolved_output_keys(
                data['keyboard_layout'], data.get('input_profile'), mod,
                data['keymap_editor']['outputs'])
        # Canonical native remaps are infrastructure, not user macro entries.
        if v2_projection is None:
            from core.native_remaps import SOURCE as REMAP_SOURCE, parse as parse_remaps
            remap_file=mod.PROJECT_ROOT/REMAP_SOURCE
            if remap_file.is_file():
                try:parse_remaps(remap_file.read_bytes(),'v1')
                except (TransactionError,ValueError,OSError):pass
                else:data['entries']=[e for e in data.get('entries',[]) if str(e.get('source','')).replace('\\','/').casefold()!=REMAP_SOURCE.casefold()]
        entries = data.get('entries', [])
        active_sources = _main_reachable_sources(mod.PROJECT_ROOT)
        if v2_projection is None:
            from core.project_transactions import hotstring_base, TransactionError
            try: base_path=hotstring_base(mod.PROJECT_ROOT)
            except TransactionError: base_path=None
            _add_external_v1_hotstrings(mod, data, active_sources)
        data['hotstrings_base']=base_path
        data['hotstrings_custom_dir']='AHK/Features/'+('CustomSnippets/' if base_path=='AHK/Features/Snippets.ahk' else 'CustomHotstrings/')
        # Category names are a PRESENTATION of linked manual hotstrings, not
        # editable sections in the canonical Snippets.ahk. Keep source ownership
        # and disambiguate duplicate basenames before exposing clickable links.
        canonical=str(data.get('snippets_file') or 'AHK/Features/Hotstrings.ahk')
        manual={}
        for row in data.get('snippets', []):
            source=str(row.get('source') or '')
            if source.casefold()!=canonical.casefold() and row.get('section') == Path(source).name:
                manual.setdefault(source, []).append(row)
        from core.external_snippets import preview_sources
        external=(v2_projection.get('external_snippets',{}) if v2_projection is not None else
                  preview_sources(mod.PROJECT_ROOT,(mod.PROJECT_ROOT/'AutoHotkey_Main.AHK').read_bytes(),
                                  manual,'v1'))
        for path,info in external.items():
            if not info['blocks']:manual.setdefault(path,[])
        canonical_names={r['section'] for r in data.get('snippets', [])
                         if str(r.get('source','')).casefold()==canonical.casefold()}
        collisions={}
        for path in manual:collisions.setdefault(Path(path).name, []).append(path)
        source_groups={}
        for path, rows in manual.items():
            label=Path(path).name
            if len(collisions[label])>1 or label in canonical_names:
                label=f'{label} · {Path(path).parent.as_posix()}'
            for row in rows:row['section']=label
            source_groups[label]=path
        data['snippet_source_groups']=source_groups
        # A file group is a presentation label; ownership is the actual
        # path, source digest, and bounded block parsed from that source.
        data['external_snippet_sources']={}
        for path,rows in manual.items():
            info=external.get(path)
            if not info:continue
            matched=[]
            for row in rows:
                blocks=[b for b in info['blocks'] if b['trigger']==row['trigger'] and b['start']+1==row['start_line']]
                if len(blocks)!=1:continue
                b=blocks[0]
                row.update(external_owned=True,kind=b['kind'],content=b['content'],options=b['options'],end_line=b['end'])
                matched.append(row)
            if matched or not info['blocks']:
                data['external_snippet_sources'][path]={k:info[k] for k in ('sha256','main_sha256')}
                # Dedicated snippet sources are not hotkey creation destinations.
                # Keep their original location and browse/edit access; do not
                # exclude arbitrary mixed or unverified user files.
                data.get('hotkey_destination_contexts',{}).pop(path,None)
                data.get('v2_file_hotkey_targets',{}).pop(path,None)

        # Manual v2 Base items keep their original section and source; they are
        # never adopted into the canonical managed region.
        if v2_projection is not None:
            base=base_path
            info=v2_projection.get('manual_base_snippets')
            if info:
                for row in data.get('snippets',[]):
                    if row.get('source')!=base:continue
                    if managed and managed.get('style')=='sectioned' and (row['trigger'],base) in managed_details:continue
                    matches=[b for b in info['blocks'] if b['trigger']==row['trigger'] and b['start']+1==row['start_line']]
                    if len(matches)==1:
                        b=matches[0]
                        row.update(external_owned=True,kind=b['kind'],content=b['content'],options=b['options'],end_line=b['end'])
                data['external_snippet_sources'][base]={k:info[k] for k in ('sha256','main_sha256')}

        data['snippet_sections']=list(dict.fromkeys(
            [section for section in data.get('snippet_sections', [])
             if section not in {Path(p).name for p in manual}]
            +[r['section'] for r in data.get('snippets', []) if r.get('section')]))
        # Shared, source-derived contract for Home and Map statistic tiles.
        # Keep all parser entries for browsing/editing: disconnecting a source
        # must not make it disappear from the file explorer.
        data['active_hotkey_sources'] = sorted(active_sources) if v2_projection is None else sorted(
            e['file'].casefold() for e in v2_projection['bindings'] if e['kind'] == 'hotkey')
        linked_hotkeys = sum(e.get('kind') == 'hotkey' and not e.get('generated_from')
                             and str(e.get('source', '')).casefold() in active_sources
                             for e in entries)
        summary = {
            'family': 'v1', 'readonly': True, 'parser': 'legacy-v1',
            'hotkeys': (v2_projection['project']['hotkeys'] if v2_projection is not None else linked_hotkeys),
            'hotstrings': (v2_projection['project']['hotstrings'] if v2_projection is not None else sum(e.get('kind') == 'hotstring' for e in entries)),
            'snippets': len(data.get('snippets', [])),
            'conflicts': len(data.get('conflicts', [])),
            'files': len(data.get('files', [])),
            'native_mappings': sum(e.get('kind') == 'system' for e in entries),
            # Count source-owned nonempty output overrides once per layer/key.
            # Generated AHK hotkey entries are deliberately excluded from the
            # separate static hotkey total above. Explicit blank assignments
            # stay in the source, but are not active character outputs.
            'keymap_outputs': sum(bool(value) for layer in data.get('keymap_editor', {}).get('outputs', {}).values()
                                  for value in layer.values()),
            'exact_duplicates': len(data.get('conflicts', [])),
            'map_bindings': sum(len(v) for v in data.get('keymap_editor', {}).get('bindings', {}).values()),
        }
        # E3-R3: source browse tree is independent from the *linked* index.
        # Never use it to grant write permission or resolve project paths.
        from core.shared_e3r3_browser import preview_tree
        data['ahkmap_browser_tree'] = (
            v2_projection['ahkmap_browser_tree'] if v2_projection is not None and argv[3]=='preview'
            else preview_tree(mod.PROJECT_ROOT) if v2_projection is None and argv[3]=='preview'
            else {'directories': [], 'files': []})
        if argv[3] == 'preview':
            # A staged SHA-256 is bound to this exact Map rendering, so a stale
            # snippet editor cannot overwrite subsequent external edits.
            snippet_source = data.get('snippets_file', '')
            if v2_projection is not None:
                data['snippets_file_hash'] = data['v2_managed_hotstrings']['source_sha256']
            elif base_path and snippet_source == base_path:
                snippet_path = mod.PROJECT_ROOT / snippet_source
                data['snippets_file_hash'] = hashlib.sha256(snippet_path.read_bytes()).hexdigest() if snippet_path.is_file() else None
            else:
                data['snippets_file_hash'] = None
            data['snippet_main_sha256'] = (v2_projection['snippet_main_sha256'] if v2_projection is not None else hashlib.sha256((mod.PROJECT_ROOT/'AutoHotkey_Main.AHK').read_bytes()).hexdigest())
            # R1: upgrade known standard legends in the disposable preview only.
            # The original layout hash remains the actual source hash; no disk writes.
            from core.keyboard_modifier_styles import apply_modifier_style, STYLES
            active_keyboard = data.get('keyboard_layout') or {}
            if (active_keyboard.get('type') == 'keyboard' and isinstance(active_keyboard.get('keys'), list)
                    and isinstance(active_keyboard.get('modifier_style', 'windows'), str)
                    and active_keyboard.get('modifier_style', 'windows') in STYLES):
                apply_modifier_style(active_keyboard, active_keyboard.get('modifier_style', 'windows'))
            # Use the original UI/template, not a newly authored visualization.
            html = mod.HTML_TEMPLATE.replace('__DATA__', json.dumps(data, ensure_ascii=False).replace('</', '<\\/'))
            html = html.replace('__UI_MESSAGES__', json.dumps(mod.load_ui_messages(), ensure_ascii=False).replace('</', '<\\/'))
            if v2_projection is not None:
                # Only bounded static source blocks get direct edit/delete.
                # Complex/manual code remains read-only with a localized hint.
                static_hint = '? `<div class="hotkeyReadOnlyHint">${esc(e.edit_reason)}</div>`'
                if html.count(static_hint)!=1:
                    raise RuntimeError('Original hotkey read-only hint changed')
                html=html.replace(static_hint,
                    "? `<div class=\"hotkeyReadOnlyHint\">${t('ui.v2_static_guarded')}</div>`",1)
                # Only v2 duplicate punctuation identities need a distinct
                # internal selection key; do not change physical legends.
                input_anchor="  const fallback=String(item?.input??item?.id??'');"
                if html.count(input_anchor)!=1:raise RuntimeError('Layout input identity anchor changed')
                html=html.replace(input_anchor,"  const physicalKey=DATA.v2_hotkey_physical_keys?.[item?.physical_id];\n  if(physicalKey)return physicalKey;\n"+input_anchor,1)
                label_anchor="    ||layoutProp(mouseItem,'display_name','displayName')\n    ||key;"
                if html.count(label_anchor)!=1:raise RuntimeError('Layout display label anchor changed')
                html=html.replace(label_anchor,"    ||layoutProp(mouseItem,'display_name','displayName')\n    ||(DATA.v2_hotkey_physical_keys?.[keyboardItem?.physical_id]?String(profileNativeForItem(keyboardItem,KEYBOARD_LAYOUT)?.base??keyboardItem?.input??key):key);",1)
            # A sandboxed Map cannot read the Home's localStorage. The preview
            # URL already carries a server-validated language (?lang=it-IT).
            # Apply it before the original Map's init() draws the empty toolbar
            # so there is not even a one-frame English fallback. Both families
            # use this same original UI and the original builder stays intact.
            bootstrap = 'let generalSettings=readGeneralSettings();'
            if html.count(bootstrap) != 1:
                raise RuntimeError('Original Map language bootstrap changed')
            html = html.replace(bootstrap, '''let generalSettings=readGeneralSettings();
try {
 const mapLang=new URLSearchParams(window.location.search).get('lang');
 if(UI_LANGUAGES.some(([code])=>code===mapLang))generalSettings.language=mapLang;
} catch(_) { /* The parent preferences-sync remains the fallback. */ }''', 1)
            # Preserve the original modal controls, but place language BEFORE
            # the code-font selector so the font preview sits below its owner.
            font_row = '<div class="modalField"><label for="generalCodeFont" data-i18n="ui.static.661ea6edc2">Font codice</label><select id="generalCodeFont"></select></div>'
            language_row = '<div class="modalField"><label for="generalLanguage" data-i18n="ui.static.8bfe8ec988">Lingua dell\'interfaccia</label>\n      <select id="generalLanguage"></select></div>'
            if html.count(font_row) != 1 or html.count(language_row) != 1 or html.index(font_row) > html.index(language_row):
                raise RuntimeError('Legacy settings order changed; review required')
            html = html.replace(font_row+'\n    '+language_row,language_row+'\n    '+font_row,1)
            # Session toggle is a shell setting; the historical editor remains
            # unchanged. Each language comes from the shell's actual catalog.
            catalogs = Path(__file__).resolve().parents[1] / 'localization' / 'shell'
            session_labels = {locale: json.loads((catalogs / f'{locale}.json').read_text(encoding='utf-8'))['restore_session_label']
                              for locale in ('en-US','it-IT','es-ES','de-DE','fr-FR','pt-BR','zh-CN','ja-JP','ru-RU','ko-KR','pl-PL')}
            row = ('<label class="editorCheckRow" style="margin:12px 0 4px">'
                   '<input type="checkbox" id="ahkmapRestoreSession">'
                   '<span id="ahkmapRestoreSessionLabel"></span></label>')
            auto_labels = {locale: json.loads((catalogs / f'{locale}.json').read_text(encoding='utf-8'))['process_auto_restart_setting']
                           for locale in session_labels}
            auto_row = ('<label class="editorCheckRow" style="margin:8px 0 4px">'
                        '<input type="checkbox" id="ahkmapAutoRestartMain">'
                        '<span id="ahkmapAutoRestartMainLabel"></span></label>')
            marker = '<p class="settingsHint" id="generalSettingsHint"></p>' 
            if html.count(marker) != 1:
                raise RuntimeError('Legacy settings hint changed')
            highlight_row = ('<label class="editorCheckRow" style="margin:8px 0 4px">'
                             '<input type="checkbox" id="ahkmapHighlightOutputs" checked>'
                             '<span data-i18n="ui.highlight_outputs"></span></label>')
            html = html.replace(marker,row+'\n    '+auto_row+'\n    '+highlight_row+'\n    '+marker,1)
            # Step 03 UI correction: the original editor suppressed Add hotkey
            # whenever "All layers" was selected, including modifier-free F8.
            # Patch ONLY the disposable document; leave the historical builder
            # and the private baseline unchanged. Preserve real base-combo
            # duplicate checks, and do not turn a lone modifier into a hotkey.
            base_combo_guard = "  if(allLayersToggle.checked)return [];"
            base_combo_check = """function currentComboHotkeys(key){
  if(allLayersToggle.checked)return [];

  const c=contextSel.value;
  const nk=normKey(key);

  return DATA.entries.filter(e=>
    e.kind==='hotkey' &&
    entryMatchesActiveDevice(e) &&
    normKey(e.key)===nk &&
    entryMatchesActiveModifiers(e) &&
    (c==='*'||e.context===c)
  );
}"""
            if html.count(base_combo_guard) != 1 or html.count(base_combo_check) != 1:
                raise RuntimeError('Legacy combo ownership changed; refusing unsafe preview patch')
            html = html.replace(base_combo_check, base_combo_check.replace(
                "if(allLayersToggle.checked)return [];", "if(allLayersToggle.checked&&activeModifiers.size)return [];"
            ).replace(
                "    entryMatchesActiveModifiers(e) &&",
                "    (allLayersToggle.checked ? !(e.modifiers||[]).length : entryMatchesActiveModifiers(e)) &&"
            ), 1)
            old_layer_prompt = "  if(allLayersToggle.checked){\n    html+=`<div class=\"addHotkeyBox\">"
            new_layer_prompt = "  if(allLayersToggle.checked&&activeModifiers.size){\n    html+=`<div class=\"addHotkeyBox\">"
            if html.count(old_layer_prompt) != 1:
                raise RuntimeError('Legacy detail renderer changed; refusing unsafe preview patch')
            html = html.replace(old_layer_prompt, new_layer_prompt, 1)
            old_modal_guard = '  if(allLayersToggle.checked||hotkeyOperationPending)return;'
            if html.count(old_modal_guard) != 1:
                raise RuntimeError('Legacy add editor guard changed')
            html = html.replace(old_modal_guard,
                '  if((allLayersToggle.checked&&activeModifiers.size)||hotkeyOperationPending)return;',1)
            # Reopening the editor on a base key must never synthesize modifier
            # prefixes. A modifier key is handled by toggleModifierKey() above.
            # E3: _runtime belongs exclusively to the v1 engine. It is not a
            # user-selectable destination in EITHER family. Preserve the
            # historical builder and change only its disposable preview.
            file_guard = "if(/(^|\\/)assets?(\\/|$)/i.test(f))return false;"
            if html.count(file_guard)!=1:
                raise RuntimeError('Original hotkey folder guard changed')
            html=html.replace(file_guard, file_guard+"\n      if(/^AHK\\/_runtime\\//i.test(f))return false;",1)
            # Hotkey additions in both versions belong to Hotkeys/Apps.
            # Other feature/library files remain readable from File AHK.
            if True:  # Both AHK families: user hotkeys belong only in Hotkeys/Apps.
                categories="const HOTKEY_CREATE_CATEGORIES=['Hotkeys','Apps','Features','Lib'];"
                if html.count(categories)!=1:
                    raise RuntimeError('Original destination category list changed')
                html=html.replace(categories,"const HOTKEY_CREATE_CATEGORIES=['Hotkeys','Apps'];",1)
                html=html.replace("const discovered=files.map(f=>f.split('/')[1]).filter(Boolean);",
                    "const discovered=files.map(f=>f.split('/')[1]).filter(x=>['Hotkeys','Apps'].includes(x));",1)
                html=html.replace("if(!f.toLowerCase().endsWith('.ahk'))return false;",
                    "if(!f.toLowerCase().endsWith('.ahk'))return false;\n      if(!/^AHK\\/(Hotkeys|Apps)\\//i.test(f))return false;",1)
                new_folder_options='''<option value="AHK/Features">AHK / Features</option>
              <option value="AHK/Lib">AHK / Lib</option>'''
                if html.count(new_folder_options)!=1:
                    raise RuntimeError('Original new-file folder options changed')
                html=html.replace(new_folder_options,'',1)
            # Familiar Windows path presentation; canonical POSIX values stay unchanged.
            html=html.replace('>AHK / Hotkeys</option>','>AHK\\Hotkeys</option>').replace('>AHK / Apps</option>','>AHK\\Apps</option>')
            old_new_file_contexts = "if(file==='__new__')return DATA.hotkey_new_file_contexts||['Global'];"
            if html.count(old_new_file_contexts) != 1:
                raise RuntimeError('Legacy new-file context selector changed')
            # E3-R2: use the builder's verified context choices for new files.
            # The backend independently checks exact existing contexts.
            html = html.replace(
                'Il file non esiste ancora: scegli esplicitamente Global oppure un contesto applicativo già riconosciuto.',
                'Per nuovi file scegli Global oppure un contesto applicativo già verificato.', 1)
            # E3: body scrolling must be frozen while the original
            # "Aggiungi contesto" dialog is open, but its own process list
            # remains independently scrollable on desktop and small screens.
            close_anchor="function closeContextModal(){\n  const modal=document.getElementById('contextModal');"
            open_anchor="function openContextModal(){\n  document.getElementById('contextAppSearch').value='';"
            if html.count(close_anchor)!=1 or html.count(open_anchor)!=1:
                raise RuntimeError('Original context modal lifecycle changed')
            html=html.replace(close_anchor,
                "function closeContextModal(){\n  window.__AHKMAP_CONTEXT_SCROLL_LOCK__(false);\n  const modal=document.getElementById('contextModal');",1)
            html=html.replace(open_anchor,
                "function openContextModal(){\n  window.__AHKMAP_CONTEXT_SCROLL_LOCK__(true);\n  document.getElementById('contextAppSearch').value='';",1)
            scroll_js='''<script>
(function(){
 let saved=null;
 window.__AHKMAP_CONTEXT_SCROLL_LOCK__=function(locked){
  if(locked){
    if(saved)return;
    saved={html:document.documentElement.style.overflow,body:document.body.style.overflow};
    document.documentElement.style.overflow='hidden';document.body.style.overflow='hidden';
  }else if(saved){
    document.documentElement.style.overflow=saved.html;document.body.style.overflow=saved.body;
    saved=null;
  }
 };
})();
</script>'''
            html=html.replace('</body>',scroll_js+'\n</body>',1)
            # Features/Lib may accept a new file, but their include order is
            # not safely inferred from the original project Main template.
            old_include_default = "document.getElementById('addHotkeyNewInclude').checked=folderSel.value!=='AHK/Lib';"
            if html.count(old_include_default) != 1:
                raise RuntimeError('Legacy new-file include default changed')
            html = html.replace(old_include_default,
                "document.getElementById('addHotkeyNewInclude').checked=!['AHK/Lib','AHK/Features'].includes(folderSel.value);", 1)
            # Pass the already selected trusted-model ID for customized new
            # keyboards. The original save call omits this field; in the new
            # project writer it is needed to check provenance on the server.
            keyboard_create_call = "source_id:keyboardEditorCreateMode?'':keyboardEditorOriginal.id,payload});"
            if html.count(keyboard_create_call) != 1:
                raise RuntimeError('Legacy customized keyboard save signature changed')
            html = html.replace(keyboard_create_call,
                "source_id:keyboardEditorCreateMode?'':keyboardEditorOriginal.id,"
                "template_id:keyboardEditorCreateMode?keyboardEditorCreateTemplateId:'',payload});",1)
            if v2_projection is None:
                # External hotstrings are writable only with a separate
                # source-bound proof, never through the canonical writer.
                replacements = (
                    ('    for(const s of items){\n      const selected=',
                     '    for(const s of items){\n      const canEditSnippet=s.source===DATA.snippets_file||s.external_owned===true;\n      const selected='),
                    ('<button class="snippetIconButton snippetEditButton" type="button"',
                     '<button class="snippetIconButton snippetEditButton" ${canEditSnippet?"":"disabled"} type="button"'),
                    ('<button class="snippetIconButton delete snippetDeleteButton" type="button"',
                     '<button class="snippetIconButton delete snippetDeleteButton" ${canEditSnippet?"":"disabled"} type="button"'),
                    ("  if(mode==='edit'&&!selected)return;",
                     "  if(mode==='edit'&&(!selected||(selected.source!==DATA.snippets_file&&!selected.external_owned)))return;"),
                    ("  if(!s||!DATA.snippets_file)return;",
                     "  if(!s||!DATA.snippets_file||(s.source!==DATA.snippets_file&&!s.external_owned))return;"),
                )
                for original, replacement in replacements:
                    original=original.replace('\\n','\n')
                    replacement=replacement.replace('\\n','\n')
                    if html.count(original)!=1:
                        raise RuntimeError('Original v1 Snippet ownership UI changed')
                    html=html.replace(original,replacement,1)
                html=html.replace('</style>',
                    '.snippetIconButton:disabled{opacity:.28;cursor:default;pointer-events:none}\n</style>',1)
            # Step 05.C13: only extend the SINGLE original preferences modal.
            # Both v1/v2 Map renderers receive precisely the same controls.
            editor_html='''<div class="modalField" id="generalEditorField">
  <label for="generalEditorValue" data-i18n="ui.editor.label">Editor codice predefinito</label>
  <div class="ahkmapEditorPicker"><input id="generalEditorValue" type="text" readonly value="Notepad">
    <button class="secondaryButton" id="generalEditorBrowse" type="button" data-i18n="ui.editor.browse">Sfoglia…</button>
    <button class="secondaryButton" id="generalEditorReset" type="button" data-i18n="ui.editor.reset">Predefinito</button>
  </div>
  <p class="settingsHint" id="generalEditorStatus" role="status" aria-live="polite"></p>
</div>'''
            ahk_html='''<div class="modalField" id="generalAhkField">
  <div class="ahkmapAhkRow" data-family="v1">
    <label for="generalAhkV1Value" data-i18n="ui.ahk.v1">Interprete AutoHotkey v1.1</label>
    <div class="ahkmapEditorPicker"><input id="generalAhkV1Value" type="text" readonly data-i18n-aria="ui.ahk.v1" aria-label="Interprete AutoHotkey v1.1">
      <button class="secondaryButton" type="button" id="generalAhkV1Browse" data-i18n="ui.editor.browse">Sfoglia…</button>
      <button class="secondaryButton" type="button" id="generalAhkV1Reset" data-i18n="ui.ahk.auto">Automatico</button>
    </div>
  </div>
  <div class="ahkmapAhkRow" data-family="v2">
    <label for="generalAhkV2Value" data-i18n="ui.ahk.v2">Interprete AutoHotkey v2.0</label>
    <div class="ahkmapEditorPicker"><input id="generalAhkV2Value" type="text" readonly data-i18n-aria="ui.ahk.v2" aria-label="Interprete AutoHotkey v2.0">
      <button class="secondaryButton" type="button" id="generalAhkV2Browse" data-i18n="ui.editor.browse">Sfoglia…</button>
      <button class="secondaryButton" type="button" id="generalAhkV2Reset" data-i18n="ui.ahk.auto">Automatico</button>
    </div>
  </div>
  <p class="settingsHint" id="generalAhkStatus" role="status" aria-live="polite"></p>
</div>'''
            editor_anchor='<div class="settingsCodePreview" id="generalCodeFontPreview">F13 &amp; ^!k::Send, Hello 123</div>'
            if html.count(editor_anchor)!=1:raise RuntimeError('Shared code-font preview markup changed')
            html=html.replace(editor_anchor,editor_anchor+'\n'+editor_html+'\n'+ahk_html,1)
            editor_css='''<style>
.ahkmapEditorPicker{display:flex;align-items:center;gap:8px;min-width:0;flex-wrap:wrap}
.ahkmapEditorPicker input{flex:1 1 145px;min-width:0;overflow:hidden;text-overflow:ellipsis}
.ahkmapEditorPicker button{flex:0 0 auto;white-space:nowrap}
/* One transient, fixed-position notice for BOTH settings pickers: never grows the modal. */
#generalEditorStatus,#generalAhkStatus{position:fixed;left:50%;bottom:22px;transform:translateX(-50%);width:max-content;max-width:min(520px,calc(100vw - 32px));box-sizing:border-box;z-index:1200;padding:10px 14px;margin:0;border:1px solid #52657b;border-radius:9px;background:#18232e;color:#cbd8e6;font-size:12px;line-height:1.5;overflow-wrap:anywhere;box-shadow:0 10px 30px rgba(0,0,0,.46);pointer-events:none;text-align:center}
#generalEditorStatus:empty,#generalAhkStatus:empty{display:none}
#generalEditorStatus.notice-error,#generalAhkStatus.notice-error{background:#391f24;border-color:#ad5965;color:#ffb3bc}
#generalEditorStatus.notice-success,#generalAhkStatus.notice-success{background:#17352b;border-color:#428568;color:#9ce7bc}
#generalEditorStatus.notice-info,#generalAhkStatus.notice-info{background:#202b36;border-color:#536579;color:#c1ccda}
#generalAhkField{margin:12px 0;gap:12px}
/* Same reset width across editor and interpreter pickers, even after translation. */
.ahkmapEditorPicker button:last-child{min-width:var(--ahkmap-reset-width,0px)}
.ahkmapAhkRow{display:flex;flex-direction:column;gap:6px;margin:0;min-width:0}
.ahkmapAhkRow>label{display:block;margin:0}


@media(max-width:390px){.ahkmapEditorPicker input{flex-basis:100%}}
</style>'''
            html=html.replace('</head>',editor_css+'</head>',1)
            # Identical settings surface in Home and both isolated Map families.
            # Keep the protected builder and all existing control IDs/handlers.
            settings_start = html.index('<div class="modalBackdrop" id="generalSettingsModal"')
            settings_end = html.index('</div>\n</div>\n<script>', settings_start) + len('</div>\n</div>')
            settings_markup = html[settings_start:settings_end]
            for old, new in (
                ('modalBox modalBoxSmall','modalBox modalBoxSmall ahkmapSettingsSurface'),
                ('class="modalHead"','class="modalHead settingsHead"'),
                ('class="modalClose"','class="modalClose settingsClose"'),
                ('class="modalField"','class="modalField settingsField"'),
                ('class="ahkmapEditorPicker"','class="ahkmapEditorPicker settingsPicker"'),
                ('class="settingsCodePreview"','class="settingsCodePreview settingsPreview"'),
                ('class="editorCheckRow"','class="editorCheckRow settingsCheck"'),
                ('class="modalActions"','class="modalActions settingsActions"'),
            ):
                settings_markup = settings_markup.replace(old,new)
            html = html[:settings_start]+settings_markup+html[settings_end:]
            shared_settings = (Path(__file__).resolve().parents[1] / 'ui' / 'shell.css').read_text(encoding='utf-8')
            shared_settings = shared_settings.split('/* BEGIN SHARED SETTINGS SURFACE */',1)[1].split('/* END SHARED SETTINGS SURFACE */',1)[0]
            html = html.replace('</head>','<style>'+shared_settings+'</style></head>',1)

            # Legacy text incorrectly said browser-only preferences. The shell stores
            # current settings in ignored data/settings.json. Keep only a genuine
            # browser-local fallback error; the normal stale tooltip is hidden.
            hint_code = """<script>
(function(){
 const hint=document.getElementById('generalSettingsHint');
 if(!hint)return;
 const update=()=>{hint.hidden=!generalSettingsStorageFailed;
   hint.textContent=generalSettingsStorageFailed?t('ui.settings.storage_failed'):'';};
 const originalApplyGeneralSettings=applyGeneralSettings;
 applyGeneralSettings=function(...args){originalApplyGeneralSettings(...args);update();};
 update();
})();
</script>"""
            html=html.replace('</body>',hint_code+'\n</body>',1)
            editor_listener='''<script>
// Fixed-position, non-layout-shifting feedback for editor and AHK pickers.
// Error/success/information notices expire after 5 seconds, even on cancel.
// Only known application-level picker errors are translated here. Preserve
// unexpected diagnostics verbatim for troubleshooting instead of guessing.
window.__AHKMAP_PICKER_ERROR__=function(message, picker, family){
 const raw=String(message||'');
 const rules=picker==='editor'?[
  [/Choose a text editor executable|Invalid source editor executable/i,'ui.editor.error_type'],
  [/Selected source editor executable is missing/i,'ui.editor.error_missing'],
  [/symlink or junction/i,'ui.editor.error_unsafe'],
  [/Windows.*picker failed|selection timed out|file picker is not available|selection is available only on Windows/i,'ui.editor.error_picker']
 ]:[
  [/Selected executable is not verified AutoHotkey/i,'ui.ahk.error_family'],
  [/AutoHotkey executable was not found/i,'ui.ahk.error_missing'],
  [/version metadata missing|invalid version resource|invalid signature|Cannot verify AutoHotkey executable/i,'ui.ahk.error_identity'],
  [/symlink or junction|local absolute AutoHotkey/i,'ui.ahk.error_unsafe'],
  [/Windows.*picker|selection timed out|picker is available only on Windows/i,'ui.ahk.error_picker']
 ];
 for(const [pattern,key] of rules)if(pattern.test(raw)){
  const translated=t(key);
  return picker==='ahk'&&key==='ui.ahk.error_family'
   ?translated.replace('{family}',family==='v1'?'v1.1':'v2') :translated;
 }
 return raw;
};
// One gate across editor, v1 and v2; the original settings modal is not
// dismissible until the native picker returns (including Cancel/error).
window.__AHKMAP_PICKER_GATE__=(function(){
 const modal=document.getElementById('generalSettingsModal');
 let current=null, controls=[];
 function begin(kind){
  if(current)return false;
  current=kind;
  controls=Array.from(modal.querySelectorAll('button,input,select')).map(el=>[el,el.disabled]);
  for(const [el] of controls)el.disabled=true;
  modal.setAttribute('aria-busy','true');
  return true;
 }
 function end(kind){
  if(current!==kind)return false;
  current=null;
  for(const [el,disabled] of controls)el.disabled=disabled;
  controls=[];modal.removeAttribute('aria-busy');
  return true;
 }
 // The original Map closes General Settings on Esc and backdrop clicks.
 // Capture both BEFORE its handlers (the builder itself remains unchanged).
 window.addEventListener('keydown',event=>{
  if(current&&event.key==='Escape'){
   event.preventDefault();event.stopImmediatePropagation();
  }
 },true);
 modal.addEventListener('click',event=>{
  if(current){event.preventDefault();event.stopImmediatePropagation();}
 },true);
 return {begin,end,pending:()=>current!==null};
})();
window.__AHKMAP_SETTINGS_NOTICE__=(function(){
 const ids=['generalEditorStatus','generalAhkStatus'];
 const timers=new Map();
 return function(id,message,kind='info'){
  for(const key of ids){const node=document.getElementById(key);
    if(!node)continue;
    clearTimeout(timers.get(key));node.textContent='';node.className='settingsHint';
  }
  const node=document.getElementById(id);if(!node||!message)return;
  node.classList.add('notice-'+(kind==='error'?'error':kind==='success'?'success':'info'));
  node.textContent=message;
  if(window.__AHKMAP_PICKER_GATE__.pending())return; // Keep waiting notice visible.
  timers.set(id,setTimeout(()=>{node.textContent='';node.className='settingsHint';timers.delete(id)},5000));
 };
})();
(function(){
 const input=document.getElementById('generalEditorValue');
 const browse=document.getElementById('generalEditorBrowse');
 const reset=document.getElementById('generalEditorReset');
 const pickerModal=document.getElementById('generalSettingsModal');
 const resets=[reset,document.getElementById('generalAhkV1Reset'),document.getElementById('generalAhkV2Reset')];
 function alignResetButtons(){
   if(!pickerModal.classList.contains('on'))return;
   // Remove previous minimum before measuring the current translated labels.
   pickerModal.style.removeProperty('--ahkmap-reset-width');
   const width=Math.ceil(Math.max(...resets.map(b=>b.getBoundingClientRect().width)));
   if(width>0)pickerModal.style.setProperty('--ahkmap-reset-width',width+'px');
 }
 new MutationObserver(alignResetButtons).observe(pickerModal,{attributes:true,attributeFilter:['class']});
 const resetLabels=new MutationObserver(alignResetButtons);
 for(const b of resets)resetLabels.observe(b,{childList:true,characterData:true,subtree:true});
 if(document.fonts?.ready)document.fonts.ready.then(alignResetButtons);

 const status=document.getElementById('generalEditorStatus');
 const show=name=>{input.value=name||t('ui.editor.default');input.title=input.value};
 const gate=window.__AHKMAP_PICKER_GATE__;
 browse.addEventListener('click',()=>{if(!gate.begin('editor'))return;window.__AHKMAP_SETTINGS_NOTICE__('generalEditorStatus',t('ui.editor.choosing'),'info');window.parent.postMessage({app:'AutoHotkeyMap',action:'editor-choose'},'*')});
 reset.addEventListener('click',()=>{if(!gate.begin('editor'))return;window.__AHKMAP_SETTINGS_NOTICE__('generalEditorStatus','','info');window.parent.postMessage({app:'AutoHotkeyMap',action:'editor-reset'},'*')});
 window.addEventListener('message',event=>{
  if(event.source!==window.parent||event.data?.app!=='AutoHotkeyMap')return;
  const data=event.data;
  if(data.action==='preferences-sync')show(typeof data.editorName==='string'?data.editorName:null);
  if(data.action==='editor-status'&&gate.end('editor')){
    show(typeof data.editorName==='string'?data.editorName:null);
    window.__AHKMAP_SETTINGS_NOTICE__('generalEditorStatus',data.error?window.__AHKMAP_PICKER_ERROR__(data.error,'editor'): (data.cancelled?t('ui.editor.cancelled'):t('ui.editor.saved')),data.error?'error':data.cancelled?'info':'success');
  }
 });
 show(null);
})();
// C16: same original Preferences modal, two independent AHK family selectors.
(function(){
 const families=['v1','v2'];
 const rows=Object.fromEntries(families.map(f=>{
  const tag=f.toUpperCase();
  return [f,{input:document.getElementById('generalAhk'+tag+'Value'),
    browse:document.getElementById('generalAhk'+tag+'Browse'),
    reset:document.getElementById('generalAhk'+tag+'Reset')}];
 }));
 const status=document.getElementById('generalAhkStatus');
 const gate=window.__AHKMAP_PICKER_GATE__;
 let names={v1:null,v2:null};
 const show=(f,name)=>{
  names[f]=name;const text=name||t('ui.ahk.detect');rows[f].input.value=text;rows[f].input.title=text;
 };
 document.getElementById('generalLanguage').addEventListener('change',()=>{
   queueMicrotask(()=>families.forEach(f=>show(f,names[f])));
 });
 families.forEach(f=>{
  rows[f].browse.addEventListener('click',()=>{
   if(!gate.begin('ahk:'+f))return;window.__AHKMAP_SETTINGS_NOTICE__('generalAhkStatus',t('ui.editor.choosing'),'info');
   window.parent.postMessage({app:'AutoHotkeyMap',action:'ahk-choose',family:f},'*');
  });
  rows[f].reset.addEventListener('click',()=>{
   if(!gate.begin('ahk:'+f))return;window.__AHKMAP_SETTINGS_NOTICE__('generalAhkStatus','','info');
   window.parent.postMessage({app:'AutoHotkeyMap',action:'ahk-reset',family:f},'*');
  });
 });
 window.addEventListener('message',event=>{
  if(event.source!==window.parent||event.data?.app!=='AutoHotkeyMap')return;
  const data=event.data;
  if(data.action==='preferences-sync'){
   families.forEach(f=>show(f,data.ahkNames?.[f]||null));
  }
  if(data.action==='ahk-status'&&families.includes(data.family)&&gate.end('ahk:'+data.family)){
   show(data.family,data.name||null);
   window.__AHKMAP_SETTINGS_NOTICE__('generalAhkStatus',data.error?window.__AHKMAP_PICKER_ERROR__(data.error,'ahk',data.family): (data.cancelled?t('ui.editor.cancelled'):t('ui.ahk.saved')),data.error?'error':data.cancelled?'info':'success');
  }
 });
 families.forEach(f=>show(f,null));
})();
</script>'''
            html=html.replace('</body>',editor_listener+'</body>',1)
            # Step 05.C12: the ORIGINAL Snippet modal keeps its layout, but
            # linked external files are never offered as a writable section.
            # Both AHK families default to the unsectioned canonical group.
            common_edits=(
                ("  const sections=snippetSectionsInOrder();\n  sel.innerHTML='';",
                 "  const sourceGroups=DATA.snippet_source_groups||{};\n  const sections=snippetSectionsInOrder().filter(s=>!Object.hasOwn(sourceGroups,s));\n  if(!sections.includes('Senza sezione'))sections.unshift('Senza sezione');\n  sel.innerHTML='';"),
                ("  if(allowEmpty){\n    const empty=document.createElement('option');\n    empty.value='';\n    empty.textContent='(Scegli sezione)';\n    sel.appendChild(empty);\n  }",
                 "  // No empty placeholder: the unsectioned canonical group is valid."),
                ("    opt.textContent=section;",
                 "    opt.textContent=section==='Senza sezione'?t('ui.snippets.no_section'):section;"),
                ("  else if(allowEmpty)sel.value='';",
                 "  else if(allowEmpty)sel.value='Senza sezione';"),
                ("        <b>${esc(section)}</b>",
                 "        ${Object.hasOwn(DATA.snippet_source_groups||{},section) ? `<button type=\"button\" class=\"sourceLink snippetSourceGroup\" data-source-file=\"${esc(DATA.snippet_source_groups[section])}\" title=\"${esc(t('ui.snippets.open_source'))}\">${esc(section)}</button>` : `<b>${esc(section==='Senza sezione'?t('ui.snippets.no_section'):section)}</b>`}"),
                ("  container.querySelectorAll('.snippetItem').forEach(el=>{",
                 "  container.querySelectorAll('.snippetSourceGroup').forEach(button=>{\n    button.addEventListener('click',event=>{\n      event.stopPropagation();\n      window.parent.postMessage({app:'AutoHotkeyMap',action:'source-open',file:button.dataset.sourceFile},'*');\n    });\n  });\n  container.querySelectorAll('.snippetItem').forEach(el=>{"),
            )
            for old,new in common_edits:
                old=old.replace('\\n','\n');new=new.replace('\\n','\n')
                if html.count(old)!=1:raise RuntimeError('Shared Snippet UI contract changed: '+old[:70])
                html=html.replace(old,new,1)
            html=html.replace('</style>', '''
.snippetSourceGroup{border:0;background:transparent;font:inherit;font-size:12px;font-weight:700;letter-spacing:.04em;cursor:pointer;padding:0;text-align:left;overflow-wrap:anywhere;text-decoration:underline;text-underline-offset:3px}
.snippetSourceGroup:hover{background:transparent;color:#b8dcff}
.snippetSourceGroup:focus-visible{outline:2px solid #8a9cff;outline-offset:3px;border-radius:2px}
</style>''',1)
            if v2_projection is not None:
                # The historical modal remains intact, but its old private-v1
                # file label would misidentify the v2 managed source.
                editor_note='<div class="sub" data-i18n="ui.static.3e28394b94">Le modifiche vengono scritte direttamente nel file base.</div>'
                delete_note='<div class="sub" data-i18n="ui.static.2e653d2f00">L\'operazione modifica direttamente il file base.</div>'
                if html.count(editor_note)!=1 or html.count(delete_note)!=1:
                    raise RuntimeError('Original Snippet modal help text changed')
                html=html.replace(editor_note,'<div class="sub" id="ahkmap-v2-snippet-help"></div>',1)
                html=html.replace(delete_note,'<div class="sub" id="ahkmap-v2-snippet-delete-help"></div>',1)
                # Patch ONLY the disposable HTML. Do not fork or modify the
                # established Snippet editor. Unmanaged v2 records are listed
                # in that same tab but never receive editable controls.
                v2_ui_edits = (
                    ("  button.disabled=snippetOperationPending;",
                     "  button.disabled=snippetOperationPending || Boolean(DATA.v2_index && !DATA.v2_managed_hotstrings?.writable);"),
                    ("    for(const s of items){\n      const selected=",
                     "    for(const s of items){\n      const canEditSnippet=s.external_owned===true||Boolean(DATA.v2_managed_hotstrings?.writable && s.source===DATA.v2_managed_hotstrings.source && DATA.v2_managed_hotstrings.owned.includes(s.trigger));\n      const selected="),
                    ('<button class="snippetIconButton snippetEditButton" type="button"',
                     '<button class="snippetIconButton snippetEditButton" ${canEditSnippet?"":"disabled"} type="button"'),
                    ('<button class="snippetIconButton delete snippetDeleteButton" type="button"',
                     '<button class="snippetIconButton delete snippetDeleteButton" ${canEditSnippet?"":"disabled"} type="button"'),
                    ("  if(!DATA.snippets_file||snippetOperationPending)return;",
                     "  if(!DATA.snippets_file||snippetOperationPending||(mode==='add'&&!DATA.v2_managed_hotstrings?.writable))return;"),
                    ("  if(mode==='edit'&&!selected)return;",
                     "  if(mode==='edit'&&(!selected||(!selected.external_owned&&(!DATA.v2_managed_hotstrings?.writable||selected.source!==DATA.v2_managed_hotstrings.source||!DATA.v2_managed_hotstrings.owned.includes(selected.trigger)))))return;"),
                    ("  if(!s||!DATA.snippets_file)return;",
                     "  if(!s||!DATA.snippets_file||(!s.external_owned&&(!DATA.v2_managed_hotstrings?.writable||s.source!==DATA.v2_managed_hotstrings.source||!DATA.v2_managed_hotstrings.owned.includes(s.trigger))))return;"),
                )
                for original, replacement in v2_ui_edits:
                    original=original.replace('\\n','\n')
                    replacement=replacement.replace('\\n','\n')
                    if html.count(original)!=1:
                        raise RuntimeError('Original snippet UI changed; refusing v2 editor integration')
                    html=html.replace(original,replacement,1)
                # Same original Snippet type dropdown, now backed by a distinct
                # v2 script-action writer with bounded canonical source parsing.
                anchor="  updateNewSnippetSectionVisibility();\n}\n\nfunction updateNewSnippetSectionVisibility(){".replace('\\n','\n')
                patch='''  updateNewSnippetSectionVisibility();
  if(DATA.v2_index){
    // Both literal replacements and bounded v2 action bodies use the
    // original editor, but only uniquely writer-owned entries are editable.
  }
}

function updateNewSnippetSectionVisibility(){'''
                if html.count(anchor)!=1:raise RuntimeError('Snippet section selection contract changed')
                html=html.replace(anchor,patch,1)
                # Disabled icons stay visually unobtrusive and never react.
                html=html.replace('</style>', '''
.snippetIconButton:disabled{opacity:.28;cursor:default;pointer-events:none}
.snippetIconButton:disabled:hover{background:#17212c;border-color:#405268;color:#cbd8e6}
</style>''',1)
            # Imported snippets keep their original group/file, never move to Base.
            snippet_patches=(
                ("  populateSnippetSectionSelect(source?.section||'',mode==='add');", """  populateSnippetSectionSelect(source?.section||'',mode==='add');
  const sectionSelect=document.getElementById('snippetSection');
  if(source?.external_owned){
    sectionSelect.replaceChildren(new Option(source.section,source.section));
    sectionSelect.value=source.section;
    updateNewSnippetSectionVisibility();
  }
  sectionSelect.disabled=Boolean(source?.external_owned);
  const help=document.querySelector('#snippetEditorModal .modalHead .sub');
  if(help){
    help.textContent=source?.external_owned?t('ui.source')+': '+source.source:t('ui.static.3e28394b94');
  }"""),
                ("  modal.querySelectorAll('input,select,textarea').forEach(el=>{el.disabled=busy});\n  document.getElementById('snippetEditorSave')", "  modal.querySelectorAll('input,select,textarea').forEach(el=>{el.disabled=busy||(el.id==='snippetSection'&&Boolean(editingSnippetOriginal?.external_owned))});\n  document.getElementById('snippetEditorSave')"),
                ("  pendingDeleteSnippet={...s};", """  pendingDeleteSnippet={...s};
  const help=document.querySelector('#snippetDeleteModal .modalHead .sub');
  if(help){
    help.textContent=s.external_owned?t('ui.source')+': '+s.source:t('ui.static.2e653d2f00');
  }"""),
            )
            for original,replacement in snippet_patches:
                if html.count(original)!=1:raise RuntimeError('External snippet modal contract changed')
                html=html.replace(original,replacement,1)
            # Extend the original modal only; section names remain Base metadata,
            # external destinations are resolved through the source ownership map.
            snippet_destinations = (
                ("  const add=document.createElement('option');\n  add.value='__new__';", """  if(allowEmpty){
    const files=Object.keys(sourceGroups).filter(label=>DATA.external_snippet_sources?.[sourceGroups[label]])
      .sort((a,b)=>a.localeCompare(b,undefined,{sensitivity:'base'}));
    for(const label of files){const opt=new Option(label,label);opt.dataset.externalSource=sourceGroups[label];sel.appendChild(opt);}
  }
  const separator=new Option('────────────','__separator__');separator.disabled=true;sel.appendChild(separator);
  const add=document.createElement('option');
  add.value='__new__';"""),
                ("  add.textContent='+ Nuova sezione…';\n  sel.appendChild(add);", """  add.textContent='+ '+t('ui.new_section')+'…';
  sel.appendChild(add);
  if(allowEmpty){const opt=new Option('+ '+t('ui.snippets.new_file')+'…','__new_file__');opt.dataset.newFile='1';sel.appendChild(opt);}"""),
                ("  const isNew=document.getElementById('snippetSection').value==='__new__';\n  document.getElementById('snippetNewSectionWrap').style.display=isNew?'flex':'none';", """  const select=document.getElementById('snippetSection');
  const value=select.value;
  const isFile=select.selectedOptions[0]?.dataset.newFile==='1';
  const isNew=value==='__new__'||isFile;
  document.getElementById('snippetNewSectionWrap').style.display=isNew?'flex':'none';
  document.querySelector('label[for=snippetNewSection]').textContent=t(isFile?'ui.snippets.new_file':'ui.new_section');
  const field=document.getElementById('snippetNewSection');
  field.placeholder='';
  const wrap=field.parentElement;
  if(wrap.classList.contains('snippetFilenameControl')){
    wrap.classList.toggle('ahkmapFilenameWrap',isFile);
    wrap.querySelector('.ahkmapFilenameSuffix').style.display=isFile?'':'none';
    if(isFile)field.value=field.value.replace(/\\.ahk$/i,'').replace(/\\./g,'');
  }
  const help=document.querySelector('#snippetEditorModal .modalHead .sub');
  const source=editingSnippetOriginal?.external_owned?editingSnippetOriginal.source:select.selectedOptions[0]?.dataset.externalSource;
  if(help)help.textContent=source?t('ui.source')+': '+source:isFile?t('ui.snippets.new_file_hint'):t('ui.static.3e28394b94');"""),
                ("  if(sel.value==='__new__')return document.getElementById('snippetNewSection').value.trim();", "  if(sel.value==='__new__')return document.getElementById('snippetNewSection').value.trim();\n  if(sel.value==='__new_file__')return '__new_file__';"),
                ("    // The GUI changes only after the handler has written and re-read Snippets.ahk.", """    const destination=document.getElementById('snippetSection').selectedOptions[0]?.dataset;
    if(!original&&(destination?.newFile==='1'||destination?.externalSource)){
      setSnippetEditorBusy(false);
      closeSnippetEditor(true);
      setSnippetStatus(`✓ ${ack.message||''}`,'success');
      window.parent.postMessage({app:'AutoHotkeyMap',action:'map-refresh',tab:'snippets',quiet:true},'*');
      return;
    }
    // The GUI changes only after the handler has written and re-read Snippets.ahk."""),
            )
            for old,new in snippet_destinations:
                if html.count(old)!=1:raise RuntimeError('Snippet destination UI contract changed: '+old[:60])
                html=html.replace(old,new,1)
            html=html.replace('</style>', '#snippetEditorModal #snippetSection:disabled{opacity:.5;cursor:not-allowed;pointer-events:none;color:var(--muted)}\n</style>',1)
            # The document must never launch Windows protocol handlers, even when
            # the user already registered the old private ahkmap:// handler.
            html = html.replace('autohotkey-map://', '#preview-disabled-')
            html = html.replace('ahkmap://', '#preview-disabled-')
            # Shared v1.1/v2 protection against redundant native output.
            # Attach native *profile* values to the four existing inputs; the
            # legacy keycap/labels/geometries remain completely unchanged.
            native_input_anchor="    input.type='text';input.maxLength=64;input.value=override;input.placeholder=t('ui.output.no_override');"
            native_input_patch=(native_input_anchor+"\n    input.dataset.nativeKnown=typeof native[field]==='string' && native[field].length>0?'1':'0';"+
                "\n    input.dataset.nativeValue=input.dataset.nativeKnown==='1'?native[field]:'';")
            if html.count(native_input_anchor)!=1:
                raise RuntimeError('Original four-corner profile-native editor changed')
            html=html.replace(native_input_anchor,native_input_patch,1)
            duplicate_anchor="  values.custom=custom;\n  setOutputEditorBusy(true"
            duplicate_patch="""  values.custom=custom;
  // Compare exactly to the actual active input profile, not the key label.
  // NFC is Unicode canonically equivalent; case and layer remain distinct.
  for(const input of document.querySelectorAll('#outputEditorFields input')){
    if(input.dataset.nativeKnown!=='1')continue;
    const entered=values[input.dataset.layer]||'';
    const baseline=input.dataset.nativeValue||'';
    if(entered && entered.normalize('NFC')===baseline.normalize('NFC')){
      setBackendMessage('outputEditorStatus',
        t('ui.output.same_native',{layer:input.dataset.layer,value:baseline}),'nativeWarning');
      input.focus();input.select();return;
    }
  }
  setOutputEditorBusy(true"""
            if html.count(duplicate_anchor)!=1:
                raise RuntimeError('Original four-corner output save contract changed')
            html=html.replace(duplicate_anchor,duplicate_patch,1)
            if html.count('#outputEditorStatus.resetHint{color:#dfa963}')!=1:
                raise RuntimeError('Original output feedback style changed')
            html=html.replace('#outputEditorStatus.resetHint{color:#dfa963}',
                '#outputEditorStatus.resetHint{color:#dfa963}#outputEditorStatus.nativeWarning{color:#ebc363}',1)
            # Shared, localized output-save feedback, without rewriting the
            # original builder or changing the existing v1 writer contract.
            output_success="`✓ ${ack.message||'Output salvati.'}`"
            assert html.count(output_success)==1, 'Original output ACK signature changed'
            html=html.replace(output_success,"`✓ ${t('ui.output.saved')}`",1)
            output_value_check="if(value.length>64"
            assert html.count(output_value_check)==1, 'Original output value validation changed'
            html=html.replace(output_value_check,
                r"if(DATA.v2_index&&/[\u0085\u2028\u2029]/.test(value)){setBackendMessage('outputEditorStatus',t('ui.output.v2_text_restricted'),'error');return;}"+"\n    "+output_value_check,1)
            # The original editor calls its protocol BEFORE polling an ACK.
            # Rewriting the scheme alone made unsupported writes look frozen for
            # 60 seconds; the user could also be left with busy/disabled controls.
            # Only verified edit/delete/add-to-existing/add-new operations for static hotkeys reach the new
            # project writer. Other legacy protocol operations are rejected
            # with immediate ACK; the legacy builder stays byte-identical.
            action_call = 'window.location.href=actionProtocolUri('
            snippet_call = 'window.location.href=snippetProtocolUri('
            if html.count(action_call) != 18 or html.count(snippet_call) != 2:
                raise RuntimeError('Legacy protocol actions changed; preview safety guard needs review')
            html = html.replace(action_call, 'window.__AHKMAP_PREVIEW_ACTION__(')
            html = html.replace(snippet_call, 'window.__AHKMAP_PREVIEW_SNIPPET__(')
            # The bridge has no direct network access. Parent validates its
            # current project and forwards only explicitly allowlisted hotkey requests.
            guard = '''<script>
(function(){
  const messages={
    'it':'Anteprima in sola lettura: il salvataggio non è ancora disponibile.',
    'en':'Read-only preview: saving is not available yet.',
    'de':'Schreibgeschützte Vorschau: Speichern ist noch nicht verfügbar.',
    'fr':'Aperçu en lecture seule : l’enregistrement n’est pas encore disponible.',
    'es':'Vista previa de solo lectura: aún no se puede guardar.',
    'pt':'Prévia somente leitura: ainda não é possível salvar.',
    'ru':'Предпросмотр только для чтения: сохранение пока недоступно.',
    'pl':'Podgląd tylko do odczytu: zapisywanie jest jeszcze niedostępne.',
    'ja':'読み取り専用プレビュー：保存はまだ利用できません。',
    'ko':'읽기 전용 미리보기: 저장 기능은 아직 사용할 수 없습니다.',
    'zh':'只读预览：目前尚不支持保存。'
  };
  function refuse(params){
    const id=params && params.request_id;
    const language=((typeof generalSettings!=='undefined'&&generalSettings.language)||document.documentElement.lang||navigator.language||'en').slice(0,2).toLowerCase();
    const message=messages[language]||messages.en;
    // The existing legacy ACK callback resets all affected busy controls.
    if(typeof id==='string' && /^[a-zA-Z0-9_-]{1,128}$/.test(id)){
      window.__AHKMAP_ACTION_ACKS__=window.__AHKMAP_ACTION_ACKS__||{};
      window.__AHKMAP_ACTION_ACKS__[id]={request_id:id,ok:false,message};
    }
    let notice=document.getElementById('ahkmap-preview-refusal');
    if(!notice){
      notice=document.createElement('div');
      notice.id='ahkmap-preview-refusal';
      notice.setAttribute('role','status');
      notice.style.cssText='position:fixed;bottom:18px;left:50%;transform:translateX(-50%);max-width:min(90vw,520px);padding:12px 16px;border:1px solid #a87338;border-radius:9px;background:#2d2119;color:#ffe1b6;font:13px Inter,Segoe UI,Arial,sans-serif;text-align:center;z-index:2147483647;pointer-events:none;box-shadow:0 8px 28px #0009';
      document.body.appendChild(notice);
    }
    notice.textContent=message;
    clearTimeout(window.__AHKMAP_PREVIEW_NOTICE_TIMER__);
    window.__AHKMAP_PREVIEW_NOTICE_TIMER__=setTimeout(()=>notice.remove(),4500);
  }
  // The original four-corner output editor (including custom layer fields)
  // sends one atomic operation. No file paths or AHK runtime commands cross
  // the opaque iframe boundary. The server resolves physical_id afresh.
  const outputInFlight=new Set();
  function sendKeymapsOutput(params){
    // Both families use the original four-corner editor. AHK v2 has its
    // OWN backend writer, with separately verified on-disk physical identity.
    if(DATA.v2_index && DATA.v2_managed_outputs?.writable!==true){refuse(params);return;}
    const id=params?.request_id;
    const active=DATA.active_devices?.keyboard;
    const hash=DATA.keymap_editor?.keyboard_layout_hash;
    if(typeof id!=='string'||!/^[a-zA-Z0-9_-]{1,128}$/.test(id)||
       outputInFlight.has(id)||typeof params?.physical_id!=='string'||
       !/^[A-Za-z0-9_.-]{1,80}$/.test(params.physical_id)||
       typeof params?.payload!=='string'||params.payload.length>24000||
       typeof params?.source_file_hash!=='string'||
       params.source_file_hash!==DATA.keymap_editor?.file_hash||
       typeof active!=='string'||!active||
       typeof hash!=='string'||!/^[a-fA-F0-9]{64}$/.test(hash)){
      refuse(params);return;
    }
    outputInFlight.add(id);
    window.parent.postMessage({app:'AutoHotkeyMap',action:'keymap-output-write',params:{
      request_id:id,physical_id:params.physical_id,keyboard_id:active,
      keyboard_layout_hash:hash,source_file_hash:params.source_file_hash,
      payload:params.payload,
      ...(DATA.v2_index?{main_sha256:DATA.v2_managed_outputs.main_sha256,
        custom_sha256:DATA.v2_managed_custom_outputs?.source_sha256??null,
        custom_layer_sha256:DATA.v2_managed_custom_layers?.source_sha256??null}:{}),
      family:DATA.v2_index?'v2':'v1'
    }},'*');
  }
  window.addEventListener('message',event=>{
    if(event.source!==window.parent)return;
    const data=event.data;
    if(!data||data.app!=='AutoHotkeyMap'||data.action!=='keymap-output-result'||
       typeof data.request_id!=='string'||!outputInFlight.has(data.request_id))return;
    outputInFlight.delete(data.request_id);
    window.__AHKMAP_ACTION_ACKS__=window.__AHKMAP_ACTION_ACKS__||{};
    window.__AHKMAP_ACTION_ACKS__[data.request_id]={request_id:data.request_id,
      ok:data.ok===true,message:String(data.message||'').slice(0,320)};
    if(data.ok===true&&/^[a-f0-9]{64}$/.test(data.new_hash||''))
      DATA.keymap_editor.file_hash=data.new_hash;
  });
  const layoutInFlight=new Set();
  // Existing project layouts only. The browser never chooses the target
  // path, including for deletion; the backend validates identity and hash.
  function sendExistingLayout(action,params){
    const id=params?.request_id;
    const kind=action==='layout-save'?'keyboard':'mouse';
    const relative=DATA.active_layout_files?.[kind];
    const folder='Hardware/Layouts/'+(kind==='keyboard'?'Keyboards':'Mice')+'/';
    const hash=kind==='keyboard'?DATA.keymap_editor?.keyboard_layout_hash:DATA.mouse_layout_hash;
    const active=DATA.active_devices?.[kind];
    if(!['save','save-as'].includes(params?.mode)||!relative?.startsWith(folder)||
       params?.source_id!==active||!params?.payload||
       typeof hash!=='string'||!(/^[a-fA-F0-9]{64}$/.test(hash))||
       !relative.endsWith('.json')||typeof id!=='string'||
       !/^[-_a-zA-Z0-9]{1,128}$/.test(id)||layoutInFlight.has(id)){
      refuse(params);return;
    }
    layoutInFlight.add(id);
    window.parent.postMessage({app:'AutoHotkeyMap',action:'layout-write',params:{
      request_id:id,kind,mode:params.mode,source_id:active,source_hash:hash,payload:params.payload
    }},'*');
  }
  // Creation from the original keyboard/mouse model dialogs: the shell
  // chooses the CURRENT project, while the backend resolves trusted templates
  // from its own read-only defaults. Browser-supplied paths are ignored.
  function sendNewLayout(kind,params){
    const id=params?.request_id;
    const tId=params?.template_id;
    if((kind!=='keyboard'&&kind!=='mouse')||typeof id!=='string'||
       !/^[-_a-zA-Z0-9]{1,128}$/.test(id)||layoutInFlight.has(id)||
       typeof tId!=='string'||!/^[-a-zA-Z0-9._]{1,80}$/.test(tId)){
      refuse(params);return;
    }
    const data={request_id:id,kind,template_id:tId};
    if(kind==='mouse'){
      if(typeof params.template_hash!=='string'||!(/^[a-f0-9]{64}$/i.test(params.template_hash))||
         typeof params.payload!=='string'){refuse(params);return;}
      data.template_hash=params.template_hash;
      data.payload=params.payload;
    }else if(typeof params.payload==='string'){
      data.payload=params.payload;
    }else{
      if(typeof params.profile_id!=='string'||typeof params.layout_id!=='string'||
         typeof params.name!=='string'){refuse(params);return;}
      if(params.modifier_style!==undefined&&!['windows','mac','linux','windows_symbols','mac_text','linux_symbols'].includes(params.modifier_style)){refuse(params);return;}
      data.modifier_style=params.modifier_style??'windows';
      data.profile_id=params.profile_id;
      data.layout_id=params.layout_id;
      data.name=params.name;
    }
    layoutInFlight.add(id);
    window.parent.postMessage({app:'AutoHotkeyMap',action:'layout-create-write',params:data},'*');
  }
  window.addEventListener('message',event=>{
    if(event.source!==window.parent)return;
    const data=event.data;
    if(!data||data.app!=='AutoHotkeyMap'||data.action!=='layout-result'||
       typeof data.request_id!=='string'||!layoutInFlight.has(data.request_id))return;
    layoutInFlight.delete(data.request_id);
    window.__AHKMAP_ACTION_ACKS__=window.__AHKMAP_ACTION_ACKS__||{};
    window.__AHKMAP_ACTION_ACKS__[data.request_id]={request_id:data.request_id,
      ok:data.ok===true,message:String(data.message||'').slice(0,320)};
  });
  // Project-scoped active-device selection. The legacy selector may only
  // request an ID already present in this rendered project's device catalog.
  const selectedDeviceRequests=new Set();
  window.addEventListener('message',event=>{
    if(event.source!==window.parent)return;
    const data=event.data;
    if(data?.app!=='AutoHotkeyMap'||data.action!=='device-select-result'||
       typeof data.request_id!=='string'||!selectedDeviceRequests.has(data.request_id))return;
    selectedDeviceRequests.delete(data.request_id);
    window.__AHKMAP_ACTION_ACKS__=window.__AHKMAP_ACTION_ACKS__||{};
    window.__AHKMAP_ACTION_ACKS__[data.request_id]={request_id:data.request_id,
      ok:data.ok===true,message:String(data.message||'').slice(0,320)};
  });
  // E2: read-only process enumeration and transactional context creation.
  // The legacy modal and its ACK/polling code are unchanged. No protocol
  // navigation and no project/file path chosen by the sandboxed iframe.
  const contextRequests=new Map();
  let contextMainHash=null;
  let visibleContextExes=new Set();
  window.addEventListener('message',event=>{
    if(event.source!==window.parent)return;
    const data=event.data;
    if(!data||data.app!=='AutoHotkeyMap'||
       !['context-apps-result','new-context-result'].includes(data.action))return;
    const id=data.request_id;
    const expected=data.action==='context-apps-result'?'list':'create';
    if(typeof id!=='string'||contextRequests.get(id)!==expected)return;
    contextRequests.delete(id);
    const ok=data.ok===true;
    if(expected==='list'){
      contextMainHash=ok&&/^[a-f0-9]{64}$/.test(data.main_hash||'')?data.main_hash:null;
      visibleContextExes=new Set(ok&&Array.isArray(data.apps)?
        data.apps.map(x=>String(x.exe||'').toLowerCase()):[]);
    }else{
      contextMainHash=null;
      visibleContextExes.clear();
    }
    window.__AHKMAP_ACTION_ACKS__=window.__AHKMAP_ACTION_ACKS__||{};
    window.__AHKMAP_ACTION_ACKS__[id]={request_id:id,ok,
      message:String(data.message||'').slice(0,1024),
      ...(expected==='list'?{apps:ok&&Array.isArray(data.apps)?data.apps:[]}:{}),
      ...(expected==='create'&&ok&&typeof data.file==='string'?{file:data.file}:{}),
      ...(data.existing===true?{existing:true,existing_files:data.existing_files||[]}:{})};
  });
  const inFlight=new Set();
  // Only verified static hotkey edit/delete/add-existing/add-new operations
  // may reach the project writer. Other legacy actions are still denied.
  window.__AHKMAP_PREVIEW_ACTION__=function(action,params){
    if(action==='context-apps'||action==='new-context'){
      const id=params?.request_id;
      if(typeof id!=='string'||!/^[-_a-zA-Z0-9]{1,128}$/.test(id)||
         contextRequests.has(id)){refuse(params);return;}
      if(action==='context-apps'){
        contextMainHash=null;visibleContextExes.clear();
        contextRequests.set(id,'list');
        window.parent.postMessage({app:'AutoHotkeyMap',action:'context-apps-request',
          request_id:id},'*');
      }else{
        const exe=params?.exe,name=params?.name;
        if(!contextMainHash||typeof exe!=='string'||
           !visibleContextExes.has(exe.toLowerCase())||
           typeof name!=='string'||!/^[A-Za-z0-9][A-Za-z0-9_-]{0,78}(?:\\.ahk)?$/.test(name)){
          refuse(params);return;
        }
        contextRequests.set(id,'create');
        window.parent.postMessage({app:'AutoHotkeyMap',action:'new-context-request',params:{
          request_id:id,exe,name,main_hash:contextMainHash
        }},'*');
      }
      return;
    }
    // The legacy gear first requests a filesystem catalog refresh, before it
    // opens the configurator. The project preview has a fixed, isolated input
    // snapshot, so acknowledge ONLY that existing in-memory snapshot. A new
    // Map render is required to discover externally added layout files. No
    // writer or legacy Windows protocol is involved in this read-only ACK.
    if(action==='device-refresh'){
      const id=params?.request_id;
      if(typeof id==='string' && /^[-_a-zA-Z0-9]{1,128}$/.test(id) &&
         (params?.kind==='keyboard'||params?.kind==='mouse') &&
         params.kind===currentDeviceKind() &&
         typeof params.known_ids==='string' && params.known_ids.length<=12000){
        window.__AHKMAP_ACTION_ACKS__=window.__AHKMAP_ACTION_ACKS__||{};
        window.__AHKMAP_ACTION_ACKS__[id]={request_id:id,ok:true,changed:false};
      }else refuse(params);
      return;
    }
    if(action==='layout-template-create'){
      sendNewLayout('keyboard',params);return;
    }
    if(action==='layout-save'||action==='mouse-layout-save'){
      if(params?.mode==='create'){
        sendNewLayout(action==='layout-save'?'keyboard':'mouse',params);return;
      }
      sendExistingLayout(action,params);return;
    }
    // The selector can target an INACTIVE device only when the SHA-256
    // matches the exact catalog entry in the current rendered project. The
    // original configurator (without expected_active_id) stays active-only.
    if(action==='layout-delete'){
      const id=params?.request_id,kind=params?.kind,target=params?.layout_id;
      const active=DATA.active_devices?.[kind];
      const entries=kind==='keyboard'?DATA.device_catalog?.keyboards:
        kind==='mouse'?DATA.device_catalog?.mice:null;
      const entry=Array.isArray(entries)?entries.find(e=>e.id===target):null;
      const fileHash=entry?.file_hash;
      const activeHash=kind==='keyboard'?DATA.keymap_editor?.keyboard_layout_hash:
        kind==='mouse'?DATA.mouse_layout_hash:null;
      const expected=params?.expected_active_id;
      const quickDelete=typeof expected==='string' && expected===active &&
        params.source_hash===fileHash;
      const originalDelete=expected===undefined && target===active &&
        fileHash===activeHash;
      const folder='Hardware/Layouts/'+(kind==='keyboard'?'Keyboards':'Mice')+'/';
      if(!['keyboard','mouse'].includes(kind)||kind!==currentDeviceKind()||
         typeof id!=='string'||!/^[-_a-zA-Z0-9]{1,128}$/.test(id)||layoutInFlight.has(id)||
         typeof active!=='string'||!active||!entry||!entry.file?.startsWith(folder)||
         !entry.file.endsWith('.json')||typeof fileHash!=='string'||
         !/^[a-fA-F0-9]{64}$/.test(fileHash)||!(quickDelete||originalDelete)){
        refuse(params);return;
      }
      layoutInFlight.add(id);
      window.parent.postMessage({app:'AutoHotkeyMap',action:'layout-delete-write',params:{
        request_id:id,kind,layout_id:target,source_hash:fileHash,
        expected_active_id:quickDelete?active:null
      }},'*');
      return;
    }
    if(action==='keymap-output'){sendKeymapsOutput(params);return;}
    if(action==='device-select'){
      const id=params?.request_id,kind=params?.kind,layoutId=params?.layout_id;
      const entries=kind==='keyboard'?DATA.device_catalog?.keyboards:
        kind==='mouse'?DATA.device_catalog?.mice:null;
      const expectedId=DATA.active_devices?.[kind];
      if(typeof id!=='string'||!/^[-_a-zA-Z0-9]{1,128}$/.test(id)||
         selectedDeviceRequests.has(id)||kind!==currentDeviceKind()||
         !Array.isArray(entries)||typeof layoutId!=='string'||
         !entries.some(entry=>entry.id===layoutId)||
         typeof expectedId!=='string'||!expectedId){refuse(params);return;}
      selectedDeviceRequests.add(id);
      window.parent.postMessage({app:'AutoHotkeyMap',action:'device-select-write',params:{
        request_id:id,kind,layout_id:layoutId,expected_id:expectedId,
        resume_edit:params.resume_edit==='1'
      }},'*');
      return;
    }
    if(action==='v2-static-hotkey'){
      const p=params||{},id=p.request_id;
      if(typeof id!=='string'||!/^[-_A-Za-z0-9]{1,128}$/.test(id)||inFlight.has(id)||
         !['edit','delete'].includes(p.op)||typeof p.file!=='string'||
         !Number.isSafeInteger(p.line)||p.line<1||
         ![p.main_sha256,p.source_sha256,p.block_sha256].every(s=>typeof s==='string'&&/^[a-f0-9]{64}$/i.test(s))||
         (p.op==='edit'?(typeof p.code!=='string'||new TextEncoder().encode(p.code).length>4096):p.code!==null)){
        refuse(params);return;
      }
      inFlight.add(id);
      window.parent.postMessage({app:'AutoHotkeyMap',action:'v2-static-hotkey-write',params:{
        request_id:id,op:p.op,file:p.file,line:p.line,main_sha256:p.main_sha256,
        source_sha256:p.source_sha256,block_sha256:p.block_sha256,code:p.code
      }},'*');return;
    }
    if(action==='v2-file-hotkey'){
      const id=params?.request_id;
      const fields=['request_id','op','main_sha256','file','source_sha256',
        'folder','name','include','context','code','action_name','old_trigger'];
      if(typeof id!=='string'||!/^[-_a-zA-Z0-9]{1,128}$/.test(id)||
         inFlight.has(id)||!['add','add-new','edit','delete'].includes(params?.op)||
         (params.op==='delete'?params.code!==null:(typeof params.code!=='string'||new TextEncoder().encode(params.code).length>24000))||
         typeof params.context!=='string'||params.context.length>1000||
         typeof params.include!=='boolean'||
         fields.some(k=>Object.hasOwn(params,k)&&
           (k==='request_id'?false:params[k]===undefined))){refuse(params);return;}
      const payload={};
      for(const key of fields)if(Object.hasOwn(params,key))payload[key]=params[key];
      inFlight.add(id);
      window.parent.postMessage({app:'AutoHotkeyMap',action:'v2-file-hotkey-write',params:payload},'*');
      return;
    }
    if(action==='v1-file-create'||action==='v2-file-create'){
      const id=params?.request_id;
      if(typeof id!=='string'||!/^[-_a-zA-Z0-9]{1,128}$/.test(id)||inFlight.has(id)||
         !['AHK/Hotkeys','AHK/Apps','AHK/Features','AHK/Lib'].includes(params.folder)||
         !/^[A-Za-z0-9][A-Za-z0-9_-]{0,78}\.ahk$/i.test(params.name||'')||
         !/^[a-f0-9]{64}$/i.test(params.main_sha256||'')||typeof params.include!=='boolean'){
        refuse(params);return;
      }
      inFlight.add(id);
      window.parent.postMessage({app:'AutoHotkeyMap',action:action,params:{
        request_id:id,folder:params.folder,name:params.name,
        main_sha256:params.main_sha256,include:params.include
      }},'*');return;
    }
    if(DATA.v2_index){
      const managed=DATA.v2_managed_hotkeys;
      const id=params?.request_id,op=params?.op;
      const names=new Set((managed?.entries||[]).map(e=>e.trigger));
      const validId=typeof id==='string'&&/^[-_a-zA-Z0-9]{1,128}$/.test(id);
      const validHash=typeof managed?.main_sha256==='string'&&/^[a-f0-9]{64}$/.test(managed.main_sha256)&&
        (managed.source_sha256===null||/^[a-f0-9]{64}$/.test(managed.source_sha256));
      // Same supported static vocabulary as the original modal and Python
      // writer.  Never silently widen manual, AltGr or custom-prefix writes.
      const trigger=/^(?![^:]*<\\^>!)(?:[<>]?[\\^!+#]){0,4}(?:[A-Z0-9]|F(?:[1-9]|1[0-9]|2[0-4])|Numpad(?:[0-9]|Add|Sub|Mult|Div|Dot|Enter)|(?:Enter|Escape|Esc|Tab|Backspace|Delete|Insert|Home|End|PgUp|PgDn|Up|Down|Left|Right|Space|CapsLock|NumLock|ScrollLock|PrintScreen|Pause|AppsKey|LButton|RButton|MButton|XButton[12]|Wheel(?:Up|Down|Left|Right))|vk(?:BA|BB|BC|BD|BE|BF|C0|DB|DC|DD|DE|E2)|__V2_HOTKEY_SCAN_EXPR__|__V2_HOTKEY_LITERAL_EXPR__)$/i;
      const triggerSuffix=/(?:[A-Z0-9]|F(?:[1-9]|1[0-9]|2[0-4])|Numpad(?:[0-9]|Add|Sub|Mult|Div|Dot|Enter)|(?:Enter|Escape|Esc|Tab|Backspace|Delete|Insert|Home|End|PgUp|PgDn|Up|Down|Left|Right|Space|CapsLock|NumLock|ScrollLock|PrintScreen|Pause|AppsKey|LButton|RButton|MButton|XButton[12]|Wheel(?:Up|Down|Left|Right))|vk(?:BA|BB|BC|BD|BE|BF|C0|DB|DC|DD|DE|E2)|__V2_HOTKEY_SCAN_EXPR__|__V2_HOTKEY_LITERAL_EXPR__)$/i;
      const validTrigger=value=>{
        if(typeof value!=='string'||!trigger.test(value))return false;
        const suffix=triggerSuffix.exec(value),prefix=value.slice(0,suffix.index);
        const mods=prefix.match(/[<>]?[\\^!+#]/g)||[];
        return mods.join('')===prefix&&new Set(mods.map(m=>m.at(-1))).size===mods.length&&
          (mods.length>0||!/^[A-Z0-9]$/i.test(suffix[0]));
      };
      const text=typeof params?.text==='string'&&params.text.length>=1&&params.text.length<=120&&
        /^[ -~]+$/.test(params.text)&&!params.text.includes('`')&&!params.text.includes('"')&&!params.text.includes(String.fromCharCode(92));
      const code=typeof params?.code==='string'&&params.code.length>0&&
        new TextEncoder().encode(params.code).length<=4096&&
        params.code.split('\\n').length<=48&&!/[\\r\\x00]/.test(params.code)&&
        params.code.split('\\n').some(l=>l.trim()&&!l.trimStart().startsWith(';'))&&
        params.code.split('\\n').every(l=>!l.trimStart().startsWith('#')&&!l.trimStart().startsWith('; @AHKMAP-'));
      const kind=params?.kind||'text';
      const supportedBody=kind==='text'?(text&&params.code===undefined):
                          kind==='code'?(code&&params.text===undefined):false;
      const valid=action==='v2-managed-hotkey'&&managed?.writable===true&&validId&&validHash&&
        !inFlight.has(id)&&['add','edit','delete'].includes(op)&&
        (op==='add'||names.has(params.old_trigger))&&
        (op==='delete'||(validTrigger(params.trigger)&&supportedBody));
      if(!valid){refuse(params);return;}
      inFlight.add(id);
      window.parent.postMessage({app:'AutoHotkeyMap',action:'v2-hotkey-write',params:{
        request_id:id,op,main_sha256:managed.main_sha256,source_sha256:managed.source_sha256,
        ...(op==='delete'?{old_trigger:params.old_trigger}:
        op==='edit'?{old_trigger:params.old_trigger,trigger:params.trigger,kind,
                    ...(kind==='code'?{code:params.code}:{text:params.text})}:
        {trigger:params.trigger,kind,...(kind==='code'?{code:params.code}:{text:params.text})})
      }},'*');
      return;
    }
    const id=params?.request_id;
    if(action!=='hotkey'||!['edit','delete','add','add-new'].includes(params?.op)||
       typeof id!=='string'||!/^[-_a-zA-Z0-9]{1,128}$/.test(id)||inFlight.has(id)){
      refuse(params);return;
    }
    inFlight.add(id);
    const fields=['request_id','op','file','start_line','end_line','source_hash','source_file_hash','payload','context','action_name','main_source_hash','folder','name','include'];
    const payload={};
    for(const key of fields){if(Object.hasOwn(params,key))payload[key]=params[key]}
    window.parent.postMessage({app:'AutoHotkeyMap',action:'hotkey-write',params:payload},'*');
  };
  window.addEventListener('message',event=>{
    if(event.source!==window.parent)return;
    const data=event.data;
    if(!data||data.app!=='AutoHotkeyMap'||data.action!=='hotkey-result')return;
    const id=data.request_id;
    if(typeof id!=='string'||!inFlight.has(id))return;
    inFlight.delete(id);
    window.__AHKMAP_ACTION_ACKS__=window.__AHKMAP_ACTION_ACKS__||{};
    window.__AHKMAP_ACTION_ACKS__[id]={request_id:id,ok:data.ok===true,
      message:String(data.message||'').slice(0,1024)};
  });
  // The original ACK flow binds edits to the selected source and its
  // captured SHA-256. The server independently rechecks source ownership.
  const snippetsInFlight=new Set();
  const v2SnippetChanges=new Map();
  const externalSnippetChanges=new Map();
  document.addEventListener('DOMContentLoaded',()=>{
    if(!DATA.v2_index)return;
    // Keep the original modal and intercept ONLY unsupported v2 text conversions.
    // Two code statements must never be silently joined or truncated to a hotstring.
    document.getElementById('snippetEditorSave')?.addEventListener('click',event=>{
      if(document.getElementById('snippetKind')?.value!=='text')return;
      const value=document.getElementById('snippetContent')?.value||'';
      if(/^[A-Za-z0-9 .,?!()"-]{1,120}$/.test(value))return;
      event.preventDefault();event.stopImmediatePropagation();
      setBackendMessage('snippetEditorError',t('ui.v2_text_literal_hint'),'error');
    },true);
  });
  function validV2SnippetTrigger(value){
    return typeof value==='string' && value.length>=1 && value.length<=40 && value.trim()===value &&
      !value.includes(':') && !value.includes('`') && !value.includes(' ;') &&
      !/[\\p{C}\\p{Z}]/u.test(value.replace(/ /g,''));
  }
  window.__AHKMAP_PREVIEW_SNIPPET__=function(params){
    const id=params?.request_id;
    if(DATA.v2_index && params?.op!=='delete' && !validV2SnippetTrigger(params?.trigger)){
      window.__AHKMAP_SNIPPET_ACKS__=window.__AHKMAP_SNIPPET_ACKS__||{};
      if(typeof id==='string')window.__AHKMAP_SNIPPET_ACKS__[id]={request_id:id,ok:false,message:t('ui.v2_snippet_trigger_format')};
      return;
    }
    const selected=params?.op==='edit'?editingSnippetOriginal:params?.op==='delete'?pendingDeleteSnippet:null;
    if(selected?.external_owned){
      const info=DATA.external_snippet_sources?.[selected.source];
      if(!info||typeof id!=='string'||!/^[-_a-zA-Z0-9]{1,128}$/.test(id)||snippetsInFlight.has(id)||params.old_trigger!==selected.trigger){
        refuse(params);
        window.__AHKMAP_SNIPPET_ACKS__=window.__AHKMAP_SNIPPET_ACKS__||{};
        if(typeof id==='string')window.__AHKMAP_SNIPPET_ACKS__[id]={request_id:id,ok:false,message:'Unsupported or unavailable hotstrings source.'};
        return;
      }
      snippetsInFlight.add(id);externalSnippetChanges.set(id,selected.source);
      const payload={request_id:id,op:params.op,source:selected.source,source_file_hash:info.sha256,
        main_sha256:info.main_sha256,old_trigger:selected.trigger};
      if(params.op==='edit'){payload.trigger=params.trigger;payload.kind=params.kind;payload.content=params.content;payload.require_ending=params.require_ending;}
      window.parent.postMessage({app:'AutoHotkeyMap',action:'snippet-write',params:payload},'*');
      return;
    }
    const destination=document.getElementById('snippetSection')?.selectedOptions[0]?.dataset;
    if(params?.op==='add'&&(destination?.newFile==='1'||destination?.externalSource)){
      const creating=destination.newFile==='1';
      let filename=document.getElementById('snippetNewSection').value.trim();
      if(filename&&!/\\.ahk$/i.test(filename))filename+='.ahk';
      const source=creating?DATA.hotstrings_custom_dir+filename:destination.externalSource;
      const info=DATA.external_snippet_sources?.[source];
      if(typeof id!=='string'||!/^[-_a-zA-Z0-9]{1,128}$/.test(id)||snippetsInFlight.has(id)||
         (creating?!/^[A-Za-z0-9][A-Za-z0-9_-]{0,78}\\.ahk$/i.test(filename):!info)){
        window.__AHKMAP_SNIPPET_ACKS__=window.__AHKMAP_SNIPPET_ACKS__||{};
        if(typeof id==='string')window.__AHKMAP_SNIPPET_ACKS__[id]={request_id:id,ok:false,message:t('ui.snippets.invalid_destination')};
        return;
      }
      snippetsInFlight.add(id);externalSnippetChanges.set(id,source);
      window.parent.postMessage({app:'AutoHotkeyMap',action:'snippet-write',params:{request_id:id,
        op:creating?'create':'add',source,source_file_hash:creating?null:info.sha256,
        main_sha256:creating?DATA.snippet_main_sha256:info.main_sha256,
        trigger:params.trigger,kind:params.kind,content:params.content,require_ending:params.require_ending}},'*');
      return;
    }
    if(DATA.v2_index){
      const managed=DATA.v2_managed_hotstrings;
      const op=params?.op;
      const original=params?.old_trigger;
      const allowed=managed?.writable===true &&
        /^[a-f0-9]{64}$/.test(managed.main_sha256||'') &&
        (managed.source_sha256===null||/^[a-f0-9]{64}$/.test(managed.source_sha256||'')) &&
        typeof id==='string' && /^[a-zA-Z0-9_-]{1,128}$/.test(id) &&
        !snippetsInFlight.has(id) && ['add','edit','delete'].includes(op) &&
        (op==='add'||(managed.source_sha256&&managed.owned.includes(original))) &&
        (op==='delete'||(typeof params?.section==='string' && params.section.length>=1 && params.section.length<=120 && params.section.trim()===params.section && !/[:;]/.test(params.section) && !/^=+$/.test(params.section) && !/[\\p{C}\\p{Z}]/u.test(params.section.replace(/ /g,'')) && ['text','script'].includes(params?.kind))) &&
        (op==='delete'||(validV2SnippetTrigger(params.trigger)
          && typeof params.content==='string' && (params.kind==='text'
            ? /^[A-Za-z0-9 .,?!()"-]{1,120}$/.test(params.content)
            : params.kind==='script' && params.content.length<=4096 && params.content.length>0 &&
              !/[\\r\\x00]/.test(params.content) && params.content.split('\\n').length<=48 &&
              !params.content.split('\\n').some(line=>/^\\s*#/.test(line)))));
      if(!allowed){
        refuse(params);
        window.__AHKMAP_SNIPPET_ACKS__=window.__AHKMAP_SNIPPET_ACKS__||{};
        if(typeof id==='string'){
          const invalidText=params?.kind==='text' &&
            (typeof params?.content!=='string' || !/^[A-Za-z0-9 .,?!()"-]{1,120}$/.test(params.content));
          const invalidTrigger=op!=='delete' && !validV2SnippetTrigger(params?.trigger);
          const message=invalidTrigger?t('ui.v2_snippet_trigger_format'):invalidText?t('ui.v2_text_literal_hint'):t('ui.v2_snippet_guarded');
          window.__AHKMAP_SNIPPET_ACKS__[id]={request_id:id,ok:false,message};
        }
        return;
      }
      snippetsInFlight.add(id);
      v2SnippetChanges.set(id,{op,original,trigger:params.trigger});
      const payload={request_id:id,op,main_sha256:managed.main_sha256,
        abbreviation:op==='add'?params.trigger:original};
      payload.source_sha256=managed.source_sha256;
      if(op==='edit')payload.new_abbreviation=params.trigger;
      if(op!=='delete'){payload.replacement=params.content;payload.section=params.section;payload.kind=params.kind;payload.require_ending=params.require_ending;}
      if(managed.canonical_sha256)payload.canonical_sha256=managed.canonical_sha256;
      window.parent.postMessage({app:'AutoHotkeyMap',action:'v2-snippet-write',params:payload},'*');
      return;
    }
    if(!DATA.hotstrings_base||DATA.snippets_file!==DATA.hotstrings_base||
       typeof DATA.snippets_file_hash!=='string'||
       typeof id!=='string'||!/^[-_a-zA-Z0-9]{1,128}$/.test(id)||
       !['add','edit','delete'].includes(params?.op)||snippetsInFlight.has(id)){
      refuse(params);
      window.__AHKMAP_SNIPPET_ACKS__=window.__AHKMAP_SNIPPET_ACKS__||{};
      if(typeof id==='string')window.__AHKMAP_SNIPPET_ACKS__[id]={request_id:id,ok:false,message:'Unsupported or unavailable hotstrings source.'};
      return;
    }
    snippetsInFlight.add(id);
    const allowed=['request_id','op','old_trigger','section','trigger','kind','content','options'];
    const payload={source_file_hash:DATA.snippets_file_hash};
    for(const key of allowed){if(Object.hasOwn(params,key))payload[key]=params[key]}
    window.parent.postMessage({app:'AutoHotkeyMap',action:'snippet-write',params:payload},'*');
  };
  window.addEventListener('message',event=>{
    if(event.source!==window.parent)return;
    const data=event.data;
    if(!data||data.app!=='AutoHotkeyMap'||data.action!=='snippet-result'||
       typeof data.request_id!=='string'||!snippetsInFlight.has(data.request_id))return;
    snippetsInFlight.delete(data.request_id);
    const v2Change=v2SnippetChanges.get(data.request_id);
    v2SnippetChanges.delete(data.request_id);
    if(v2Change && data.ok===true){
      const managed=DATA.v2_managed_hotstrings;
      if(/^[a-f0-9]{64}$/.test(data.main_sha256||''))managed.main_sha256=data.main_sha256;
      if(/^[a-f0-9]{64}$/.test(data.new_hash||'')){
        managed.source_sha256=data.new_hash;
        managed.canonical_sha256=data.new_hash;
        const base=DATA.external_snippet_sources?.[DATA.hotstrings_base];
        if(base)base.sha256=data.new_hash;
      }
      if(data.migrated===true){
        const former=managed.source;
        managed.source=DATA.hotstrings_base;
        DATA.snippets_file=managed.source;
        for(const item of snippetState)if(item.source===former)item.source=managed.source;
      }
      if(v2Change.op==='delete'||v2Change.op==='edit')
        managed.owned=managed.owned.filter(x=>x!==v2Change.original);
      if(v2Change.op==='add'||v2Change.op==='edit')managed.owned.push(v2Change.trigger);
    }
    window.__AHKMAP_SNIPPET_ACKS__=window.__AHKMAP_SNIPPET_ACKS__||{};
    window.__AHKMAP_SNIPPET_ACKS__[data.request_id]={request_id:data.request_id,
      ok:data.ok===true,message:String(data.message||'').slice(0,320)};
    const externalSource=externalSnippetChanges.get(data.request_id);
    externalSnippetChanges.delete(data.request_id);
    if(data.ok===true && /^[a-f0-9]{64}$/.test(data.new_hash||'')){
      if(externalSource){
        if(DATA.external_snippet_sources[externalSource])DATA.external_snippet_sources[externalSource].sha256=data.new_hash;
        if(externalSource===DATA.hotstrings_base&&DATA.v2_managed_hotstrings?.source===externalSource){
          DATA.v2_managed_hotstrings.source_sha256=data.new_hash;
          DATA.v2_managed_hotstrings.canonical_sha256=data.new_hash;
          DATA.snippets_file_hash=data.new_hash;
        }
      }
      else DATA.snippets_file_hash=data.new_hash;
    }
  });
})();
</script>'''
            if html.count('</head>') != 1:
                raise RuntimeError('Legacy document head changed; refuse unsafe preview')
            html=html.replace('</head>', guard+'\n</head>',1)
            # The preview is sandboxed with an opaque origin, so browser storage is
            # intentionally unavailable. Let the owning shell persist the existing
            # legacy Map language/code-font preference instead of creating a second
            # source of truth. Changes never grant access to a writer endpoint.
            original_settings = " generalSettings={...generalSettings,...newFields};\n saveGeneralSettings();"
            bridged_settings = """ generalSettings={...generalSettings,...newFields};
 window.parent.postMessage({app:'AutoHotkeyMap',action:'preferences',language:generalSettings.language,codeFont:generalSettings.codeFont},'*');"""
            if html.count(original_settings) != 1:
                raise RuntimeError('Legacy general settings changed; refuse to bridge preferences')
            html = html.replace(original_settings, bridged_settings, 1)
            titleline = '<div class="headerMeta">'
            if html.count(titleline) != 1:
                raise RuntimeError('Legacy header structure changed')
            # Preserve the original subtitle position, but only the shell owns
            # the persisted project modification timestamp (not generation time).
            # Show the project label alongside the source-action buttons.
            subtitle = '<div class="sub" id="subtitle"></div>'
            if html.count(subtitle) != 1:
                raise RuntimeError('Legacy subtitle layout changed; cannot place project label')
            project_badge = ('<span class="ahkmap-project-tag" title="Project">'
                             + escape(argv[4], quote=True) + ' · '+ ('AHK v2.0' if v2_projection is not None else 'AHK v1.1') + '</span>')
            html = html.replace(subtitle, subtitle + project_badge, 1)
            old_subtitle_translate = "if(subtitle?.dataset.generatedLabel)subtitle.textContent=(t('ui.last_updated')+': ')+subtitle.dataset.generatedLabel;"
            old_subtitle_init = """document.getElementById('subtitle').dataset.generatedLabel=generatedLabel;
    document.getElementById('subtitle').textContent=
      `${t('ui.last_updated')}: ${generatedLabel}`;"""
            if html.count(old_subtitle_translate)!=1 or html.count(old_subtitle_init)!=1:
                raise RuntimeError('Legacy subtitle rendering changed')
            html=html.replace(old_subtitle_translate, "/* Project subtitle is supplied by the owning shell. */", 1)
            html=html.replace(old_subtitle_init, "/* Wait for authoritative project activity from the shell. */", 1)
            # The legacy renderer owns both version placeholders. This is a
            # Map-only public application, so keep required DOM nodes but hide
            # the obsolete private AHK Config badge and show app VERSION.ini.
            if not re.fullmatch(r'[0-9]+(?:\.[0-9]+){2}(?:[-+][A-Za-z0-9.]+)?', argv[5]):
                raise RuntimeError('Invalid application version')
            version_badge = "document.getElementById('mapVersionBadge').textContent="
            occurrence = html.count(version_badge)
            if occurrence != 1:
                raise RuntimeError('Legacy version renderer changed; cannot safely override')
            pos=html.index(version_badge)
            end=html.index(';', pos)+1
            html=html[:pos] + version_badge + repr('v'+argv[5]) + ';' + html[end:]

            # Project navigation belongs to the application shell, but the
            # full-screen view preserves the original Map header and UI.
            # Modify only this disposable rendered HTML, never the template.
            home_title = '<h1>AutoHotkey Map</h1>'
            if html.count(home_title) != 1:
                raise RuntimeError('Legacy Map heading changed; refuse to inject navigation')
            html = html.replace(home_title, '<h1 id="ahkmap-shell-home" role="link" tabindex="0" title="Home" aria-label="Home">AutoHotkey Map</h1>', 1)
            restart_anchor = '<button class="headerAction generalSettingsIconButton" id="generalSettingsButton"'
            if html.count(restart_anchor) != 1:
                raise RuntimeError('Legacy header changed; cannot place managed restart')
            # Modern toolbar: replace the original rendered controls only.
            toolbar_icons = {'restart': '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M20 11a8 8 0 1 0-2.4 6.7"/><path d="M20 4v7h-7"/></svg>', 'refresh': '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M20 7a8 8 0 0 0-13.7-1.3L3 9"/><path d="M3 3v6h6"/><path d="M4 17a8 8 0 0 0 13.7 1.3L21 15"/><path d="M21 21v-6h-6"/></svg>', 'folder': '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 19H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h5l3 3h7a2 2 0 0 1 2 2v1"/><path d="M13 15h9m-4-4 4 4-4 4"/></svg>', 'file': '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M13 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V10Z"/><path d="M13 3v7h7M10 12l-3 3 3 3m4-6 3 3-3 3"/></svg>', 'play': '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><polygon points="6 3 20 12 6 21 6 3"/></svg>', 'stop': '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><rect x="4" y="4" width="16" height="16" rx="2"/></svg>'}
            for pattern, ident, icon in (
                (r'<a class="headerAction" href="#preview-disabled-root"[^>]*>[^<]*</a>', 'ahkmap-project-folder', 'folder'),
                (r'<button class="headerAction" id="projectFilesButton"[^>]*>[^<]*</button>', 'projectFilesButton', 'file'),
                (r'<a class="headerAction" id="rebuildMapButton"[^>]*>[^<]*</a>', 'rebuildMapButton', 'refresh')):
                replacement = '<button class="headerAction ahkmapToolbarButton" id="'+ident+'" type="button">'+toolbar_icons[icon]+'</button>'
                html, count = re.subn(pattern, lambda _: replacement, html, count=1)
                if count != 1:
                    raise RuntimeError('Legacy toolbar changed: '+ident)
            runtime_group = ('<span class="ahkmapToolbarSeparator" aria-hidden="true"></span>'
                '<div class="ahkmapRuntimeGroup">'
                '<button class="headerAction ahkmapToolbarButton" id="ahkmap-managed-toggle" type="button" disabled>'+toolbar_icons['play']+'</button>'
                '<button class="headerAction ahkmapToolbarButton" id="ahkmap-managed-restart" type="button" hidden disabled>'+toolbar_icons['restart']+'</button></div>'
                '<span id="ahkmap-managed-pending" role="status" hidden><span class="pending-exclamation" aria-hidden="true">⚠</span><span id="ahkmap-managed-pending-text"></span></span>')
            # Settings belongs to the fixed controls, before the expanding runtime group.
            # Reserve the second runtime slot so preceding controls never shift.
            exit_button = ('<button class="headerAction ahkmapToolbarButton" id="ahkmap-shell-exit" type="button" disabled>'
                '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M10 17l5-5-5-5M15 12H3" transform="translate(6 0)"/><path d="M10 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h5"/></svg></button>')
            settings_pattern = re.escape(restart_anchor) + r'[^>]*>.*?</button>'
            html, count = re.subn(settings_pattern, lambda m: '<span class="ahkmapToolbarSeparator" aria-hidden="true"></span>'+m.group(0).replace('generalSettingsIconButton','generalSettingsIconButton ahkmapToolbarButton',1)+exit_button+runtime_group, html, count=1, flags=re.S)
            if count != 1:
                raise RuntimeError('Legacy settings button changed; cannot place runtime group')
            html = html.replace("if(rebuildButton&&!DATA.show_rebuild_button)rebuildButton.style.display='none';", "if(rebuildButton)rebuildButton.style.display='';",1)
            html = html.replace('</style>', '''
#layerManagerSave{display:none!important}
.ahkmap-owned-layer-button{font-size:11px;padding:6px 9px;white-space:nowrap}
#ahkmap-managed-restart{color:#91caf6;background:transparent;border-color:transparent}
#ahkmap-managed-restart[hidden]{display:none!important}
#ahkmap-managed-restart:hover:not(:disabled){background:rgba(103,168,221,.13);color:#eaf6ff}
#ahkmap-managed-restart:focus-visible{outline:2px solid #7eb9ee;outline-offset:2px}
#ahkmap-managed-restart:disabled{opacity:.32;cursor:not-allowed}
.headerMeta .ahkmapToolbarButton{display:inline-grid;place-items:center;box-sizing:border-box;width:34px;height:34px;padding:0;border:0;border-radius:8px;background:transparent;color:#bcd7ec;flex:none;line-height:1;filter:none}
.headerMeta .ahkmapToolbarButton svg{display:block;width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;pointer-events:none}
.headerMeta .ahkmapToolbarButton:hover:not(:disabled){background:rgba(103,168,221,.13);color:#eaf6ff;filter:none}
.headerMeta .ahkmapToolbarButton:active:not(:disabled){background:rgba(103,168,221,.23)}
.headerMeta .ahkmapToolbarButton:focus-visible{outline:2px solid #7eb9ee;outline-offset:2px}
.headerMeta .ahkmapToolbarButton:disabled{opacity:.32;cursor:not-allowed}
.headerMeta #ahkmap-managed-toggle{color:#8bd2ac}
.headerMeta #ahkmap-managed-toggle.is-stop{color:#f1c2b1}
.headerMeta #ahkmap-managed-restart{color:#91caf6}
.ahkmapRuntimeGroup{display:flex;align-items:center;gap:10px;flex:0 0 78px;min-width:78px}
#ahkmap-managed-pending{display:inline-flex;align-items:center;gap:6px;color:#ecbb6d;font-size:11px;font-weight:400;line-height:1.35;max-width:min(340px,100%);min-width:0;overflow-wrap:anywhere;pointer-events:none}
#ahkmap-managed-pending[hidden]{display:none!important}
#ahkmap-managed-pending .pending-exclamation{flex:none;font-weight:600}
.ahkmapToolbarSeparator{width:1px;height:24px;background:var(--line);flex:none;opacity:.8}
#ahkmap-shell-home{cursor:pointer}
.ahkmap-project-tag{display:inline-flex;align-items:center;min-height:27px;max-width:min(240px,28vw);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;border:1px solid #365272;background:#172b41;color:#b8dcff;border-radius:7px;padding:5px 9px;font-size:12px;font-weight:700}
#ahkVersionBadge{display:none!important}
#mapVersionBadge{pointer-events:none;cursor:default}
.versionBadges{gap:0}
#ahkmap-shell-home:hover{color:var(--accent)}
#ahkmap-shell-home:focus-visible{outline:2px solid var(--accent);outline-offset:4px;border-radius:3px}
</style>''', 1)
            home_script = '''<script>
(function(){
  const heading=document.getElementById('ahkmap-shell-home');
  if(!heading)return;
  // Use the ORIGINAL Layer Manager modal for v1 inspection. The historical
  // write protocol is still not project-scoped, so never allow editing in this
  // interim view. AHK v2 is gated separately (its KeymapsData is not v1 data).
  const layerManager=document.getElementById('layerManagerButton');
  if(layerManager){
    layerManager.disabled=false;
    layerManager.removeAttribute('aria-disabled');
    const reasons={
      'it-IT':'I nuovi layer richiedono ancora un writer multiprogetto validato.',
      'en-US':'New layers require a validated project-scoped writer.',
      'de-DE':'Neue Layer benötigen noch einen geprüften projektspezifischen Writer.',
      'es-ES':'Los nuevos niveles requieren un escritor validado por proyecto.',
      'fr-FR':'Les nouveaux calques nécessitent un writer validé par projet.',
      'pt-BR':'Novas camadas exigem um gravador validado por projeto.',
      'zh-CN':'新层需要经验证的项目专用写入模块。',
      'ja-JP':'新規レイヤーには検証済みのプロジェクト別保存機能が必要です。',
      'ru-RU':'Для новых слоёв требуется проверенный модуль записи проекта.',
      'ko-KR':'새 레이어에는 검증된 프로젝트별 저장 기능이 필요합니다.',
      'pl-PL':'Nowe warstwy wymagają sprawdzonego zapisu w obrębie projektu.'
    };
    // The original button handler constructs the dialog synchronously. This
    // listener runs afterwards and disables every mutation surface in it.
    const v2LayerReasons={
      'it-IT':'Layer AHK v2: gestione non ancora implementata. Nessun dato v1.1 viene interpretato come v2.',
      'en-US':'AHK v2 layers are not yet supported. V1.1 layer data is not interpreted as v2.',
      'de-DE':'AHK-v2-Layer werden noch nicht unterstützt. V1.1-Layerdaten werden nicht als v2 interpretiert.',
      'es-ES':'Las capas AHK v2 aún no son compatibles. Los datos v1.1 no se interpretan como v2.',
      'fr-FR':'Les calques AHK v2 ne sont pas encore pris en charge. Les données v1.1 ne sont pas interprétées en v2.',
      'pt-BR':'Camadas AHK v2 ainda não são suportadas. Dados v1.1 não são interpretados como v2.',
      'zh-CN':'AHK v2 层尚不受支持。不会将 v1.1 层数据解释为 v2。',
      'ja-JP':'AHK v2 レイヤーは未対応です。v1.1 のレイヤーデータを v2 として解釈しません。',
      'ru-RU':'Слои AHK v2 пока не поддерживаются. Данные слоёв v1.1 не интерпретируются как v2.',
      'ko-KR':'AHK v2 레이어는 아직 지원되지 않습니다. v1.1 레이어 데이터를 v2로 해석하지 않습니다.',
      'pl-PL':'Warstwy AHK v2 nie są jeszcze obsługiwane. Dane v1.1 nie są interpretowane jako v2.'
    };
    const updateLayerReason=()=>{
      const v2=Boolean(DATA.v2_index);
      layerManager.title=v2?(v2LayerReasons[generalSettings.language]||v2LayerReasons['en-US']):
        (reasons[generalSettings.language]||reasons['en-US']);
    };
    updateLayerReason();
    document.getElementById('generalLanguage')?.addEventListener('change',updateLayerReason);
    layerManager.addEventListener('click',()=>{
      const modal=document.getElementById('layerManagerModal');
      if(!modal?.classList.contains('on'))return;
      modal.setAttribute('aria-readonly','true');
      for(const control of modal.querySelectorAll(
        '#layerManagerCustomBindings select,#layerManagerCustomBindings button,'+
        '#layerManagerAddTrigger,#layerManagerSave')){
        control.disabled=true;
        control.setAttribute('aria-disabled','true');
      }
      const v2=Boolean(DATA.v2_index);
      if(v2){
        // The renderer shares the original HTML, but the staged v1 template
        // does NOT represent actual AHK v2 KeymapsData/layer associations.
        for(const id of ['layerManagerBindings','layerManagerCustomBindings',
                          'layerManagerStaticBindings'])
          document.getElementById(id)?.replaceChildren();
        // Same read-only native inventory as v1, backed by the v2 parser projection.
        const host=document.getElementById('layerManagerBindings');
        renderNativeLayerRows(host);
        const info=document.createElement('div');
        info.className='layerManagerEmpty';info.style.padding='9px 12px';
        info.textContent=t('ui.layer.v2_standard_info');
        host.appendChild(info);
        const note=modal.querySelector('.layerManagerNote');
        if(note){note.hidden=true;note.textContent=v2LayerReasons[generalSettings.language]||v2LayerReasons['en-US'];}
      }
      const note=document.getElementById('layerManagerStatus');
      if(note){note.textContent=v2?(v2LayerReasons[generalSettings.language]||v2LayerReasons['en-US']):
        (reasons[generalSettings.language]||reasons['en-US']);note.setAttribute('role','status')}
      if(v2){mountC59V2Modifiers(modal);renderStaticPrefixRows();}
      else {
        // Clear the historical read-only placeholder, as the retired policy
        // mount used to do, without clearing an indeterminate legacy write.
        setBackendMessage('layerManagerStatus',
          c50UnknownCommit?t('ui.layer.c50_unknown_commit'):'',
          c50UnknownCommit?'error':'');
        mountOwnedLayerLifecycle(modal);mountC49Commit(modal);
      }
    });
  }
  // C66: original layer rows, modal, icons and keyboard geometry.
  // Canonical empty v2 custom layers support atomic rename/rebind/standard conversion.
  // Output and block writers are still intentionally gated.
  let c59Pending=null,c59Timer=null,c59Unknown=false,c59PickerRow=null;
  const c59F=/^F(?:1[3-9]|2[0-4])$/;
  const c59Hash=h=>typeof h==='string'&&/^[a-f0-9]{64}$/i.test(h);
  const c59State=()=>DATA.v2_managed_standard_modifiers;
  const c65State=()=>DATA.v2_managed_custom_layers;
  const c59Aliases=()=>DATA.v2_managed_virtual_inputs?.aliases||[];
  // C67: physical F13-F24 inputs are peers of virtual F targets, not aliases.
  // An occupied or ambiguous physical/input token is never offered.
  function c59Inputs(){
    const layout=(DATA.keyboard_layout?.keys||[]).filter(k=>k&&k.configurable!==false);
    const aliases=c59Aliases(),result=[];
    const countInput=input=>layout.filter(k=>k.input===input).length;
    for(const key of layout){
      const physical=String(key.physical_id||''),input=String(key.input||'');
      if(!physical)continue;
      if(countInput(input)!==1&&!c59F.test(input))continue;
      const virtual=aliases.filter(a=>a.physical===physical&&a.source===input&&c59F.test(a.target||''));
      if(virtual.length===1&&aliases.filter(a=>a.target===virtual[0].target).length===1&&
         countInput(virtual[0].target)===0){
        result.push({...virtual[0],direct:false});continue;
      }
      if(c59F.test(input)&&!aliases.some(a=>a.physical===physical||a.target===input||a.source===input))
        result.push({physical,source:input,target:input,direct:true});
    }
    // Multiple direct physical emitters share one logical F trigger. Each
    // remains selectable in the original keyboard; one owned binding per F.
    return result.filter(x=>x.direct||result.filter(y=>y.target===x.target).length===1);
  }
  const c65Name=/^[A-Za-z][A-Za-z0-9_]{0,30}$/;
  const c65Reserved=new Set(['base','shift','ctrl','win','altgr','shiftaltgr']);
  const c65Bindings=()=>c65State()?.bindings||{};
  function c65Enabled(){
    const state=c65State(),standard=c59State();
    return c59Enabled()&&state?.writable===true&&
      c59Hash(state.main_sha256)&&
      (state.source_sha256===null||c59Hash(state.source_sha256))&&
      standard?.writable===true&&
      (standard.source_sha256===null||c59Hash(standard.source_sha256));
  }
  function c59Enabled(){
    const state=c59State(),aliases=DATA.v2_managed_virtual_inputs;
    // C68: adding a DRAFT does not require available F13-F24 inputs.
    // Availability is evaluated in the picker and independently by the writer.
    return Boolean(DATA.v2_index&&state?.writable===true&&aliases?.writable===true&&
      c59Hash(state.main_sha256)&&
      (aliases.source_sha256===null||c59Hash(aliases.source_sha256))&&
      (state.source_sha256===null||c59Hash(state.source_sha256))&&
      c59Hash(DATA.keymap_editor?.keyboard_layout_hash)&&
      /^[A-Za-z0-9_.-]{1,80}$/.test(DATA.active_devices?.keyboard||''));
  }
  function c59Status(key,error=false){
    setBackendMessage('layerManagerStatus',t(key),error?'error':'');
  }
  function c59ProtectUnknown(){
    const modal=document.getElementById('layerManagerModal');
    modal?.querySelectorAll('#layerManagerCustomBindings button,#layerManagerCustomBindings select,#layerManagerAddTrigger')
      .forEach(control=>control.disabled=true);
  }
  function c59Existing(){return c59State()?.bindings||{};}
  function c59Row(kind='',trigger='',customName=''){
    // layerCustomRow is the unchanged original visual renderer; capture phase
    // prevents its v1 composite-save handlers from writing anything in v2.
    const row=layerCustomRow(kind?kind+'Map':'',trigger);
    row.dataset.c59='1';
    if(customName){row.dataset.c65='1';row.dataset.customName=customName;}
    const select=row.querySelector('[data-role="map"]');
    select.replaceChildren();
    for(const [value,key] of [['', 'ui.layer.select_layer'],['ShiftMap',null],['AltGrMap',null],['ShiftAltGrMap',null],['CtrlMap',null],['AltMap',null],['WinMap',null]]){
      const option=document.createElement('option');option.value=value;
      option.textContent=key?t(key):(value==='ShiftAltGrMap'?'Shift+AltGr':value.replace('Map',''));select.appendChild(option);
    }
    if(customName){
      const option=document.createElement('option');option.value='Keymaps_Custom_'+customName;
      option.textContent=customName;select.appendChild(option);
    }else if(!trigger){
      const option=document.createElement('option');option.value='__new_layer__';
      option.textContent=t('ui.layer.add_new');option.disabled=!c65Enabled();select.appendChild(option);
    }
    select.value=customName?'Keymaps_Custom_'+customName:(kind?kind+'Map':'');
    // C63: saved v2 native rows may change destination through an owned
    // transaction, just as their original v1 dropdown does.
    select.disabled=Boolean(customName&&!c65Enabled());
    const alias=c59Inputs().find(x=>x.target===trigger);
    row.dataset.physicalId=alias?.physical||'';
    row.dataset.trigger=trigger;
    // C69: populate the ORIGINAL count cell from canonical source-owned v2
    // custom outputs, rather than leaving the historical empty placeholder.
    if(customName&&trigger)row._setTrigger(trigger,alias?.physical||'');
    row._refreshLayerPresentation(alias?.source);
    const edit=row.querySelector('.triggerEdit');
    const remove=row.querySelector('.removeTrigger');
    if(edit){edit.hidden=!trigger;edit.disabled=!trigger||(Boolean(customName)&&!c65Enabled());if(trigger&&!edit.disabled)edit.removeAttribute('aria-disabled');}
    if(remove){remove.hidden=false;remove.disabled=false;}
    const keyBtn=row.querySelector('[data-role="trigger"]');
    if(trigger){keyBtn.textContent=trigger;keyBtn.disabled=true;}
    else {keyBtn.disabled=true;keyBtn.hidden=true;} // Select destination first.
    row.addEventListener('change',e=>{
      if(e.target!==select)return;
      e.stopImmediatePropagation();
      if(!trigger){
        if(select.value==='__new_layer__'){
          select.value='';c65OpenPicker(row);return;
        }
        const pick=row.querySelector('.layerManagerTriggerCell button');pick.disabled=!select.value;pick.hidden=!select.value;
        setBackendMessage('layerManagerStatus',select.value?'':t('ui.layer.c59_choose_kind'));
        return;
      }
      // Keep the displayed destination source-backed until a validated ACK.
      const proposed=select.value;
      const current=customName?'Keymaps_Custom_'+customName:kind+'Map';
      select.value=current;
      const newKind={ShiftMap:'Shift',CtrlMap:'Ctrl',WinMap:'Win',AltMap:'Alt',
        AltGrMap:'AltGr',ShiftAltGrMap:'ShiftAltGr'}[proposed];
      if(!newKind||c59Pending||c59Unknown||!c59Enabled())return;
      if(customName){
        if(!c65Enabled())return;
        ahkmapConfirmLayerAction(t('ui.layer.c54_title'),
          customName+' ('+trigger+') → '+newKind+'?',
          ()=>c65Submit('to_standard',trigger,customName,alias?.physical||'',{standard_kind:newKind}));
        return;
      }
      if(newKind===kind)return;
      ahkmapConfirmLayerAction(t('ui.layer.c54_title'),
        t('ui.layer.c54_confirm')+' '+trigger+' → '+newKind,
        ()=>c59Submit('retarget',trigger,newKind,alias?.physical||'','',kind));
    },true);
    row.addEventListener('click',e=>{
      const button=e.target.closest('button');
      if(!button||!row.contains(button))return;
      e.preventDefault();e.stopImmediatePropagation();
      if(c59Pending||c59Unknown||!c59Enabled())return;
      if(customName){
        if(!c65Enabled())return;
        if(button.classList.contains('triggerEdit'))c65OpenPicker(row);
        else if(button.classList.contains('removeTrigger'))
          ahkmapConfirmLayerAction(t('ui.layer.c40_confirm_delete'),
            customName+' ('+trigger+')?',()=>c65Submit('delete',trigger,customName,alias?.physical||trigger));
        return;
      }
      if(button.classList.contains('triggerEdit')){
        if(trigger)c59OpenPicker(row);
      }else if(button.classList.contains('removeTrigger')){
        if(!trigger){row.remove();return;}
        ahkmapConfirmLayerAction(t('ui.layer.remove_binding'),kind+' ('+trigger+')?',
          ()=>c59Submit('delete',trigger,kind,alias?.physical||trigger));
      }else if(button.matches('[data-role="trigger"]')){
        if(!trigger&&select.value)c59OpenPicker(row);
        else if(!trigger)c59Status('ui.layer.c59_choose_kind',true);
      }
    },true);
    return row;
  }
  function c59OpenPicker(row){
    if(!row?.isConnected||c59Pending||c59Unknown||!c59Enabled())return;
    c59PickerRow=row;
    c65PickerRow=null;
    openNewLayerModal(row,'trigger');
    const existing=Boolean(row?.dataset.trigger);
    document.getElementById('newLayerTitle').textContent=t(existing?'ui.layer.c41_rebind':'ui.layer.c59_choose_title');
    // Never expose the legacy KeymapsData subtitle in a v2-native picker.
    document.getElementById('newLayerSubtitle').textContent='';
    document.getElementById('newLayerHelp').textContent=t(existing?'ui.layer.c41_rebind_help':'ui.layer.c59_choose_help');
    document.getElementById('newLayerNameField').hidden=true;
    c59DrawPicker(existing?String(row.dataset.trigger||''):'');
  }
  function c59DrawPicker(ignoreTrigger=''){
    // Start from the original keyboard SVG (including ISO Enter and mouse/
    // device geometry); retag only the keys with a *verified* v2 F13-F24 alias.
    // Cloning removes any pre-existing v1 selection handlers from the SVG.
    const svg=document.getElementById('newLayerKeyboard');
    const used=new Set([...Object.keys(c59Existing()),...Object.keys(c65Bindings())].filter(x=>x!==ignoreTrigger));
    const aliases=new Map(c59Inputs().map(x=>[String(x.physical),x]));
    let count=0,selectCurrent=null;
    for(const original of [...svg.querySelectorAll('.newLayerKey')]){
      const node=original.cloneNode(true);original.replaceWith(node);
      const alias=aliases.get(node.dataset.physicalId||'');
      const free=Boolean(alias&&!used.has(alias.target));
      // C69: F13-F24 retain the original legend even when occupied (amber).
      // Disabled physical modifiers stay neutral; only valid free F keys click.
      node.setAttribute('class','newLayerKey '+(alias?'selectable':'blocked')+
        (alias&&!free?' inuse':''));
      node.removeAttribute('tabindex');node.removeAttribute('role');
      const title=node.querySelector('title');
      if(title&&alias)title.textContent=alias.source+' → '+alias.target+
        (free?'':' · '+t('ui.layer.in_use_suffix'));
      if(!free)continue;
      count++;
      node.setAttribute('tabindex','0');node.setAttribute('role','button');
      node.setAttribute('aria-label',title?.textContent||alias.target);
      const choose=()=>{
        document.getElementById('newLayerTrigger').value=alias.target;
        document.getElementById('newLayerPhysicalId').value=alias.physical;
        for(const other of svg.querySelectorAll('.newLayerKey'))
          other.classList.toggle('selected',aliases.get(other.dataset.physicalId||'')?.target===alias.target);
        document.getElementById('newLayerSelected').textContent=alias.source+' → '+alias.target;
        document.getElementById('newLayerConfirm').disabled=false;
        setBackendMessage('newLayerStatus','');
      };
      node.addEventListener('click',choose);
      if(ignoreTrigger&&alias.target===ignoreTrigger)selectCurrent=choose;
      node.addEventListener('keydown',e=>{
        if(e.key==='Enter'||e.key===' '){e.preventDefault();choose();}
      });
    }
    // C63: the original v1 editor opens with its existing key selected.
    // Project v2 must show the identical violet selected state immediately.
    if(selectCurrent)selectCurrent();
    if(!count)document.getElementById('newLayerSelected').textContent=t('ui.layer.c59_no_alias');
  }
  function c59Submit(op,trigger,kind,physical_id,old_trigger='',old_kind=''){
    if(!c59Enabled()||c59Pending||c59Unknown||!c59F.test(trigger)||
       !['Shift','Ctrl','Win','AltGr','ShiftAltGr','Alt'].includes(kind))return;
    if(op==='rebind'&&(!c59F.test(old_trigger)||old_trigger===trigger))return;
    if(op==='retarget'&&(!['Shift','Ctrl','Win','AltGr','ShiftAltGr','Alt'].includes(old_kind)||old_kind===kind||
       c59Existing()[trigger]!==old_kind))return;
    const matching=c59Inputs().filter(x=>x.target===trigger&&x.physical===physical_id);
    if(op!=='delete'&&matching.length!==1){c59Status('ui.layer.c59_no_alias',true);return;}
    const id='v2-mod-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2,9);
    c59Pending=id;
    setLayerManagerBusy(true,t('ui.layer.c40_saving'));
    window.parent.postMessage({app:'AutoHotkeyMap',action:'v2-standard-modifier-write',params:{
      request_id:id,op,trigger,kind,...(op==='rebind'?{old_trigger}:{}),
      ...(op==='retarget'?{old_kind}:{}),physical_id,
      keyboard_id:DATA.active_devices.keyboard,
      keyboard_layout_hash:DATA.keymap_editor.keyboard_layout_hash,
      main_sha256:c59State().main_sha256,source_sha256:c59State().source_sha256,
      virtual_sha256:DATA.v2_managed_virtual_inputs.source_sha256,acknowledged:true
    }},'*');
    c59Timer=window.setTimeout(()=>{
      if(c59Pending!==id)return;
      c59Pending=null;c59Timer=null;c59Unknown=true;
      setLayerManagerBusy(false);
      c59ProtectUnknown();c59Status('ui.layer.c50_unknown_commit',true);
    },45000);
  }
  function mountC59V2Modifiers(modal){
    const add=document.getElementById('layerManagerAddTrigger');
    const host=document.getElementById('layerManagerCustomBindings');
    const enabled=c59Enabled();
    if(enabled)modal.removeAttribute('aria-readonly');
    const state=c59Existing();
    for(const [trigger,kind] of Object.entries(state).sort((a,b)=>+a[0].slice(1)-+b[0].slice(1)))
      if(c59F.test(trigger)&&['Shift','Ctrl','Win','AltGr','ShiftAltGr','Alt'].includes(kind))host.appendChild(c59Row(kind,trigger));
    // Display ONLY canonical writer-owned empty custom layers; never adopt v1 rows.
    if(c65State()?.writable===true)
      for(const [trigger,name] of Object.entries(c65Bindings()).sort((a,b)=>+a[0].slice(1)-+b[0].slice(1)))
        if(c59F.test(trigger)&&c65Name.test(name))host.appendChild(c59Row('',trigger,name));
    if(add&&!add.dataset.c59Wired){
      add.dataset.c59Wired='1';
      add.addEventListener('click',e=>{
        if(!DATA.v2_index)return;
        e.preventDefault();e.stopImmediatePropagation();
        if(!c59Enabled()||c59Pending||c59Unknown)return;
        const incomplete=[...host.querySelectorAll('.layerManagerCustomRow')]
          .find(row=>!row.dataset.trigger);
        if(incomplete){c59Status('ui.layer.c59_complete_draft',true);return;}
        host.appendChild(c59Row());
        c59Status('ui.layer.c59_choose_kind');
      },true);
    }
    if(add){add.disabled=!enabled;add.removeAttribute('aria-disabled');}
    // The original close/discard calculation must snapshot actual v2 rows,
    // not the staged legacy KeymapsData rows.
    layerManagerCustomOriginal=currentLayerManagerCustom();
    const reason=c59State()?.writable===true&&
      DATA.v2_managed_virtual_inputs?.writable===true&&!c59Inputs().length
      ?'ui.layer.c59_no_alias':'ui.layer.c59_readonly';
    const info=document.querySelector('#layerManagerBindings .layerManagerEmpty');
    if(info){info.textContent=enabled?'':t(reason);info.hidden=enabled;}
    const note=modal.querySelector('.layerManagerNote');
    if(note){note.hidden=true;note.textContent='';}
    setBackendMessage('layerManagerStatus','', '');
  }
  // C65: original layer-creation modal, reusing the native v2 alias picker.
  let c65PickerRow=null;
  function c65OpenPicker(row){
    if(!row?.isConnected||!c65Enabled()||c59Pending||c59Unknown)return;
    c59PickerRow=null;c65PickerRow=row;
    const existing=Boolean(row.dataset.customName);
    openNewLayerModal(row,existing?'trigger':'create');
    document.getElementById('newLayerNameField').hidden=false;
    document.getElementById('newLayerSubtitle').textContent='';
    document.getElementById('newLayerTitle').textContent=t(existing?'ui.layer.c41_rebind':'ui.layer.c40_create');
    document.getElementById('newLayerHelp').textContent=t(existing?'ui.layer.c41_rebind_help':'ui.layer.c59_choose_help');
    document.getElementById('newLayerConfirm').textContent=t(existing?'ui.confirm':'ui.layer.c40_create');
    if(existing)document.getElementById('newLayerName').value=row.dataset.customName;
    c59DrawPicker(existing?row.dataset.trigger:'');
  }
  let c65CompletedOp=null;
  function c65Submit(op,trigger,name,physical_id,extra={}){
    if(!c65Enabled()||c59Pending||c59Unknown||!c59F.test(trigger)||
       !c65Name.test(name)||c65Reserved.has(name.toLowerCase()))return;
    if(op!=='delete'&&c59Inputs().filter(x=>x.target===trigger&&x.physical===physical_id).length!==1)return;
    if(op==='update'&&(!c59F.test(extra.old_trigger)||!c65Name.test(extra.old_name)))return;
    if(op==='to_standard'&&!['Shift','Ctrl','Win','AltGr','ShiftAltGr','Alt'].includes(extra.standard_kind))return;
    const id='v2-custom-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2,9);
    c59Pending=id;c65CompletedOp={op,trigger,name,physical_id};
    setLayerManagerBusy(true,t('ui.layer.c40_saving'));
    window.parent.postMessage({app:'AutoHotkeyMap',action:'v2-custom-layer-write',params:{
      request_id:id,op,trigger,name,physical_id,
      ...(op==='update'?{old_trigger:extra.old_trigger,old_name:extra.old_name}:{}),
      ...(op==='to_standard'?{standard_kind:extra.standard_kind}:{}),
      keyboard_id:DATA.active_devices.keyboard,
      keyboard_layout_hash:DATA.keymap_editor.keyboard_layout_hash,
      main_sha256:c65State().main_sha256,source_sha256:c65State().source_sha256,
      virtual_sha256:DATA.v2_managed_virtual_inputs.source_sha256,
      standard_sha256:c59State().source_sha256,
      ...(op==='delete'?{output_sha256:DATA.v2_managed_custom_outputs?.source_sha256??null}:{}),
      acknowledged:true
    }},'*');
    c59Timer=window.setTimeout(()=>{
      if(c59Pending!==id)return;
      c59Pending=null;c59Timer=null;c59Unknown=true;c65CompletedOp=null;
      setLayerManagerBusy(false);c59ProtectUnknown();
      c59Status('ui.layer.c50_unknown_commit',true);
    },45000);
  }
  function c65OfferAliasRestoration(alias){
    const original=c59Aliases().filter(a=>a.physical===alias?.physical&&
      a.target===alias?.target&&a.source===alias?.source);
    if(original.length!==1){c46ReloadLayerManager();return;}
    const dismiss=e=>{
      e.preventDefault();e.stopImmediatePropagation();
      cleanup();closeLayoutDiscardModal();c46ReloadLayerManager();
    };
    const cancel=document.getElementById('layoutDiscardCancel');
    const close=document.getElementById('layoutDiscardClose');
    const cleanup=()=>{cancel.removeEventListener('click',dismiss,true);close.removeEventListener('click',dismiss,true);};
    cancel.addEventListener('click',dismiss,true);close.addEventListener('click',dismiss,true);
    openLayoutDiscardModal({
      title:t('ui.layer.c46_restore_title'),
      body:t('ui.layer.c46_restore_body',{source:alias.source,target:alias.target}),
      cancel:t('ui.layer.c46_keep_alias'),confirm:t('ui.layer.c46_restore_alias'),
      action:()=>{
        cleanup();
        if(c59Pending||c59Unknown){c46ReloadLayerManager();return;}
        const id='v2-restore-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2,8);
        c59Pending=id;
        setLayerManagerBusy(true,t('ui.layer.c40_saving'));
        window.parent.postMessage({app:'AutoHotkeyMap',action:'v2-virtual-input-write',params:{
          request_id:id,physical_id:alias.physical,source_input:alias.source,target:'',
          keyboard_id:DATA.active_devices.keyboard,
          keyboard_layout_hash:DATA.keymap_editor.keyboard_layout_hash,
          source_sha256:DATA.v2_managed_virtual_inputs.source_sha256,
          main_sha256:DATA.v2_managed_virtual_inputs.main_sha256,
          acknowledged:true
        }},'*');
        c59Timer=window.setTimeout(()=>{
          if(c59Pending!==id)return;
          c59Pending=null;c59Timer=null;c59Unknown=true;
          setLayerManagerBusy(false);c59ProtectUnknown();c59Status('ui.layer.c50_unknown_commit',true);
        },45000);
      }
    });
    document.getElementById('layoutDiscardConfirm').classList.add('c46NeutralConfirm');
  }
  window.addEventListener('message',event=>{
    const p=event.data;
    if(event.source!==window.parent||!p||p.app!=='AutoHotkeyMap'||
       p.action!=='v2-virtual-input-result'||p.request_id!==c59Pending||
       !String(c59Pending).startsWith('v2-restore-'))return;
    c59Pending=null;
    if(c59Timer!==null){window.clearTimeout(c59Timer);c59Timer=null;}
    if(p.ok===true&&c59Hash(p.new_hash)){c46ReloadLayerManager();return;}
    if(p.ok===true||p.error_code==='unknown_outcome')c59Unknown=true;
    setLayerManagerBusy(false);
    if(c59Unknown){c59ProtectUnknown();c59Status('ui.layer.c50_unknown_commit',true);}
    else setBackendMessage('layerManagerStatus',String(p.message||t('ui.layer.c40_failed')).slice(0,320),'error');
  });
  // Capture before historical v1 composite-save handler; no generic Save.
  document.getElementById('newLayerConfirm').addEventListener('click',event=>{
    const row=c65PickerRow;
    if(!DATA.v2_index||!row||!row.isConnected||layerPickerTargetRow!==row||
       !document.getElementById('newLayerModal').classList.contains('on'))return;
    event.preventDefault();event.stopImmediatePropagation();
    if(c59Pending||c59Unknown||!c65Enabled())return;
    const name=document.getElementById('newLayerName').value.trim();
    const trigger=document.getElementById('newLayerTrigger').value;
    const physical=document.getElementById('newLayerPhysicalId').value;
    const oldTrigger=String(row.dataset.trigger||'');
    const oldName=String(row.dataset.customName||'');
    const validName=c65Name.test(name)&&!c65Reserved.has(name.toLowerCase())&&
      !Object.entries(c65Bindings()).some(([key,n])=>key!==oldTrigger&&n.toLowerCase()===name.toLowerCase());
    if(!validName){
      document.getElementById('newLayerName').classList.add('newLayerInvalid');
      setBackendMessage('newLayerStatus',t('ui.layer.invalid_name'),'error');return;
    }
    if(!c59F.test(trigger)||c59Existing()[trigger]||
       (c65Bindings()[trigger]&&trigger!==oldTrigger)||
       c59Inputs().filter(a=>a.target===trigger&&a.physical===physical).length!==1){
      setBackendMessage('newLayerStatus',t('ui.layer.c59_no_alias'),'error');return;
    }
    c65PickerRow=null;
    if(oldName){
      if(trigger===oldTrigger&&name===oldName){closeNewLayerModal();return;}
      closeNewLayerModal();
      ahkmapConfirmLayerAction(t('ui.layer.c41_confirm_rebind'),
        oldName+' ('+oldTrigger+') → '+name+' ('+trigger+')?',
        ()=>c65Submit('update',trigger,name,physical,{old_trigger:oldTrigger,old_name:oldName}));
      return;
    }
    closeNewLayerModal();
    c65Submit('create',trigger,name,physical);
  },true);
  window.addEventListener('message',event=>{
    const p=event.data;
    if(event.source!==window.parent||!p||p.app!=='AutoHotkeyMap'||
       p.action!=='v2-custom-layer-result'||p.request_id!==c59Pending)return;
    c59Pending=null;
    const completed=c65CompletedOp;c65CompletedOp=null;
    if(c59Timer!==null){window.clearTimeout(c59Timer);c59Timer=null;}
    if(p.ok===true&&c59Hash(p.new_hash)){
      if(completed?.op==='delete'&&p.virtual_cleanup_candidate){
        setLayerManagerBusy(false);c59ProtectUnknown();
        c65OfferAliasRestoration(p.virtual_cleanup_candidate);return;
      }
      c46ReloadLayerManager();return;
    }
    if(p.ok===true||p.error_code==='unknown_outcome')c59Unknown=true;
    setLayerManagerBusy(false);
    if(c59Unknown){c59ProtectUnknown();c59Status('ui.layer.c50_unknown_commit',true);}
    else setBackendMessage('layerManagerStatus',String(p.message||t('ui.layer.c40_failed')).slice(0,320),'error');
  });
  document.getElementById('newLayerConfirm').addEventListener('click',event=>{
    if(!DATA.v2_index||!c59PickerRow||
       !document.getElementById('newLayerModal').classList.contains('on'))return;
    event.preventDefault();event.stopImmediatePropagation();
    const row=c59PickerRow;
    const kind={ShiftMap:'Shift',CtrlMap:'Ctrl',WinMap:'Win',AltMap:'Alt',AltGrMap:'AltGr',ShiftAltGrMap:'ShiftAltGr'}[row?.querySelector('[data-role="map"]')?.value];
    const trigger=document.getElementById('newLayerTrigger').value;
    const physical=document.getElementById('newLayerPhysicalId').value;
    const oldTrigger=String(row?.dataset.trigger||'');
    const exactAlias=c59Inputs().filter(a=>a.target===trigger&&a.physical===physical).length===1;
    if(!row?.isConnected||!kind||!c59F.test(trigger)||!exactAlias){
      setBackendMessage('newLayerStatus',t('ui.layer.c59_no_alias'),'error');return;
    }
    c59PickerRow=null;
    if(oldTrigger){
      if(trigger===oldTrigger){closeNewLayerModal();return;}
      if(c59Existing()[trigger]){setBackendMessage('newLayerStatus',t('ui.layer.c40_no_trigger'),'error');c59PickerRow=row;return;}
      closeNewLayerModal();
      ahkmapConfirmLayerAction(t('ui.layer.c55_confirm_title'),kind+': '+oldTrigger+' → '+trigger+'?',
        ()=>c59Submit('rebind',trigger,kind,physical,oldTrigger));
      return;
    }
    if(c59Existing()[trigger]){setBackendMessage('newLayerStatus',t('ui.layer.c59_no_alias'),'error');c59PickerRow=row;return;}
    closeNewLayerModal();
    ahkmapConfirmLayerAction(t('ui.confirm'),trigger+' → '+kind+'?',
      ()=>c59Submit('create',trigger,kind,physical));
  },true);
  // No v2 modal can be dismissed while the writer ACK is still pending.
  const c59LayerModal=document.getElementById('layerManagerModal');
  c59LayerModal.addEventListener('click',event=>{
    if(!DATA.v2_index||!c59Pending)return;
    if(event.target===c59LayerModal||event.target.closest?.('#layerManagerClose,#layerManagerCancel')){
      event.preventDefault();event.stopImmediatePropagation();
    }
  },true);
  document.addEventListener('keydown',event=>{
    if(!DATA.v2_index||!c59Pending||event.key!=='Escape'||
       !c59LayerModal.classList.contains('on'))return;
    event.preventDefault();event.stopImmediatePropagation();
  },true);
  window.addEventListener('message',event=>{
    const reply=event.data;
    if(event.source!==window.parent||!reply||reply.app!=='AutoHotkeyMap'||
       reply.action!=='v2-standard-modifier-result'||reply.request_id!==c59Pending)return;
    c59Pending=null;
    if(c59Timer!==null){window.clearTimeout(c59Timer);c59Timer=null;}
    if(reply.ok===true&&c59Hash(reply.new_hash)){
      // The only trusted completion is the source-owned postcommit SHA.
      window.location.hash='ahkmap-layer-resume';window.location.reload();
      return;
    }
    if(reply.ok===true||reply.error_code==='unknown_outcome')c59Unknown=true;
    setLayerManagerBusy(false);
    if(c59Unknown){c59ProtectUnknown();c59Status('ui.layer.c50_unknown_commit',true);}
    else setBackendMessage('layerManagerStatus',layerDiagnostic(String(reply.message||t('ui.layer.c40_failed')).slice(0,320)),'error');
  });
  // Legacy layer row close guard, independent of the retired policy editor.
  let c50UnknownCommit=false;
  function c50RequestLayerClose(){
    if(DATA.v2_index){reallyCloseLayerManager();return;}
    if(lifecycleInFlight){setBackendMessage('layerManagerStatus',t('ui.layer.c40_saving'));return;}
    closeLayerManager();
  }
  function mountC49Commit(modal){
    if(DATA.v2_index)return;
    const save=document.getElementById('layerManagerSave');
    if(save){save.hidden=true;save.disabled=true;}
    const custom=modal.querySelector('#layerManagerCustomBindings');
    const prune=()=>{
      for(const row of custom?.querySelectorAll('.layerManagerCustomRow')||[]){
        const select=row.querySelector('[data-role="map"]');
        const owned=(DATA.keymap_editor?.named_layers||[]).some(n=>n.map===select?.value);
        for(const option of [...(select?.options||[])]){
          if(option.value==='BaseMap'){option.remove();continue;}
          if(owned&&option.value&&!option.value.startsWith('Keymaps_Custom_')){
            // Never communicate runtime availability through a grey item.
            // The change handler reports a precise refusal when necessary.
            option.disabled=!['ShiftMap','CtrlMap','WinMap','AltGrMap','ShiftAltGrMap','AltMap'].includes(option.value);
          }
        }
      }
    };
    prune();
    if(modal._c49Observer)modal._c49Observer.disconnect();
    modal._c49Observer=new MutationObserver(prune);
    if(custom)modal._c49Observer.observe(custom,{childList:true});
    if(!modal.dataset.c50CloseGuard){
      modal.dataset.c50CloseGuard='1';
      modal.addEventListener('click',event=>{
        if(event.target===modal || event.target.closest?.('#layerManagerClose,#layerManagerCancel')){
          event.preventDefault();event.stopImmediatePropagation();
          c50RequestLayerClose();
        }
      },true);
      document.addEventListener('keydown',event=>{
        if(event.key!=='Escape'||!modal.classList.contains('on')||
          ['layoutDiscardModal','newLayerModal'].some(id=>
            document.getElementById(id)?.classList.contains('on')))return;
        event.preventDefault();event.stopImmediatePropagation();
        c50RequestLayerClose();
      },true);
    }
  }
  // The action already commits immediately in the create-modal handler;
  // clarify it with an explicit localized label, leaving the same button and
  // interaction (no duplicate confirm).
  const c51CreateConfirm=document.getElementById('newLayerConfirm');
  const c51CreateModal=document.getElementById('newLayerModal');
  if(c51CreateConfirm&&c51CreateModal){
    const update=()=>{
      if(c51CreateModal.classList.contains('on'))
        c51CreateConfirm.textContent=layerPickerMode==='create'?
          t('ui.layer.c40_create'):t('ui.confirm');
    };
    new MutationObserver(update).observe(c51CreateModal,{attributes:true,attributeFilter:['class']});
  }
  // Project previews run in a sandbox that forbids native confirm/prompt.
  // Reuse the historical in-page confirmation modal for scoped layer actions.
  function ahkmapConfirmLayerAction(title,body,action){
    document.getElementById('layoutDiscardConfirm').classList.remove('c46NeutralConfirm');
    openLayoutDiscardModal({title,body,cancel:t('ui.cancel'),confirm:t('ui.confirm'),action});
  }
  // C40: use the ORIGINAL trigger row and original physical-key picker.
  // Save stays disabled. Only complete NEW drafts and individually verified
  // existing writer-owned names can be sent to the scoped v1 endpoints.
  let lifecycleInFlight=null;
  let lifecyclePickerRow=null;
  let standardRebindRow=null; // C55: separate from the named-layer rename/rebind editor.
  const lifecycleRequests=new Map();
  function layerDiagnostic(message){
    const known={
      'An explicit hotkey depends on this modifier trigger':'ui.layer.native_manual_conflict',
      'Explicit v2 hotkey depends on this virtual trigger':'ui.layer.native_manual_conflict',
      'Manual hotkey uses this virtual modifier prefix':'ui.layer.native_manual_conflict',
      'Explicit hotkey already uses this Shift trigger':'ui.layer.native_manual_conflict',
      'An explicit AHK hotkey already owns this output':'ui.layer.projection_output_conflict',
      'Reserve explicit hotkey suffixes before enabling the layer blocker':'ui.layer.projection_block_conflict',
      'This legacy projection can only mirror a standard output map':'ui.layer.projection_only',
      'Layer trigger already assigned':'ui.layer.trigger_owned',
      'Layer projection no longer matches the selected row':'ui.layer.c40_failed'
    };
    return known[message]?t(known[message]):message;
  }
  function lifecycleStatus(message,error=false){
    setBackendMessage('layerManagerStatus',error?layerDiagnostic(message):message,error?'error':'');
  }
  function lifecycleSubmit(params){
    if(lifecycleInFlight||DATA.v2_index)return;
    const id='layer-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2,9);
    lifecycleInFlight=id;
    lifecycleRequests.set(id,params);
    for(const button of document.querySelectorAll('[data-owned-layer-action]'))button.disabled=true;
    lifecycleStatus(t('ui.layer.c40_saving'));
    window.parent.postMessage({app:'AutoHotkeyMap',action:'v1-layer-lifecycle-write',params:{
      request_id:id,source_sha256:DATA.keymap_editor.file_hash,acknowledged:true,...params}},'*');
  }
  // C54: change a SAVED row's standard modifier destination with a single
  // authenticated transaction. Nonempty custom maps, explicit Fxx hotkeys and
  // manual references remain protected by the backend. The preview must not
  // claim an immediate save without a validated post-commit hash.
  let c54RetargetTimer=null;
  function c54Retarget(trigger,target){
    if(DATA.v2_index||lifecycleInFlight||c50UnknownCommit)return;
    const aliases=DATA.keymap_editor?.virtual_inputs||[];
    const alias=aliases.find(v=>v.target===trigger);
    const direct=(DATA.keyboard_layout?.keys||[]).find(k=>k.configurable!==false&&k.input===trigger&&
      !aliases.some(v=>v.target===trigger||v.source===trigger||v.physical===k.physical_id));
    const projection=(DATA.keymap_editor?.standard_projections||[]).some(x=>x.trigger===trigger);
    const physical=alias?.physical||direct?.physical_id||(projection?trigger:'');
    const keyboard_id=String(DATA.active_devices?.keyboard||'');
    const keyboard_layout_hash=DATA.keymap_editor?.keyboard_layout_hash||'';
    const source_sha256=DATA.keymap_editor?.file_hash||'';
    if(!physical||!/^F(?:1[3-9]|2[0-4])$/.test(trigger)||
       !['ShiftMap','CtrlMap','WinMap','AltGrMap','ShiftAltGrMap','AltMap'].includes(target.replace(/^Native:/,''))||
       !/^[a-f0-9]{64}$/i.test(keyboard_layout_hash)||
       !/^[a-f0-9]{64}$/i.test(source_sha256)){
      lifecycleStatus(t('ui.layer.c49_reassign_limits'),true);return;
    }
    const id='retarget-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2,9);
    lifecycleInFlight=id;
    lifecycleStatus(t('ui.layer.c40_saving'));
    window.parent.postMessage({app:'AutoHotkeyMap',action:'v1-layer-destination-write',params:{
      request_id:id,trigger,target,physical_id:physical,
      keyboard_id,keyboard_layout_hash,source_sha256,acknowledged:true
    }},'*');
    c54RetargetTimer=window.setTimeout(()=>{
      if(lifecycleInFlight!==id)return;
      lifecycleInFlight=null;c54RetargetTimer=null;c50UnknownCommit=true;
      lifecycleStatus(t('ui.layer.c50_unknown_commit'),true);
    },45000);
  }
  window.addEventListener('message',event=>{
    const p=event.data;
    if(event.source!==window.parent||!p||p.app!=='AutoHotkeyMap'||
       p.action!=='v1-layer-destination-result'||p.request_id!==lifecycleInFlight)return;
    lifecycleInFlight=null;
    if(c54RetargetTimer!==null){window.clearTimeout(c54RetargetTimer);c54RetargetTimer=null;}
    if(p.ok===true&&/^[a-f0-9]{64}$/i.test(p.new_hash||'')){
      DATA.keymap_editor.file_hash=p.new_hash;
      window.location.hash='ahkmap-layer-resume';window.location.reload();
    }else{
      if(p.ok===true)c50UnknownCommit=true;
      lifecycleStatus(p.ok===true?t('ui.layer.c50_unknown_commit'):
        String(p.message||t('ui.layer.c40_failed')).slice(0,320),true);
    }
  });
  // C55: same original physical-key selector and pencil for already-owned
  // standard modifier rows. One authenticated request atomically replaces only
  // the source-owned binding, leaving BOTH virtual aliases unchanged.
  let c55RebindTimer=null;
  function c55Submit(kind,old_trigger,new_trigger,physical_id){
    if(DATA.v2_index||lifecycleInFlight||c50UnknownCommit)return;
    const keyboard_id=String(DATA.active_devices?.keyboard||'');
    const keyboard_layout_hash=DATA.keymap_editor?.keyboard_layout_hash||'';
    const source_sha256=DATA.keymap_editor?.file_hash||'';
    if(!['Shift','Ctrl','Win','AltGr','ShiftAltGr','Alt'].includes(kind)||
       !/^F(?:1[3-9]|2[0-4])$/.test(old_trigger)||
       !/^F(?:1[3-9]|2[0-4])$/.test(new_trigger)||
       !/^[a-f0-9]{64}$/i.test(keyboard_layout_hash)||
       !/^[a-f0-9]{64}$/i.test(source_sha256)){
      lifecycleStatus(t('ui.layer.c41_invalid_rebind'),true);return;
    }
    const id='standard-rebind-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2,9);
    lifecycleInFlight=id;
    lifecycleStatus(t('ui.layer.c40_saving'));
    window.parent.postMessage({app:'AutoHotkeyMap',action:'v1-standard-binding-rebind-write',params:{
      request_id:id,kind,old_trigger,new_trigger,physical_id,
      keyboard_id,keyboard_layout_hash,source_sha256,acknowledged:true
    }},'*');
    c55RebindTimer=window.setTimeout(()=>{
      if(lifecycleInFlight!==id)return;
      lifecycleInFlight=null;c55RebindTimer=null;c50UnknownCommit=true;
      lifecycleStatus(t('ui.layer.c50_unknown_commit'),true);
    },45000);
  }
  window.addEventListener('message',event=>{
    const p=event.data;
    if(event.source!==window.parent||!p||p.app!=='AutoHotkeyMap'||
       p.action!=='v1-standard-binding-rebind-result'||p.request_id!==lifecycleInFlight)return;
    lifecycleInFlight=null;
    if(c55RebindTimer!==null){window.clearTimeout(c55RebindTimer);c55RebindTimer=null;}
    if(p.ok===true&&/^[a-f0-9]{64}$/i.test(p.new_hash||'')){
      DATA.keymap_editor.file_hash=p.new_hash;
      window.location.hash='ahkmap-layer-resume';window.location.reload();
    }else{
      if(p.ok===true)c50UnknownCommit=true;
      lifecycleStatus(p.ok===true?t('ui.layer.c50_unknown_commit'):
        String(p.message||t('ui.layer.c40_failed')).slice(0,320),true);
    }
  });
  function c55EditStandard(row,kind){
    if(lifecycleInFlight||DATA.v2_index||c50UnknownCommit)return;
    standardRebindRow=row;
    openNewLayerModal(row,'trigger');
  }
  function mountOwnedLayerLifecycle(modal){
    if(DATA.v2_index||!/^[a-f0-9]{64}$/i.test(DATA.keymap_editor?.file_hash||''))return;
    const add=document.getElementById('layerManagerAddTrigger');
    // The general Save cannot persist composite drafts. Hide it in writable
    // v1 rather than suggesting a second, impossible save step.
    const compositeSave=document.getElementById('layerManagerSave');
    compositeSave.disabled=true;compositeSave.hidden=true;
    // Only this original control becomes available. The historical Save,
    // existing row selectors/trigger editors and policy checkboxes stay gated.
    add.disabled=false;add.removeAttribute('aria-disabled');
    const keys=(DATA.keyboard_layout?.keys||[]).filter(k=>
      k?.configurable!==false&&/^F(?:1[3-9]|2[0-4])$/.test(String(k.input||'')));
    const unique=keys.filter(k=>keys.filter(o=>o.input===k.input).length===1);
    const note=modal.querySelector('.layerManagerNote');
    if(note){note.hidden=true;note.textContent='';}
    // C46: no separate Create button. Confirming the NEW picker performs the
    // scoped backend commit directly; the legacy composite Save stays disabled.
    // New rows are produced by the unchanged original Add trigger handler.
    // For a new row only, retain the original "+ New layer" picker and block
    // arbitrary rebinding of any existing map through the historical Save.
    if(!add.dataset.ownedLayerWired){
      add.dataset.ownedLayerWired='1';
      add.addEventListener('click',()=>{
        const rows=[...modal.querySelectorAll('#layerManagerCustomBindings .layerManagerCustomRow')];
        const existing=new Set((DATA.keymap_editor.named_layers||[]).map(x=>x.map));
        const draft=rows.find(row=>!row.querySelector('[data-role="map"]')?.value);
        if(draft){
          const select=draft.querySelector('[data-role="map"]');
          // C68: selecting a destination never depends on current F-key
          // availability. The picker presents the actual selectable keys,
          // and the server rejects unsupported runtime or collisions.
          for(const option of select.options)
            if(['ShiftMap','AltGrMap','ShiftAltGrMap','CtrlMap','AltMap','WinMap'].includes(option.value))
              option.disabled=false;
          // A second trigger for the SAME named layer is unsupported: omit
          // that impossible destination instead of offering a grey item.
          for(const option of [...select.options])
            if(option.value.startsWith('Keymaps_Custom_')&&existing.has(option.value))option.remove();
        }
      });
    }
    // C44: the original matrix already provides EXACTLY one pencil and one
    // trash icon in its 66px action column. Rebind those original controls
    // to scoped source-owned writers instead of appending text buttons.
    // Capture suppresses the legacy composite-save listeners safely.
    for(const row of modal.querySelectorAll('#layerManagerCustomBindings .layerManagerCustomRow')){
      // C48: existing rows must remain usable as native dropdowns. The
      // historical composite Save is NOT writable; a changed owner map must
      // be handled by a separate contract, not silently staged as a write.
      const mapSelect=row.querySelector('[data-role="map"]');
      if(mapSelect&&!mapSelect.dataset.c48Selectable){
        mapSelect.disabled=false;
        mapSelect.removeAttribute('aria-disabled');
        const original=mapSelect.value;
        const projection=(DATA.keymap_editor?.standard_projections||[]).find(x=>x.trigger===row.dataset.trigger&&x.map===original);
        if(projection){
          const standard=['ShiftMap','CtrlMap','AltMap','WinMap','AltGrMap','ShiftAltGrMap'];
          // A standard destination always means a native modifier on edit.
          // An untouched historical projection is not silently converted.
          const known=new Set();
          for(const option of [...mapSelect.options]){
            if(!standard.includes(option.value)||known.has(option.value))option.remove();
            else {known.add(option.value);option.disabled=false;}
          }
          for(const kind of ['Shift','Ctrl','Alt','Win','AltGr','ShiftAltGr']){
            const value=kind+'Map';if(known.has(value))continue;
            const option=document.createElement('option');option.value=value;option.textContent=kind==='ShiftAltGr'?'Shift + AltGr':kind;mapSelect.append(option);
          }
          mapSelect.value=original;
        }
        mapSelect.dataset.c48Selectable='1';
        mapSelect.addEventListener('change',event=>{
          const proposed=mapSelect.value;
          const trigger=String(row.dataset.trigger||'');
          const previous=original;
          if(proposed===previous)return;
          event.stopImmediatePropagation();
          // Native modifiers have an independent owned runtime registry. A
          // custom->native conversion is possible only for an EMPTY named map;
          // no output, policy or hotkey is silently transferred into Shift etc.
          if(projection){
            mapSelect.value=previous;
            if(!['ShiftMap','CtrlMap','AltMap','WinMap','AltGrMap','ShiftAltGrMap'].includes(proposed))return;
            ahkmapConfirmLayerAction(t('ui.layer.c54_title'),
              t('ui.layer.native_conversion')+' '+trigger+' → '+String(mapSelect.querySelector('option[value="'+proposed+'"]')?.textContent||proposed),
              ()=>c54Retarget(trigger,'Native:'+proposed));
            return;
          }
          const nativeDest=['ShiftMap','CtrlMap','WinMap','AltGrMap','ShiftAltGrMap','AltMap'];
          if(nativeDest.includes(proposed)&&(!DATA.keymap_editor?.extra_runtime_ready||
              (proposed==='AltMap'&&!DATA.keymap_editor?.alt_runtime_ready))){
            mapSelect.value=previous;
            lifecycleStatus(t('ui.layer.c52_engine_upgrade'),true);return;
          }
          if(nativeDest.includes(proposed)&&DATA.keymap_editor?.extra_runtime_ready){
            mapSelect.value=previous;
            if((previous.startsWith('Keymaps_Custom_')&&DATA.keymap_editor?.outputs?.[previous]&&
               Object.keys(DATA.keymap_editor.outputs[previous]).length>0)){
              lifecycleStatus(t('ui.layer.c54_nonempty'),true);return;
            }
            ahkmapConfirmLayerAction(t('ui.layer.c54_title'),
              t('ui.layer.c54_confirm')+' '+trigger+' → '+
              String(mapSelect.querySelector('option[value="'+proposed+'"]')?.textContent||proposed),
              ()=>c54Retarget(trigger,proposed));
            return;
          }
          // The old batch destination swap endpoint was retired in Cleanup01.
          mapSelect.value=previous;
          lifecycleStatus(t('ui.layer.c49_reassign_limits'),true);
        },true);
      }
      const map=row.querySelector('[data-role="map"]')?.value;
      const owned=(DATA.keymap_editor.named_layers||[]).filter(x=>x.map===map&&
        x.map==='Keymaps_Custom_'+x.name&&/^[A-Za-z][A-Za-z0-9_]{0,30}$/.test(x.name));
      // C52: extra native modifiers are owned source-backed records.  The
      // original two icons remain; deleting only the modifier record never
      // deletes the independently saved F-key alias.
      const extraKinds={AltGrMap:'AltGr',ShiftAltGrMap:'ShiftAltGr',CtrlMap:'Ctrl',WinMap:'Win',AltMap:'Alt'};
      const projection=(DATA.keymap_editor?.standard_projections||[]).some(x=>x.trigger===row.dataset.trigger&&x.map===map);
      if(projection){
        const kind={ShiftMap:'Shift',AltGrMap:'AltGr',ShiftAltGrMap:'ShiftAltGr'}[map];
        const edit=row.querySelector('.triggerEdit'),remove=row.querySelector('.removeTrigger');
        if(edit&&remove&&!remove.dataset.projectionWired){
          remove.dataset.projectionWired='1';edit.hidden=false;edit.disabled=false;edit.removeAttribute('aria-disabled');
          remove.hidden=false;remove.disabled=false;remove.removeAttribute('aria-disabled');
          row.querySelector('.layerManagerRowActions').hidden=false;
          edit.addEventListener('click',event=>{event.preventDefault();event.stopImmediatePropagation();c55EditStandard(row,kind);},true);
          remove.addEventListener('click',event=>{
            event.preventDefault();event.stopImmediatePropagation();if(lifecycleInFlight)return;
            const trigger=String(row.dataset.trigger||'');
            ahkmapConfirmLayerAction(t('ui.layer.remove_binding'),t('ui.layer.projection_delete')+' '+trigger+'?',
              ()=>lifecycleSubmit({op:kind==='Shift'?'shift-delete':'standard-delete',name:kind,trigger}));
          },true);
        }
        continue;
      }
      const extraKind=extraKinds[map];
      const extraOwned=(DATA.keymap_editor?.standard_extra_owned||[]).some(x=>
        x.trigger===String(row.dataset.trigger||'')&&x.kind===extraKind);
      if(extraKind&&extraOwned){
        const actions=row.querySelector('.layerManagerRowActions');
        const edit=actions?.querySelector('.triggerEdit');
        const remove=actions?.querySelector('.removeTrigger');
        if(edit&&remove&&!remove.dataset.c52ExtraWired){
          remove.dataset.c52ExtraWired='1';edit.hidden=false;edit.disabled=false;
          edit.removeAttribute('aria-disabled');
          edit.addEventListener('click',event=>{
            event.preventDefault();event.stopImmediatePropagation();
            c55EditStandard(row,extraKind);
          },true);
          remove.hidden=false;remove.disabled=false;remove.removeAttribute('aria-disabled');actions.hidden=false;
          remove.addEventListener('click',event=>{
            event.preventDefault();event.stopImmediatePropagation();
            if(lifecycleInFlight)return;
            const trigger=String(row.dataset.trigger||'');
            ahkmapConfirmLayerAction(t('ui.layer.remove_binding'),
              extraKind+' ('+trigger+')?',
              ()=>lifecycleSubmit({op:'standard-delete',name:extraKind,trigger}));
          },true);
        }
        continue;
      }
      // C46: one additional source-owned binding to the actual standard
      // ShiftMap, using the runtime's existing held virtual-Shift semantics.
      if(map==='ShiftMap'&&
         (DATA.keymap_editor?.standard_shift_owned||[]).includes(String(row.dataset.trigger||''))){
        const actions=row.querySelector('.layerManagerRowActions');
        const edit=actions?.querySelector('.triggerEdit');
        const remove=actions?.querySelector('.removeTrigger');
        if(edit&&remove&&!remove.dataset.c46ShiftWired){
          remove.dataset.c46ShiftWired='1';
          edit.hidden=false;edit.disabled=false;edit.removeAttribute('aria-disabled');
          edit.addEventListener('click',event=>{
            event.preventDefault();event.stopImmediatePropagation();
            c55EditStandard(row,'Shift');
          },true);
          remove.hidden=false;remove.disabled=false;
          actions.hidden=false;
          remove.addEventListener('click',event=>{
            event.preventDefault();event.stopImmediatePropagation();
            if(lifecycleInFlight)return;
            const trigger=String(row.dataset.trigger||'');
            ahkmapConfirmLayerAction(t('ui.layer.c46_shift_delete_title'),
              t('ui.layer.c46_shift_delete_body',{trigger}),
              ()=>lifecycleSubmit({op:'shift-delete',name:'Shift',trigger}));
          },true);
        }
        continue;
      }
      if(owned.length!==1)continue;
      const actions=row.querySelector('.layerManagerRowActions');
      const edit=actions?.querySelector('.triggerEdit');
      const remove=actions?.querySelector('.removeTrigger');
      if(!actions||!edit||!remove||edit.dataset.c44OwnedWired)continue;
      edit.dataset.c44OwnedWired='1';
      edit.hidden=false;remove.hidden=false;actions.hidden=false;
      edit.disabled=false;remove.disabled=false;
      edit.removeAttribute('aria-disabled');remove.removeAttribute('aria-disabled');
      edit.title=t('ui.notice.17c454744f');
      edit.setAttribute('aria-label',edit.title);
      remove.title=t('ui.layer.remove_binding');
      remove.setAttribute('aria-label',remove.title);
      edit.addEventListener('click',event=>{
        event.preventDefault();event.stopImmediatePropagation();
        if(lifecycleInFlight||DATA.v2_index)return;
        if((DATA.keymap_editor?.block_policies||[]).some(p=>p.prefix===String(row.dataset.trigger||'')+' & ') &&
           !(DATA.keymap_editor?.owned_block_policies||[]).includes(String(row.dataset.trigger||''))){
          lifecycleStatus(t('ui.layer.c47_remove_policy_first'),true);return;
        }
        lifecyclePickerRow=row;
        openNewLayerModal(row,'trigger');
        document.getElementById('newLayerNameField').hidden=false;
      },true);
      remove.addEventListener('click',event=>{
        event.preventDefault();event.stopImmediatePropagation();
        if(lifecycleInFlight||DATA.v2_index)return;
        if((DATA.keymap_editor?.block_policies||[]).some(p=>p.prefix===String(row.dataset.trigger||'')+' & ') &&
           !(DATA.keymap_editor?.owned_block_policies||[]).includes(String(row.dataset.trigger||''))){
          lifecycleStatus(t('ui.layer.c47_remove_policy_first'),true);return;
        }
        const name=owned[0].name;
        const outputs=Object.keys(DATA.keymap_editor.outputs?.[map]||{}).length;
        const trigger=String(row.dataset.trigger||'');
        const alias=(DATA.keymap_editor?.virtual_inputs||[]).find(v=>
          v.target===trigger&&/^F(?:1[3-9]|2[0-4])$/.test(trigger));
        ahkmapConfirmLayerAction(t('ui.layer.c40_confirm_delete'),
          name+' ('+outputs+' '+t('ui.layer.c40_outputs')+')?',
          ()=>lifecycleSubmit({op:'delete',name}));
      },true);
    }
  }
  // C46: one Confirm is ONE committed operation. No provisional row,
  // second confirmation, duplicate Create button or disabled general Save.
  // C46: a new ShiftMap row is NOT a new custom layer. Reuse its original
  // F-key picker, then commit one narrowly supported *virtual* Shift binding.
  document.getElementById('newLayerConfirm').addEventListener('click',event=>{
    if(DATA.v2_index||layerPickerMode!=='trigger'||
       !document.getElementById('newLayerModal').classList.contains('on'))return;
    const row=layerPickerTargetRow;
    const kindByMap={ShiftMap:'Shift',AltGrMap:'AltGr',ShiftAltGrMap:'ShiftAltGr',
      CtrlMap:'Ctrl',WinMap:'Win',AltMap:'Alt'};
    const modifierKind=kindByMap[row?.querySelector('[data-role="map"]')?.value]||'';
    if(!row?.isConnected||!modifierKind||row.dataset.trigger)return;
    event.preventDefault();event.stopImmediatePropagation();
    if(lifecycleInFlight)return;
    const trigger=document.getElementById('newLayerTrigger').value;
    const physical=document.getElementById('newLayerPhysicalId').value;
    const matches=(DATA.keyboard_layout?.keys||[]).filter(k=>
      k.configurable!==false&&ahkInputForItem(k)===trigger);
    const aliases=(DATA.keymap_editor?.virtual_inputs||[]).filter(v=>
      v.target===trigger&&v.physical===physical&&
      matches.length===1&&v.source===matches[0].input);
    const direct=matches.length===1&&matches[0].physical_id===physical&&aliases.length===0&&
      !(DATA.keymap_editor?.virtual_inputs||[]).some(v=>v.target===trigger||v.physical===physical||v.source===trigger);
    if((direct&&!DATA.keymap_editor?.direct_runtime_ready)||(modifierKind==='Alt'&&!DATA.keymap_editor?.alt_runtime_ready)){
      setBackendMessage('newLayerStatus',t('ui.layer.c52_engine_upgrade'),'error');return;
    }
    if(!/^F(?:1[3-9]|2[0-4])$/.test(trigger||'')||(!direct&&aliases.length!==1)||
       newLayerExistingTriggers().has(trigger)){
      setBackendMessage('newLayerStatus',t('ui.layer.c46_shift_virtual_only'),'error');return;
    }
    const active=String(DATA.active_devices?.keyboard||'');
    const keyboardHash=DATA.keymap_editor?.keyboard_layout_hash;
    if(!/^[A-Za-z0-9_.-]{1,80}$/.test(active)||
       !/^[a-f0-9]{64}$/i.test(keyboardHash||'')){
      setBackendMessage('newLayerStatus',t('ui.layer.c40_no_trigger'),'error');return;
    }
    closeNewLayerModal();
    lifecycleSubmit({op:modifierKind==='Shift'?'shift-create':'standard-create',name:modifierKind,trigger,physical_id:physical,
      keyboard_id:active,keyboard_layout_hash:keyboardHash});
  },true);
  document.getElementById('newLayerConfirm').addEventListener('click',event=>{
    if(DATA.v2_index||layerPickerMode!=='create'||
       !document.getElementById('newLayerModal').classList.contains('on'))return;
    event.preventDefault();event.stopImmediatePropagation();
    if(lifecycleInFlight)return;
    const row=layerPickerTargetRow;
    const name=document.getElementById('newLayerName').value.trim();
    const trigger=document.getElementById('newLayerTrigger').value;
    const physical=document.getElementById('newLayerPhysicalId').value;
    const names=new Set((DATA.keymap_editor?.named_layers||[]).map(x=>x.name.toLowerCase()));
    if(!row?.isConnected||!row.closest('#layerManagerCustomBindings')||
       !/^[A-Za-z][A-Za-z0-9_]{0,30}$/.test(name)||
       names.has(name.toLowerCase())||
       ['base','shift','altgr','shiftaltgr'].includes(name.toLowerCase())){
      setBackendMessage('newLayerStatus',t('ui.layer.invalid_name'),'error');return;
    }
    const matches=(DATA.keyboard_layout?.keys||[]).filter(k=>
      k.configurable!==false&&ahkInputForItem(k)===trigger);
    if(!/^F(?:1[3-9]|2[0-4])$/.test(trigger||'')||
       matches.length!==1||matches[0].physical_id!==physical||
       newLayerExistingTriggers().has(trigger)){
      setBackendMessage('newLayerStatus',t('ui.layer.c40_no_trigger'),'error');return;
    }
    const active=String(DATA.active_devices?.keyboard||'');
    const keyboardHash=DATA.keymap_editor?.keyboard_layout_hash;
    if(!/^[A-Za-z0-9_.-]{1,80}$/.test(active)||
       !/^[a-f0-9]{64}$/i.test(keyboardHash||'')){
      setBackendMessage('newLayerStatus',t('ui.layer.c40_no_trigger'),'error');return;
    }
    // The outer Layer Manager stays open during the transaction.
    closeNewLayerModal();
    lifecycleSubmit({op:'create',name,trigger,physical_id:physical,
      keyboard_id:active,keyboard_layout_hash:keyboardHash});
  },true);
  // C55: original editor for an existing standard row, not a named layer.
  document.getElementById('newLayerConfirm').addEventListener('click',event=>{
    const row=standardRebindRow;
    if(!row||!row.isConnected||layerPickerTargetRow!==row||layerPickerMode!=='trigger'||
       !document.getElementById('newLayerModal').classList.contains('on'))return;
    event.preventDefault();event.stopImmediatePropagation();
    if(lifecycleInFlight||c50UnknownCommit)return;
    const map=row.querySelector('[data-role="map"]')?.value||'';
    const kind={ShiftMap:'Shift',CtrlMap:'Ctrl',WinMap:'Win',AltMap:'Alt',
      AltGrMap:'AltGr',ShiftAltGrMap:'ShiftAltGr'}[map];
    const oldTrigger=String(row.dataset.trigger||'');
    const trigger=document.getElementById('newLayerTrigger').value;
    const physical=document.getElementById('newLayerPhysicalId').value;
    const matches=(DATA.keyboard_layout?.keys||[]).filter(k=>
      k.configurable!==false&&ahkInputForItem(k)===trigger&&k.physical_id===physical);
    if(!kind||!/^F(?:1[3-9]|2[0-4])$/.test(trigger)||matches.length!==1){
      setBackendMessage('newLayerStatus',t('ui.layer.c41_invalid_rebind'),'error');return;
    }
    if(trigger===oldTrigger){standardRebindRow=null;closeNewLayerModal();return;}
    if(newLayerExistingTriggers().has(trigger)){
      setBackendMessage('newLayerStatus',t('ui.layer.c40_no_trigger'),'error');return;
    }
    const alias=(DATA.keymap_editor?.virtual_inputs||[]).filter(v=>
      v.target===trigger&&v.physical===physical);
    const direct=matches.length===1&&aliases.length===0&&
      !(DATA.keymap_editor?.virtual_inputs||[]).some(v=>v.target===trigger||v.physical===physical||v.source===trigger);
    if((direct&&!DATA.keymap_editor?.direct_runtime_ready)||(kind==='Alt'&&!DATA.keymap_editor?.alt_runtime_ready)){
      setBackendMessage('newLayerStatus',t('ui.layer.c52_engine_upgrade'),'error');return;
    }
    if((alias.length!==1&&!direct)||(alias.length===1&&alias[0].source==='Pause')){
      setBackendMessage('newLayerStatus',t('ui.layer.c55_alias_required'),'error');return;
    }
    ahkmapConfirmLayerAction(t('ui.layer.c55_confirm_title'),
      kind+': '+oldTrigger+' → '+trigger+'?',()=>{
        standardRebindRow=null;closeNewLayerModal();
        c55Submit(kind,oldTrigger,trigger,physical);
      });
  },true);
  // Reuse original physical F-key picker, intercept only the dedicated
  // C41 rebind action. Never invoke original composite Save or rename.
  document.getElementById('newLayerConfirm').addEventListener('click',event=>{
    const row=lifecyclePickerRow;
    if(!row||!row.isConnected||layerPickerTargetRow!==row||layerPickerMode!=='trigger'||
       !document.getElementById('newLayerModal').classList.contains('on'))return;
    event.preventDefault();event.stopImmediatePropagation();
    if(lifecycleInFlight)return;
    const map=row.querySelector('[data-role="map"]')?.value||'';
    const owned=(DATA.keymap_editor?.named_layers||[]).filter(x=>x.map===map&&
      map==='Keymaps_Custom_'+x.name);
    if(owned.length!==1){
      setBackendMessage('newLayerStatus',t('ui.layer.c41_invalid_rebind'),'error');return;
    }
    const oldName=owned[0].name;
    const newName=document.getElementById('newLayerName').value.trim();
    const trigger=document.getElementById('newLayerTrigger').value;
    const physical=document.getElementById('newLayerPhysicalId').value;
    const oldTrigger=String(row.dataset.trigger||'');
    const rename=newName!==oldName,rebind=trigger!==oldTrigger;
    if(!/^[A-Za-z][A-Za-z0-9_]{0,30}$/.test(newName)||
       !/^F(?:1[3-9]|2[0-4])$/.test(trigger)){
      setBackendMessage('newLayerStatus',t('ui.layer.c41_invalid_rebind'),'error');return;
    }
    if(rename&&rebind){
      setBackendMessage('newLayerStatus',t('ui.layer.c44_one_change'),'error');return;
    }
    // The original picker also lets the user leave both values unchanged.
    if(!rename&&!rebind){lifecyclePickerRow=null;closeNewLayerModal();return;}
    const layout=DATA.keyboard_layout?.keys||[];
    const matching=layout.filter(k=>k.configurable!==false&&
      ahkInputForItem(k)===trigger&&k.physical_id===physical);
    if(matching.length!==1){
      setBackendMessage('newLayerStatus',t('ui.layer.c41_invalid_rebind'),'error');return;
    }
    if(rename){
      ahkmapConfirmLayerAction(t('ui.layer.c40_rename'),oldName+' → '+newName+'?',()=>{
        lifecyclePickerRow=null;closeNewLayerModal();
        lifecycleSubmit({op:'rename',name:oldName,new_name:newName});
      });
      return;
    }
    // C28 only supports direct, unique physical F-key trigger rebinds;
    // aliases remain read-only for rebind until the writer contract expands.
    const direct=layout.filter(k=>k.configurable!==false&&k.input===trigger);
    if(direct.length!==1||direct[0].physical_id!==physical){
      setBackendMessage('newLayerStatus',t('ui.layer.c41_invalid_rebind'),'error');return;
    }
    const active=String(DATA.active_devices?.keyboard||'');
    const keyboardHash=DATA.keymap_editor?.keyboard_layout_hash;
    if(!/^[A-Za-z0-9_.-]{1,80}$/.test(active)||
       !/^[a-f0-9]{64}$/i.test(keyboardHash||'')){
      setBackendMessage('newLayerStatus',t('ui.layer.c40_no_trigger'),'error');return;
    }
    ahkmapConfirmLayerAction(t('ui.layer.c41_confirm_rebind'),
      oldName+' → '+trigger+'?',()=>{
        lifecyclePickerRow=null;closeNewLayerModal();
        lifecycleSubmit({op:'rebind',name:oldName,new_trigger:trigger,
          physical_id:physical,keyboard_id:active,keyboard_layout_hash:keyboardHash});
      });
  },true);
  // Rebuild the projection from the committed AHK source and return to
  // the SAME original Layer Manager instead of dropping the user into Map.
  function c46ReloadLayerManager(){
    window.location.hash='ahkmap-layer-resume';
    window.location.reload();
  }
  window.addEventListener('load',()=>{
    if(window.location.hash!=='#ahkmap-layer-resume')return;
    window.location.hash='';
    document.getElementById('layerManagerButton')?.click();
  });
  let c46AliasRestorePending=null;
  let c46AliasRestoreTimer=null;
  function c46OfferAliasRestoration(alias){
    // The backend has scanned all project-owned AHK sources, not only rows
    // visible in the browser. Explicit hotkeys suppress this offer entirely.
    if(!alias||!/^F(?:1[3-9]|2[0-4])$/.test(alias.target||'')){
      c46ReloadLayerManager();return;
    }
    const cancel=document.getElementById('layoutDiscardCancel');
    const keep=(event)=>{
      event.preventDefault();event.stopImmediatePropagation();
      cancel.removeEventListener('click',keep,true);
      closeLayoutDiscardModal();c46ReloadLayerManager();
    };
    cancel.addEventListener('click',keep,true);
    openLayoutDiscardModal({
      title:t('ui.layer.c46_restore_title'),
      body:t('ui.layer.c46_restore_body',{source:alias.source,target:alias.target}),
      cancel:t('ui.layer.c46_keep_alias'),
      confirm:t('ui.layer.c46_restore_alias'),
      action:()=>{
        cancel.removeEventListener('click',keep,true);
        const keyboard_id=String(DATA.active_devices?.keyboard||'');
        const keyboard_layout_hash=DATA.keymap_editor?.keyboard_layout_hash||'';
        const source_sha256=DATA.keymap_editor?.file_hash||'';
        if(!/^[A-Za-z0-9_.-]{1,80}$/.test(keyboard_id)||
           !/^[a-f0-9]{64}$/i.test(keyboard_layout_hash)||
           !/^[a-f0-9]{64}$/i.test(source_sha256)){
          lifecycleStatus(t('ui.layer.c40_failed'),true);return;
        }
        const id='alias-cleanup-'+Date.now().toString(36);
        c46AliasRestorePending=id;
        lifecycleStatus(t('ui.layer.c40_saving'));
        c46AliasRestoreTimer=window.setTimeout(()=>{
          if(c46AliasRestorePending===id){
            c46AliasRestorePending=null;
            lifecycleStatus(t('ui.layer.c42_timeout'),true);
            // Unknown commit state: resync, never replay automatically.
            c46ReloadLayerManager();
          }
        },45000);
        window.parent.postMessage({app:'AutoHotkeyMap',action:'v1-virtual-input-write',params:{
          request_id:id,physical_id:alias.physical,source_input:alias.source,target:'',
          keyboard_id,keyboard_layout_hash,source_sha256,acknowledged:true
        }},'*');
      }
    });
    // The restoration is a neutral OPTION, not a destructive warning.
    document.getElementById('layoutDiscardConfirm').classList.add('c46NeutralConfirm');
  }
  window.addEventListener('message',event=>{
    const p=event.data;
    if(event.source!==window.parent||!p||p.app!=='AutoHotkeyMap'||
       p.action!=='v1-virtual-input-result'||p.request_id!==c46AliasRestorePending)return;
    c46AliasRestorePending=null;
    if(c46AliasRestoreTimer!==null){window.clearTimeout(c46AliasRestoreTimer);c46AliasRestoreTimer=null}
    if(p.ok===true&&/^[a-f0-9]{64}$/i.test(p.new_hash||'')){
      DATA.keymap_editor.file_hash=p.new_hash;
      c46ReloadLayerManager();
    }else{
      lifecycleStatus(String(p.message||t('ui.layer.c40_failed')).slice(0,320),true);
      // The layer is deleted but the alias is still present; no silent retry.
    }
  });
  window.addEventListener('message',event=>{
    if(event.source!==window.parent)return;
    const data=event.data;
    if(!data||data.app!=='AutoHotkeyMap'||data.action!=='v1-layer-lifecycle-result'||
       typeof data.request_id!=='string'||!lifecycleRequests.has(data.request_id))return;
    const completedRequest=lifecycleRequests.get(data.request_id);
    lifecycleRequests.delete(data.request_id);
    lifecycleInFlight=null;
    if(data.ok===true&&/^[a-f0-9]{64}$/i.test(data.new_hash||'')){
      DATA.keymap_editor.file_hash=data.new_hash;
      lifecycleStatus(t('ui.layer.c40_saved'));
      if(completedRequest?.op==='delete'&&data.virtual_cleanup_candidate){
        c46OfferAliasRestoration(data.virtual_cleanup_candidate);
      }else c46ReloadLayerManager();
    }else{
      lifecycleStatus(String(data.message||t('ui.layer.c40_failed')).slice(0,320),true);
      for(const b of document.querySelectorAll('[data-owned-layer-action]'))b.disabled=false;
    }
  });
  const LANGS=new Set(['en-US','it-IT','es-ES','de-DE','fr-FR','pt-BR','zh-CN','ja-JP','ru-RU','ko-KR','pl-PL']);
  const FONTS=new Set(['consolas','courier','lucida','cascadia','liberation','source-code-pro']);
  window.addEventListener('message',event=>{
    if(event.source!==window.parent)return;
    const data=event.data;
    if(!data||data.app!=='AutoHotkeyMap'||data.action!=='preferences-sync')return;
    if(!LANGS.has(data.language)||!FONTS.has(data.codeFont))return;
    if(generalSettings.language!==data.language||generalSettings.codeFont!==data.codeFont)
      setGeneralSettings({language:data.language,codeFont:data.codeFont});
    // Dynamic toolbar text is not a data-i18n node: unlike static labels it
    // must be recomputed when the Home language arrives AFTER the first render.
    // Apply to the ONE original Map for BOTH AHK families (also an empty layout).
    updateDeviceToolbar();
    if(typeof data.restoreSession==='boolean')sessionToggle.checked=data.restoreSession;
    if(typeof data.autoRestartMain==='boolean')autoRestartToggle.checked=data.autoRestartMain;
    if(typeof data.highlightOutputs==='boolean')applyHighlightOutputs(data.highlightOutputs);
  });

  // Step 03: the unchanged legacy configurators commit text fields on
  // `change` (blur). A disabled Save button cannot receive the click that
  // would blur the focused field. Reflect *pending* edits in the button state
  // immediately, while leaving the original change/validation/undo handlers
  // responsible for committing the values on blur.
  function liveDirtyControls(modalId, saveId, stateDirty, isBusy){
    const modal=document.getElementById(modalId);
    const save=document.getElementById(saveId);
    if(!modal||!save)return;
    const pending=new WeakMap();
    const editable=e=>e instanceof HTMLInputElement||e instanceof HTMLTextAreaElement;
    const sync=()=>{
      if(!modal.classList.contains('on'))return;
      const field=document.activeElement;
      const pendingChange=editable(field)&&modal.contains(field)&&!field.disabled&&
        pending.has(field)&&field.value!==pending.get(field);
      save.disabled=!!isBusy()||!(stateDirty()||pendingChange);
    };
    modal.addEventListener('focusin',e=>{
      if(editable(e.target))pending.set(e.target,e.target.value);
    });
    modal.addEventListener('input',e=>{
      if(editable(e.target))sync();
    });
    modal.addEventListener('change',()=>queueMicrotask(sync));
    // When an input loses focus, the legacy `change` handler has to run
    // before we recompute. Do not synthesize changes on every keystroke:
    // doing so would pollute Undo and disturb selection/geometry state.
    modal.addEventListener('focusout',()=>queueMicrotask(sync));
  }
  liveDirtyControls('layoutConfigurator','configuratorSave',
    ()=>keyboardEditorIsDirty(),()=>keyboardEditorBusy);
  liveDirtyControls('mouseConfigurator','mouseCfgSave',
    ()=>mouseCfgDirty(),()=>mouseCfgBusy);
  // The iframe intentionally has an opaque origin, so sessionStorage cannot
  // reliably restore the active tab after the original editor reloads the Map.
  // The owning shell sends a project-scoped restoration hint on frame load.
  window.addEventListener('message',event=>{
    if(event.source!==window.parent)return;
    const data=event.data;
    if(data?.app==='AutoHotkeyMap'&&data.action==='restore-tab'&&
       (data.tab==='keyboard'||data.tab==='mouse'||data.tab==='snippets') &&
       typeof setMapTab==='function')setMapTab(data.tab);
    if(data?.app==='AutoHotkeyMap' && data.action==='restore-device-editor' &&
       (data.kind==='keyboard'||data.kind==='mouse')){
      // The shell owns this project-scoped one-shot resume. The iframe has
      // an opaque origin: never attempt to persist it in sessionStorage.
      const kind=data.kind;
      setTimeout(()=>{
        if(typeof currentDeviceKind==='function' && currentDeviceKind()===kind){
          if(kind==='keyboard' && typeof openKeyboardConfigurator==='function')
            openKeyboardConfigurator();
          else if(kind==='mouse' && typeof openMouseConfigurator==='function')
            openMouseConfigurator();
        }
      },80);
    }
  });

  const highlightToggle=document.getElementById('ahkmapHighlightOutputs');
  function applyHighlightOutputs(enabled){
    highlightToggle.checked=enabled;
    const changed=document.documentElement.classList.contains('ahkmap-hide-output-highlight')===enabled;
    document.documentElement.classList.toggle('ahkmap-hide-output-highlight',!enabled);
    if(changed)renderKeyboard();
  }
  highlightToggle.addEventListener('change',()=>{
    applyHighlightOutputs(highlightToggle.checked);
    window.parent.postMessage({app:'AutoHotkeyMap',action:'highlight-outputs-change',enabled:highlightToggle.checked},'*');
  });
  const sessionLabels=__AHKMAP_SESSION_LABELS__;
  const autoLabels=__AHKMAP_AUTO_LABELS__;
  const autoRestartToggle=document.getElementById('ahkmapAutoRestartMain');
  const autoRestartLabel=document.getElementById('ahkmapAutoRestartMainLabel');
  const sessionToggle=document.getElementById('ahkmapRestoreSession');
  const sessionLabel=document.getElementById('ahkmapRestoreSessionLabel');
  function translateSession(){
    const lang=generalSettings.language;
    sessionLabel.textContent=sessionLabels[lang]||sessionLabels['en-US'];
    autoRestartLabel.textContent=autoLabels[lang]||autoLabels['en-US'];
  }
  translateSession();
  document.getElementById('generalLanguage').addEventListener('change',translateSession);
  new MutationObserver(translateSession).observe(document.documentElement,{attributes:true,attributeFilter:['lang']});
  autoRestartToggle.addEventListener('change',()=>{
    window.parent.postMessage({app:'AutoHotkeyMap',action:'auto-restart-change',enabled:autoRestartToggle.checked},'*');
  });
  sessionToggle.addEventListener('change',()=>{
    window.parent.postMessage({app:'AutoHotkeyMap',action:'session-change',restoreSession:sessionToggle.checked},'*');
  });
  const restartButton=document.getElementById('ahkmap-managed-restart');
  const runtimeButton=document.getElementById('ahkmap-managed-toggle');
  const exitButton=document.getElementById('ahkmap-shell-exit');
  const pendingLabel=document.getElementById('ahkmap-managed-pending');
  const pendingText=document.getElementById('ahkmap-managed-pending-text');
  const projectSubtitle=document.getElementById('subtitle');
  const refreshButton=document.getElementById('rebuildMapButton');
  const folderButton=document.getElementById('ahkmap-project-folder');
  const fileButton=document.getElementById('projectFilesButton');
  const modalOpen=()=>!!document.querySelector('.modalBackdrop.on,#layoutConfigurator.on,#mouseConfigurator.on');
  const toolbarAction=(button,action)=>button.addEventListener('click',()=>{
    if(button.disabled||modalOpen())return;
    document.getElementById('ahkmap-restart-error')?.remove();
    window.parent.postMessage({app:'AutoHotkeyMap',action,tab:currentMapTab},'*');
  });
  toolbarAction(runtimeButton,'managed-runtime-toggle');toolbarAction(refreshButton,'map-refresh');toolbarAction(folderButton,'project-folder-open');toolbarAction(exitButton,'app-exit');
  restartButton.addEventListener('click',()=>{
    if(restartButton.disabled||restartButton.hidden||document.querySelector('.modalBackdrop.on,#layoutConfigurator.on,#mouseConfigurator.on'))return;
    document.getElementById('ahkmap-restart-error')?.remove();
    window.parent.postMessage({app:'AutoHotkeyMap',action:'managed-restart',tab:currentMapTab},'*');
  });
  window.addEventListener('message',event=>{
    if(event.source!==window.parent||event.data?.app!=='AutoHotkeyMap')return;
    const data=event.data;
    if(data.action==='managed-runtime'){
      restartButton.hidden=data.visible!==true;
      restartButton.disabled=data.disabled===true||data.visible!==true;
      restartButton.title=String(data.label||'');restartButton.setAttribute('aria-label',restartButton.title);
      runtimeButton.disabled=data.runtimeDisabled===true;runtimeButton.classList.toggle('is-stop',data.visible===true);
      runtimeButton.innerHTML=data.visible===true?'<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><rect x="4" y="4" width="16" height="16" rx="2"/></svg>':'<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><polygon points="6 3 20 12 6 21 6 3"/></svg>';
      for(const [button,label] of [[runtimeButton,data.runtimeLabel],[refreshButton,data.refreshLabel],[folderButton,data.folderLabel],[fileButton,data.filesLabel],[exitButton,data.exitLabel]]){
        button.title=String(label||'');button.setAttribute('aria-label',button.title);
      }
      refreshButton.disabled=data.disabled===true;exitButton.disabled=data.disabled===true;
      pendingLabel.hidden=!(data.visible===true&&data.pending===true);
      const warning=String(data.pendingLabel||'');if(pendingText.textContent!==warning)pendingText.textContent=warning;
      const modified=String(data.modifiedLabel||'');if(projectSubtitle.textContent!==modified)projectSubtitle.textContent=modified;
    }else if(data.action==='managed-restart-error'){
      // Native browser alert is disabled in the sandbox; render an accessible inline notice.
      let notice=document.getElementById('ahkmap-restart-error');
      if(!notice){notice=document.createElement('div');notice.id='ahkmap-restart-error';notice.setAttribute('role','alert');notice.style.cssText='color:#f5a58b;font-size:12px;white-space:pre-wrap;max-width:75vw';document.querySelector('.headerMeta').append(notice);}
      notice.textContent=String(data.message||'');
    }
  });
  const home=()=>window.parent.postMessage({app:'AutoHotkeyMap',action:'home'},'*');
  heading.addEventListener('click',()=>{if(!modalOpen()&&!hotkeyOperationPending)home()});
  // Capture before legacy modal handlers close a modal on Escape.
  document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!modalOpen()&&!hotkeyOperationPending)home()},true);
  heading.addEventListener('keydown',e=>{
    if((e.key==='Enter'||e.key===' ')&&!modalOpen()&&!hotkeyOperationPending){e.preventDefault();home()}
  });
})();
</script>'''
            if '</body>' not in html:
                raise RuntimeError('Legacy Map document closing tag not found')
            # The original Map already renders source-file anchors. The private
            # protocol handler is intentionally never registered by this app;
            # route *AHK files only* through the authenticated source opener.
            # Non-AHK legacy links (e.g. VERSION.ini) remain safely disabled.
            source_links = '''<script>
(function(){
  document.addEventListener('click',event=>{
    const link=event.target.closest?.('a[href^="#preview-disabled-open?"]');
    if(!link)return;
    event.preventDefault();
    const raw=link.getAttribute('href')||'';
    try{
      const parts=new URLSearchParams(raw.split('?',2)[1]||'');
      const file=parts.get('file'), rawLine=parts.get('line');
      const line=rawLine===null?undefined:Number(rawLine);
      if(rawLine!==null&&(!/^[1-9][0-9]*$/.test(rawLine)||!Number.isSafeInteger(line)||line>2147483647))return;
      window.__AHKMAP_OPEN_SOURCE__(file,line);
    }catch(_){ /* Unsupported legacy links must not execute scripts. */ }
  },true);
})();
</script>'''
            html = html.replace('</body>', source_links + '\n' + home_script.replace('__AHKMAP_SESSION_LABELS__',json.dumps(session_labels,ensure_ascii=False)).replace('__AHKMAP_AUTO_LABELS__',json.dumps(auto_labels,ensure_ascii=False)) + '\n</body>', 1)
            # E3-R1: the generated Map is hosted in a sandboxed iframe. The
            # old autohotkey-map:// links never reached the new shell. Route
            # explicit clicks through the authenticated, project-bound opener;
            # .ahk associations must NEVER execute user scripts.
            open_rewrites={
              "window.location.href=`#preview-disabled-open?file=${encodeURIComponent(file.path)}&line=1`;":
                "window.__AHKMAP_OPEN_SOURCE__(file.path);",
              "window.location.href=`#preview-disabled-open?file=${encodeURIComponent(file)}&line=1`;":
                "window.__AHKMAP_OPEN_SOURCE__(file);",
              "window.location.href=`#preview-disabled-open?file=${encodeURIComponent(file)}&line=${encodeURIComponent(line)}`;":
                "window.__AHKMAP_OPEN_SOURCE__(file,line);",
            }
            for before,after in open_rewrites.items():
                if html.count(before)!=1:
                    raise RuntimeError('Legacy source-opening action changed: refusing partial wiring')
                html=html.replace(before,after,1)
            source_open_script=r'''<script>
(function(){
  const regular=file=>typeof file==='string'&&
    /^(?:AHK\/(?:[A-Za-z0-9_. -]+\/){0,5}[A-Za-z0-9_. -]+\.ahk|AutoHotkey_Main\.AHK)$/i.test(file)&&
    !file.split('/').some(x=>x==='.'||x==='..');
  window.__AHKMAP_OPEN_SOURCE__=function(file,line){
    if(!regular(file))return;
    if(line!==undefined&&(!Number.isSafeInteger(line)||line<1||line>2147483647))return;
    const message={app:'AutoHotkeyMap',action:'source-open',file};
    if(line!==undefined)message.line=line;
    window.parent.postMessage(message,'*');
  };
  document.addEventListener('click',event=>{
    const link=event.target.closest?.('a[href^="#preview-disabled-"]');
    if(!link)return;
    const url=link.getAttribute('href')||'';
    if(url==='#preview-disabled-root'){
      event.preventDefault();event.stopImmediatePropagation();
      window.parent.postMessage({app:'AutoHotkeyMap',action:'project-folder-open'},'*');
      return;
    }
    // #preview-disabled-open? links are handled by the existing, guarded
    // source_links listener. Do not emit duplicate open requests here.
  },true);
})();
</script>'''
            html=html.replace('</body>',source_open_script+'\n</body>',1)
            # The same ORIGINAL filename control now shows an uneditable .ahk
            # suffix, in both families. Only basename is submitted to writers.
            filename_input='<input id="addHotkeyNewName" type="text" autocomplete="off" spellcheck="false" placeholder="MioFile.ahk">'
            if html.count(filename_input)!=1:
                raise RuntimeError('Original new-file name input changed')
            html=html.replace(filename_input,
                '<div class="ahkmapFilenameWrap"><input id="addHotkeyNewName" type="text" autocomplete="off" spellcheck="false" placeholder="MioFile.ahk"><span class="ahkmapFilenameSuffix" aria-hidden="true">.ahk</span></div>',1)
            snippet_filename_input='<input id="snippetNewSection" type="text" autocomplete="off">'
            if html.count(snippet_filename_input)!=1:
                raise RuntimeError('Original snippet filename field changed')
            html=html.replace(snippet_filename_input,
                '<div class="snippetFilenameControl"><input id="snippetNewSection" type="text" autocomplete="off"><span class="ahkmapFilenameSuffix" aria-hidden="true" style="display:none">.ahk</span></div>',1)
            suffix_script=r'''<style>
.snippetFilenameControl:not(.ahkmapFilenameWrap) input{width:100%;box-sizing:border-box}
.ahkmapFilenameWrap{display:flex;align-items:center;border:1px solid var(--line);border-radius:8px;background:#111923;min-width:0;overflow:hidden}
.ahkmapFilenameWrap:focus-within{border-color:#8a9cff;outline:2px solid #8a9cff;outline-offset:0}
.ahkmapFilenameWrap input{min-width:0;flex:1;border:0;outline:0;background:transparent;box-shadow:none}
.ahkmapFilenameSuffix{padding:0 11px 0 2px;color:#bdcde1;font-family:var(--code-font);font-size:12px;white-space:nowrap;visibility:visible;user-select:none}
</style>
<script>
(function(){
  const input=document.getElementById('addHotkeyNewName');
  const suffix=input.parentElement.querySelector('.ahkmapFilenameSuffix');
  const update=()=>{
    // The extension is presentation, not part of the editable basename.
    const clean=input.value.replace(/\.ahk$/i,'').replace(/\./g,'');
    if(input.value!==clean)input.value=clean;
    suffix.style.visibility='visible';
  };
  input.addEventListener('input',update);input.addEventListener('change',update);
  const snippetName=document.getElementById('snippetNewSection');
  const normalizeSnippet=()=>{
    if(document.getElementById('snippetSection').value==='__new_file__'){
      const clean=snippetName.value.replace(/\.ahk$/i,'').replace(/\./g,'');
      if(snippetName.value!==clean)snippetName.value=clean;
    }
  };
  snippetName.addEventListener('input',normalizeSnippet);snippetName.addEventListener('change',normalizeSnippet);
  update();
})();
</script>'''
            html=html.replace('</body>',suffix_script+'\n</body>',1)
            from core.shared_e3r2_ui import SCRIPT as shared_e3r2_ui
            html=html.replace('</body>',shared_e3r2_ui+'\n</body>',1)
            from core.shared_e3r3_ui import SCRIPT as shared_e3r3_ui
            html=html.replace('</body>',shared_e3r3_ui+'\n</body>',1)
            from core.shared_e3r5_browser_create import SCRIPT as shared_e3r5_browser_create
            html=html.replace('</body>',shared_e3r5_browser_create+'\n</body>',1)

            # E3-R1: show even empty app contexts and keep exact expression as
            # the option VALUE. Friendly text cannot become the writer scope.
            scope_anchor="optionize(contextSel,unique(visualEntries.map(e=>e.context)),t('ui.all_contexts'),true);"
            if html.count(scope_anchor)!=1:
                raise RuntimeError('Original context dropdown signature changed')
            version_scopes='v2_app_contexts' if v2_projection is not None else 'v1_app_contexts'
            scope_code=("optionize(contextSel,unique(['Global',...(DATA."+version_scopes+
                "||[]),...visualEntries.map(e=>e.context)]),t('ui.all_contexts'),true);"+
                "for(const o of contextSel.options){const label=DATA.ahkmap_context_labels?.[o.value];if(label)o.textContent=label;}")
            html=html.replace(scope_anchor,scope_code,1)
            # Use exactly the same friendly labels in the detail badge as in
            # the context selector. Leave technical expression and entry intact.
            detail_context='<span class="chip">${esc(e.context)}</span>'
            if html.count(detail_context)!=1:
                raise RuntimeError('Original detail context badge signature changed')
            html=html.replace(detail_context,
                '<span class="chip">${esc(DATA.ahkmap_context_labels?.[e.context]||e.context)}</span>',1)
            if v2_projection is not None:
                # Step 05.C13: reuse the SINGLE original Hotkey modal. The
                # The writer owns bounded v2 source blocks; no arbitrary
                # unowned source locations can cross this bridge.
                v2_hotkey_ui = r'''<script>
(function(){
 const managed=DATA.v2_managed_hotkeys;
 if(!DATA.v2_file_hotkey_state?.writable)return;
 const suffix=/^(?:[A-Z0-9]|F(?:[1-9]|1[0-9]|2[0-4])|Numpad(?:[0-9]|Add|Sub|Mult|Div|Dot|Enter)|(?:Enter|Escape|Esc|Tab|Backspace|Delete|Insert|Home|End|PgUp|PgDn|Up|Down|Left|Right|Space|CapsLock|NumLock|ScrollLock|PrintScreen|Pause|AppsKey|LButton|RButton|MButton|XButton[12]|Wheel(?:Up|Down|Left|Right))|vk(?:BA|BB|BC|BD|BE|BF|C0|DB|DC|DD|DE|E2)|__V2_HOTKEY_SCAN_EXPR__|__V2_HOTKEY_LITERAL_EXPR__)$/i;
 const hotkeyBlock=/^([^\r\n]+?)::\{[ \t]*\n([\s\S]*?)\n[ \t]*\}[ \t]*$/;
 const literalLine=/^SendText\("([^"`\\\r\n]+)"\)$/;
 // One canonical physical-key vocabulary for keyboard and mouse. The legacy
 // renderer, modal, SVG and input profiles are never reimplemented here.
 const physicalScan=__V2_HOTKEY_SCANS__;
 const aliases={ControlLeft:'LCtrl',ControlRight:'RCtrl',ShiftLeft:'LShift',ShiftRight:'RShift',
   AltLeft:'LAlt',AltRight:'RAlt',MetaLeft:'LWin',MetaRight:'RWin',
   ArrowUp:'Up',ArrowDown:'Down',ArrowLeft:'Left',ArrowRight:'Right',
   Digit0:'0',Digit1:'1',Digit2:'2',Digit3:'3',Digit4:'4',Digit5:'5',Digit6:'6',Digit7:'7',Digit8:'8',Digit9:'9',
   PageUp:'PgUp',PageDown:'PgDn',Delete:'Delete',Insert:'Insert',Escape:'Esc'};
 const supportedMods=new Set(['LCtrl','RCtrl','Ctrl','LShift','RShift','Shift','LAlt','RAlt','Alt','LWin','RWin','Win']);
 const modifierSymbol={LCtrl:'<^',RCtrl:'>^',Ctrl:'^',LShift:'<+',RShift:'>+',Shift:'+',LAlt:'<!',RAlt:'>!',Alt:'!',LWin:'<#',RWin:'>#',Win:'#'};
 const suffixFor=(key,modified)=>{
   const item=keyboardLayoutItem(key)||mouseLayoutItem(key);
   const physical=String(item?.physical_id||'');
   // A key's physical_id is not automatically its input token. Resolve only
   // known Windows VK punctuation, never guess from a localized key label.
   const value=String(key||'');
   // Prefer the active profile's native character. SC stays only for a
   // duplicate physical position or a character unsafe in a literal label.
   const native=profileNativeForItem(item,KEYBOARD_LAYOUT)?.base??value;
   const literal=String(native||'');
   const raw=DATA.v2_hotkey_physical_keys?.[physical]||
      (physicalScan[physical]?(literal===';'?'`'+';':literal===':'&&modified&&physical==='Period'?'vkBF':literal):aliases[value]||value);
   const candidate=/^[a-z]$/i.test(raw)?raw.toUpperCase():raw;
   return suffix.test(candidate)?candidate:null;
 };
 const triggerParts=lhs=>{
   if(typeof lhs!=='string'||lhs.includes('<^>!'))return false;
   const m=/(?:[A-Z0-9]|F(?:[1-9]|1[0-9]|2[0-4])|Numpad(?:[0-9]|Add|Sub|Mult|Div|Dot|Enter)|(?:Enter|Escape|Esc|Tab|Backspace|Delete|Insert|Home|End|PgUp|PgDn|Up|Down|Left|Right|Space|CapsLock|NumLock|ScrollLock|PrintScreen|Pause|AppsKey|LButton|RButton|MButton|XButton[12]|Wheel(?:Up|Down|Left|Right))|vk(?:BA|BB|BC|BD|BE|BF|C0|DB|DC|DD|DE|E2)|__V2_HOTKEY_SCAN_EXPR__|__V2_HOTKEY_LITERAL_EXPR__)$/i.exec(lhs);
   if(!m||m.index+m[0].length!==lhs.length)return false;
   const head=lhs.slice(0,m.index),parts=head.match(/(?:[<>]?[\\^!+#])/g)||[];
   if(parts.join('')!==head||parts.length>4||new Set(parts.map(p=>p.at(-1))).size!==parts.length)return false;
   if(m[0]===':'&&head)return false;
   if(m[0]===';'&&!head)return false;
   // E3 file hotkeys support bare 0-9 as well as bare A-Z. The C17
   // managed-static writer remains unchanged; staged file writes own these.
   return parts.length>0||/^[A-Z0-9]$/i.test(m[0])||!/^[A-Z0-9]$/i.test(m[0]);
 };
 const comboFor=key=>{
   if(addHotkeyCustomBlockReason())return null;
   if((allLayersToggle.checked&&activeModifiers.size)||activeModifiers.size>12)return null;
   const visual=[...activeModifiers].find(visualLayerForInput);
   if(visual){
     // Visual metadata is not a private runtime layer. Emit a native two-key
     // chord using its logical AHK input, including a remapped F-key target.
     const prefix=visualLayerForInput(visual).trigger;
     const first=prefix===';'?'`;':/^[A-Z]$/i.test(prefix)?prefix.toLowerCase():prefix;
     const last=suffixFor(key,true);
     if(!suffix.test(first)||!last||normKey(first)===normKey(last))return null;
     return {lhs:first+' & '+(/^[A-Z]$/i.test(last)?last.toLowerCase():last),condition:''};
   }
   const rawMods=[...activeModifiers].map(m=>m.replace(/^([LR])-(?=Ctrl|Shift|Alt|Win)/,'$1'));
   const native=new Map((DATA.keymap_editor?.standard_extra_owned||[]).map(x=>[x.trigger,x.kind]));
   const mods=[...new Set(rawMods.flatMap(m=>(native.get(m)||m)==='ShiftAltGr'?['Shift','AltGr']:[native.get(m)||m]))];
   const fkeys=mods.filter(m=>/^F(?:1[3-9]|2[0-4])$/i.test(m));
   const standards=mods.filter(m=>!fkeys.includes(m));
   if(standards.some(m=>!supportedMods.has(m)&&m!=='AltGr'))return null;
   const kinds=standards.map(m=>m.replace(/^[LR](?=Ctrl|Shift|Alt|Win)/,''));
   if(new Set(kinds).size!==standards.length||(standards.includes('AltGr')&&kinds.some(m=>m==='Ctrl'||m==='Alt')))return null;
   const last=suffixFor(key,mods.length>0);if(!last)return null;
   if(fkeys.length){
     if(fkeys.some(f=>f.toLowerCase()===last.toLowerCase()))return null;
     const prefix=fkeys[0], tail=/^[A-Z]$/i.test(last)?last.toLowerCase():last;
     const extra=[...standards,...fkeys.slice(1)];
     const logical=new Set(rawMods.filter(m=>native.has(m)).flatMap(m=>native.get(m)==='ShiftAltGr'?['Shift','AltGr']:[native.get(m)]));
     const condition=m=>{
       const mode=logical.has(m)?'':', "P"';
       if(m==='Win')return `(GetKeyState("LWin"${mode}) || GetKeyState("RWin"${mode}))`;
       if(m==='AltGr')return '(GetKeyState("LCtrl") && GetKeyState("RAlt"))';
       return `GetKeyState("${m}"${mode})`;
     };
     return {lhs:prefix+' & '+tail,condition:extra.map(condition).join(' && ')};
   }
   const ordered=standards.includes('AltGr')?[...standards.filter(x=>x!=='AltGr'),'AltGr']:standards;
   const lhs=ordered.map(m=>m==='AltGr'?'<^>!':modifierSymbol[m]).join('')+last;
   return triggerParts(lhs)||standards.includes('AltGr')?{lhs,condition:''}:null;
 };
 // Accept tabs, spaces and ordinary pasted AHK v2 indentation. The editor
 // scaffold is not source authority: the writer re-emits canonical 4-space
 // indentation after v2 /Validate on a staged copy.
 const bodyFromEditor=original=>{
   // Ignore blank padding around the body, but never erase internal blank
   // lines: AHK v2 continuation sections may depend on their presence.
   const lines=[...original];
   while(lines.length&&!lines[0].trim())lines.shift();
   while(lines.length&&!lines[lines.length-1].trim())lines.pop();
   const nonempty=lines.filter(x=>x.trim());
   if(!nonempty.length)return '';
   const widths=nonempty.map(s=>(/^[ \t]*/.exec(s)||[''])[0]);
   let prefix=widths[0];
   for(const w of widths)while(prefix&&!w.startsWith(prefix))prefix=prefix.slice(0,-1);
   return lines.map(line=>prefix&&line.startsWith(prefix)?line.slice(prefix.length):line).join('\n');
 };
 const initialOpen=openAddHotkeyModal;
 openAddHotkeyModal=function(key){
  const combo=comboFor(key);
  if(!combo)return;
  initialOpen(key);
  const modal=document.getElementById('addHotkeyModal');
  if(!modal.classList.contains('on'))return;
  const block=combo.lhs+'::{\n\t\n}';
  document.getElementById('addHotkeyCode').value=combo.condition?'#HotIf '+combo.condition+'\n'+block+'\n#HotIf':block;
  document.getElementById('addHotkeyCodeHint').textContent=t('ui.v2_hotkey_help');
  document.getElementById('addHotkeyNameWrap').style.display='none';
  document.getElementById('addHotkeyTargetWrap').style.display='none';
  document.getElementById('openHotkeyFile').style.display='none';
  document.getElementById('copyHotkeySnippet').style.display='';
  document.getElementById('addHotkeyCode').focus();
 };
 const originalEdit=openEditHotkeyModal;
 openEditHotkeyModal=function(entry){
  if(entry?.edit_mode!=='static_block'||entry.source!==managed.source||
     !managed.entries.some(x=>x.trigger===entry.raw))return;
  originalEdit(entry);
  document.getElementById('addHotkeyCode').value=entry.source_code.trimEnd();
  document.getElementById('addHotkeyCodeHint').textContent=t('ui.v2_hotkey_help');
  document.getElementById('addHotkeyNameWrap').style.display='none';
  document.getElementById('addHotkeyTargetWrap').style.display='none';
  document.getElementById('openHotkeyFile').style.display='none';
 };
 // The legacy save handler was bound at init(); use capture to route its
 // existing button through the v2-only validation and separate API.
 document.getElementById('saveHotkeyEditor').addEventListener('click',event=>{
  if(hotkeyEditorMode==='edit'&&editingHotkeyEntry?.v2_static_source&&window.__AHKMAP_V2_STATIC_SAVE__){
    event.stopImmediatePropagation();event.preventDefault();window.__AHKMAP_V2_STATIC_SAVE__();return;
  }
  if((hotkeyEditorMode==='add'||editingHotkeyEntry?.e3_owned)&&window.__AHKMAP_E3_SAVE__){event.stopImmediatePropagation();event.preventDefault();window.__AHKMAP_E3_SAVE__();return;}
  event.stopImmediatePropagation();event.preventDefault();
  if(hotkeyOperationPending)return;
  const code=document.getElementById('addHotkeyCode').value.replace(/\r\n?/g,'\n').trim();
  const match=hotkeyBlock.exec(code);
  if(!code){
   setBackendMessage('addHotkeyStatus',t('ui.v2_hotkey_error_empty'),'error');return;
  }
  if(!match||!triggerParts(match[1])){
   setBackendMessage('addHotkeyStatus',t('ui.v2_hotkey_error_format'),'error');return;
  }
  const lines=match[2].split('\n');
  const body=bodyFromEditor(lines);
  if(!body.split('\n').some(l=>l.trim()&&!l.trim().startsWith(';'))){
   setBackendMessage('addHotkeyStatus',t('ui.v2_hotkey_error_empty'),'error');return;
  }
  if(new TextEncoder().encode(body).length>4096||body.split('\n').length>48){
   setBackendMessage('addHotkeyStatus',t('ui.v2_hotkey_error_limits'),'error');return;
  }
  if(body.split('\n').some(l=>l.trimStart().startsWith('#')||l.trimStart().startsWith('; @AHKMAP-'))){
   setBackendMessage('addHotkeyStatus',t('ui.v2_hotkey_error_directives'),'error');return;
  }
  const plain=literalLine.exec(body);
  const kind=plain&&plain[1].length<=120?'text':'code';
  const op=hotkeyEditorMode;
  const old=editingHotkeyEntry?.raw;
  if(op==='edit'&&!managed.entries.some(x=>x.trigger===old))return;
  const id=createActionRequestId();
  setHotkeyEditorBusy(true,t('ui.hotkey.saving'));
  window.__AHKMAP_PREVIEW_ACTION__('v2-managed-hotkey',{
   request_id:id,op,...(op==='edit'?{old_trigger:old}:{}),trigger:match[1],kind,
   ...(kind==='text'?{text:plain[1]}:{code:body})
  });
  waitForActionBackend(id,ack=>{
   if(!ack?.ok){setHotkeyEditorBusy(false);setBackendMessage('addHotkeyStatus',ack?.message||'Save rejected','error');return;}
   setHotkeyEditorBusy(false,t('ui.v2_hotkey_saved'),'success');setTimeout(reloadMapAfterHotkeyChange,420);
  });
 },true);
 document.getElementById('hotkeyDeleteConfirm').addEventListener('click',event=>{
  if(pendingDeleteHotkey?.e3_owned||pendingDeleteHotkey?.v2_static_source)return;
  event.stopImmediatePropagation();event.preventDefault();
  const e=pendingDeleteHotkey;
  if(hotkeyOperationPending||!e||e.source!==managed.source||
    !managed.entries.some(x=>x.trigger===e.raw))return;
  const id=createActionRequestId();setHotkeyDeleteBusy(true,t('ui.hotkey.saving'));
  window.__AHKMAP_PREVIEW_ACTION__('v2-managed-hotkey',{
   request_id:id,op:'delete',old_trigger:e.raw
  });
  waitForActionBackend(id,ack=>{
   if(!ack?.ok){setHotkeyDeleteBusy(false);setBackendMessage('hotkeyDeleteStatus',ack?.message||'Delete rejected','error');return;}
   setHotkeyDeleteBusy(false);setTimeout(reloadMapAfterHotkeyChange,420);
  });
 },true);
 // Only unmodified F-keys in the global context may be created in this
 // first UI increment. Unsupported combo/context rows stay visibly locked.
 const allowButton=()=>{
  const button=document.getElementById('addHotkeyCurrentButton');
  if(!button)return;
  const key=selectedKey;
  const enabled=!!comboFor(key);
  button.disabled=!enabled;
  button.setAttribute('aria-disabled',String(!enabled));
  setAddHotkeyBlockHint(button,enabled?'':(addHotkeyCustomBlockReason()||'ui.details.hotkey_combo_unsupported_tooltip'));
  // Keep the empty-state description separate from editor eligibility.
  // The existing button tooltip explains the bounded writer vocabulary.
  const hint=button.closest('.addHotkeyBox')?.querySelector('.addHotkeyText .muted');
  const nextHint=t('ui.details.no_hotkeys_combo');
  // The detail MutationObserver also observes this text: do not create a
  // self-triggering observer loop by rewriting an unchanged text node.
  if(hint&&hint.textContent!==nextHint)hint.textContent=nextHint;
 };
 new MutationObserver(allowButton).observe(document.getElementById('detail'),{childList:true,subtree:true});
 contextSel.addEventListener('change',()=>queueMicrotask(allowButton));
 document.getElementById('keyboardTab').addEventListener('click',()=>queueMicrotask(allowButton));
 document.getElementById('mouseTab').addEventListener('click',()=>queueMicrotask(allowButton));
 allowButton();
})();
</script>'''
                from core.v2_output_identity import HOTKEY_PUNCTUATION_SCANS,HOTKEY_SCAN_EXPR,HOTKEY_LITERAL_EXPR
                v2_hotkey_ui=v2_hotkey_ui.replace('__V2_HOTKEY_SCANS__',json.dumps(HOTKEY_PUNCTUATION_SCANS)).replace('__V2_HOTKEY_SCAN_EXPR__',HOTKEY_SCAN_EXPR).replace('__V2_HOTKEY_LITERAL_EXPR__',HOTKEY_LITERAL_EXPR)
                html=html.replace('</body>',v2_hotkey_ui+'\n</body>',1)
                from core.v2_e3_hotkey_ui import SCRIPT as e3_hotkey_ui
                html=html.replace('</body>',e3_hotkey_ui+'\n</body>',1)
                from core.v2_e3r2_ui import SCRIPT as e3r2_hotkey_ui
                html=html.replace('</body>',e3r2_hotkey_ui+'\n</body>',1)
                from core.v2_static_source_ui import SCRIPT as static_v2_ui
                html=html.replace('</body>',static_v2_ui+'\n</body>',1)
                # With all original destination controls visible, narrow
                # viewports need a scrollable dialog rather than hiding Save
                # below the viewport. Does not resize desktop modals.
                html=html.replace('</style>',
                    '#addHotkeyModal .modalBox{max-height:calc(100dvh - 24px);overflow-y:auto;overscroll-behavior:contain}\n</style>',1)
                # Preserve EXACT HTML_TEMPLATE, CSS and ISO key geometry. No
                # second SVG renderer, stylesheet, editor, or modal is created.
                # Buttons which require missing v2 writer APIs are disabled.
                readonly_script = r'''<script>
(function(){
 const managedEditable=DATA.v2_managed_hotstrings?.writable===true;
 const hotkeyEditable=DATA.v2_file_hotkey_state?.writable===true;
 const outputEditable=DATA.v2_managed_outputs?.writable===true;
 const disabledIds=[];
 if(!managedEditable)disabledIds.push('addSnippetButton','emptySnippetCreate');
 // Hardware CRUD uses original modals and version-specific transactional services.
 // AHK source/output/layer writers remain separately disabled for v2.
 // In v2 the original File AHK browser is read/open-only. The legacy
 // '+ Nuovo file' action would invoke a v1 protocol writer, so make its
 // absence explicit instead of rendering a misleading active button.
 const oldNewAhk=document.getElementById('toggleNewAhkPanel');
 if(oldNewAhk){oldNewAhk.disabled=false;oldNewAhk.title='';}
 const gatedHardwareIds=[]; // Full original hardware lifecycle now has a v2 transaction backend.
 const labels=__AHKMAP_V2_LABELS__;
 function currentLabel(){const l=labels[generalSettings.language]||labels['en-US'];return DATA.hotstrings_base==='AHK/Features/Snippets.ahk'?l.map(v=>v.replaceAll('Hotstrings.ahk','Snippets.ahk')):l}
 function disableWriters(){
   for(const id of disabledIds){const e=document.getElementById(id);if(e){
     e.setAttribute('aria-disabled','true');e.title='AHK v2 · '+currentLabel()[0];
     if('disabled' in e)e.disabled=true;else e.removeAttribute('href');}}
   const blocked=['#ahkmap-virtual-writer-not-available'];
   if(!outputEditable)blocked.push('#openOutputEditor');
   if(!hotkeyEditable)blocked.push('#addHotkeyCurrentButton','.hotkeyEditButton','.hotkeyDeleteButton');
   document.querySelectorAll(blocked.join(',')).forEach(e=>{e.disabled=true;e.setAttribute('aria-disabled','true');if(e.id==='addHotkeyCurrentButton')setAddHotkeyBlockHint(e,'ui.details.hotkey_readonly_tooltip');});
   if(!managedEditable)document.querySelectorAll('.snippetEditButton,.snippetDeleteButton').forEach(e=>{const row=snippetState.find(s=>s.id===e.closest('.snippetItem')?.dataset.snippetId);if(!row?.external_owned){e.disabled=true;e.setAttribute('aria-disabled','true')}});
   for(const id of gatedHardwareIds){const e=document.getElementById(id);if(e){e.disabled=true;e.setAttribute('aria-disabled','true');e.title='AHK v2 · '+currentLabel()[0]}}
   // The original gear opens the keyboard/mouse configurator. A newly created
   // existing layout must have a bound source checksum and active file.
   const kind=currentDeviceKind();
   const file=DATA.active_layout_files?.[kind];
   const hash=kind==='keyboard'?DATA.keymap_editor?.keyboard_layout_hash:DATA.mouse_layout_hash;
   const gear=document.getElementById('deviceSettingsButton');
   if(gear&&(!file||!(/^[a-f0-9]{64}$/i.test(hash||'')))){
     gear.disabled=true;gear.setAttribute('aria-disabled','true');
   }
 }
 disableWriters();
 // Original configurators refresh their own button states on every edit.
 // Keep unsupported v2 operations VISIBLY disabled even after those refreshes.
 for(const id of gatedHardwareIds){
   const b=document.getElementById(id);
   if(!b)continue;
   new MutationObserver(()=>{
     if(!b.disabled)b.disabled=true;
     if(b.getAttribute('aria-disabled')!=='true')b.setAttribute('aria-disabled','true');
   }).observe(b,{attributes:true,attributeFilter:['disabled','aria-disabled']});
 }
 // Most detail actions are produced after physical-key clicks.
 new MutationObserver(disableWriters).observe(document.getElementById('detail'),{childList:true,subtree:true});
 new MutationObserver(disableWriters).observe(document.getElementById('snippetsContent'),{childList:true,subtree:true});
 document.addEventListener('click',event=>{
   const selectors=['#ahkmap-virtual-writer-not-available',...gatedHardwareIds.map(id=>'#'+id)];
   if(!outputEditable)selectors.push('#openOutputEditor');
   if(!hotkeyEditable)selectors.push('#addHotkeyCurrentButton','.hotkeyEditButton','.hotkeyDeleteButton');
   if(!managedEditable){const row=snippetState.find(s=>s.id===event.target.closest('.snippetItem')?.dataset.snippetId);if(!row?.external_owned)selectors.push('.snippetEditButton','.snippetDeleteButton');}
   const e=event.target.closest(selectors.join(','));
   if(e){event.preventDefault();event.stopImmediatePropagation()}
 },true);
 // This is an inventory, not a promise of dynamic #HotIf execution.
 const index=DATA.v2_index;
 const note=document.createElement('div');note.id='ahkmap-v2-status';
 note.setAttribute('role','status');note.style.cssText='margin:0 0 12px;padding:10px 13px;border:1px solid #3a5270;border-radius:9px;background:#132235;color:#c5d9f0;font-size:12px';
 function translate(){const l=currentLabel();note.textContent='AHK v2 · '+l[0]+' · '+l[1]+': '+index.project.not_indexed;
  const help=document.getElementById('ahkmap-v2-snippet-help');if(help)help.textContent=editingSnippetOriginal?.external_owned?t('ui.source')+': '+editingSnippetOriginal.source:l[2];
  const deleteHelp=document.getElementById('ahkmap-v2-snippet-delete-help');if(deleteHelp)deleteHelp.textContent=pendingDeleteSnippet?.external_owned?t('ui.source')+': '+pendingDeleteSnippet.source:l[3];
  disableWriters();
  note.title=index.diagnostics.map(x=>x.file+':'+x.line+' · '+x.kind).join('\n')}
 const main=document.querySelector('main');if(!main)throw Error('Shared Map main missing');note.style.display='none';main.prepend(note);
 document.getElementById('generalLanguage').addEventListener('change',()=>queueMicrotask(translate));
 new MutationObserver(translate).observe(document.documentElement,{attributes:true,attributeFilter:['lang']});
 translate();
})();
</script>'''
                v2_labels = {
                    language: [
                        json.loads((catalogs / f'{language}.json').read_text(encoding='utf-8'))[
                            'v2_map_snippet_status' if v2_projection.get('managed_hotstrings',{} ) and v2_projection['managed_hotstrings'].get('writable') else 'v2_map_readonly'],
                        json.loads((catalogs / f'{language}.json').read_text(encoding='utf-8'))['v2_stat_unindexed'],
                        json.loads((catalogs / f'{language}.json').read_text(encoding='utf-8'))['v2_snippet_editor_hint'],
                        json.loads((catalogs / f'{language}.json').read_text(encoding='utf-8'))['v2_snippet_delete_hint']]
                    for language in session_labels}
                readonly_script = readonly_script.replace('__AHKMAP_V2_LABELS__',
                    json.dumps(v2_labels, ensure_ascii=False).replace('</','<\\/'))
                if html.count('</body>') != 1:
                    raise RuntimeError('Cannot safely install shared Map v2 read-only guard')
                html = html.replace('</body>', readonly_script + '\n</body>', 1)
            # C30: shared visual-only fixes in generated HTML; the original
            # private v1 builder remains byte-for-byte untouched.
            base_combo = "const parts=[...e.modifiers];\n    for(const held"
            if html.count(base_combo)!=1:
                raise RuntimeError('Shared combo formatter changed')
            html=html.replace('<div class="virtualInputDetails"><span class="chip">Input virtuale AHK</span>','<div class="virtualInputDetails" style="${alias?\'\':\'display:none\'}"><span class="chip">Input virtuale AHK</span>',1)
            html=html.replace(base_combo,
                "const parts=e.generated_from?[...e.modifiers].filter(m=>m!=='Base'):[...e.modifiers];\n    for(const held",1)
            color='.layerManagerMatrixRow .countText .layerCountExplicit{color:#edf6ff}'
            if html.count(color)!=1:
                raise RuntimeError('Shared layer counter color contract changed')
            html=html.replace(color,color.replace('#edf6ff','#bdd0de'),1)
            marker="function setBackendMessage(id,text='',kind=''){\n  const el=".replace('\\n','\n')
            if html.count(marker)!=1:raise RuntimeError('Original message helper changed')
            replacement="""function setBackendMessage(id,text='',kind=''){
  if(kind==='error'){
    const raw=String(text||'');
    if(raw.includes('A global v2 hotkey already overlaps this generic or directional modifier combination'))
      text=t('ui.hotkey.error_generic_overlap');
    else if(raw.includes('A global hotkey already owns this combination;') ||
       raw.includes('A separate v2 source already owns this physical output') ||
       raw.includes('A separate v2 source already owns this output hotkey'))
      text=t('ui.output.error_hotkey_collision');
    else if(raw.includes('This combination already has a custom output;') ||
            raw.includes('This v2 combination already has a managed custom output;'))
      text=t('ui.output.error_output_collision');
  }
  const el="""
            html=html.replace(marker,replacement,1)
            # Step 05.C32: shared, layout-aware directional/generic modifier
            # selection for both families. Historical builder remains untouched.
            patch_path = Path(__file__).resolve().with_name('shared_modifier_selection.py')
            patch_spec = importlib.util.spec_from_file_location('ahkmap_shared_modifier_selection', patch_path)
            if not patch_spec or not patch_spec.loader:
                raise RuntimeError('Shared modifier patch missing')
            patch_module = importlib.util.module_from_spec(patch_spec)
            patch_spec.loader.exec_module(patch_module)
            html = patch_module.apply_shared_modifier_selection(html)
            # C35: Alt Gr role and ISO Enter inspector in shared disposable UI.
            flags_path = Path(__file__).resolve().with_name('shared_keyboard_role_flags.py')
            flags_spec = importlib.util.spec_from_file_location('ahkmap_keyboard_role_flags', flags_path)
            if not flags_spec or not flags_spec.loader:
                raise RuntimeError('C35 keyboard-role patch missing')
            flags_module = importlib.util.module_from_spec(flags_spec)
            flags_spec.loader.exec_module(flags_module)
            html = flags_module.apply_shared_keyboard_role_flags(html)
            from core.keyboard_modifier_styles import patch_modifier_styles
            html = patch_modifier_styles(html)
            from core.character_output_keys import patch_character_ui
            html = patch_character_ui(html)
            c41_path = Path(__file__).resolve().with_name('shared_layer_c41.py')
            c41_spec = importlib.util.spec_from_file_location('ahkmap_shared_layer_c41', c41_path)
            if not c41_spec or not c41_spec.loader:
                raise RuntimeError('C41 shared preview patch missing')
            c41_module = importlib.util.module_from_spec(c41_spec)
            c41_spec.loader.exec_module(c41_module)
            html = c41_module.patch_c41_shared_preview(html)
            c42_path = Path(__file__).resolve().with_name('shared_virtual_c42.py')
            c42_spec = importlib.util.spec_from_file_location('ahkmap_shared_virtual_c42', c42_path)
            if not c42_spec or not c42_spec.loader:
                raise RuntimeError('C42 virtual-input preview patch missing')
            c42_module = importlib.util.module_from_spec(c42_spec)
            c42_spec.loader.exec_module(c42_module)
            html = c42_module.patch_c42(html)
            # C43: alias-aware layer CREATE and source-backed virtual indicators.
            c43_path = Path(__file__).resolve().with_name('shared_layer_c43.py')
            c43_spec = importlib.util.spec_from_file_location('ahkmap_shared_layer_c43', c43_path)
            if not c43_spec or not c43_spec.loader:
                raise RuntimeError('C43 shared-layer patch missing')
            c43_module = importlib.util.module_from_spec(c43_spec)
            c43_spec.loader.exec_module(c43_module)
            html = c43_module.patch_c43(html)
            # C44: virtual modifier identity and legend typography only.
            c44_path = Path(__file__).resolve().with_name('shared_layer_c44.py')
            c44_spec = importlib.util.spec_from_file_location('ahkmap_shared_layer_c44', c44_path)
            if not c44_spec or not c44_spec.loader:
                raise RuntimeError('C44 shared Map overlay missing')
            c44_module = importlib.util.module_from_spec(c44_spec)
            c44_spec.loader.exec_module(c44_module)
            html = c44_module.patch_c44(html)
            # C52: source-owned native modifiers use actual ^/#/<^>! prefixes
            # in the shared hotkey editor, not an inert Fxx & key expression.
            c52_path=Path(__file__).resolve().with_name('shared_standard_c52.py')
            c52_spec=importlib.util.spec_from_file_location('ahkmap_shared_standard_c52',c52_path)
            if not c52_spec or not c52_spec.loader:raise RuntimeError('C52 native overlay missing')
            c52_module=importlib.util.module_from_spec(c52_spec)
            c52_spec.loader.exec_module(c52_module)
            html=c52_module.patch_c52(html)
            if v2_projection is None:
                from core.v1_conditional_hotkeys import patch_conditional_hotkey_ui
                html=patch_conditional_hotkey_ui(html)
            old_layer_options="  for(const name of [...Object.keys(DATA.keymap_editor.bindings||{}),...layerManagerNewLayers.map(x=>x.map)]){"
            new_layer_options="""  const nativeOrder=['ShiftMap','AltGrMap','ShiftAltGrMap','CtrlMap','AltMap','WinMap'];
  const available=[...Object.keys(DATA.keymap_editor.bindings||{}),...layerManagerNewLayers.map(x=>x.map)];
  const ordered=[...nativeOrder.filter(name=>available.includes(name)),...available.filter(name=>!nativeOrder.includes(name))];
  for(const name of ordered){"""
            if html.count(old_layer_options)!=1:raise RuntimeError('Layer option ordering signature changed')
            html=html.replace(old_layer_options,new_layer_options,1)
            # C53: keep the original dialog; Pause is a one-shot virtual key,
            # never a held custom-layer modifier.
            c53_path=Path(__file__).resolve().with_name('shared_virtual_c53.py')
            c53_spec=importlib.util.spec_from_file_location('ahkmap_shared_virtual_c53',c53_path)
            if not c53_spec or not c53_spec.loader:raise RuntimeError('C53 virtual overlay missing')
            c53_module=importlib.util.module_from_spec(c53_spec)
            c53_spec.loader.exec_module(c53_module)
            html=c53_module.patch_c53(html)
            from core.shared_virtual_c54 import patch_c54
            html=patch_c54(html)
            from core.shared_virtual_c56 import patch_c56
            html=patch_c56(html)
            from core.shared_virtual_c57 import patch_c57
            html=patch_c57(html)
            from core.shared_custom_output_c69 import patch_c69
            html=patch_c69(html)
            # C74: show AHK-nonconfigurable physical keys as readonly/dashed
            # in the same original layer and Exceptions picker, for both v1/v2.
            from core.shared_configurability_c74 import patch_c74
            html=patch_c74(html)
            # C76: multiple physical direct F13..F24 emitters are supported;
            # no duplicate warning dialog. One binding remains per logical F.
            from core.shared_direct_f_c76 import patch_c76
            html=patch_c76(html)
            # R3: list every F target, but never weaken virtual ownership or
            # permit concurrent synthetic key-up producers.
            old_targets="""    if(occupied.has(target)||mouseInputs.includes(target))continue;
    const option=document.createElement('option');option.value=target;option.textContent=target;select.appendChild(option);"""
            new_targets="""    const unavailable=target!==previous?.target&&(occupied.has(target)||mouseInputs.includes(target));
    const option=document.createElement('option');option.value=target;
    option.disabled=unavailable;option.textContent=target+(unavailable?t('ui.layer.in_use_suffix'):'');select.appendChild(option);"""
            if html.count(old_targets)!=1:raise RuntimeError('R3 virtual target list signature changed')
            html=html.replace(old_targets,new_targets,1)
            # E3-R4: the context-creation control is deliberately simpler than
            # the independent "Create and open" file-browser action.
            from core.shared_e3r4_context import patch_e3r4_context
            html = patch_e3r4_context(html)
            # R6: use the committed source returned by the authenticated ACK,
            # not a guessed executable/name alias. Resolve the actual context
            # from the freshly generated preview, including empty contexts.
            context_reload = "setTimeout(()=>window.location.reload(),550);"
            context_success = "setBackendMessage('newContextStatus',`✓ ${ack.message||'Contesto creato.'}`,'success');\n    " + context_reload
            if html.count(context_success)!=1:raise RuntimeError('Context creation reload changed')
            html=html.replace(context_success,context_success.replace(context_reload,
                "setTimeout(()=>reloadMapAfterHotkeyChange(ack.file||''),550);"),1)
            if v2_projection is not None:
                # Lowercase single ASCII letter tokens in the detail badge ONLY.
                # Do not mutate source triggers, entry identities or named keys.
                combo_badge='<span class="chip">${esc(formatEntryCombo(e))}</span>'
                if html.count(combo_badge)!=1:raise RuntimeError('R6 detail combo badge changed')
                html=html.replace(combo_badge, r'<span class="chip">${esc(formatEntryCombo(e).replace(/(^| \+ )([A-Z])(?= \+ |$)/g,(_,prefix,letter)=>prefix+letter.toLowerCase()))}</span>',1)
            # 09.1-R3: the success ACK is not the end of the UI transaction.
            # Keep the original busy flag and disabled controls until the
            # refreshed document replaces this one. Errors still unlock.
            # v1 compression is asynchronous: validate the target first, then
            # lock before awaiting compression so a second click cannot race.
            early_encode = """  let payload='';
  try{payload=await encodeTextPayload(code)}
  catch(err){setBackendMessage('addHotkeyStatus',String(err?.message||err),'error');return}

"""
            if html.count(early_encode)!=1:raise RuntimeError('v1 hotkey encoding changed')
            html=html.replace(early_encode,'',1)
            params_anchor="    op:hotkeyEditorMode,\n    payload,"
            if html.count(params_anchor)!=1:raise RuntimeError('v1 hotkey parameters changed')
            html=html.replace(params_anchor,"    op:hotkeyEditorMode,\n    payload:'',",1)
            busy_anchor="  setHotkeyEditorBusy(true,hotkeyEditorMode==='edit'?'Verifica sorgente, salvataggio e rebuild…':'Scrittura hotkey e rebuild…');"
            if html.count(busy_anchor)!=1:raise RuntimeError('v1 hotkey busy anchor changed')
            html=html.replace(busy_anchor,busy_anchor+"\n  try{params.payload=await encodeTextPayload(code)}\n  catch(err){setHotkeyEditorBusy(false);setBackendMessage('addHotkeyStatus',t('ui.hotkey.error_encode'),'error');return}",1)
            v1_saved = "setHotkeyEditorBusy(false,`✓ ${ack.message||'Hotkey salvata.'}`,'success');"
            if html.count(v1_saved)!=1:raise RuntimeError('v1 hotkey success branch changed')
            html=html.replace(v1_saved,"setBackendMessage('addHotkeyStatus',`✓ ${ack.message||'Hotkey salvata.'}`,'success');",1)
            v2_saved = "setHotkeyEditorBusy(false,t('ui.v2_hotkey_saved'),'success');"
            expected_v2 = 4 if v2_projection is not None else 0
            if html.count(v2_saved)!=expected_v2:raise RuntimeError('v2 hotkey success branches changed')
            html=html.replace(v2_saved,"setBackendMessage('addHotkeyStatus',t('ui.v2_hotkey_saved'),'success');")
            # Deletion shares the same operation flag and delayed reload.
            html=html.replace("setHotkeyDeleteBusy(false);\n    setBackendMessage('hotkeyDeleteStatus',`✓", "setBackendMessage('hotkeyDeleteStatus',`✓",1)
            html=html.replace("setHotkeyDeleteBusy(false);setTimeout(reloadMapAfterHotkeyChange,420);", "setTimeout(reloadMapAfterHotkeyChange,420);")
            html=html.replace("else setHotkeyDeleteBusy(false);\n     setTimeout(reloadMapAfterHotkeyChange,420);", "setTimeout(reloadMapAfterHotkeyChange,420);")
            # Prevent keyboard focus/navigation escaping the busy modal (even
            # during the success feedback interval), including legacy Escape.
            hotkey_gate = """<script>
(function(){
 const editor=document.getElementById('addHotkeyModal'), deletion=document.getElementById('hotkeyDeleteModal');
 const active=()=>hotkeyOperationPending&&(editor.classList.contains('on')||deletion.classList.contains('on'));
 const gate=event=>{if(active()){event.preventDefault();event.stopImmediatePropagation();}};
 for(const type of ['keydown','keyup','keypress','click','dblclick','pointerdown','pointerup','contextmenu'])window.addEventListener(type,gate,true);
 for(const [modal,name] of [[editor,'editor'],[deletion,'delete']]){
   const original=name==='editor'?setHotkeyEditorBusy:setHotkeyDeleteBusy;
   const wrapped=function(busy,...args){
     const result=original(busy,...args);
     if(busy){modal.setAttribute('aria-busy','true');modal.querySelectorAll('button,input,select,textarea').forEach(el=>el.disabled=true);}
     else modal.removeAttribute('aria-busy');
     return result;
   };
   if(name==='editor')setHotkeyEditorBusy=wrapped;else setHotkeyDeleteBusy=wrapped;
 }
})();
</script>"""
            html=html.replace('</body>',hotkey_gate+'\n</body>',1)
            # A user-initiated copy in the sandbox needs neither clipboard
            # read permission nor a native bridge. Preserve ordinary selection.
            copy_guard = """<script>
for(const id of ['addHotkeyCode','snippetContent']){
 const editor=document.getElementById(id);
 if(!editor)continue;
 editor.addEventListener('keydown',event=>{
  if(!(event.ctrlKey||event.metaKey)||event.altKey||event.shiftKey||event.key.toLowerCase()!=='c'||editor.disabled)return;
  if(editor.selectionStart===editor.selectionEnd)return;
  event.stopPropagation();
  try{if(document.execCommand('copy'))event.preventDefault();}catch(_){/* native fallback */}
 });
}
</script>"""
            html=html.replace('</body>',copy_guard+'\n</body>',1)
            from core.v2_output_identity import HOTKEY_SCAN_EXPR,HOTKEY_LITERAL_EXPR
            html=html.replace('__V2_HOTKEY_SCAN_EXPR__',HOTKEY_SCAN_EXPR).replace('__V2_HOTKEY_LITERAL_EXPR__',HOTKEY_LITERAL_EXPR)
            from core.shared_layer_conflicts import patch_layer_conflicts
            html=patch_layer_conflicts(html)
            anchor='function openVirtualInputModal(item){'
            assert html.count(anchor)==1
            html=html.replace(anchor,"""function c11ShareableTarget(target){
  if(DATA.v2_index)return false;
  return (DATA.keymap_editor?.shared_virtual_targets||[]).includes(target);
}
function c11MayRemoveShared(item,prior){
  return Boolean(item&&prior&&c11ShareableTarget(prior.target)&&
    ((DATA.keymap_editor?.mixed_direct_existing||[]).includes(prior.target)||(DATA.keymap_editor?.virtual_inputs||[]).some(a=>a.physical!==item.physical_id&&a.target===prior.target)||
    ((DATA.keymap_editor?.mixed_direct_targets||[]).includes(prior.target)&&layout.some(k=>k.physical_id!==item.physical_id&&k.input===prior.target&&k.configurable!==false&&!(DATA.keymap_editor?.virtual_inputs||[]).some(a=>a.physical===k.physical_id||a.source===prior.target)))));
}
"""+anchor,1)
            # A shared logical layer can lose one of several emitters. Its last
            # emitter is still protected by the pre-existing lifecycle guard.
            for old,new in (
                ("const bound=Boolean(previous&&(DATA.keymap_editor?.custom_bindings||[]).some(","const bound=Boolean(previous&&!c11MayRemoveShared(item,previous)&&(DATA.keymap_editor?.custom_bindings||[]).some("),
                ("const bound=prior&&(DATA.keymap_editor?.custom_bindings||[]).some(","const bound=prior&&!c11MayRemoveShared(item,prior)&&(DATA.keymap_editor?.custom_bindings||[]).some("),
                ("const bound=previous&&(DATA.keymap_editor?.custom_bindings||[]).some(","const bound=previous&&!c11MayRemoveShared(virtualInputItem,previous)&&(DATA.keymap_editor?.custom_bindings||[]).some(")):
                assert html.count(old)>=1,(old,html.count(old))
                html=html.replace(old,new)

            # C11: a draft cannot open the key picker until a destination is selected.
            old="    const complete=Boolean(map.value && row.dataset.trigger);"
            assert html.count(old)==1
            html=html.replace(old,old+"\n    keyText.hidden=!map.value;\n    keyText.disabled=!map.value||Boolean(row.dataset.trigger);",1)
            old="if(!row.dataset.trigger)openNewLayerModal(row,'trigger');"
            assert html.count(old)==1
            html=html.replace(old,"if(map.value&&!row.dataset.trigger)openNewLayerModal(row,'trigger');",1)
            html=html.replace('</style>', '.layerManagerTriggerCell .triggerName[hidden]{display:none!important}</style>',1)
            (result.parent / 'preview.html').write_text(html, encoding='utf-8')
        result.write_text(json.dumps({'ok': True, 'summary': summary}), encoding='utf-8')
        return 0
    except Exception as e:
        # The UI will receive a generic error. This file is a temporary,
        # non-public diagnostic that gets deleted with the staging tree.
        result.write_text(json.dumps({'ok': False, 'error': str(e)[:1800]}), encoding='utf-8')
        return 1


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
