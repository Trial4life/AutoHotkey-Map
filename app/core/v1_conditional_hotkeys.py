"""R16: bounded, native AHK v1 custom-chord variants (no private metadata).

Only recognized physical/logical modifier predicates and F13–F24 prefix
keys are generated. Application conditions are derived from verified source,
not from the browser. The ordinary staged writer remains the commit authority.
"""
from __future__ import annotations
import re

FKEY = r'F(?:1[3-9]|2[0-4])'
KEYS = ('Ctrl','LCtrl','RCtrl','Shift','LShift','RShift','Alt','LAlt','RAlt','LWin','RWin')
SYMBOLS = {'^':'Ctrl','<^':'LCtrl','>^':'RCtrl','+':'Shift','<+':'LShift','>+':'RShift',
           '!':'Alt','<!':'LAlt','>!':'RAlt','#':'Win','<#':'LWin','>#':'RWin','<^>!':'AltGr'}


def term(key, physical=True):
    mode = ', "P"' if physical else ''
    if key == 'Win':
        return f'(GetKeyState("LWin"{mode}) || GetKeyState("RWin"{mode}))'
    if key == 'AltGr':
        return '(GetKeyState("LCtrl") && GetKeyState("RAlt"))'
    return f'GetKeyState("{key}"{mode})'


# Exact, bounded vocabulary shared by the serializer and parser adapter.
TERMS = {term(k,p): k for k in (*KEYS,'Win','AltGr') for p in (True,False)}
TERMS.update({term(f'F{i}'): f'F{i}' for i in range(13,25)})
TERM_KEYS = {re.sub(r'\s+','',s).casefold(): k for s,k in TERMS.items()}
CANONICAL = {re.sub(r'\s+','',s).casefold(): s for s in TERMS}


def term_key(s):
    return TERM_KEYS.get(re.sub(r'\s+','',s).casefold())


def terms_from_expression(parser, expr):
    parts=parser.split_top_level_and(expr)
    if not parts or len(parts)>12 or any(term_key(p) is None for p in parts):
        return None
    keys=[term_key(p) for p in parts]
    if len(set(keys))!=len(keys):
        return None
    return tuple(CANONICAL[re.sub(r'\s+','',p).casefold()] for p in parts)


def split_candidate(parser, lines):
    """Accept an exact generated wrapper or the old invalid modifier notation.

    Arbitrary user directives are NOT accepted. Return only an owned body and
    bounded predicate terms; the writer independently derives the app scope.
    """
    from core.v1_hotkey_operations import HotkeyOperationError
    lines=list(lines)
    while lines and not lines[0].strip():lines.pop(0)
    while lines and not lines[-1].strip():lines.pop()
    terms=()
    if lines and re.match(r'(?i)^\s*#If\s+',lines[0]):
        expr=re.sub(r'(?i)^\s*#If\s+','',lines[0])
        terms=terms_from_expression(parser,expr)
        if not terms or len(lines)<3 or not re.fullmatch(r'(?i)\s*#If\s*',lines[-1]):
            raise HotkeyOperationError('Preprocessor directives are not accepted in hotkey edits')
        lines=lines[1:-1]
    for i,code in enumerate(parser._hotkey_code_lines(lines)):
        matched=parser._match_static_hotkey_label(code)
        if not matched:continue
        lhs=matched[0]
        # Old Map notation: +F14 & j or ^F13 & F14 & j. Do not rewrite
        # ordinary two-key hotkeys, hook flags, or arbitrary manual labels.
        m=re.fullmatch(r'((?:<\^>!|[<>]?[+^!#])*)('+FKEY+r')((?:\s*&\s*'+FKEY+r')*)\s*&\s*(\S+)',lhs,re.I)
        if m and (m[1] or m[3]):
            if terms:raise HotkeyOperationError('Preprocessor directives are not accepted in hotkey edits')
            tokens=re.findall(r'<\^>!|[<>]?[+^!#]',m[1])
            extra=re.findall(FKEY,m[3],re.I)
            terms=tuple(dict.fromkeys([term(SYMBOLS[t]) for t in tokens]+[term(x.upper()) for x in extra]))
            newlhs=m[2].upper()+' & '+m[4]
            lines[i]=lines[i].replace(lhs,newlhs,1)
            lhs=newlhs
        if terms:
            parts=re.fullmatch(r'('+FKEY+r')\s*&\s*(\S+)',lhs,re.I)
            if not parts or '&' in parts[2] or parts[1].casefold()==parts[2].casefold():
                raise HotkeyOperationError('Preprocessor directives are not accepted in hotkey edits')
            if any(term_key(t).casefold() in {parts[1].casefold(),parts[2].casefold()} for t in terms):
                raise HotkeyOperationError('Preprocessor directives are not accepted in hotkey edits')
        break
    return lines,terms


def base_expression(parser, directive):
    """Convert only a verified simple active-window scope, never arbitrary #If."""
    from core.v1_hotkey_operations import HotkeyOperationError
    if not directive or re.fullmatch(r'(?i)#If(?:WinActive)?\s*',directive):return ''
    m=re.fullmatch(r'(?i)#IfWinActive\s+([\w .()\-]+)',directive)
    if m:return 'WinActive("'+m[1]+'")'
    m=re.fullmatch(r'(?i)#If\s+(WinActive\s*\(\s*"[\w .()\-]+"\s*\))',directive)
    if m:return m[1]
    raise HotkeyOperationError('Context is not writable in this source; refresh the Map')


def conditional_directive(parser, directive, terms):
    expr=base_expression(parser,directive)
    return '#If '+' && '.join(([expr] if expr else [])+list(terms))


def scope_terms(parser, directive, base):
    """Recognize only the same exact app condition plus known held predicates."""
    if not re.match(r'(?i)^#If\s+',directive):return None
    parts=parser.split_top_level_and(re.sub(r'(?i)^#If\s+','',directive))
    if base:
        def title(s):
            m=re.fullmatch(r'(?i)WinActive\s*\(\s*"([^"]*)"\s*\)',s)
            return m[1] if m else None
        matches=[i for i,p in enumerate(parts) if title(p) is not None and title(p)==title(base)]
        if len(matches)!=1:return None
        parts.pop(matches[0])
    return terms_from_expression(parser,' && '.join(parts)) if parts else None


def strictly_more_specific(candidate, existing):
    """Positive conjunction implication, including left/right -> generic.

    Only compare physical with physical and logical with logical. Incomparable
    overlapping variants retain ordinary AHK source-order semantics.
    """
    family={'LCtrl':'Ctrl','RCtrl':'Ctrl','LShift':'Shift','RShift':'Shift',
            'LAlt':'Alt','RAlt':'Alt','LWin':'Win','RWin':'Win'}
    def closure(terms):
        out=set(terms)
        for t in terms:
            k=term_key(t)
            if k in family:out.add(term(family[k], '"P"' in t.upper()))
        return out
    return set(existing)<=closure(candidate) and not set(candidate)<=closure(existing)


def scope_fingerprints(parser, lines, blocks):
    """Bind every existing label to its exact lexical directive and owner."""
    from collections import Counter
    active='';result=Counter()
    for n,c in enumerate(parser._hotkey_code_lines(lines),1):
        if re.match(r'(?i)^#If(?:Win\w*|\b)',c):
            active='' if parser.simple_hotkey_destination_context(c)=='Global' else c
        label=parser._match_static_hotkey_label(c)
        if label:
            result[(label[0],active,blocks[n]['source_hash'])]+=1
    return result

def extend_conditional_hotkeys(parser):
    original=parser.parse_if_requirements
    parser.GETKEYSTATE_MODIFIERS.update({f'f{i}':f'F{i}' for i in range(13,25)})
    def parse(code):
        m=re.match(r'(?i)^#If\s+(.+)$',code)
        if not m:return original(code)
        parts=parser.split_top_level_and(m[1])
        special=[];rest=[]
        for p in parts:
            k=term_key(p)
            if k and (k in ('Win','AltGr') or '"P"' not in p.upper()):
                special.append({'LCtrl':'L-Ctrl','RCtrl':'R-Ctrl','LShift':'L-Shift','RShift':'R-Shift',
                                'LAlt':'L-Alt','RAlt':'R-Alt','LWin':'L-Win','RWin':'R-Win'}.get(k,k))
            else:rest.append(p)
        if not special:return original(code)
        result=original('#If '+ ' && '.join(rest))
        if result:
            for k in special:
                if k not in result[0]:result[0].append(k)
        return result
    parser.parse_if_requirements=parse
    contexts=parser.hotkey_editable_contexts
    def editable(lines):
        result=contexts(lines)
        if 'Global' not in result and any(scope_terms(parser,c,'') for c in parser._hotkey_code_lines(lines)):
            result=['Global']+result
        return result
    parser.hotkey_editable_contexts=editable


def patch_conditional_hotkey_ui(html):
    old='''  const lhs=currentAhkLhs(key);
  return `${lhs}::\\n${HOTKEY_BODY_INDENT}\\nreturn`;'''
    new=r'''  const lhs=currentAhkLhs(key);
  const match=/^((?:<\^>!|[<>]?[+^!#])*)(F(?:1[3-9]|2[0-4]))((?: & F(?:1[3-9]|2[0-4]))*) & (\S+)$/i.exec(lhs);
  if(!match||(!match[1]&&!match[3]))return `${lhs}::\n${HOTKEY_BODY_INDENT}\nreturn`;
  const symbols={'^':'Ctrl','<^':'LCtrl','>^':'RCtrl','+':'Shift','<+':'LShift','>+':'RShift',
    '!':'Alt','<!':'LAlt','>!':'RAlt','#':'Win','<#':'LWin','>#':'RWin','<^>!':'AltGr'};
  const native=new Set((DATA.keymap_editor?.standard_extra_owned||[])
    .filter(x=>activeModifiers.has(x.trigger)).flatMap(x=>x.kind==='ShiftAltGr'?['Shift','AltGr']:[x.kind]));
  const condition=k=>{
    const mode=native.has(k)?'':', "P"';
    if(k==='Win')return `(GetKeyState("LWin"${mode}) || GetKeyState("RWin"${mode}))`;
    if(k==='AltGr')return '(GetKeyState("LCtrl") && GetKeyState("RAlt"))';
    return `GetKeyState("${k}"${mode})`;
  };
  const keys=[...(match[1].match(/<\^>!|[<>]?[+^!#]/g)||[]).map(t=>symbols[t]),
    ...(match[3].match(/F(?:1[3-9]|2[0-4])/gi)||[])];
  return `#If ${[...new Set(keys)].map(condition).join(' && ')}\n${match[2]} & ${match[4]}::\n${HOTKEY_BODY_INDENT}\nreturn\n#If`;'''
    if html.count(old)!=1:raise RuntimeError('R16 hotkey scaffold signature changed')
    html=html.replace(old,new,1)
    old="  document.getElementById('addHotkeyCodeHint').textContent=t('ui.hotkey.new_hint');"
    new="  document.getElementById('addHotkeyCodeHint').textContent=t(document.getElementById('addHotkeyCode').value.startsWith('#If ')?'ui.hotkey.conditional_hint':'ui.hotkey.new_hint');"
    if html.count(old)!=1:raise RuntimeError('R16 hotkey hint signature changed')
    return html.replace(old,new,1)
