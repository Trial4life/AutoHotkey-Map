"""Bounded native AHK v2 Base hotstrings.

Recognized global snippet-only files use ordinary section headings and exact
spans. Legacy marked regions remain readable and isolated in mixed files;
only fully proven global snippet-only Base files are compacted on an explicit write.
All writes are hash-pinned, staged and validated, without running Main.
"""
from __future__ import annotations
import re
from project_store import _id, _read_registry, _project, _folder
from core.project_transactions import MAX_CHANGES, TransactionError, _path, commit_validated, sha256
from core.v2_interpreter import validate_v2_staged_main
from core.v2_source_analysis import analyze_v2_project

MAIN = 'AHK/Main.ahk'
from core.project_transactions import hotstring_base, HOTSTRING_BASE, hotstring_termination_options
SCRIPT = HOTSTRING_BASE
INCLUDE = r'#Include %A_ScriptDir%\Features\Hotstrings.ahk'
OLD_SCRIPT = 'AHK/Features/MapV2Snippets.ahk'
OLD_INCLUDE = r'#Include %A_ScriptDir%\Features\MapV2Snippets.ahk'
CONTEXT_RESET = '#HotIf'
OLD_HEADER = '; AutoHotkey Map v2: managed global plain-text hotstrings.\n'
START = '; BEGIN AUTOHOTKEY MAP V2 MANAGED HOTSTRINGS\n'
END = '; END AUTOHOTKEY MAP V2 MANAGED HOTSTRINGS\n'
SECTION_TAG = '; @AHKMAP-SECTION: '
SCRIPT_TAG = '; @AHKMAP-KIND: script\n'
DEFAULT_SECTION = 'Senza sezione'
LEGACY_SECTION = 'AHK v2'
# Literal Unicode abbreviation; _clean_id enforces native length and delimiters.
HOTSTRING_PATTERN = r'[^:\r\n]{1,40}'
HOTSTRING_ID = re.compile(HOTSTRING_PATTERN + r'\Z')
# Explicitly allow quotes/parentheses as LITERAL replacement text, not evaluated AHK.
# Backticks, backslashes, braces, semicolons and linebreaks remain excluded.
REPLACEMENT = re.compile(r'[A-Za-z0-9 .,?!()"-]{1,120}\Z')
LEGACY_BLOCK = re.compile(r'::(?P<id>[a-z][a-z0-9]{1,19})::(?P<text>[A-Za-z0-9 .,?!()"-]{1,120})\n')
BLOCK = re.compile(r'(?P<options>:\*0?:|::)(?P<id>' + HOTSTRING_PATTERN + r')::(?P<text>[A-Za-z0-9 .,?!()"-]{1,120})\n')
HASH = re.compile(r'[a-f0-9]{64}\Z')
MAX_MANAGED_HOTSTRINGS = 256
MAX_SCRIPT_BYTES = 4096
MAX_SCRIPT_LINES = 48
REQUIRES = re.compile(r'(?m)^#Requires\s+AutoHotkey\s+v2(?:\.\d+)?\s*$')
OLD_INCLUDE_LINE = re.compile(r'(?im)^\s*#Include(?:Again)?\b.*MapV2Snippets\.ahk\s*$')
SNIPPETS_INCLUDE_LINE = re.compile(r'(?im)^\s*#Include(?:Again)?\b.*Features\\(?:Hotstrings|Snippets)\.ahk\s*$')


def _clean_id(value):
    if (not isinstance(value, str) or not value or not value.isprintable()
            or value != value.strip() or ':' in value or '`' in value or ' ;' in value
            or len(value.encode('utf-16-le')) > 80):
        raise TransactionError('Use 1–40 literal characters; no colons, backticks, controls or ambiguous comment delimiters')
    return value


def _clean_text(value):
    if not isinstance(value, str) or not REPLACEMENT.fullmatch(value):
        raise TransactionError('Plain v2 replacement requires 1–120 safe ASCII characters')
    return value


def _clean_script(value):
    """Canonical human-authored AHK v2 function body, NEVER executed by the Map.

    The actual syntax is checked by the verified v2 /Validate on a staging tree.
    Restrict delimiters, controls and size so source round-tripping is exact.
    """
    if not isinstance(value, str) or not value or value != value.strip('\n'):
        raise TransactionError('AHK v2 action body must contain code without surrounding blank lines')
    if ('\r' in value or '\x00' in value or
        len(value.encode('utf-8')) > MAX_SCRIPT_BYTES or len(value.split('\n')) > MAX_SCRIPT_LINES or
        any(ord(c) < 32 and c not in ('\n','\t') for c in value)):
        raise TransactionError('AHK v2 action body contains controls or exceeds 48 lines / 4 KiB')
    if any(line.lstrip().startswith(('#', '; @AHKMAP-')) for line in value.split('\n')):
        raise TransactionError('Compiler directives and managed delimiters are not permitted in AHK v2 action bodies')
    if not any(line.strip() and not line.lstrip().startswith(';') for line in value.split('\n')):
        raise TransactionError('AHK v2 action body must contain at least one statement')
    return value


def _clean_section(value):
    if (not isinstance(value, str) or not value or not value.isprintable() or value != value.strip()
            or len(value.encode('utf-16-le'))>240 or any(c in value for c in ':;') or set(value)=={'='}):
        raise TransactionError('Section requires 1–120 printable characters without colons or semicolons')
    return value


def _clean_hash(value):
    if not isinstance(value, str) or not HASH.fullmatch(value):
        raise TransactionError('Original v2 SHA-256 checksum is mandatory')
    return value


def _legacy_blocks(contents: bytes):
    try:
        decoded = contents.decode('utf-8')
    except UnicodeError as exc:
        raise TransactionError('Old managed v2 hotstrings must be UTF-8') from exc
    if not decoded.startswith(OLD_HEADER):
        raise TransactionError('Old managed v2 header has changed; manual review required')
    body = decoded[len(OLD_HEADER):]
    found = list(LEGACY_BLOCK.finditer(body))
    if ''.join(m.group(0) for m in found) != body:
        raise TransactionError('Old managed v2 file was manually modified; refuse migration')
    entries = [(m.group('id'), m.group('text'), LEGACY_SECTION, 'text', '::') for m in found]
    _unique(entries)
    return entries


def _unique(entries):
    if len(entries) > MAX_MANAGED_HOTSTRINGS or len({a.casefold() for a, *_ in entries}) != len(entries):
        raise TransactionError('Duplicate or excessive managed v2 hotstrings')


def _parse_region(source: bytes):
    """Return untouched bytes prefix/suffix plus fully parsed managed entries."""
    try:
        source.decode('utf-8-sig')
    except UnicodeError as exc:
        raise TransactionError('Canonical hotstring Base must be UTF-8') from exc
    begin, end = START.encode(), END.encode()
    if source.count(begin) == 0 and source.count(end) == 0:
        if b'BEGIN AUTOHOTKEY MAP V2 MANAGED HOTSTRINGS' in source or b'END AUTOHOTKEY MAP V2 MANAGED HOTSTRINGS' in source:
            raise TransactionError('Managed region markers were edited; refuse rewrite')
        return source, [], b'', False
    if source.count(begin) != 1 or source.count(end) != 1:
        raise TransactionError('Invalid or duplicated managed region markers')
    a = source.index(begin)
    b = source.index(end, a + len(begin))
    body = source[a+len(begin):b]
    if not body.startswith(b'#HotIf\n') or not body.endswith(b'#HotIf\n'):
        raise TransactionError('Managed v2 region context reset is missing')
    content = body[len(b'#HotIf\n'):-len(b'#HotIf\n')].decode('utf-8')
    entries = []
    lines = content.splitlines(keepends=True)
    i = 0
    while i < len(lines):
        heading = lines[i]
        if not heading.startswith(SECTION_TAG) or not heading.endswith('\n'):
            raise TransactionError('Unexpected/manual edits inside managed v2 region')
        section = _clean_section(heading[len(SECTION_TAG):-1]); i += 1
        kind = 'text'
        if i < len(lines) and lines[i] == SCRIPT_TAG:
            kind = 'script'; i += 1
        if i >= len(lines):
            raise TransactionError('Missing hotstring after managed section marker')
        if kind == 'text':
            m = BLOCK.fullmatch(lines[i])
            if not m:
                raise TransactionError('Noncanonical v2 text hotstring inside managed region')
            entries.append((m.group('id'), m.group('text'), section, kind, m.group('options'))); i += 1
        else:
            m = re.fullmatch(r'(:\*0?:|::)(' + HOTSTRING_PATTERN + r')::\{\n', lines[i])
            if not m:
                raise TransactionError('Noncanonical v2 action hotstring header')
            i += 1
            script_lines = []
            while i < len(lines) and lines[i] != '}\n':
                if not lines[i].startswith('    ') or not lines[i].endswith('\n'):
                    raise TransactionError('Noncanonical indentation or terminator in managed v2 action')
                script_lines.append(lines[i][4:-1]); i += 1
                if len(script_lines) > MAX_SCRIPT_LINES:
                    raise TransactionError('Managed v2 action is too long')
            if i >= len(lines):
                raise TransactionError('Missing final brace in managed v2 action')
            i += 1
            script = _clean_script('\n'.join(script_lines))
            entries.append((m.group(2), script, section, kind, m.group(1)))
    for abbreviation, *_ in entries:
        _clean_id(abbreviation)
    _unique(entries)
    return source[:a], entries, source[b+len(end):], True


def _build_region(entries):
    _unique(entries)
    region = START + '#HotIf\n'
    for abbreviation, content, section, kind, *opts in entries:
        options=opts[0] if opts else '::'
        if options not in ('::',':*:',':*0:'):
            raise TransactionError('Unsupported managed hotstring options')
        region += SECTION_TAG + _clean_section(section) + '\n'
        if kind == 'text':
            region += f'{options}{_clean_id(abbreviation)}::{_clean_text(content)}\n'
        elif kind == 'script':
            code = _clean_script(content)
            region += SCRIPT_TAG + f'{options}{_clean_id(abbreviation)}::{{\n'
            region += ''.join('    '+line+'\n' for line in code.split('\n'))
            region += '}\n'
        else:
            raise TransactionError('Unsupported managed v2 hotstring kind')
    return (region + '#HotIf\n' + END).encode('utf-8')

def _compose(prefix: bytes, entries: list, suffix: bytes, present: bool):
    if not present and prefix and not prefix.endswith(b'\n'):
        prefix += b'\n'
    return prefix + _build_region(entries) + suffix


def _project_files(pid):
    pid = _id(pid)
    entry = next((x for x in _read_registry()['projects'] if x['id'] == pid), None)
    if entry is None or _project(entry)['state'] != 'ready' or _project(entry)['family'] != 'v2':
        raise TransactionError('A ready AHK v2 project is required')
    root = _folder(entry)
    script = hotstring_base(root)
    include = '#Include %A_ScriptDir%\\' + script[4:].replace('/', '\\')
    main_bytes = _path(root, MAIN).read_bytes()
    try:
        main_text = main_bytes.decode('utf-8-sig')
    except UnicodeError as exc:
        raise TransactionError('AHK v2 Main must be UTF-8') from exc
    if not REQUIRES.search(main_text) or re.search(r'(?im)^\s*#IncludeAgain\b', main_text):
        raise TransactionError('Unsupported AHK v2 Main')
    if len(SNIPPETS_INCLUDE_LINE.findall(main_text)) != 1 or include not in main_text.splitlines():
        raise TransactionError('Canonical hotstring Base must be included exactly once in Main')
    canonical = _path(root, script)
    if not canonical.is_file():
        raise TransactionError('Project hotstring Base is missing: restore it before editing')
    canonical_bytes = canonical.read_bytes()
    prefix, entries, suffix, present = _parse_region(canonical_bytes)
    old_path = _path(root, OLD_SCRIPT)
    old_bytes = old_path.read_bytes() if old_path.exists() else None
    old_matches = OLD_INCLUDE_LINE.findall(main_text)
    migrate = bool(old_bytes is not None or old_matches)
    if migrate:
        if present or old_bytes is None or len(old_matches) != 1 or old_matches[0].strip() != OLD_INCLUDE:
            raise TransactionError('Conflicting legacy managed v2 files/includes; manual review required')
        # C9 always appended an exact final reset+include. Other or modified
        # directives are deliberately not rewritten automatically.
        ending = '\n' + CONTEXT_RESET + '\n' + OLD_INCLUDE + '\n'
        if not main_text.endswith(ending):
            raise TransactionError('Legacy managed v2 include is not the canonical final block')
        entries = _legacy_blocks(old_bytes)
    return pid, root, main_bytes, main_text, canonical_bytes, prefix, entries, suffix, present, old_bytes, migrate


def _plain_signature(block):
    return tuple(block[k] for k in ('trigger','options','kind','content','section'))


def _plain_payload(trigger, content, kind, options='::', indent=''):
    header = indent + options + _clean_id(trigger) + '::'
    if kind == 'text':
        return [header + _clean_text(content)]
    return [header + '{', *(indent + '    ' + line for line in _clean_script(content).split('\n')), indent + '}']


def _section_header(section):
    _clean_section(section)
    if section.casefold() == 'snippets':
        raise TransactionError('SNIPPETS is reserved for the file title')
    return [';===============================================================================', '; '+section,
            ';===============================================================================']


def _sectioned_state(root, raw, prefix, entries, suffix, present, index, *, compact=False):
    """Prove the complete global Base. Never reinterpret mixed or scoped code.

    Compaction is opt-in via a successful user write, not on open/import/preview.
    Only a complete global, snippet-only file can lose its old resets.
    Recognized manual definitions outside the region retain their bytes and
    order; ambiguous, mixed-code or scoped files keep the isolated path.
    """
    from core.external_snippets import inspect, _manual_base_pins, _indexed_manual_blocks
    try:
        script = hotstring_base(root)
        if (index['project']['not_indexed'] or index['truncated'] or index['diagnostics_truncated']
                or index['source_initial_contexts'].get(script) != ''):
            return None
        pins = _manual_base_pins(root,index)
        if pins.get(script) != sha256(raw):
            return None
        if not present:
            lines, blocks, eol, bom = inspect(raw,'v2',sectioned=True)
            if len(_indexed_manual_blocks(blocks,index,script)) != len(blocks):
                return None
        else:
            if not compact or (prefix not in (b'',b'\xef\xbb\xbf') and not prefix.endswith(b'\n')):
                return None
            _, before, _, _ = inspect(prefix,'v2',sectioned=True)
            _, after, _, _ = inspect(suffix,'v2',sectioned=True)
            # Outside regions must also be completely recognized. Keep their
            # bytes and the original definition order. Explicit headings are
            # needed at transitions, even for the default group.
            rendered=[]; previous=None; last_kind=None
            for abbreviation, content, section, kind, options in entries:
                if previous != section:
                    if rendered: rendered.append('')
                    rendered.extend(_section_header(section)); rendered.append('')
                elif last_kind == 'script' or kind == 'script':
                    rendered.append('')
                rendered.extend(_plain_payload(abbreviation,content,kind,options))
                previous, last_kind = section, kind
            body=('\n'.join(rendered)+'\n').encode('utf-8') if rendered else b''
            expected=([_plain_signature(b) for b in before]+[(a,o,k,c,sec) for a,c,sec,k,o in entries]
                      +[_plain_signature(b) for b in after])
            lines,blocks,eol,bom=inspect(prefix+body+suffix,'v2',sectioned=True)
            if [_plain_signature(b) for b in blocks] != expected and after and after[0]['section']==DEFAULT_SECTION:
                # The suffix previously started in an independent unsectioned
                # group. Restore that label without touching any suffix byte.
                reset=('\n'.join(_section_header(DEFAULT_SECTION))+'\n\n').encode('utf-8')
                lines,blocks,eol,bom=inspect(prefix+body+reset+suffix,'v2',sectioned=True)
            if [_plain_signature(b) for b in blocks] != expected:
                return None
        actual = [(e['trigger'], ':'+e['options']+':', e['context']) for e in index['bindings']
                  if e['file']==script and e['kind']=='hotstring']
        if actual != [(b['trigger'],b['options'],'') for b in blocks]:
            return None
        if any(e['file']==script and e['kind']!='hotstring' for e in index['bindings']):
            return None
        # All existing triggers must be globally unambiguous. Do not silently
        # claim an item that shares its abbreviation with a different source.
        for b in blocks:
            _clean_section(b['section'])
            if sum(e['kind']=='hotstring' and e['trigger'].casefold()==b['trigger'].casefold()
                   for e in index['bindings']) != 1:
                return None
        return lines,blocks,eol,bom,pins
    except (TransactionError, UnicodeError, OSError, ValueError):
        return None


def _insert_sectioned(lines, blocks, section, payload, kind, eol):
    from core.external_snippets import section_title_at
    # Headers inside a script body are code/comments, not file sections.
    occupied={i for b in blocks for i in range(b['start'],b['end'])}
    headings=[]
    for i in range(1,len(lines)-1):
        title=section_title_at(lines,i)
        if title and title.casefold()!='snippets' and not any(j in occupied for j in (i-1,i,i+1)):
            headings.append((i-1,title))
    starts=[(0,DEFAULT_SECTION)]+[(i+3,title) for i,title in headings]
    ends=[i for i,_ in headings]+[len(lines)]
    ranges=[(a,z,t) for (a,t),z in zip(starts,ends) if a<=z and t==section]
    new=[line+eol for line in payload]
    if not ranges:
        # Do not silently sort existing definitions: AHK can use declaration
        # order to decide overlapping hotstrings. Only insert the new item.
        if lines and not lines[-1].endswith(eol): lines[-1]+=eol
        if lines and lines[-1].strip(): lines.append(eol)
        lines.extend([x+eol for x in _section_header(section)]+[eol]+new)
        return lines
    a,z,_=ranges[-1]
    # Insert after the last definition, before trailing comments/whitespace.
    # Preserve the surrounding comment bytes and avoid accumulating blank lines
    # on an add/delete round trip.
    last=max((b['end'] for b in blocks if a<=b['start']<z),default=None)
    at=last if last is not None else z
    if last is None:
        while at>a and not lines[at-1].strip(): at-=1
    if at and not lines[at-1].endswith(eol): lines[at-1]+=eol
    prior=next((b for b in reversed(blocks) if b['end']==at and b['start']>=a),None)
    if at and lines[at-1].strip() and (prior is None or prior['kind']=='script' or kind=='script'):
        new.insert(0,eol)
    if at<len(lines) and lines[at].strip() and any(i==at for i,_ in headings):
        new.append(eol)
    lines[at:at]=new
    return lines


def _change_sectioned(pid, root, raw, main_sha256, index, state, *, op, abbreviation,
                      next_abbr, next_text, next_section, kind, require_ending=None):
    script = hotstring_base(root)
    from core.external_snippets import inspect
    lines,blocks,eol,bom,pins=state
    from core.v2_source_analysis import MAX_BINDINGS
    if op=='add' and len(index['bindings'])>=MAX_BINDINGS:
        raise TransactionError('Static source inventory is at capacity')
    matches=[b for b in blocks if b['trigger']==abbreviation]
    if op!='add' and len(matches)!=1:
        raise TransactionError('Hotstring is not uniquely identified in Base')
    old=matches[0] if matches and op!='add' else None
    if op!='delete' and any(e['kind']=='hotstring' and e['trigger'].casefold()==next_abbr.casefold()
               and not (old and e['file']==script and e['trigger']==abbreviation)
               for e in index['bindings']):
        raise TransactionError('Hotstring trigger is already present in linked AHK v2 sources')
    expected=[_plain_signature(b) for b in blocks if b is not old]
    if op=='delete':
        del lines[old['start']:old['end']]
    else:
        if next_section.casefold()=='snippets':
            raise TransactionError('SNIPPETS is reserved for the file title')
        options=hotstring_termination_options(old['options'] if old else '::',require_ending)
        payload=_plain_payload(next_abbr,next_text,kind,options,old['indent'] if old else '')
        if old and next_section==old['section']:
            terminated=lines[old['end']-1].endswith(eol)
            new=[line+eol for line in payload]
            if not terminated: new[-1]=new[-1][:-len(eol)]
            lines[old['start']:old['end']]=new
        else:
            if old:
                del lines[old['start']:old['end']]
            interim=''.join(lines).encode('utf-8-sig' if bom else 'utf-8')
            _, remaining, _, _=inspect(interim,'v2',sectioned=True)
            lines=_insert_sectioned(lines,remaining,next_section,payload,kind,eol)
    candidate=''.join(lines).encode('utf-8-sig' if bom else 'utf-8')
    _,after,_,_=inspect(candidate,'v2',sectioned=True)
    unaffected=[_plain_signature(b) for b in after if op=='delete' or b['trigger']!=next_abbr]
    if unaffected!=expected:
        raise TransactionError('Candidate snippet spans or section order changed unexpectedly')
    if op!='delete' and [_plain_signature(b) for b in after if b['trigger']==next_abbr] != [(next_abbr,options,kind,next_text,next_section)]:
        raise TransactionError('Candidate hotstring or section could not be verified')
    if candidate==raw:
        raise TransactionError('No hotstring change to save')
    if pins.pop(script,None)!=sha256(raw) or pins.get(MAIN)!=main_sha256 or analyze_v2_project(pid)!=index:
        raise TransactionError('Snippet source or dependencies changed; reopen the Map')
    if len(pins)>MAX_CHANGES:
        raise TransactionError('Too many dependencies for v2 hotstrings')
    return commit_validated(pid,{script:candidate},{script:sha256(raw)},validate_v2_staged_main,dependencies=pins)


def preview_v2_managed_hotstrings(pid: str) -> dict:
    pid, root, main, _text, canonical, prefix, entries, suffix, present, old, migrate = _project_files(pid)
    script = hotstring_base(root)
    index = analyze_v2_project(pid)
    writable = not (index['project']['not_indexed'] or index['truncated'] or index['diagnostics_truncated'])
    plain = None if migrate else _sectioned_state(root,canonical,prefix,entries,suffix,present,index,compact=True)
    if plain is not None:
        entries=[(b['trigger'],b['content'],b['section'],b['kind'],b['options']) for b in plain[1]]
    return {
        'family':'v2', 'source': OLD_SCRIPT if migrate else script,
        'canonical_source': script, 'canonical_sha256':sha256(canonical),
        'main_sha256':sha256(main),
        'source_sha256':sha256(old) if migrate else sha256(canonical),
        'legacy_migration_pending':migrate, 'linked':True, 'writable':writable,
        'style':'sectioned' if plain is not None else 'legacy',
        'entries':[({'abbreviation':a,'replacement':t,'section':section} if kind=='text' else
                    {'abbreviation':a,'replacement':None,'content':t,'kind':'script','section':section})
                    for a,t,section,kind,_ in entries],
    }


def change_v2_plain_hotstring(pid: str, *, op: str, main_sha256: str,
                              abbreviation: str, replacement: str | None = None,
                              source_sha256: str | None = None,
                              new_abbreviation: str | None = None,
                              section: str = DEFAULT_SECTION,
                              canonical_sha256: str | None = None,
                              kind: str = 'text', require_ending: bool | None = None) -> dict:
    if op not in ('add', 'edit', 'delete'):
        raise TransactionError('Unsupported managed AHK v2 hotstring operation')
    if kind not in ('text','script'):
        raise TransactionError('Unsupported AHK v2 hotstring kind')
    abbreviation = _clean_id(abbreviation)
    main_sha256 = _clean_hash(main_sha256)
    if op == 'add':
        if new_abbreviation is not None:
            raise TransactionError('Add does not accept replacement abbreviation')
        next_abbr, next_text, next_section = abbreviation, (_clean_text(replacement) if kind=='text' else _clean_script(replacement)), _clean_section(section)
    elif op == 'edit':
        next_abbr, next_text, next_section = _clean_id(new_abbreviation), (_clean_text(replacement) if kind=='text' else _clean_script(replacement)), _clean_section(section)
    else:
        if replacement is not None or new_abbreviation is not None:
            raise TransactionError('Delete accepts no replacement')
        next_abbr = next_text = next_section = None
    pid, root, main, main_text, canonical, prefix, entries, suffix, present, old, migrate = _project_files(pid)
    script = hotstring_base(root)
    if sha256(main) != main_sha256:
        raise TransactionError('Main changed since snippet preview')
    if source_sha256 is None or not HASH.fullmatch(str(source_sha256)):
        raise TransactionError('Canonical hotstring Base SHA-256 is mandatory')
    if migrate:
        if canonical_sha256 != sha256(canonical) or source_sha256 != sha256(old):
            raise TransactionError('Legacy or canonical hotstring Base changed since preview')
    elif source_sha256 != sha256(canonical):
        raise TransactionError('Hotstring Base changed since preview')
    index = analyze_v2_project(pid)
    if not migrate:
        plain = _sectioned_state(root,canonical,prefix,entries,suffix,present,index,compact=True)
        if plain is not None:
            return _change_sectioned(pid,root,canonical,main_sha256,index,plain,op=op,abbreviation=abbreviation,
                                     next_abbr=next_abbr,next_text=next_text,next_section=next_section,kind=kind,require_ending=require_ending)
    if op == 'add' and any(a.casefold() == abbreviation.casefold() for a,*_ in entries):
        raise TransactionError('Duplicate managed v2 hotstring')
    if op != 'add' and sum(a == abbreviation for a,*_ in entries) != 1:
        raise TransactionError('Hotstring is not uniquely writer-managed')
    if index['project']['not_indexed'] or index['truncated'] or index['diagnostics_truncated']:
        raise TransactionError('Unsupported v2 source requires manual review')
    # Never take over a manually written hotstring, even inside Snippets.ahk.
    # Only a precisely writer-owned item is exempt from its old trigger.
    old_source = OLD_SCRIPT if migrate else script
    if op != 'delete' and any(
        e['kind']=='hotstring' and e['trigger'].casefold()==next_abbr.casefold()
        and (op=='add' or e['file'] != old_source or e['trigger'] != abbreviation)
        for e in index['bindings']):
        raise TransactionError('Hotstring trigger is already present in linked AHK v2 sources')
    if op == 'add':
        new_entries = entries + [(next_abbr, next_text, next_section, kind, hotstring_termination_options('::',require_ending))]
    elif op == 'edit':
        new_entries = [(next_abbr,next_text,next_section,kind,hotstring_termination_options(o,require_ending)) if a == abbreviation else (a,t,s,k,o)
                       for a,t,s,k,o in entries]
    else:
        new_entries = [(a,t,s,k,o) for a,t,s,k,o in entries if a != abbreviation]
    new_source = _compose(prefix, new_entries, suffix, present)
    if new_source == canonical and not migrate:
        raise TransactionError('No hotstring change to save')
    changes = {script:new_source}
    expected = {script:sha256(canonical)}
    if migrate:
        changes[OLD_SCRIPT] = None
        expected[OLD_SCRIPT] = sha256(old)
        ending = ('\n' + CONTEXT_RESET + '\n' + OLD_INCLUDE + '\n').encode('utf-8')
        # Keep all earlier Main bytes intact; do not normalize BOM or line endings.
        if not main.endswith(ending):
            raise TransactionError('Legacy Main source changed before migration')
        changes[MAIN] = main[:-len(ending)] + b'\n'
        expected[MAIN] = main_sha256
    dependencies = {}
    for rel in index['sources']:
        if rel not in changes:
            dependencies[rel] = sha256(_path(root, rel).read_bytes())
    if MAIN not in changes:
        dependencies[MAIN] = main_sha256
    if len(dependencies)>MAX_CHANGES:
        raise TransactionError('Too many dependencies for managed v2 hotstrings')
    return commit_validated(pid,changes,expected,validate_v2_staged_main,dependencies=dependencies)
