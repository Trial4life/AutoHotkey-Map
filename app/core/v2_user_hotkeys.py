"""Plain user-source hotkey edits. No persistent ownership signature for native code.

The source index and exact spans are a preview, not authorization: callers pin
all dependencies, check conflicts and validate the staged Main before commit.
Private generated layer predicates still use their separate ownership contract.
"""
from __future__ import annotations
import re
from core.project_transactions import TransactionError

# Ordinary WinActive contexts (including single quotes and whitespace). Keep
# the expression verbatim; do not infer equivalence of arbitrary expressions.
from core.v2_conditional_hotkeys import APP as CONTEXT, scope_parts, supported_trigger, conditional_precedes
from core.hotkey_source_format import deletion_start

HOTIF = re.compile(r'^\s*#HotIf(?:\s+(.*?))?\s*$',re.I)


def source_text(blob):
    from core.v2_static_source_edit import _text
    if b'\r\n' in blob and b'\n' in blob.replace(b'\r\n',b''):
        raise TransactionError('Mixed v2 source line endings; normalize in the external editor')
    return _text(blob).replace('\r\n','\n'), '\r\n' if b'\r\n' in blob else '\n', blob.startswith(b'\xef\xbb\xbf')


def encode(text, eol, bom):
    return (b'\xef\xbb\xbf' if bom else b'')+text.replace('\n',eol).encode('utf-8')


def directives(text):
    """Visible top-level directives; ignore block comments/continuations.

    AHK directives are positional. Do not treat a line inside a multiline
    string or block comment as a context. If a continuation is unclosed, no
    insertion is safe. AHK /Validate remains authoritative.
    """
    block=False; continuation=False; result=[]
    for i,line in enumerate(text.splitlines()):
        s=line.strip()
        if block:
            if s.startswith('*/'):block=False
            continue
        if continuation:
            if s.startswith(')'):continuation=False
            continue
        if s.startswith('/*'):
            block=not s.endswith('*/');continue
        if re.match(r'^\(\s*(?:$|(?:LTrim|RTrim|Join|Comments|`|%|,)\b)',s,re.I):
            continuation=True;continue
        if s.startswith(';'):continue
        # Only remove whitespace-introduced comments outside quoted text.
        from core.v2_include_operations import _ahk_executable_line
        code,_=_ahk_executable_line(line)
        m=HOTIF.fullmatch(code.strip())
        if m:result.append((i,(m.group(1) or '').strip()))
    if block or continuation:raise TransactionError('Unclosed comment or continuation in v2 user source')
    return result


def contexts(blob, initial=''):
    text,_,_=source_text(blob)
    values={'Global'}
    if CONTEXT.fullmatch(initial):values.add(initial)
    values.update(p[0] for _,v in directives(text) if (p:=scope_parts(v)) and p[0]!='Global')
    return sorted(values,key=lambda x:(x!='Global',x.casefold()))


def candidate(blob, line, trigger):
    """One exact static hotkey, including OTB and next-line braces.

    Do not adopt stacked labels, remaps, named functions, continuation
    sections, or ambiguous one-line expressions. Brace balance ignores quoted
    strings and comments. Return exact line span, editable code, description.
    """
    from core.v2_static_writer import allowed_trigger
    from core.v2_include_operations import _ahk_executable_line
    from core.v2_source_analysis import HOTKEY
    text,_,_=source_text(blob); lines=text.split('\n'); start=line-1
    if not 0<=start<len(lines):return None
    first=lines[start]; m=HOTKEY.match(first)
    previous=start-1
    while previous>=0 and (not lines[previous].strip() or lines[previous].lstrip().startswith(';')):previous-=1
    if previous>=0 and re.search(r'::\s*$',lines[previous]):return None
    if not m or m['key']!=trigger or not supported_trigger(trigger):return None
    # Hotkeys indented at top level are legal, but preserve their whitespace.
    lhs_end=first.find('::',m.end('key'))
    if lhs_end<0:return None
    tail=first[lhs_end+2:].strip(); body=[]; end=start
    if tail in ('','{') or tail.startswith('{ ;'):
        if not tail:
            end+=1
            if end>=len(lines) or lines[end].strip()!='{':return None
        depth=1; end+=1
        for j in range(end,min(len(lines),start+504)):
            raw=lines[j]; s=raw.strip()
            if s.startswith(('#','/*','*/','; @AHKMAP-')) or re.match(r'^\(\s*(?:$|(?:LTrim|RTrim|Join|Comments)\b)',s,re.I):return None
            code,mask=_ahk_executable_line(raw)
            depth+=mask.count('{')-mask.count('}')
            if depth==0:
                if code.strip()!='}' or raw.strip()!='}':return None
                end=j;break
            if depth<0 or HOTKEY.match(raw):return None
            body.append(raw)
        else:return None
    else:
        # Remaps and bare labels are not the same as a hotkey function.
        if not re.match(r'^[A-Za-z_][\w.]*\s*(?:\(|\s+[^\s])',tail):return None
        body=[tail]
    if not body or len(body)>500:return None
    widths=[len(x)-len(x.lstrip(' \t')) for x in body if x.strip()]
    if not widths:return None
    common=min(widths); body=[x[common:] if x.strip() else '' for x in body]
    raw='\n'.join(body)
    if len(raw.encode('utf-8'))>20000 or not any(x.strip() and not x.lstrip().startswith(';') for x in body):return None
    name=''; name_line=start
    # Exactly one adjacent normal comment. Preserve other comments.
    if start and re.fullmatch(r'\s*; [^\r\n]+',lines[start-1]) and not lines[start-1].lstrip().startswith(('; @AHKMAP-','; BEGIN ','; END ','; AutoHotkey Map')):
        possible=lines[start-1].strip()[2:]
        if len(possible)<=120 and not any(ord(c)<32 for c in possible):name=possible;name_line=start-1
    return {'trigger':trigger,'body':raw,'name':name,'start':start,'end':end+1,'name_line':name_line}


def rows_from_index(blob, bindings):
    rows=[]
    for item in bindings:
        if item['kind']!='hotkey' or not scope_parts(item['context']):continue
        row=candidate(blob,item['line'],item['trigger'])
        if row:
            row['context']=item['context'] or 'Global';row['line']=item['line'];rows.append(row)
    return rows


def render_row(row):
    prefix='\t' if row['context']!='Global' else ''
    return ((prefix+'; '+row['name']+'\n') if row['name'] else '')+prefix+row['trigger']+'::{\n'+''.join(prefix+'    '+x+'\n' if x.strip() else '\n' for x in row['body'].split('\n'))+prefix+'}\n'


def insert_row(text, row, initial='', *, allow_new=False):
    """Use an existing scope, or insert a bounded more-specific variant.

    Insert before original trailing whitespace. One leading separator is
    owned by a new row; its deletion removes that separator, not a global
    normalization pass. Never reorder existing source or alter inherited scope.
    """
    if re.search(r'(?mi)^\s*#Include(?:Again)?\b',text):
        raise TransactionError('Cannot infer insertion scope across nested includes; choose a user hotkey file')
    from core.v2_source_analysis import HOTKEY
    lines=text.splitlines(keepends=True); points=directives(text)
    scope=initial; sections=[]; begin=0
    for line,expr in points:
        sections.append((scope,begin,line));scope=expr;begin=line+1
    sections.append((scope,begin,len(lines)))
    wanted='' if row['context']=='Global' else row['context']
    parts=scope_parts(wanted)
    conditional=bool(parts and (parts[1] or parts[2]))
    def same_key(a,b):
        return any((m:=HOTKEY.match(lines[i])) and m['key'].casefold()==row['trigger'].casefold() for i in range(a,b))
    def insert(a,b):
        while b>a and not lines[b-1].strip():b-=1
        before=''.join(lines[:b]);after=''.join(lines[b:])
        sep=('' if not before or before.endswith('\n') else '\n')+('\n' if b>a and lines[b-1].strip() else '')
        added=render_row(row)
        if not after and text and not text.endswith('\n'):added=added.rstrip('\n')
        return before+sep+added+after
    matches=[(a,b) for value,a,b in sections if value.casefold()==wanted.casefold()]
    if conditional:
        # AHK gives the first applicable contextual variant priority. The
        # scope precedes a less-specific declaration of the same native key.
        fallback=[(a,b,value) for value,a,b in sections if same_key(a,b) and (
            conditional_precedes(wanted,value) or (parts[2] is None and value.casefold()==('' if parts[0]=='Global' else parts[0]).casefold()))]
        limit=min((a-1 if a else 0 for a,b,v in fallback),default=len(lines))
        reuse=next(((a,b) for a,b in matches if a<=limit),None)
        if reuse:return insert(*reuse)
        if fallback:
            a,b,value=min(fallback,key=lambda x:x[0]); at=a-1 if a else 0
            if not a:
                # Preserve the file preamble and start just before the first
                # matching hotkey/description in the inherited global scope.
                at=next(i for i in range(a,b) if (m:=HOTKEY.match(lines[i])) and m['key'].casefold()==row['trigger'].casefold())
                if at and lines[at-1].lstrip().startswith('; '):at-=1
            before=''.join(lines[:at]);after=''.join(lines[at:])
            sep=('' if not before or before.endswith('\n') else '\n')
            restore='' if at==a-1 and a else '#HotIf'+(' '+value if value else '')+'\n'
            return before+sep+'#HotIf '+wanted+'\n'+render_row(row)+restore+after
        # Prefer inserting before an app's first existing section, or the
        # file's final explicit reset, rather than after a generic fallback.
        base=parts[0]; bases=[(a,b,v) for v,a,b in sections if v.casefold()==('' if base=='Global' else base).casefold()]
        if bases and base!='Global':
            a,_,v=bases[0]
            if a:
                at=a-1
                return ''.join(lines[:at])+'#HotIf '+wanted+'\n'+render_row(row)+''.join(lines[at:])
    elif matches:return insert(*matches[-1])
    if not allow_new and wanted and not conditional:raise TransactionError('Selected destination context is not present in file')
    at=len(lines)
    while at>0 and not lines[at-1].strip():at-=1
    before=''.join(lines[:at]);after=''.join(lines[at:])
    sep='\n' if before and not before.endswith('\n') else ''
    block='#HotIf'+(' '+wanted if wanted else '')+'\n'+render_row(row)+'#HotIf'+(' '+scope if scope else '')+'\n'
    if not after and text and not text.endswith('\n'):block=block.rstrip('\n')
    return before+sep+block+after


def insert_new_scope(text, row, initial, spans):
    """New app scope in a pre-existing source: use a proven local boundary.

    An opaque neighbor or trailing function is left untouched, and the
    exact previous #HotIf directive is restored. Never infer across includes.
    """
    if re.search(r'(?mi)^\s*#Include(?:Again)?\b',text):
        raise TransactionError('Cannot infer insertion scope across nested includes; choose a user hotkey file')
    lines=text.splitlines(keepends=True)
    points=directives(text)
    if spans:
        # Only spans the existing ownership parser certified, not textual
        # guesses at a closing brace or the last nonempty line of the file.
        at=max(span['end'] for span in spans)
        if not 0<at<=len(lines):raise TransactionError('Complex hotkey requires manual source editing')
    else:
        directive_lines={n for n,_ in points}
        if any(line.strip() and not line.lstrip().startswith(';') and n not in directive_lines for n,line in enumerate(lines)):
            raise TransactionError('Complex hotkey requires manual source editing')
        at=len(lines)
        while at and not lines[at-1].strip():at-=1
    scope=initial
    for n,value in points:
        if n>=at:break
        scope=value
    before=''.join(lines[:at]);after=''.join(lines[at:])
    wanted='' if row['context']=='Global' else row['context']
    sep=('\n' if before and not before.endswith('\n') else '')+('\n' if at and lines[at-1].strip() else '')
    added='#HotIf'+(' '+wanted if wanted else '')+'\n'+render_row(row)+'#HotIf'+(' '+scope if scope else '')+'\n'
    if not after and text and not text.endswith('\n'):added=added.rstrip('\n')
    return before+sep+added+after


def _edit_native_row(lines, span, row):
    """Reuse the indexed wrapper, including comments absent from the preview."""
    start, end = span['start'], span['end']
    first = lines[start]
    pad = first[:len(first)-len(first.lstrip(' \t'))]
    header = pad + row['trigger'] + first[len(pad)+len(span['trigger']):]
    if row['name'] == span['name']:
        name = ''.join(lines[span['name_line']:start])
    else:
        name = pad + '; ' + row['name'] + '\n' if row['name'] else ''
    if row['body'] == span['body']:
        return name + header + ''.join(lines[start+1:end])
    if end == start + 1:
        # A new body may need a block even if the old action was inline.
        return render_row(row)
    body_start = start + (2 if not first.partition('::')[2].strip() else 1)
    old = lines[body_start:end-1]
    margins = [line[:len(line)-len(line.lstrip(' \t'))] for line in old if line.strip()]
    margin = min(margins, key=len)
    body = ''.join(margin + line + '\n' if line.strip() else '\n' for line in row['body'].split('\n'))
    return name + header + ''.join(lines[start+1:body_start]) + body + lines[end-1]


def replace_row(text, span, row, initial=""):
    lines=text.splitlines(keepends=True)
    start=span['name_line'];end=span['end']
    if row:
        replacement=_edit_native_row(lines, span, row)
        if end==len(lines) and not text.endswith('\n'):replacement=replacement.rstrip('\n')
        return ''.join(lines[:start])+replacement+''.join(lines[end:])
    points=directives(text)
    preceding=[(n,expr) for n,expr in points if n<start]
    section_start=preceding[-1][0]+1 if preceding else 0
    parts=scope_parts(preceding[-1][1]) if preceding else None
    if (parts and (parts[1] or parts[2]) and start==section_start
        and (end==len(lines) or any(n==end for n,v in points))):
        start=section_start-1
        previous=preceding[-2][1] if len(preceding)>1 else initial
        if any(n==end and v.casefold()==previous.casefold() for n,v in points):end+=1
    else:start=deletion_start(lines,start,section_start)
    result=''.join(lines[:start])+''.join(lines[end:])
    if end==len(lines) and not text.endswith('\n'):result=result.rstrip('\n')
    return result
