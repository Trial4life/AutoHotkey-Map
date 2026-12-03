"""Step 05.C17: conservative canonical v2 hotkey source blocks.

Writer-owned text hotkeys from C11-C16 remain byte-identical. New multi-line
AHK v2 actions are explicitly marked, bounded and syntax-checked with a
verified v2 interpreter on a staged Main tree. This module NEVER executes Main.
Manual and ambiguous AHK sources are NEVER adopted for editing.
"""
from __future__ import annotations
import re
from pathlib import Path
from project_store import _id, _read_registry, _project, _folder
from core.project_transactions import TransactionError, commit_validated, sha256, _path, MAX_CHANGES
from core.v2_source_analysis import analyze_v2_project
from core import v2_static_writer as static_writer
from core.v2_static_writer import HEADER, SCRIPT, MAIN, INCLUDE, TRIGGER, TRIGGER_EXPR, allowed_trigger

CODE_TAG = '; @AHKMAP-KIND: code\n'
MAX_CODE_LINES = 48
MAX_CODE_BYTES = 4096
MAX_BLOCKS = 60
TEXT_BLOCK = re.compile(
    rf'(?P<trigger>{TRIGGER_EXPR})::\{{\n'
    r'    SendText\("(?P<text>[^"`\\\r\n]+)"\)\n\}\n', re.IGNORECASE)
CODE_START = re.compile(rf'(?P<trigger>{TRIGGER_EXPR})::\{{\n', re.IGNORECASE)
REQUIRES = re.compile(r'(?m)^#Requires\s+AutoHotkey\s+v2(?:\.\d+)?\s*$')
INCLUDES = re.compile(r'(?i)^\s*#Include(?:Again)?\b.*MapV2Static\.ahk\s*$')
SHA = re.compile(r'[a-f0-9]{64}\Z')


def clean_text(value):
    if (not isinstance(value, str) or not 1 <= len(value) <= 120 or
        any(not (' ' <= c <= '~') or c in ('`','"','\\') for c in value)):
        raise TransactionError('Only canonical v2 SendText literals (1–120 safe ASCII characters) are accepted')
    return value


def clean_code(value):
    """Normalize editor-only surrounding whitespace, never semantic body lines.

    An AHK v2 block can contain blank separators and comments. Blank lines
    around the first/last instruction (including whitespace-only lines) do not
    make a block invalid. Interior lines, string contents, indentation relative
    to other statements and comments are preserved: blindly removing interior
    blanks could alter AHK continuation sections and string literals.

    The staged v2 interpreter, *not* the editor's indentation policy, judges
    syntax. The return value is the normalized body to commit.
    """
    if not isinstance(value, str):
        raise TransactionError('AHK v2 hotkey code must be text')
    # Normalize Windows clipboard newlines; leave stray CR/control characters
    # invalid instead of silently converting potentially different source.
    value=value.replace('\r\n','\n')
    if '\r' in value or '\x00' in value or any(
            ord(ch)<32 and ch not in ('\n','\t') for ch in value):
        raise TransactionError('AHK v2 hotkey code contains unsupported control characters')
    lines=value.split('\n')
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    value='\n'.join(lines)
    if len(lines)>MAX_CODE_LINES or len(value.encode('utf-8'))>MAX_CODE_BYTES:
        raise TransactionError('AHK v2 hotkey body must have at most 48 lines and 4 KiB')
    if any(line.lstrip().startswith(('#','; @AHKMAP-')) for line in lines):
        raise TransactionError('Directives and managed delimiters are not supported inside managed v2 hotkeys')
    if not any(line.strip() and not line.lstrip().startswith(';') for line in lines):
        raise TransactionError('Empty/comment-only v2 hotkey body is not writable')
    return value


def make_block(record):
    trigger = record['trigger']
    if not allowed_trigger(trigger):
        raise TransactionError('Unsupported static v2 hotkey trigger')
    kind = record['kind']
    if kind=='text':
        text=clean_text(record['text'])
        return f'{trigger}::{{\n    SendText("{text}")\n}}\n'
    if kind=='code':
        body=clean_code(record['code'])
        return CODE_TAG + f'{trigger}::{{\n' + ''.join('    '+line+'\n' for line in body.split('\n')) + '}\n'
    raise TransactionError('Unknown v2 hotkey kind')


def parse_managed(blob: bytes | None):
    if blob is None:
        return []
    try: source=blob.decode('utf-8')
    except UnicodeError as exc: raise TransactionError('Managed v2 source must be UTF-8') from exc
    if not source.startswith(HEADER):
        raise TransactionError('Managed v2 source header differs from the writer')
    tail=source[len(HEADER):]
    result=[]
    pos=0
    while pos<len(tail):
        if len(result)>=MAX_BLOCKS:
            raise TransactionError('Too many managed v2 hotkeys')
        begin=pos
        if tail.startswith(CODE_TAG,pos):
            pos+=len(CODE_TAG)
            match=CODE_START.match(tail,pos)
            if not match:
                raise TransactionError('Invalid managed v2 hotkey code header')
            trigger=match.group('trigger');pos=match.end()
            lines=[]
            while True:
                end=tail.find('\n',pos)
                if end<0:
                    raise TransactionError('Managed v2 code has no canonical closing brace')
                line=tail[pos:end+1];pos=end+1
                if line=='}\n':break
                if not line.startswith('    '):
                    raise TransactionError('Noncanonical v2 managed code indentation')
                lines.append(line[4:-1])
                if len(lines)>MAX_CODE_LINES:
                    raise TransactionError('Managed v2 hotkey code exceeds line limit')
            record={'trigger':trigger,'kind':'code','code':clean_code('\n'.join(lines))}
        else:
            match=TEXT_BLOCK.match(tail,pos)
            if not match:
                raise TransactionError('Unrecognized/manual edits inside managed v2 hotkey source')
            pos=match.end()
            record={'trigger':match.group('trigger'),'kind':'text','text':clean_text(match.group('text'))}
        if make_block(record)!=tail[begin:pos]:
            raise TransactionError('Noncanonical managed v2 hotkey block')
        result.append(record)
    triggers=[r['trigger'].casefold() for r in result]
    if len(triggers)!=len(set(triggers)):
        raise TransactionError('Duplicate managed v2 triggers')
    return result


def _sources(pid):
    pid=_id(pid)
    entry=next((p for p in _read_registry()['projects'] if p['id']==pid),None)
    if entry is None or _project(entry)['state']!='ready' or _project(entry)['family']!='v2':
        raise TransactionError('The managed v2 writer requires a ready v2 project')
    root=_folder(entry)
    main=_path(root,MAIN).read_bytes()
    try: main_text=main.decode('utf-8-sig')
    except UnicodeError as exc: raise TransactionError('AHK v2 Main must be UTF-8') from exc
    if not REQUIRES.search(main_text) or re.search(r'(?im)^\s*#IncludeAgain\b',main_text):
        raise TransactionError('Unsupported or missing AHK v2 Main requirement')
    includes=[line.strip() for line in main_text.splitlines() if INCLUDES.search(line)]
    if includes not in ([],[INCLUDE]):
        raise TransactionError('Ambiguous managed v2 hotkey include')
    path=_path(root,SCRIPT)
    blob=path.read_bytes() if path.is_file() else None
    if blob is None and includes:
        raise TransactionError('Managed include exists without managed file')
    if blob is not None and includes!=[INCLUDE]:
        raise TransactionError('Managed file is not canonically included')
    records=parse_managed(blob)
    return root,main,main_text,blob,records


def preview_hotkeys(pid):
    root,main,_main_text,blob,records=_sources(pid)
    index=analyze_v2_project(pid)
    if index['project']['not_indexed'] or index['truncated'] or index['diagnostics_truncated']:
        raise TransactionError('Unindexed v2 source requires manual review')
    if blob is not None and SCRIPT not in index['sources']:
        raise TransactionError('Managed source is not linked in v2 static index')
    if any(e['file']==SCRIPT and e['kind']=='hotkey' and e['context'] for e in index['bindings']):
        raise TransactionError('Contextual managed v2 include requires manual review')
    return {'family':'v2','source':SCRIPT,'main_sha256':sha256(main),
            'source_sha256':sha256(blob) if blob is not None else None,
            'entries':[({'trigger':r['trigger'],'text':r['text']} if r['kind']=='text' else
                        {'trigger':r['trigger'],'kind':'code','code':r['code']}) for r in records],
            'writable':True}


def write_hotkey(pid, *, op, main_sha256, source_sha256, trigger=None,
                 old_trigger=None, kind='text', text=None, code=None):
    if op not in ('add','edit','delete'):
        raise TransactionError('Unknown managed v2 hotkey operation')
    if not isinstance(main_sha256,str) or not SHA.fullmatch(main_sha256):
        raise TransactionError('Original Main checksum mandatory')
    if source_sha256 is not None and (not isinstance(source_sha256,str) or not SHA.fullmatch(source_sha256)):
        raise TransactionError('Invalid source checksum')
    if op=='delete':
        if any(x is not None for x in (trigger,text,code)):
            raise TransactionError('Delete does not accept a replacement body')
    else:
        if not isinstance(trigger,str) or not allowed_trigger(trigger):
            raise TransactionError('Unsupported static v2 hotkey trigger')
        if kind=='text':
            clean_text(text)
            if code is not None:raise TransactionError('Text and code are mutually exclusive')
        elif kind=='code':
            clean_code(code)
            if text is not None:raise TransactionError('Text and code are mutually exclusive')
        else:raise TransactionError('Unknown managed hotkey kind')
    if op=='add' and old_trigger is not None:
        raise TransactionError('Add does not accept old trigger')
    if op!='add' and (not isinstance(old_trigger,str) or not TRIGGER.fullmatch(old_trigger)):
        raise TransactionError('Writer-owned old trigger required')
    root,main,main_text,blob,records=_sources(pid)
    if sha256(main)!=main_sha256 or (sha256(blob) if blob is not None else None)!=source_sha256:
        raise TransactionError('V2 hotkey source changed since preview')
    index=analyze_v2_project(pid)
    if index['project']['not_indexed'] or index['truncated'] or index['diagnostics_truncated']:
        raise TransactionError('Unindexed v2 source requires manual review')
    if blob is not None and SCRIPT not in index['sources']:
        raise TransactionError('Managed source is not linked in v2 static index')
    if any(e['file']==SCRIPT and e['kind']=='hotkey' and e['context'] for e in index['bindings']):
        raise TransactionError('Contextual managed v2 include requires manual review')
    old_positions=[i for i,r in enumerate(records) if r['trigger'].casefold()==(old_trigger or '').casefold()]
    if op!='add' and len(old_positions)!=1:
        raise TransactionError('Only unambiguously writer-owned v2 hotkeys are editable')
    if op=='add' and any(r['trigger'].casefold()==trigger.casefold() for r in records):
        raise TransactionError('Duplicate managed trigger')
    if op in ('add','edit') and any(
        e['kind']=='hotkey' and e['trigger'].casefold()==trigger.casefold() and not e['context'] and
        (op=='add' or trigger.casefold()!=old_trigger.casefold()) for e in index['bindings']):
        raise TransactionError('Duplicate linked v2 hotkey trigger')
    # C34: check canonical managed outputs first, keeping the established
    # output-specific diagnostic. Their $-prefixed static labels are also
    # indexed as hotkeys; the general manual/global overlap check follows.
    collision_pins={}
    if op in ('add','edit') and (op=='add' or trigger.casefold()!=old_trigger.casefold()):
        from core.output_hotkey_collision import v2_output_for_hotkey, v2_collision_pins
        # Pin hardware identity used in any source/scan-code equivalence check.
        collision_pins=v2_collision_pins(root)
        if v2_output_for_hotkey(pid,trigger):
            raise TransactionError('This v2 combination already has a managed custom output; remove it first')
    # C32: a generic Ctrl/Shift/Alt/Win modifier overlaps either physical
    # side. Reject NEW ambiguous managed global triggers before staging;
    # preserve existing records and permit normal edits/deletions.
    if op in ('add','edit') and (op=='add' or trigger.casefold()!=old_trigger.casefold()):
        from core.v2_hotkey_overlap import static_global_overlap
        from core.v2_output_identity import active_hotkey_aliases
        aliases=active_hotkey_aliases(root)
        for entry in index['bindings']:
            if entry['kind']!='hotkey' or entry['context']:
                continue
            observed=entry['trigger']
            if op=='edit' and entry['file']==SCRIPT and observed.casefold()==old_trigger.casefold():
                continue
            if static_global_overlap(trigger, observed, aliases):
                raise TransactionError('A global v2 hotkey already overlaps this generic or directional modifier combination')
    next_records=list(records)
    if op=='delete':
        next_records.pop(old_positions[0])
    else:
        record={'trigger':trigger,'kind':kind,'text':text} if kind=='text' else {'trigger':trigger,'kind':'code','code':clean_code(code)}
        if op=='add':next_records.append(record)
        else:next_records[old_positions[0]]=record
    updated=(HEADER+''.join(make_block(r) for r in next_records)).encode('utf-8')
    new_main=main
    if blob is None:
        # First managed hotkey creates the canonical include (never autostarts AHK).
        # A v2 #HotIf reset before the include prevents a previously active
        # conditional context in Main from capturing supposedly global hotkeys.
        new_main=(main_text.rstrip('\r\n')+'\n#HotIf\n'+INCLUDE+'\n').encode('utf-8')
    if updated==blob and new_main==main:
        raise TransactionError('No v2 hotkey change to save')
    changes={SCRIPT:updated};expected={SCRIPT:source_sha256}
    if new_main!=main:
        changes[MAIN]=new_main;expected[MAIN]=main_sha256
    dependencies={}
    for rel in index['sources']:
        if rel not in changes:dependencies[rel]=sha256(_path(root,rel).read_bytes())
    if MAIN not in changes:dependencies[MAIN]=main_sha256
    dependencies.update(collision_pins)
    if len(dependencies)>MAX_CHANGES:
        raise TransactionError('Too many linked source dependencies')
    return commit_validated(pid,changes,expected,static_writer.validate_v2_staged_main,dependencies=dependencies)
