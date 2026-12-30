"""E3: project-bound, additive, source-pinned AHK v2 hotkeys in selected files.

The original v1 graphical hotkey wizard is reused, but no v1 writer is used.
Native hotkeys edit explicitly identified user source spans in Hotkeys/Apps.
Only private custom-layer predicates retain a canonical, self-delimited tail. AHK v2 /Validate runs against
an ephemeral staged project; unlinked new sources are separately validated.
"""
from __future__ import annotations

import base64
import json
import re
from pathlib import Path

from core.project_transactions import TransactionError, _path, sha256, commit_validated, MAX_CHANGES
from core.v2_hardware_create import _v2_root
from core.v2_source_analysis import analyze_v2_project, MAX_BINDINGS
from core.v2_interpreter import validate_v2_staged_main
from core.v2_include_operations import _main_state, _main_edit
from core.v2_custom_layers import _inspect as custom_inspect, SOURCE as LAYER_SOURCE
from core.v2_custom_outputs import _inspect as custom_output_inspect, SOURCE as OUTPUT_SOURCE
from core.v2_static_writer import allowed_trigger
from core.v2_hotkey_overlap import static_global_overlap
from core.v2_conditional_hotkeys import (CHORD, scope_parts, supported_trigger, unwrap_editor, normalize_chord, compose, term_key)
from core.output_hotkey_collision import v2_output_for_hotkey, v2_collision_pins
from core.v1_include_operations import SIMPLE

MAIN = 'AHK/Main.ahk'
START = '; BEGIN AUTOHOTKEY MAP V2 FILE HOTKEYS'
END = '; END AUTOHOTKEY MAP V2 FILE HOTKEYS'
TAG = '; @AHKMAP-V2-HOTKEY '
DIGEST_TAG = '; @AHKMAP-V2-HOTKEYS-SHA256 '
SHA = re.compile(r'[0-9a-fA-F]{64}\Z')
NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,78}\.ahk\Z', re.I)
FILE = re.compile(r'AHK/(Hotkeys|Apps)/([A-Za-z0-9][A-Za-z0-9_. -]{0,100}\.ahk)\Z', re.I)
CUSTOM = re.compile(r'(F(?:1[3-9]|2[0-4]))\s*&\s*([A-Za-z])\Z', re.I)
from core.v2_user_hotkeys import CONTEXT, contexts as user_contexts, rows_from_index, source_text, encode, insert_row, insert_new_scope, replace_row
CODE = re.compile(r'(?s)\s*(?P<trigger>[^\r\n]{1,100}?)::[ \t]*(?:\n[ \t]*)?\{[ \t]*\n(?P<body>.*?)\n[ \t]*\}[ \t]*\Z')
MAX_ENTRIES = MAX_BINDINGS


def _file_name(value: str) -> str:
    if not isinstance(value, str):
        raise TransactionError('Invalid v2 hotkey destination')
    match = FILE.fullmatch(value)
    if not match or (match[2].casefold().startswith(('mapv2','snippets')) or match[2].casefold()=='hotstrings.ahk'):
        raise TransactionError('Only user Hotkeys/Apps sources are writable')
    return value


def _app_exe(value):
    m=re.fullmatch(r'''WinActive\s*\(\s*["']ahk_exe\s+([^"'\r\n]+\.exe)["']\s*\)''',value,re.I)
    return m[1].casefold() if m else None


def _base_identity(value):
    exe=_app_exe(value)
    return ('exe',exe) if exe else ('expression',value.casefold())


def _equivalent_scope(a,b):
    x=scope_parts(a);y=scope_parts(b)
    return bool(x and y and _base_identity(x[0])==_base_identity(y[0]) and set(x[1])==set(y[1]) and x[2]==y[2])


def _context(value: str, *, compound=False) -> str:
    if value == 'Global':
        return 'Global'
    if not isinstance(value, str) or len(value)>1000 or not (CONTEXT.fullmatch(value) or (compound and scope_parts(value))):
        raise TransactionError('Unsupported or ambiguous v2 destination context')
    return value


def _parse_code(text: str) -> tuple[str, str]:
    if not isinstance(text, str) or len(text.encode('utf-8')) > 24000 or '\x00' in text or '\r' in text:
        raise TransactionError('Invalid AHK v2 hotkey editor content')
    match = CODE.fullmatch(text)
    if not match:
        raise TransactionError('Use one AHK v2 hotkey block: trigger::{ ... }')
    trigger = match.group('trigger').strip()
    if not supported_trigger(trigger):
        raise TransactionError('Unsupported v2 hotkey combination')
    body = match.group('body').split('\n')
    while body and not body[0].strip(): body.pop(0)
    while body and not body[-1].strip(): body.pop()
    if not body or len(body)>500:
        raise TransactionError('AHK v2 hotkey body is empty or too long')
    widths=[len(line)-len(line.lstrip(' \t')) for line in body if line.strip()]
    common=min(widths)
    body = [line[common:] if line.strip() else '' for line in body]
    raw='\n'.join(body)
    if len(raw.encode('utf-8')) > 20000 or not any(s.strip() and not s.lstrip().startswith(';') for s in body):
        raise TransactionError('AHK v2 hotkey body is empty or too long')
    if any(line.lstrip().startswith(('#', '; @AHKMAP-')) or '\x00' in line for line in body):
        raise TransactionError('Hotkey body cannot contain directives or reserved markers')
    from core.v2_user_hotkeys import candidate
    canonical=(trigger+'::{\n'+''.join('    '+x+'\n' for x in body)+'}\n').encode('utf-8')
    span=candidate(canonical,1,trigger)
    if not span or span['end']!=len(body)+2:
        raise TransactionError('Complex hotkey requires manual source editing')
    return trigger, raw


def _record(trigger: str, body: str, context: str, name: str) -> dict:
    if not isinstance(name, str) or len(name)>120 or any(ord(c)<32 for c in name):
        raise TransactionError('Invalid action name')
    if ('; '+name) in (START,END) or name.startswith('@AHKMAP-'):
        raise TransactionError('Action name contains a reserved ownership marker')
    _context(context,compound=True)
    _trigger = trigger
    # Exact-match normalization is intentionally conservative; no attempts to
    # guess physical/virtual aliases from localized key captions.
    if CUSTOM.fullmatch(_trigger):
        match = CUSTOM.fullmatch(_trigger)
        _trigger = match.group(1).upper()+' & '+match.group(2).lower()
    elif not supported_trigger(_trigger):
        raise TransactionError('Unsupported v2 hotkey trigger')
    return {'trigger':_trigger,'body':body,'context':context,'name':name}


def _render_legacy_block(row: dict, layers: dict[str,str]) -> str:
    match = CUSTOM.fullmatch(row['trigger'])
    if match:
        lname = layers.get(match.group(1).upper())
        if not lname:
            raise TransactionError('Selected F13–F24 custom layer is not writer-owned')
        if row['context'] != 'Global':
            raise TransactionError('Custom F-layer hotkeys require the Global context')
        predicate = f'AHKMapV2CustomIsActive("{lname}")'
        hotkey = match.group(2).lower()
    else:
        predicate = '' if row['context']=='Global' else row['context']
        hotkey = row['trigger']
    data = base64.urlsafe_b64encode(json.dumps(row,sort_keys=True,ensure_ascii=True,
        separators=(',', ':')).encode('ascii')).decode('ascii').rstrip('=')
    if len(data)>7000:
        raise TransactionError('Hotkey metadata limit exceeded')
    return (TAG+data+'\n'+
            '#HotIf'+(' '+predicate if predicate else '')+'\n'+
            hotkey+'::{\n'+''.join('    '+part+'\n' for part in row['body'].split('\n'))+'}\n'+
            '#HotIf\n')


def _render_legacy(records: list[dict], layers: dict[str,str]) -> bytes:
    if not 0<=len(records)<=MAX_ENTRIES:
        raise TransactionError('Invalid number of owned v2 hotkeys')
    logical = [(r['context'].casefold(),r['trigger'].casefold()) for r in records]
    if len(set(logical)) != len(logical):
        raise TransactionError('Duplicate v2 file hotkey')
    return (START+'\n'+''.join(_render_legacy_block(r,layers) for r in records)+END+'\n').encode('utf-8')


def _runtime_trigger(row, layers):
    match=CUSTOM.fullmatch(row['trigger'])
    if match:
        lname=layers.get(match.group(1).upper())
        if not lname or row['context']!='Global':
            raise TransactionError('Custom F-layer hotkeys require an owned layer and Global context')
        return f'AHKMapV2CustomIsActive("{lname}")',match.group(2).lower()
    return ('' if row['context']=='Global' else row['context']),row['trigger']


def _render(records: list[dict], layers: dict[str,str], *, scoped_indent=True) -> bytes:
    """Plain AHK, normal descriptions, one comment digest per owned tail.

    Scope changes only when needed. Always reset scope at entry and when
    leaving a non-global group, including across included user files.
    """
    if not 0<=len(records)<=MAX_ENTRIES:
        raise TransactionError('Invalid number of owned v2 hotkeys')
    logical=[(r['context'].casefold(),r['trigger'].casefold()) for r in records]
    if len(set(logical))!=len(logical):raise TransactionError('Duplicate v2 file hotkey')
    content=''
    previous=None
    for row in records:
        predicate,hotkey=_runtime_trigger(row,layers)
        if predicate!=previous:
            content+='#HotIf'+(' '+predicate if predicate else '')+'\n'
            previous=predicate
        indent='\t' if predicate and scoped_indent else ''
        if row['name']:
            comment='; '+row['name']
            if comment in (START,END) or comment.startswith('; @AHKMAP-'):
                raise TransactionError('Action name contains a reserved ownership marker')
            content+=indent+comment+'\n'
        content+=indent+hotkey+'::{\n'+''.join(indent+'    '+line+'\n' for line in row['body'].split('\n'))+indent+'}\n\n'
    if previous:content+='#HotIf\n'
    return (START+'\n'+DIGEST_TAG+sha256(content.encode('utf-8'))+'\n'+content+END+'\n').encode('utf-8')


def _read_plain(region: str, layers: dict[str,str]) -> list[dict]:
    """Bounded canonical parser. No execution, no ownership adoption."""
    header=START+'\n'+DIGEST_TAG
    checksum,sep,tail=region[len(header):].partition('\n')
    if not sep or not SHA.fullmatch(checksum) or not tail.endswith(END+'\n'):
        raise TransactionError('Invalid readable v2 hotkey ownership header')
    content=tail[:-len(END+'\n')]
    if sha256(content.encode('utf-8'))!=checksum:
        raise TransactionError('V2 hotkey ownership region was edited manually')
    lines=content.split('\n');pos=0;predicate='';rows=[]
    while pos<len(lines):
        line=lines[pos]
        if line=='#HotIf' or line.startswith('#HotIf '):
            predicate=line[7:].strip();pos+=1;continue
        if not line:pos+=1;continue
        indent='\t' if predicate and line.startswith('\t') else ''
        line=line.removeprefix(indent) if indent else line
        name=''
        if line.startswith('; '):
            name=line[2:];pos+=1
            if pos>=len(lines):raise TransactionError('Incomplete v2 description')
            line=lines[pos].removeprefix(indent) if indent else lines[pos]
        if not line.endswith('::{'):raise TransactionError('Invalid readable v2 hotkey header')
        trigger=line[:-3];pos+=1;body=[]
        while pos<len(lines) and lines[pos]!=indent+'}':
            if not lines[pos].startswith(indent+'    ') or len(body)>=500:
                raise TransactionError('Invalid readable v2 body indentation')
            body.append(lines[pos][len(indent)+4:]);pos+=1
        if pos>=len(lines):raise TransactionError('Unclosed readable v2 hotkey')
        pos+=1
        if predicate.startswith('AHKMapV2CustomIsActive('):
            candidates=[f for f,n in layers.items() if predicate==f'AHKMapV2CustomIsActive("{n}")']
            if len(candidates)!=1:raise TransactionError('Ambiguous readable v2 custom predicate')
            logical=candidates[0]+' & '+trigger;context='Global'
        else:
            logical=trigger;context=predicate or 'Global'
        logical,raw=_parse_code(logical+'::{\n'+'\n'.join('    '+x for x in body)+'\n}')
        rows.append(_record(logical,raw,context,name))
        if len(rows)>MAX_ENTRIES:raise TransactionError('Too many readable v2 hotkeys')
    if not rows or region not in (_render(rows,layers).decode('utf-8'),_render(rows,layers,scoped_indent=False).decode('utf-8')):
        raise TransactionError('Noncanonical readable v2 hotkey region')
    return rows


def _split_source(blob: bytes, layers: dict[str,str]) -> tuple[bytes,list[dict],str,str]:
    if not blob or len(blob)>2*1024*1024 or b'\x00' in blob:
        raise TransactionError('Unsupported AHK v2 target source')
    bom = blob.startswith(b'\xef\xbb\xbf')
    try: text=blob.decode('utf-8-sig')
    except UnicodeError as exc: raise TransactionError('V2 hotkey source must be UTF-8') from exc
    if '\r' in text.replace('\r\n',''):
        raise TransactionError('Mixed source line endings')
    eol = '\r\n' if '\r\n' in text else '\n'
    normalized = text.replace('\r\n','\n')
    if normalized.count(START)!=normalized.count(END) or normalized.count(START)>1:
        raise TransactionError('Ambiguous v2 hotkey ownership markers')
    if not START in normalized:
        if 'AUTOHOTKEY MAP V2 FILE HOTKEYS' in normalized or TAG in normalized or DIGEST_TAG in normalized:
            raise TransactionError('Unrecognized v2 hotkey ownership marker')
        return blob,[],eol, 'bom' if bom else ''
    start = normalized.index(START)
    if not (start==0 or normalized[start-1]=='\n') or not normalized.endswith(END+'\n'):
        raise TransactionError('Writer-owned v2 hotkeys must be a canonical tail')
    prefix = normalized[:start]
    region = normalized[start:]
    if region.startswith(START+'\n'+DIGEST_TAG):
        rows=_read_plain(region,layers)
        prefix_bytes=(b'\xef\xbb\xbf' if bom else b'')+prefix.replace('\n',eol).encode('utf-8')
        return prefix_bytes,rows,eol,'bom' if bom else ''
    rows=[]
    for encoded in re.findall(r'^'+re.escape(TAG)+r'([A-Za-z0-9_-]{1,7000})$',region,re.M):
        try:
            raw=base64.urlsafe_b64decode(encoded+'='*(-len(encoded)%4))
            record=json.loads(raw.decode('ascii'))
        except (UnicodeError,ValueError,KeyError,TypeError) as exc:
            raise TransactionError('Invalid v2 hotkey ownership metadata') from exc
        if (not isinstance(record,dict) or set(record)!={'trigger','body','context','name'}
            or not all(isinstance(v,str) for v in record.values())):
            raise TransactionError('Unsupported v2 hotkey ownership schema')
        trigger,body = _parse_code(record['trigger']+'::{\n'+
            ''.join('    '+line+'\n' for line in record['body'].split('\n'))+'}')
        if _record(trigger,body,record['context'],record['name'])!=record:
            raise TransactionError('Noncanonical v2 hotkey ownership metadata')
        rows.append(record)
    if not rows or _render_legacy(rows,layers).decode('utf-8')!=region:
        raise TransactionError('V2 hotkey ownership region was edited manually')
    prefix_bytes = (b'\xef\xbb\xbf' if bom else b'')+prefix.replace('\n',eol).encode('utf-8')
    return prefix_bytes,rows,eol,'bom' if bom else ''


def _target_bytes(prefix: bytes, rows: list[dict], eol: str, layers: dict[str,str]) -> bytes:
    if not rows:return prefix if prefix.strip() else b'; Empty user AHK v2 hotkey file.\n'
    delimiter=b'' if not prefix or prefix.endswith(b'\n') else eol.encode('ascii')
    result=prefix+delimiter+_render(rows,layers).replace(b'\n',eol.encode('ascii'))
    # Refuse a representation we cannot read back before staging it.
    _,decoded,_,_=_split_source(result,layers)
    if decoded!=rows:raise TransactionError('Readable v2 hotkey roundtrip failed')
    return result


def _contexts_from_source(blob: bytes, initial='') -> list[str]:
    return user_contexts(blob,initial)


def verified_owned_predicate(blob: bytes, layers: dict[str,str]) -> bool:
    """Only an E3-canonical tail may refer to internal custom predicates.

    Manual prefix bytes must not reference the predicate even when a valid
    E3 tail exists. Prevents adopting manual source code as writer-owned.
    """
    try:
        prefix,rows,_,_ = _split_source(blob,layers)
        text,_,_=source_text(prefix)
        from core.v2_user_hotkeys import directives
        recognized={i for i,expr in directives(text) if (parts:=scope_parts(expr)) and parts[2] in layers.values()}
        refs={i for i,line in enumerate(text.splitlines()) if 'AHKMapV2CustomIsActive' in line}
        return refs<=recognized and bool(recognized or any(CUSTOM.fullmatch(row['trigger']) for row in rows))
    except TransactionError:
        return False


def _ordinary_source(blob):
    # Private custom layer predicates and legacy metadata need the strict
    # runtime-aware decoder. Ordinary native user code does not.
    return TAG.encode() not in blob and (b'AHKMapV2CustomIsActive' not in blob or START.encode() not in blob)


def _native_entries(blob, index, relative):
    items=[i for i in index['bindings'] if i['file']==relative]
    return rows_from_index(blob,items)


def _native_cleanup(text):
    # R2 signatures are obsolete for ordinary native source. Remove only
    # exact technical comment lines, never user code or arbitrary comments.
    lines=text.splitlines(keepends=True)
    if any(x.strip()==START for x in lines) and any(x.strip()==END for x in lines):
        lines=[x for x in lines if x.strip() not in (START,END) and not
               re.fullmatch(re.escape(DIGEST_TAG)+r'[0-9a-fA-F]{64}',x.strip())]
        text=''.join(lines)
    # The R2 context creator emitted an empty pair before a second context.
    # Merge only that exact empty generated stub, and only when the same
    # context immediately follows; retain the real user's context comments.
    text=re.sub(r'(?m)^(; AutoHotkey Map context: [^\n]+\n)(#HotIf [^\n]+)\n[ \t\n]*#HotIf[ \t]*\n[ \t\n]*\2\n',r'\1\2\n',text,count=1)
    return text


def _body_view_lines(source, spans):
    """Offer Body only for ordinary rows whose native rendering is lossless.

    The E3 editor projects inline actions and noncanonical blocks as braces.
    A projected block alone cannot establish the original source style.
    This preview hint grants no write authority.
    """
    from core.v2_user_hotkeys import render_row
    text, _, _ = source_text(source)
    if _native_cleanup(text) != text:
        return []
    lines = text.split('\n')
    eligible = []
    for span in spans:
        if span['context'] != 'Global' and not CONTEXT.fullmatch(span['context']):
            continue
        original = '\n'.join(lines[span['name_line']:span['end']])
        if render_row(span).removesuffix('\n') == original:
            eligible.append(span['line'])
    return eligible


def preview_targets(pid: str) -> dict:
    """Read-only destination model from real, reachable v2 sources."""
    root = _v2_root(pid)
    state = custom_inspect(pid)
    idx = analyze_v2_project(pid)
    result={}
    for rel in idx['sources']:
        if not FILE.fullmatch(rel):continue
        try:
            _file_name(rel)
            source=_path(root,rel).read_bytes()
            initial=idx.get('source_initial_contexts',{}).get(rel,'')
            scopes=_contexts_from_source(source,initial)
            if _ordinary_source(source):
                spans=_native_entries(source,idx,rel)
                rows=[{k:r[k] for k in ('trigger','body','context','name')} for r in spans]
                result[rel]={'contexts':scopes,'hash':sha256(source),'entries':rows,
                             'managed_start':None,'native_lines':[r['line'] for r in spans]}
                eligible = _body_view_lines(source, spans)
                if eligible:
                    result[rel]['body_view_lines'] = eligible
            else:
                prefix,rows,_,_= _split_source(source,state['bindings'])
                normalized=source.decode('utf-8-sig').replace('\r\n','\n')
                begin=normalized.find(START)
                first_managed_line=(normalized[:begin].count('\n')+1 if begin>=0 else None)
                spans=_native_entries(prefix,idx,rel)
                spans=[r for r in spans if first_managed_line is None or r['line']<first_managed_line]
                native_rows=[{k:r[k] for k in ('trigger','body','context','name')} for r in spans]
                result[rel]={'contexts':scopes,'hash':sha256(source),'entries':native_rows+rows,'managed_start':first_managed_line,
                    'native_lines':[r['line'] for r in spans]+[first_managed_line or 0]*len(rows)}
        except (UnicodeError,TransactionError):
            continue
    return result


def _validate_detached_e3(stage: Path, relative: str, custom: bool) -> None:
    """Load-only verify an intentionally unlinked E3 file on Windows.

    Unlike the D1 copy-only uploader, E3 permits Hotkeys as well as Apps.
    If a custom F-layer predicate is present, its canonical runtime must be
    included into this transient wrapper before the edited user source.
    """
    from core.v2_interpreter import _validate_file
    wrapper=stage/'AHK/__ahkmap_e3_validation__.ahk'
    if wrapper.exists():
        raise TransactionError('Temporary E3 validation file already exists')
    rel=_file_name(relative).removeprefix('AHK/').replace('/','\\')
    body='#Requires AutoHotkey v2.0\n'
    if custom:
        body+='#Include %A_ScriptDir%\\Features\\MapV2CustomLayers.ahk\n'
    body+='#HotIf\n#Include %A_ScriptDir%\\'+rel+'\n'
    try:
        wrapper.write_text(body,encoding='utf-8')
        _validate_file(stage,wrapper)
    finally:
        wrapper.unlink(missing_ok=True)


def write_file_hotkey(pid: str, *, op: str, main_sha256: str,
                      source: str|None, source_sha256: str|None,
                      folder: str|None, filename: str|None, include: bool,
                      context: str, code: str|None, action_name: str='', old_trigger: str|None=None) -> dict:
    if op not in ('add','add-new','edit','delete') or not isinstance(main_sha256,str) or not SHA.fullmatch(main_sha256):
        raise TransactionError('Invalid v2 hotkey request or Main checksum')
    if type(include) is not bool or (op!='add-new' and include is not True):
        raise TransactionError('Invalid v2 hotkey include option')
    if op=='add-new':
        if folder not in ('AHK/Hotkeys','AHK/Apps') or not isinstance(filename,str):
            raise TransactionError('V2 new hotkeys belong to Hotkeys or Apps')
        if not filename.lower().endswith('.ahk'):filename+='.ahk'
        relative=_file_name(folder+'/'+filename)
        if source or source_sha256 is not None:
            raise TransactionError('Unexpected source file for v2 new-file write')
    else:
        relative=_file_name(source)
        if not isinstance(source_sha256,str) or not SHA.fullmatch(source_sha256):
            raise TransactionError('V2 original target hash required')
    root = _v2_root(pid)
    main=_path(root,MAIN).read_bytes()
    if sha256(main)!=main_sha256.lower():
        raise TransactionError('Main changed since the Map preview')
    index=analyze_v2_project(pid)
    process_context=isinstance(context,str) and context.startswith('@app:')
    if process_context:
        if op not in ('add','add-new'):raise TransactionError('Invalid application selection')
        from core.project_context_operations import verified_hotkey_application
        context='WinActive("ahk_exe '+verified_hotkey_application(context)+'")'
    selected_context=_context(context,compound=op in ('edit','delete'))
    if op in ('add','add-new') and selected_context!='Global':
        # Prefer an exact existing directive in the destination, including
        # equivalent executable spellings. Do not duplicate its section.
        candidates=[]
        for rel,scopes in index.get('source_contexts',{}).items():
            if not FILE.fullmatch(rel):continue
            for scope in scopes:
                if CONTEXT.fullmatch(scope) and _equivalent_scope(scope,selected_context):
                    candidates.append((rel,scope))
        local=[scope for rel,scope in candidates if rel==relative]
        if local or candidates:
            selected_context=(local or [scope for rel,scope in candidates])[0]
            context=selected_context
    destination_context=selected_context
    terms=()
    if op in ('edit','delete'):
        if not isinstance(old_trigger,str) or not supported_trigger(old_trigger):
            raise TransactionError('Exact writer-owned old trigger required')
    elif old_trigger is not None:
        raise TransactionError('Old trigger is not valid when creating a hotkey')
    if op=='delete':
        if code is not None:
            raise TransactionError('Delete does not accept replacement code')
        row=None
    else:
        if not isinstance(code,str) or len(code.encode('utf-8'))>24000 or '\r' in code or '\x00' in code:
            raise TransactionError('Invalid AHK v2 hotkey editor content')
        code,terms=unwrap_editor(code)
        match=CODE.fullmatch(code)
        if not match:raise TransactionError('Use one AHK v2 hotkey block: trigger::{ ... }')
        lhs,terms=normalize_chord(match.group('trigger').strip(),terms)
        code=code[:match.start('trigger')]+lhs+code[match.end('trigger'):]
        trigger,body=_parse_code(code)
        if terms and op=='edit':raise TransactionError('Change the body in the existing conditional scope; create a new combination to change its modifiers')
        row=_record(trigger,body,selected_context,action_name)
    # D8 ownership applies ONLY to Main includes, never to the user source.
    owned,external=set(),set()
    if op=='add-new' and include:
        _,_,_,owned,external=_main_state(main)
    custom=custom_inspect(pid)
    layers=custom['bindings']
    logical=row['trigger'] if row else old_trigger
    chord=CHORD.fullmatch(logical or '')
    parts=scope_parts(selected_context)
    if not parts or (parts[2] and parts[2] not in layers.values()):
        raise TransactionError('Unknown v2 conditional layer')
    # Preserve the existing simple owned layer contract. An ordinary physical
    # F-prefix is a native chord. More-specific named-layer variants use its
    # already-verified runtime predicate, not a competing custom-prefix hook.
    layer_match=(CUSTOM.fullmatch(logical or '') if chord and chord[1].upper() in layers
        and selected_context=='Global' and not terms else None)
    if op in ('add','add-new') and (terms or (chord and chord[1].upper() in layers and not layer_match)):
        layer=layers.get(chord[1].upper()) if chord else None
        if layer:
            from core.v1_conditional_hotkeys import SYMBOLS
            symbols={v:k for k,v in SYMBOLS.items()}
            native=''.join(symbols[term_key(t)] for t in terms if term_key(t) in symbols)
            row['trigger']=native+chord[2]
            if not supported_trigger(row['trigger']):raise TransactionError('Unsupported v2 hotkey combination')
        selected_context=compose(destination_context,terms,layer)
        row['context']=selected_context
    elif op=='edit' and parts[2] and chord:
        raise TransactionError('Change the body in the existing conditional scope; create a new combination to change its modifiers')
    if op=='edit' and bool(layer_match)!=bool(CUSTOM.fullmatch(old_trigger or '') and (old_trigger or '').split(' & ')[0].upper() in layers and context=='Global'):
        raise TransactionError('Cannot change the hotkey ownership family')
    if op in ('add','add-new') and len(index['bindings'])>=MAX_BINDINGS:
        raise TransactionError('V2 hotkey would exceed source-index capacity')
    context_pins={}
    if op in ('add','add-new') and destination_context!='Global' and not process_context:
        # Only a canonical, already linked Apps context can authorize a new
        # application-scoped file. Pin its bytes to the transaction.
        matched=[]
        for source_rel in index['sources']:
            if not FILE.fullmatch(source_rel):
                continue
            source_bytes=_path(root,source_rel).read_bytes()
            if any(_equivalent_scope(scope,destination_context) for scope in _contexts_from_source(source_bytes)):
                matched.append((source_rel,sha256(source_bytes)))
        if not matched:
            raise TransactionError('New-file application context is missing')
        context_pins.update(matched)
    if (index['truncated'] or index['diagnostics_truncated'] or
        index['project']['not_indexed']):
        raise TransactionError('Unindexed source; inspect the v2 project before writing')
    target=_path(root,relative)
    native_mode=False; native_spans=[]; native_text=''; native_bom=False; private_rows=[]; mixed_native=False; missing_scope=False
    initial_scope=index.get('source_initial_contexts',{}).get(relative,'')
    if op=='add-new':
        parent=target.parent
        if not parent.is_dir() or any(p.name.casefold()==target.name.casefold() for p in parent.iterdir()):
            raise TransactionError('V2 hotkey filename already exists or folder is missing')
        if not NAME.fullmatch(target.name):raise TransactionError('Invalid new v2 hotkey filename')
        prefix=b'';rows=[];eol='\n';old=None;native_mode=not bool(layer_match)
    else:
        if relative not in index['sources']:
            raise TransactionError('Only Main-linked AHK files are editable')
        old=target.read_bytes()
        if sha256(old)!=source_sha256.lower():
            raise TransactionError('V2 hotkey destination source changed')
        if _ordinary_source(old) and not layer_match:
            native_mode=True
            native_text,eol,native_bom=source_text(old)
            native_spans=_native_entries(old,index,relative)
            rows=[{k:r[k] for k in ('trigger','body','context','name')} for r in native_spans]
        else:
            if _ordinary_source(old) and layer_match:
                plain,eol,bom=source_text(old)
                prefix=encode(_native_cleanup(plain),eol,bom);rows=[];_bom='bom' if bom else ''
            else:
                prefix,rows,eol,_bom=_split_source(old,layers)
            if not layer_match:
                private_rows=[r for r in rows if CUSTOM.fullmatch(r['trigger']) and CUSTOM.fullmatch(r['trigger'])[1].upper() in layers and r['context']=='Global']
                historical_native=[r for r in rows if r not in private_rows]
                # Convert legacy native-only or mixed canonical tails on an
                # explicit operation. Existing ordinary prefix rows are editable.
                native_mode=True;mixed_native=bool(private_rows)
                native_text,eol,native_bom=source_text(prefix) if prefix else ('',eol,_bom=='bom')
                native_spans=_native_entries(prefix,index,relative) if prefix else []
                if historical_native:
                    for item in historical_native:
                        native_text=insert_row(native_text,item,initial_scope,allow_new=True)
                    from core.v2_user_hotkeys import candidate,directives
                    from core.v2_source_analysis import HOTKEY
                    newblob=encode(native_text,eol,native_bom)
                    native_spans=[];scope=initial_scope;points=dict(directives(native_text))
                    for i,line in enumerate(native_text.split('\n')):
                        if i in points:scope=points[i];continue
                        match=HOTKEY.match(line)
                        if match:
                            span=candidate(newblob,i+1,match['key'])
                            if span:
                                span['context']=scope or 'Global';span['line']=i+1;native_spans.append(span)
                rows=[{k:r[k] for k in ('trigger','body','context','name')} for r in native_spans]
        if op=='add':
            from core.v2_user_hotkeys import directives
            old_text,_,_=source_text(old)
            literal_scopes=[initial_scope]+[scope for _,scope in directives(old_text)]
            missing_scope=not any(_equivalent_scope(scope,destination_context) for scope in literal_scopes)
            if missing_scope and (not native_mode or mixed_native):
                raise TransactionError('Selected destination context is not present in file')
    # A source may contain manual definitions: add only to the clearly marked
    # tail. Manual lines are retained exactly, including original BOM and EOL.
    original_position = None
    if op in ('edit','delete'):
        matches=[i for i,r in enumerate(rows) if r['trigger'].casefold()==old_trigger.casefold()
                 and r['context'].casefold()==selected_context.casefold()]
        if len(matches)!=1:
            raise TransactionError('Only one exact writer-owned v2 hotkey may be changed')
        original_position=matches[0]
        if row is None: row=rows[original_position]
    if op!='delete' and any(i!=original_position and
          r['trigger'].casefold()==row['trigger'].casefold() and
          r['context'].casefold()==row['context'].casefold() for i,r in enumerate(rows)):
        raise TransactionError('Duplicate v2 writer-owned hotkey')
    if op=='add-new' and not include:
        # The detached syntax validator checks the new file in isolation.
        pass
    from core.v2_output_identity import active_hotkey_aliases
    aliases=active_hotkey_aliases(root) if op!='delete' else {}
    if op!='delete':
        from core.v2_output_identity import hotkey_identity_set
        native_match=CHORD.fullmatch(row['trigger'])
        if native_match and hotkey_identity_set(native_match[1],aliases)&hotkey_identity_set(native_match[2],aliases):
            raise TransactionError('Duplicate conditional hotkey key')
        if native_match and any(item['kind']=='hotkey' and item['file'].casefold()=='ahk/features/customoutputs.ahk'
            and static_global_overlap(row['trigger'],item['trigger'],aliases) for item in index['bindings']):
            raise TransactionError('This v2 combination already has a managed custom output; remove it first')
    # AHK source index is a strict minimum, not an authority to accept a
    # collision. Overlap checks include flags / generic and directional mods.
    for item in index['bindings'] if op!='delete' else []:
        if item['kind']!='hotkey':continue
        if original_position is not None and item['file']==relative:
            original=rows[original_position]
            m=CUSTOM.fullmatch(original['trigger']) if not native_mode else None
            original_context=(f'AHKMapV2CustomIsActive("{layers.get(m.group(1).upper(), "")}")'
                              if m else ('' if original['context']=='Global' else original['context']))
            original_key=m.group(2) if m else original['trigger']
            if item.get('context','').casefold()==original_context.casefold() and \
               (item['trigger'].casefold()==original_key.casefold() or item['trigger'].casefold().lstrip('~*$')==original_key.casefold()):
                continue
        if layer_match:
            name=layers[layer_match.group(1).upper()]
            conditional=f'AHKMapV2CustomIsActive("{name}")'
            if item.get('context') == conditional and str(item['trigger']).casefold().lstrip('~$*') == layer_match.group(2).casefold():
                raise TransactionError('Custom-layer hotkey already exists')
        elif selected_context=='Global' and not item.get('context'):
            if static_global_overlap(row['trigger'],str(item['trigger']),aliases):
                raise TransactionError('Global hotkey overlaps existing source')
        elif (item.get('context','').casefold()==selected_context.casefold() or _equivalent_scope(item.get('context',''),selected_context)) and static_global_overlap(row['trigger'],str(item['trigger']),aliases):
            raise TransactionError('Contextual hotkey already exists')
    pins=v2_collision_pins(root) if op!='delete' else {}
    if scope_parts(selected_context)[2]:pins[LAYER_SOURCE]=sha256(custom['source'])
    if layer_match:
        custom_output=custom_output_inspect(pid)
        output_key=layer_match.group(2).lower()
        # Scan-code output ownership must be compared with the real physical
        # base key, not its graphical 'l' caption. The collision pin below
        # also freezes active layout and the native physical alias mapping.
        from core.v2_output_identity import SCAN_CODES
        import json
        physical_scans=set()
        active_pins=v2_collision_pins(root)
        for layout_rel in active_pins:
            if layout_rel.startswith('Hardware/Layouts/Keyboards/'):
                layout=json.loads(_path(root,layout_rel).read_text(encoding='utf-8-sig'))
                for item in layout.get('keys',[]):
                    if (isinstance(item,dict) and str(item.get('input','')).casefold()==output_key
                        and item.get('physical_id') in SCAN_CODES):
                        physical_scans.add('sc'+SCAN_CODES[item['physical_id']].casefold())
        if op!='delete' and any(name==layers[layer_match.group(1).upper()] and key.casefold() in (physical_scans|{output_key})
               for (name,key) in custom_output['entries']):
            raise TransactionError('Custom output already occupies this key')
        # Source pin is mandatory even when no custom output yet exists.
        pins[LAYER_SOURCE]=sha256(custom['source'])
        pins.update(v2_collision_pins(root))
        if custom_output['source'] is not None:
            pins[OUTPUT_SOURCE]=sha256(custom_output['source'])
    elif op!='delete' and selected_context=='Global' and v2_output_for_hotkey(pid,row['trigger']):
        raise TransactionError('Standard output already occupies the hotkey')
    if op=='delete':
        rows.pop(original_position)
    elif op=='edit':
        rows[original_position]=row
    else:
        rows.append(row)
    if native_mode:
        if op=='add' or op=='add-new':
            if missing_scope:
                native_text=insert_new_scope(native_text,row,initial_scope,native_spans)
            else:
                native_text=insert_row(native_text,row,initial_scope,allow_new=op=='add-new' or mixed_native)
        else:
            native_text=replace_row(native_text,native_spans[original_position],row if op=='edit' else None,initial_scope)
        updated=encode(_native_cleanup(native_text),eol,native_bom)
        if mixed_native:updated=_target_bytes(updated,private_rows,eol,layers)
    else:
        updated=_target_bytes(prefix,rows,eol,layers)
    changes={relative:updated};expected={relative:sha256(old) if old is not None else None}
    if op=='add-new' and include:
        if relative.casefold() in {p.casefold() for p in owned} | external:
            raise TransactionError('New file is already linked in Main')
        changes[MAIN]=_main_edit(main,set(owned)|{relative})
        expected[MAIN]=main_sha256.lower()
    deps={}
    for rel in index['sources']:
        if rel not in changes:
            deps[rel]=sha256(_path(root,rel).read_bytes())
    if MAIN not in changes:deps[MAIN]=sha256(main)
    for rel,h in {**pins,**context_pins}.items():
        if rel not in changes:deps[rel]=h
    if len(deps)>MAX_CHANGES:
        raise TransactionError('V2 hotkey write exceeds dependency limit')
    def validate(stage):
        validate_v2_staged_main(stage)
        if op=='add-new' and not include:
            _validate_detached_e3(stage,relative,bool(layer_match))
    return commit_validated(pid,changes,expected,validate,dependencies=deps)


def create_v2_user_file(pid: str, *, folder: str, filename: str, include: bool,
                        main_sha256: str) -> dict:
    """Create an empty *user* v2 file in the original File AHK browser.

    No arbitrary script is run; Main is updated only in writer-managed
    Hotkeys/Apps/Lib categories. Features is deliberately copy-only because
    feature includes are owned by separate writers.
    """
    if folder not in ('AHK/Hotkeys','AHK/Apps','AHK/Lib','AHK/Features') or type(include) is not bool:
        raise TransactionError('Invalid v2 user file destination')
    if folder=='AHK/Features' and include:
        raise TransactionError('Feature includes are owned by dedicated writers')
    if folder=='AHK/Lib' and include:
        raise TransactionError('Empty v2 Lib cannot be included before functions are defined')
    if not isinstance(filename,str):
        raise TransactionError('Invalid AHK filename')
    if not filename.lower().endswith('.ahk'):filename+='.ahk'
    if not NAME.fullmatch(filename) or (filename.casefold().startswith(('mapv2','snippets')) or filename.casefold()=='hotstrings.ahk'):
        raise TransactionError('Reserved or unsupported AHK filename')
    if not isinstance(main_sha256,str) or not SHA.fullmatch(main_sha256):
        raise TransactionError('Original Main checksum required')
    relative=folder+'/'+filename
    root=_v2_root(pid)
    main=_path(root,MAIN).read_bytes()
    if sha256(main)!=main_sha256.casefold():
        raise TransactionError('Main changed; refresh the Map')
    _,_,_,managed,external=_main_state(main)
    target=_path(root,relative)
    if not target.parent.is_dir() or any(path.name.casefold()==filename.casefold()
                                         for path in target.parent.iterdir()):
        raise TransactionError('AHKMAP_FILE_EXISTS_OR_DESTINATION_UNAVAILABLE')
    source=(f'; AutoHotkey Map: user AHK v2 source ({folder.split("/")[1]}).\n'
            '#Requires AutoHotkey v2.0\n').encode('utf-8')
    changes={relative:source}; expected={relative:None}
    if include:
        if relative.casefold() in {s.casefold() for s in managed}|external:
            raise TransactionError('Source already included in Main')
        changes[MAIN]=_main_edit(main,managed|{relative})
        expected[MAIN]=main_sha256.lower()
    index=analyze_v2_project(pid)
    if index['truncated'] or index['diagnostics_truncated'] or index['project']['not_indexed']:
        raise TransactionError('Unindexed source prevents safe new file creation')
    deps={rel:sha256(_path(root,rel).read_bytes()) for rel in index['sources'] if rel not in changes}
    if MAIN not in changes:deps[MAIN]=sha256(main)
    if len(deps)>MAX_CHANGES:raise TransactionError('Too many source dependencies')
    def validate(stage):
        validate_v2_staged_main(stage)
        if not include:
            _validate_detached_e3(stage,relative,False) if folder in ('AHK/Hotkeys','AHK/Apps') else None
    return commit_validated(pid,changes,expected,validate,dependencies=deps)
