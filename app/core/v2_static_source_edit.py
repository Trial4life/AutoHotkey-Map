"""Bounded edit/delete of explicitly selected, static AHK v2 source hotkeys.

This is NOT adoption into an AHKMAP-owned region. It edits only one precisely
identified user source block, checks full-file and block SHA, then validates a
staged copy of Main. Advanced/dynamic/manual constructs remain read-only.
The public API is invoked only behind the authenticated shell project lock.
"""
from __future__ import annotations
import re
from pathlib import Path
from core.project_transactions import TransactionError, _path, _root_for_id, sha256, commit_validated
from core.v2_source_analysis import analyze_v2_project
from core.v2_static_writer import allowed_trigger
from core.v2_output_identity import HOTKEY_LITERAL_EXPR
from core.v2_interpreter import validate_v2_staged_main

SHA = re.compile(r'[0-9a-f]{64}\Z')
SOURCE = re.compile(r'AHK/(?:Hotkeys|Apps)/[A-Za-z0-9][A-Za-z0-9_. -]{0,100}\.ahk\Z',re.I)
DECLARATION = re.compile(r'^([~*$<>^!+#]*(?:[A-Za-z0-9_]+|'+HOTKEY_LITERAL_EXPR+r'))::(?P<tail>.*)$', re.I)
CONTEXT = re.compile(r'^WinActive\("ahk_exe [A-Za-z0-9_.-]+\.exe"\)$',re.I)
MAX_LINES = 48
MAX_BYTES = 4096


def _target(pid: str, source: str):
    if not isinstance(source,str) or not SOURCE.fullmatch(source) or source.casefold().endswith('/mapv2static.ahk'):
        raise TransactionError('Only supported Hotkeys/Apps AHK v2 user sources can be edited')
    root = _root_for_id(pid)
    path = _path(root,source)
    if not path.is_file():raise TransactionError('AHK source no longer exists')
    return root,path


def _text(blob: bytes):
    if len(blob)>2*1024*1024 or b'\x00' in blob:
        raise TransactionError('Unsupported AHK v2 source size or encoding')
    try:text=blob.decode('utf-8-sig')
    except UnicodeError as exc:raise TransactionError('Source must be UTF-8') from exc
    if '\r' in text.replace('\r\n',''):
        raise TransactionError('Mixed line endings are unsupported')
    return text


def _candidate(blob: bytes, line: int, expected_trigger: str):
    """Return (line count, exact normalized code). No guessed parser boundaries."""
    text=_text(blob)
    lines=text.replace('\r\n','\n').split('\n')
    if not isinstance(line,int) or type(line) is not int or not 1<=line<=len(lines):return None
    first=lines[line-1]
    # Nothing before the trigger, including indentation, may be inferred.
    m=DECLARATION.fullmatch(first)
    if (not m or m.group(1)!=expected_trigger or not (allowed_trigger(expected_trigger) or
         re.fullmatch(r'[A-Za-z0-9]',expected_trigger))):return None
    tail=m.group('tail')
    if tail and tail!='{':
        if (not tail.strip() or tail.lstrip().startswith((';','#')) or len(first.encode('utf-8'))>MAX_BYTES
            or any(x in tail for x in ('\x00','; @AHKMAP-'))):return None
        return 1,first
    if tail!='{':return None
    block=[first]
    for candidate in lines[line:line+MAX_LINES+1]:
        block.append(candidate)
        if candidate=='}':
            code='\n'.join(block)
            if len(block)>MAX_LINES or len(code.encode('utf-8'))>MAX_BYTES:return None
            body=block[1:-1]
            if (not body or not any(x.strip() and not x.lstrip().startswith(';') for x in body)
                or any(x.lstrip().startswith(('#','; @AHKMAP-')) for x in body)
                or any(x.lstrip().startswith(('}', '{')) for x in body)):
                return None
            return len(block),code
        # Nested braces and multi-line continuation blocks are not provably
        # bounded by this small lexical grammar. Leave them to external editor.
        if candidate.strip() in ('{','}') or candidate.lstrip().startswith(('#HotIf','#Include','/*','*/')):
            return None
    return None


def _index(pid):
    index=analyze_v2_project(pid)
    if (index.get('project',{}).get('not_indexed') or index.get('truncated') or
        index.get('diagnostics_truncated') or index.get('diagnostics')):
        raise TransactionError('V2 source index is incomplete; refresh and inspect manually')
    return index


def preview_static_entries(pid: str, index: dict | None=None) -> dict:
    """Only explicitly clickable static blocks, keyed by indexed file+line."""
    index=index if index is not None else _index(pid)
    if (index.get('project',{}).get('not_indexed') or index.get('truncated') or
        index.get('diagnostics_truncated') or index.get('diagnostics')):return {}
    result={};files={}
    for item in index['bindings']:
        source=item['file'];line=item['line']
        if (item['kind']!='hotkey' or (item['context'] and not CONTEXT.fullmatch(item['context'])) or not SOURCE.fullmatch(source)
            or source.casefold().endswith('/mapv2static.ahk')):continue
        try:
            if source not in files:
                _root,path=_target(pid,source)
                content=path.read_bytes()
                # Never expose a marker-backed file through the raw source editor:
                # existing source owners and E3 canonical tails are separate.
                if b'@AHKMAP-' in content or b'AUTOHOTKEY MAP V2 FILE HOTKEYS' in content:
                    files[source]=None
                else:files[source]=(content,sha256(content))
            pair=files[source]
            if pair is None:continue
            block=_candidate(pair[0],line,item['trigger'])
            if block is not None:
                length,code=block
                result[f'{source}:{line}']={'file':source,'line':line,'end_line':line+length-1,
                  'code':code,'block_sha256':sha256(code.encode('utf-8')),
                  'source_sha256':pair[1],'trigger':item['trigger']}
        except (OSError,TransactionError,ValueError):
            continue
    return result


def write_static_hotkey(pid: str, *, op: str, source: str, line: int,
                        block_sha256: str, source_sha256: str,
                        main_sha256: str, code: str | None):
    if op not in ('edit','delete') or any(not isinstance(v,str) or not SHA.fullmatch(v)
              for v in (block_sha256,source_sha256,main_sha256)):
        raise TransactionError('Invalid AHK v2 source editor request')
    if op=='delete' and code is not None:
        raise TransactionError('Deletion cannot include replacement code')
    root,path=_target(pid,source)
    main=_path(root,'AHK/Main.ahk').read_bytes()
    if sha256(main)!=main_sha256:raise TransactionError('Main changed since the Map was opened')
    old=path.read_bytes()
    if sha256(old)!=source_sha256:raise TransactionError('AHK source changed since the Map was opened')
    index=_index(pid)
    candidates=[i for i in index['bindings'] if i['file']==source and i['line']==line and i['kind']=='hotkey'
                and (not i['context'] or CONTEXT.fullmatch(i['context']))]
    if len(candidates)!=1 or source not in index['sources']:
        raise TransactionError('The hotkey is no longer uniquely indexed')
    preview=preview_static_entries(pid,index).get(f'{source}:{line}')
    if not preview or preview['source_sha256']!=source_sha256 or preview['block_sha256']!=block_sha256:
        raise TransactionError('The selected v2 hotkey block is not safely editable')
    original_trigger=candidates[0]['trigger']
    if op=='edit':
        if not isinstance(code,str) or not code or len(code.encode('utf-8'))>MAX_BYTES or '\r' in code:
            raise TransactionError('Invalid replacement v2 code')
        # Exactly one declaration, same trigger and bounded structure. No
        # trigger rename: it would require a separate global collision contract.
        replacement=_candidate(code.encode('utf-8'),1,original_trigger)
        if not replacement or replacement[1]!=code or replacement[0]!=len(code.split('\n')):
            raise TransactionError('Use a single static v2 hotkey with unchanged trigger')
    else:code=''
    raw=_text(old)
    normalized=raw.replace('\r\n','\n')
    rows=normalized.split('\n')
    start=line-1;end=preview['end_line']
    if '\n'.join(rows[start:end])!=preview['code']:
        raise TransactionError('Source block changed during editing')
    new_rows=rows[:start]+([code] if op=='edit' else [])+rows[end:]
    updated='\n'.join(new_rows)
    eol='\r\n' if '\r\n' in raw else '\n'
    updated_bytes=(b'\xef\xbb\xbf' if old.startswith(b'\xef\xbb\xbf') else b'')+updated.replace('\n',eol).encode('utf-8')
    if updated_bytes==old:raise TransactionError('No source changes to save')
    # Do not validate the user file independently: only the original Main graph
    # and family, including all original dependencies, is authoritative.
    result=commit_validated(pid,{source:updated_bytes},{source:source_sha256},
                 validate_v2_staged_main,dependencies={'AHK/Main.ahk':main_sha256})
    return result
