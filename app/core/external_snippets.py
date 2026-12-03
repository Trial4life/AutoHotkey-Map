"""Bounded in-place editing of directly linked, dedicated user hotstring files.

New dedicated files use Features/CustomHotstrings (legacy projects retain CustomSnippets); creation uses the existing checked transaction.
Unrecognized grammar is read-only. The canonical v1/v2 snippet writers remain independent.
"""
from __future__ import annotations
import re
from pathlib import Path
from core.project_transactions import TransactionError, _path, _root_for_id, sha256, commit_validated
from project_store import _id, _read_registry, _project

MAIN = 'AHK/Main.ahk'
CREATED_MARKER = '; AutoHotkey Map - dedicated hotstrings'
LEGACY_CREATED_MARKER = '; AutoHotkey Map - dedicated snippets'
CREATED_MARKERS = ([CREATED_MARKER], [LEGACY_CREATED_MARKER])
from core.project_transactions import hotstring_base, hotstring_custom_dir, HOTSTRING_BASES, HOTSTRING_CUSTOM_DIRS, HOTSTRING_BASE, HOTSTRING_CUSTOM_DIR
CUSTOM_DIR = HOTSTRING_CUSTOM_DIR
BASE = HOTSTRING_BASE
SOURCE = re.compile(r'AHK/(?:Hotkeys|Apps|Features(?:/Custom(?:Snippets|Hotstrings))?)/[A-Za-z0-9][A-Za-z0-9_. -]{0,100}\.ahk', re.I)
HEADER = re.compile(r'^([ \t]*)(:[A-Za-z0-9?*\-]*:)([^:\r\n]{1,120})::(.*)$')
DIRECT = re.compile(r'^#Include\s*,?\s*%A_ScriptDir%[\\/]([^%<>;]+\.ahk)$', re.I)

def _fail():
    raise TransactionError('This snippet source requires manual editing')

def _source_allowed(name):
    return (isinstance(name, str) and SOURCE.fullmatch(name) and name.startswith('AHK/')
            and (name.count('/')==2 and name.split('/')[1] in ('Hotkeys','Apps','Features')
                 or name.startswith(HOTSTRING_CUSTOM_DIRS) and name.count('/')==3)
            and Path(name).name.casefold() not in ('snippets.ahk','hotstrings.ahk','keymapsdata.ahk','devices.ahk','customoutputs.ahk')
            and not Path(name).name.casefold().startswith(('mapv2','mapnative','mapphysical')))

def _decode(raw):
    if len(raw)>2*1024*1024: _fail()
    text=raw.decode('utf-8-sig')
    if '\x00' in text or any(c in text for c in ('\x85','\u2028','\u2029','\v','\f')): _fail()
    bare=text.replace('\r\n','')
    if '\r' in bare or ('\r\n' in text and '\n' in bare): _fail()
    return text, '\r\n' if '\r\n' in text else '\n', raw.startswith(b'\xef\xbb\xbf')

def _linked(main, source):
    # Only an unambiguous direct literal include, not a path guessed from the UI.
    text,_,_=_decode(main)
    count=0; comment=False; continuation=False
    for line in text.splitlines():
        s=line.strip()
        if comment:
            if s.startswith('*/'): comment=False
            continue
        if continuation:
            if s.startswith(')'): continuation=False
            continue
        if s.startswith('/*'):
            comment='*/' not in s[2:]; continue
        if s.startswith('('): continuation=True; continue
        if not s or s.startswith(';'): continue
        if re.match(r'^#IncludeAgain\b',s,re.I): _fail()
        m=DIRECT.fullmatch(s)
        if m and ('AHK/'+m[1].replace('\\','/')).casefold()==source.casefold(): count+=1
    return count==1 and not comment and not continuation

def _statement(s, family):
    # Deliberately bounded straight-line action bodies; no control-flow,
    # detached labels, directives, function declarations or ambiguous joins.
    if not s or s.startswith(';'): return True
    if s.startswith(('#',':','/*','*/','(',')','{','}',',','&','|')) or '::' in s: return False
    if re.match(r'(?i)^(?:if\w*|else|loop|while|for|try|catch|finally|switch|case|default|until|goto|gosub|return|exit|exitapp|break|continue|throw)\b',s): return False
    if family=='v1' and re.fullmatch(r'[A-Za-z_][\w]*\s*,.*',s): return True
    if family=='v1' and re.fullmatch(r'(?i)(?:Send|SendInput|SendEvent|SendPlay|MsgBox|FormatTime|Run|RunWait|Sleep|ToolTip|SetTitleMatchMode|ClipWait|WinActivate|WinWait|WinClose)\s+.+',s): return True
    if family=='v1' and re.fullmatch(r'[A-Za-z_][\w]*\s*=(?!=).*',s): return True
    # A complete simple assignment or call, no expression continuation.
    if not re.match(r'^[A-Za-z_][\w.]*\s*(?::=|\()',s): return False
    depth=0; quoted=False; escaped=False
    for c in s:
        if escaped: escaped=False; continue
        if c=='`': escaped=True; continue
        if c=='"': quoted=not quoted; continue
        if quoted: continue
        if c in '{[}]': return False
        if c=='(': depth+=1
        elif c==')':
            depth-=1
            if depth<0:return False
    return not depth and not quoted and not escaped and not s.rstrip().endswith((':=' ,'=',',','+','-','*','/','.','&&','||'))

def section_title_at(lines,i):
    if not 0<i<len(lines)-1: return None
    if not all(re.fullmatch(r'\s*;\s*=+\s*',lines[j]) for j in (i-1,i+1)): return None
    match=re.fullmatch(r'\s*;\s*(.*?)\s*',lines[i])
    title=match.group(1).strip() if match else ''
    return title if title and set(title)!={'='} else None


def inspect(raw, family, *, sectioned=False):
    """Every noncomment line must belong to a uniquely bounded snippet."""
    text,eol,bom=_decode(raw)
    lines=text.splitlines(keepends=True)
    code=[line.rstrip('\r\n') for line in lines]
    blocks=[]; i=0; section='Senza sezione'
    while i<len(code):
        if sectioned and i+2<len(code) and (title:=section_title_at(code,i+1)):
            if title.casefold()!='snippets': section=title
            i+=3;continue
        s=code[i].strip()
        if not s or s.startswith(';'): i+=1; continue
        m=HEADER.fullmatch(code[i])
        if not m: _fail()
        indent,options,trigger,rhs=m.groups()
        if family=='v2':
            from core.v2_hotstring_writer import _clean_id
            _clean_id(trigger)
        elif not re.fullmatch(r'[^:\s]{1,120}',trigger): _fail()
        # X changes the meaning of the right-hand side; do not treat it as text.
        if 'x' in options.casefold(): _fail()
        start=i; i+=1; kind='text'; content=rhs
        if family=='v1' and not rhs.strip():
            if i<len(code) and code[i].strip()=='(':
                i+=1; begin=i
                while i<len(code) and code[i].strip()!=')':
                    if code[i].lstrip().startswith(')'): _fail()
                    i+=1
                if i==len(code): _fail()
                content='\n'.join(code[begin:i]); i+=1
            else:
                kind='script'; begin=i
                while i<len(code) and code[i].strip().casefold()!='return':
                    if not _statement(code[i].strip(),family): _fail()
                    # Legacy assignment continuation (literal text, not AHK).
                    if re.fullmatch(r'[A-Za-z_]\w*\s*=',code[i].strip()) and i+1<len(code) and code[i+1].strip()=='(':
                        i+=2
                        while i<len(code) and code[i].strip()!=')':
                            if code[i].lstrip().startswith(')'): _fail()
                            i+=1
                        if i==len(code): _fail()
                    i+=1
                if i==len(code): _fail()
                content='\n'.join(code[begin:i]).strip('\n'); i+=1
        elif family=='v2' and (rhs.strip()=='{' or (not rhs.strip() and i<len(code) and code[i].strip()=='{')):
            if not rhs.strip(): i+=1
            kind='script'; begin=i
            # For sectioned Base, also read the canonical indented action
            # emitted by the existing v2 writer, including nested braces.
            # Dedicated files keep their previous straight-line proof.
            end=begin
            padding=indent+'    '
            if sectioned:
                while end<len(code) and code[end].startswith(padding): end+=1
            if sectioned and end>begin and end<len(code) and code[end]==indent+'}':
                from core.v2_hotstring_writer import _clean_script
                content=_clean_script('\n'.join(line[len(padding):] for line in code[begin:end]));i=end+1
            else:
                while i<len(code) and code[i].strip()!='}':
                    if not _statement(code[i].strip(),family): _fail()
                    i+=1
                if i==len(code): _fail()
                body=code[begin:i]; content='\n'.join(body).strip('\n'); i+=1
        elif family=='v2':
            # Same literal vocabulary as the existing v2 editor. No multiline
            # text, command/expression shorthand or truncated preview content.
            from core.v2_hotstring_writer import REPLACEMENT
            if not REPLACEMENT.fullmatch(rhs): _fail()
        if not content.strip() or len(content)>10000: _fail()
        blocks.append(dict(trigger=trigger,options=options,kind=kind,content=content,
                           start=start,end=i,indent=indent))
        if sectioned: blocks[-1]['section']=section
    names=[b['trigger'].casefold() for b in blocks]
    if len(names)!=len(set(names)): _fail()
    return lines,blocks,eol,bom

def preview_sources(root, main, names, family):
    """Read-only proof for the actual source bytes represented by the Map."""
    result={}
    # New dedicated files remain valid destinations after their final snippet
    # is deleted. Only the exact creation marker identifies empty files; never
    # assume every empty or comment-only AHK file is a snippet destination.
    candidates=set(names)
    try:
        text,_,_=_decode(main)
        for line in text.splitlines():
            match=DIRECT.fullmatch(line.strip())
            if match:
                name='AHK/'+match[1].replace('\\','/')
                if _source_allowed(name):
                    path=_path(root,name)
                    with path.open('rb') as handle: prefix=handle.read(256)
                    if prefix.decode('utf-8-sig',errors='replace').splitlines()[:1] in CREATED_MARKERS:candidates.add(name)
    except (TransactionError,OSError,UnicodeError,ValueError):pass
    for name in sorted(candidates):
        if not _source_allowed(name):continue
        try:
            if not _linked(main,name):continue
            path=_path(root,name); raw=path.read_bytes()
            _,blocks,_,_=inspect(raw,family)
            if blocks or _decode(raw)[0].splitlines()[:1] in CREATED_MARKERS:
                result[name]={'sha256':sha256(raw),'main_sha256':sha256(main),'blocks':blocks}
        except (TransactionError,OSError,UnicodeError,ValueError):continue
    return result

def _candidate(block, trigger, kind, content, family, eol, terminated):
    if family=='v2':
        from core.v2_hotstring_writer import _clean_id
        _clean_id(trigger)
    if (not isinstance(trigger,str) or (family=='v1' and not re.fullmatch(r'[^:\s]{1,120}',trigger))
            or any(ord(c)<32 for c in trigger) or kind not in ('text','script')
            or not isinstance(content,str) or not content.strip() or len(content)>10000
            or '\x00' in content): _fail()
    content=content.replace('\r\n','\n').replace('\r','\n')
    header=block['indent']+block['options']+trigger+'::'
    if kind=='text':
        if '\n' in content:
            if family!='v1':_fail()
            payload=[header,'(',*content.split('\n'),')']
        else:payload=[header+content]
    else:
        body=content.strip('\n').split('\n')
        if family=='v1': payload=[header,*body,block['indent']+'return']
        else:payload=[header+'{',*body,block['indent']+'}']
    return eol.join(payload)+(eol if terminated else '')

def _active_lines(text):
    """Literal lines outside comments/continuation sections; fail on open regions."""
    comment=continuation=False
    for i,line in enumerate(text.splitlines()):
        code=line.strip()
        if comment:
            if code.startswith('*/'):comment=False
            continue
        if continuation:
            if code.startswith(')'):continuation=False
            continue
        if code.startswith('/*'):
            comment='*/' not in code[2:];continue
        if code.startswith('('):continuation=True;continue
        if code and not code.startswith(';'):yield i,code
    if comment or continuation:_fail()


def _plan_custom_include(root, main, source, family, *, staged=None):
    """Insert beside Base, without moving existing includes or adopting them.

    This is not a general Features include editor. The existing Base file and
    sibling snippet grammar must be proven, and incoming scope must be neutral.
    All source bytes read in the proof are pinned until commit.
    """
    text,eol,bom=_decode(main);lines=text.splitlines(keepends=True)
    active=list(_active_lines(text))
    base_path=hotstring_base(root)
    base_direct='#Include %A_ScriptDir%\\'+base_path[4:].replace('/','\\')
    anchor=[i for i,c in active if c==base_direct]
    if len(anchor)!=1 or not _linked(main,base_path):_fail()
    if any(re.match(r'(?i)^#IncludeAgain\b',c) for _,c in active):_fail()
    if any(source.casefold() in ('AHK/'+m[1].replace('\\','/')).casefold() for _,c in active if (m:=DIRECT.fullmatch(c))):_fail()
    if family=='v1' and sum(c.casefold()=='keymaps_init()' for i,c in active if i<anchor[0])!=1:_fail()
    pins={};seen=set();scoped=False
    staged={} if staged is None else staged
    def read(rel):
        if rel in staged:
            return staged[rel]
        raw=_path(root,rel).read_bytes();pins[rel]=sha256(raw)
        return raw
    ctx=re.compile(r'(?i)^#(?:If(?:WinActive|WinExist|WinNotActive|WinNotExist)?|HotIf)\b')
    def walk(code):
        nonlocal scoped
        if ctx.match(code):
            scoped=not bool(ctx.fullmatch(code));return
        if not re.match(r'(?i)^#Include(?:Again)?\b',code):return
        m=DIRECT.fullmatch(code)
        if not m:_fail()
        rel='AHK/'+m[1].replace('\\','/')
        if rel.casefold() in seen or len(pins)>=100:_fail()
        seen.add(rel.casefold())
        if rel=='AHK/_runtime/Keymaps.ahk' and family=='v1':
            # Runtime integrity is checked by _root_for_id/project_store;
            # it is deliberately not a legal transaction dependency path.
            from project_store import ENGINE_V1
            runtime=root/rel
            if any(x.is_symlink() or getattr(x,'is_junction',lambda:False)() for x in (runtime.parent,runtime)):_fail()
            raw=runtime.read_bytes()
            if raw!=ENGINE_V1.read_bytes():_fail()
        else:
            raw=read(rel)
        for _,c in _active_lines(_decode(raw)[0]):walk(c)
    for i,c in active:
        if i>=anchor[0]:break
        walk(c)
    # Base itself must contain only known snippet grammar (v2's canonical
    # managed region may contain its own neutral context resets).
    base=read(base_path)
    if family=='v1':
        _,blocks,_,_=inspect(base,family)
    else:
        from core.v2_hotstring_writer import _parse_region
        prefix,entries,suffix,_=_parse_region(base)
        _,before,_,_=inspect(prefix,family,sectioned=True);_,after,_,_=inspect(suffix,family,sectioned=True)
        blocks=before+entries+after
        for _,c in _active_lines(_decode(base)[0]):
            if ctx.match(c):scoped=not bool(ctx.fullmatch(c))
    if scoped:_fail()
    at=anchor[0]+1
    siblings=[]
    while at<len(lines):
        m=DIRECT.fullmatch(lines[at].strip())
        rel='AHK/'+m[1].replace('\\','/') if m else ''
        if not rel.startswith(HOTSTRING_CUSTOM_DIRS):break
        if not _source_allowed(rel) or not _linked(main,rel):_fail()
        raw=read(rel);_,existing,_,_=inspect(raw,family)
        if not existing and _decode(raw)[0].splitlines()[:1] not in CREATED_MARKERS:_fail()
        siblings.append((at,rel));at+=1
    # An empty v1 Base must not acquire its first hotstring before later
    # auto-execute statements. Only dedicated siblings, known canonical
    # native remaps and comments may follow this insertion boundary.
    if family=='v1' and not blocks:
        for i,c in active:
            if i<at:continue
            if c==r'#Include %A_ScriptDir%\Features\MapNativeRemaps.ahk':
                from core.native_remaps import parse
                rel='AHK/Features/MapNativeRemaps.ahk';raw=read(rel)
                parse(raw,family)
            else:_fail()
    # Preserve the order of preexisting siblings; choose the fewest inversions.
    key=source.casefold()
    def rank(pos):return (sum((i<pos and rel.casefold()>key) or (i>=pos and rel.casefold()<key) for i,rel in siblings),-pos)
    pos=min(range(anchor[0]+1,at+1),key=rank)
    directive='#Include %A_ScriptDir%\\'+source[4:].replace('/','\\')
    if pos and not lines[pos-1].endswith(('\n','\r')):lines[pos-1]+=eol
    lines.insert(pos,directive+eol)
    updated=''.join(lines).encode('utf-8-sig' if bom else 'utf-8')
    if family=='v2':
        from core.v2_include_operations import _main_state
        _main_state(main);_main_state(updated)
    return updated,pins


def uploaded_snippet_path(root, name, raw, family):
    """Fixed destination for Home uploads; keep the original file bytes."""
    from core.v1_include_operations import SIMPLE, IncludeOperationError
    source=hotstring_custom_dir(root)+name
    if not SIMPLE.fullmatch(name) or not _source_allowed(source):
        raise IncludeOperationError('Only simple named .ahk files are supported')
    path=_path(root,source)
    if path.exists() or (path.parent.exists() and any(p.name.casefold()==name.casefold() for p in path.parent.iterdir())):
        raise IncludeOperationError('An AHK file with that name already exists in the destination')
    try:
        _,blocks,_,_=inspect(raw,family)
        if not blocks: _fail()
    except (TransactionError, UnicodeError, ValueError) as exc:
        raise IncludeOperationError('Uploaded snippet file requires manual editing') from exc
    return source


def plan_uploaded_snippets(root, main, sources, family, staged):
    """Plan all uploaded snippet includes against one staged transaction.

    Previous uploads in the batch are visible to the proof but are not
    dependencies on live disk. Existing files are still hash-pinned.
    """
    pins={}
    for source in sorted(sources,key=str.casefold):
        try:
            main, deps=_plan_custom_include(root,main,source,family,staged=staged)
        except (TransactionError, UnicodeError, OSError, ValueError) as exc:
            from core.v1_include_operations import IncludeOperationError
            raise IncludeOperationError('Main has no unique safe include insertion marker') from exc
        for rel,digest in deps.items():
            if rel in pins and pins[rel]!=digest:
                raise TransactionError('Main changed externally; reload the dialog')
            pins[rel]=digest
    return main,pins


def _manual_base_blocks(raw):
    """Prove manual Base spans without ever adopting or rebuilding managed bytes.

    Both outside regions must consist exclusively of recognized snippets and
    comments. Directives, mixed code, malformed markers and ambiguous boundaries
    fail closed. Preserve the entire existing canonical region verbatim.
    """
    from core.v2_hotstring_writer import _parse_region
    text,eol,bom=_decode(raw)
    prefix,entries,suffix,present=_parse_region(raw)
    if present and prefix not in (b'',b'\xef\xbb\xbf') and not prefix.endswith(b'\n'):_fail()
    _,before,_,_=inspect(prefix,'v2')
    _,after,_,_=inspect(suffix,'v2')
    region=raw[len(prefix):len(raw)-len(suffix) if suffix else len(raw)]
    offset=len((prefix+region).decode('utf-8-sig').splitlines()) if present else 0
    blocks=before+[dict(b,start=b['start']+offset,end=b['end']+offset) for b in after]
    names=[b['trigger'].casefold() for b in blocks]+[a.casefold() for a,*_ in entries]
    if len(names)!=len(set(names)):_fail()
    return text.splitlines(keepends=True),blocks,eol,bom,region


def _indexed_manual_blocks(blocks,index,base_path):
    if index['project']['not_indexed'] or index['truncated'] or index['diagnostics_truncated']:_fail()
    result=[]
    for block in blocks:
        matches=[e for e in index['bindings'] if e['kind']=='hotstring' and e['trigger'].casefold()==block['trigger'].casefold()]
        if (len(matches)==1 and matches[0]['file']==base_path and matches[0]['line']==block['start']+1
                and matches[0]['trigger']==block['trigger'] and not matches[0]['context']
                and matches[0]['options']==block['options'][1:-1]):
            result.append(block)
    return result


def _manual_base_pins(root,index):
    pins={}
    for rel in index['sources']:
        raw=_path(root,rel).read_bytes()
        if re.search(r'(?im)^[ \t]*#Hotstring\b',raw.decode('utf-8-sig')):_fail()
        pins[rel]=sha256(raw)
    return pins


def preview_manual_base(root,main,index):
    try:
        base_path=hotstring_base(root)
        if not _linked(main,base_path):return None
        raw=_path(root,base_path).read_bytes()
        _,blocks,_,_,_=_manual_base_blocks(raw)
        blocks=_indexed_manual_blocks(blocks,index,base_path)
        pins=_manual_base_pins(root,index)
        if pins.get(base_path)!=sha256(raw) or pins.get(MAIN)!=sha256(main):return None
        if blocks:return {'sha256':sha256(raw),'main_sha256':sha256(main),'blocks':blocks}
    except (TransactionError,OSError,UnicodeError,ValueError):pass
    return None


from core.project_transactions import hotstring_termination_options

def _change_manual_base(pid,root,main,source_hash,main_hash,op,old_trigger,trigger,kind,content,require_ending=None):
    from core.v2_source_analysis import analyze_v2_project
    from core.v2_hotstring_writer import _clean_id, _project_files
    from core.v2_interpreter import validate_v2_staged_main
    base_path=hotstring_base(root)
    if op not in ('edit','delete') or not isinstance(old_trigger,str) or not old_trigger:_fail()
    raw=_path(root,base_path).read_bytes()
    if sha256(raw)!=source_hash or sha256(main)!=main_hash:
        raise TransactionError('Snippet source or Main changed; reopen the Map')
    if not _linked(main,base_path):_fail()
    state=_project_files(pid)
    if state[2]!=main or state[4]!=raw or state[-1]:_fail()
    lines,blocks,eol,bom,region=_manual_base_blocks(raw)
    index=analyze_v2_project(pid)
    matches=[b for b in _indexed_manual_blocks(blocks,index,base_path) if b['trigger']==old_trigger]
    if len(matches)!=1:_fail()
    b=matches[0]; a,z=b['start'],b['end']
    if op=='edit':
        _clean_id(trigger)
        if any(e['kind']=='hotstring' and e['trigger'].casefold()==trigger.casefold()
               and not(e['file']==base_path and e['line']==a+1) for e in index['bindings']):
            raise TransactionError('Hotstring trigger is already present in linked AHK v2 sources')
        options=hotstring_termination_options(b['options'],require_ending)
        replacement=_candidate(dict(b,options=options),trigger,kind,content,'v2',eol,lines[z-1].endswith(eol))
    else:replacement=''
    candidate=(''.join(lines[:a])+replacement+''.join(lines[z:])).encode('utf-8-sig' if bom else 'utf-8')
    _,after,_,_,new_region=_manual_base_blocks(candidate)
    if region!=new_region:_fail()
    signature=lambda x:(x['trigger'],x['options'],x['kind'],x['content'])
    expected=[signature(x) for x in blocks if x is not b]
    if op=='edit':
        normalized=content.replace('\r\n','\n').replace('\r','\n')
        expected.insert(blocks.index(b),(trigger,options,kind,normalized.strip('\n') if kind=='script' else normalized))
    if [signature(x) for x in after]!=expected:_fail()
    if candidate==raw:raise TransactionError('No hotstring change to save')
    # Pin all indexed dependencies and recheck the index after pinning.
    pins=_manual_base_pins(root,index)
    if pins.pop(base_path,None)!=source_hash or pins.get(MAIN)!=main_hash or analyze_v2_project(pid)!=index:_fail()
    return commit_validated(pid,{base_path:candidate},{base_path:source_hash},validate_v2_staged_main,dependencies=pins)


def change_external(pid, *, source, source_file_hash, main_sha256, op, old_trigger,
                    trigger=None, kind=None, content=None, interpreter=None, require_ending=None):
    if op not in ('add','create','edit','delete') or not (_source_allowed(source) or source in HOTSTRING_BASES): _fail()
    if op in ('edit','delete') and (not isinstance(old_trigger,str) or not old_trigger): _fail()
    pid=_id(pid); root=_root_for_id(pid)
    entry=next(p for p in _read_registry()['projects'] if p['id']==pid)
    family=_project(entry)['family']
    path=_path(root,source); main=_path(root,MAIN).read_bytes()
    base_path=hotstring_base(root)
    if source in HOTSTRING_BASES:
        if source!=base_path:_fail()
        if family!='v2':_fail()
        return _change_manual_base(pid,root,main,source_file_hash,main_sha256,op,old_trigger,trigger,kind,content,require_ending)
    if sha256(main)!=main_sha256:
        raise TransactionError('Snippet source or Main changed; reopen the Map')
    if op=='create':
        from core.v1_include_operations import SIMPLE
        if (source_file_hash is not None or not source.startswith(hotstring_custom_dir(root)) or
                not SIMPLE.fullmatch(path.name) or path.exists() or
                (path.parent.exists() and any(p.name.casefold()==path.name.casefold() for p in path.parent.iterdir()))): _fail()
        _,eol,bom=_decode(main)
        block={'indent':'','options':hotstring_termination_options(':*:' if family=='v1' else '::',require_ending)}
        marker=CREATED_MARKER if base_path==HOTSTRING_BASE else LEGACY_CREATED_MARKER
        raw=(marker+eol+eol+_candidate(block,trigger,kind,content,family,eol,True)).encode('utf-8-sig' if bom else 'utf-8')
        _verify_added(raw, family, trigger, kind, content, block['options'])
        updated,pins=_plan_custom_include(root,main,source,family)
        changes={source:raw,MAIN:updated};expected={source:None,MAIN:main_sha256}
        if family=='v1':
            from core.project_write_adapter import commit_v1_changes
            return commit_v1_changes(pid,changes,expected,interpreter=interpreter,dependencies=pins)
        from core.v2_interpreter import validate_v2_staged_main
        return commit_validated(pid,changes,expected,validate_v2_staged_main,dependencies=pins)
    raw=path.read_bytes()
    if sha256(raw)!=source_file_hash or sha256(main)!=main_sha256:
        raise TransactionError('Snippet source or Main changed; reopen the Map')
    if not _linked(main,source): _fail()
    lines,blocks,eol,bom=inspect(raw,family)
    if op=='add':
        if not blocks and _decode(raw)[0].splitlines()[:1] not in CREATED_MARKERS: _fail()
        if not isinstance(trigger,str) or any(t['trigger'].casefold()==trigger.casefold() for t in blocks):
            raise TransactionError('Snippet trigger already exists')
        block={'indent':'','options':hotstring_termination_options(':*:' if family=='v1' else '::',require_ending)}
        addition=_candidate(block,trigger,kind,content,family,eol,True)
        _verify_added(addition.encode('utf-8'), family, trigger, kind, content, block['options'])
        before=''.join(lines)
        candidate=(before+(eol if before and not before.endswith(eol) else '')+addition).encode('utf-8-sig' if bom else 'utf-8')
        _,after,_,_=inspect(candidate,family)
        if len(after)!=len(blocks)+1 or after[:-1]!=blocks: _fail()
        return _commit(pid,source,candidate,source_file_hash,main_sha256,family,interpreter)
    matches=[b for b in blocks if b['trigger']==old_trigger]
    if len(matches)!=1:_fail()
    b=matches[0]; a,z=b['start'],b['end']
    if op=='edit':
        if not isinstance(trigger,str) or any(t is not b and t['trigger'].casefold()==trigger.casefold() for t in blocks):
            raise TransactionError('Snippet trigger already exists')
        options=hotstring_termination_options(b['options'],require_ending)
        replacement=_candidate(dict(b,options=options),trigger,kind,content,family,eol,lines[z-1].endswith(eol))
    else:replacement=''
    candidate=(''.join(lines[:a])+replacement+''.join(lines[z:])).encode('utf-8-sig' if bom else 'utf-8')
    _,after,_,_=inspect(candidate,family)
    expected=[(x['trigger'],x['options'],x['kind'],x['content']) for x in blocks if x is not b]
    if op=='edit':
        expected.insert(blocks.index(b),(trigger,options,kind,content.replace('\r\n','\n').replace('\r','\n').strip('\n') if kind=='script' else content.replace('\r\n','\n').replace('\r','\n')))
    if [(x['trigger'],x['options'],x['kind'],x['content']) for x in after]!=expected:_fail()
    return _commit(pid,source,candidate,source_file_hash,main_sha256,family,interpreter)

def _verify_added(raw,family,trigger,kind,content,options):
    _,blocks,_,_=inspect(raw,family)
    normalized=content.replace('\r\n','\n').replace('\r','\n')
    if kind=='script': normalized=normalized.strip('\n')
    if len(blocks)!=1 or (blocks[0]['trigger'],blocks[0]['kind'],blocks[0]['content'],blocks[0]['options'])!=(trigger,kind,normalized,options): _fail()

def _commit(pid,source,candidate,source_file_hash,main_sha256,family,interpreter):
    if family=='v1':
        from core.project_write_adapter import commit_v1_changes
        return commit_v1_changes(pid,{source:candidate},{source:source_file_hash},interpreter=interpreter,dependencies={MAIN:main_sha256})
    from core.v2_interpreter import validate_v2_staged_main
    return commit_validated(pid,{source:candidate},{source:source_file_hash},validate_v2_staged_main,dependencies={MAIN:main_sha256})
