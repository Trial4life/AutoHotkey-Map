"""Bounded, readable v2 conditional hotkeys; no opaque ownership metadata.

The browser submits held-key terms only. The file writer derives the app
scope and any managed layer name from pinned project sources. Arbitrary
manual expressions remain inventory-only.
"""
from __future__ import annotations
import re
from core.v1_conditional_hotkeys import FKEY, SYMBOLS, term, term_key, strictly_more_specific, CANONICAL
from core.v2_static_writer import KEY_EXPR, allowed_trigger
from core.project_transactions import TransactionError

APP = re.compile(r'''WinActive\s*\(\s*(?:"(?:ahk_exe [A-Za-z0-9][A-Za-z0-9 ._()+-]{0,125}\.exe|ahk_class [A-Za-z0-9_ .()+-]{1,125})"|'(?:ahk_exe [A-Za-z0-9][A-Za-z0-9 ._()+-]{0,125}\.exe|ahk_class [A-Za-z0-9_ .()+-]{1,125})')\s*\)\Z''', re.I)
# Native two-key combinations are not restricted to the old F13–F24
# functional-layer model. Use the same bounded literal vocabulary on both
# sides; keep historical multi-key shorthand separate below.
CHORD = re.compile(rf'({KEY_EXPR})\s*&\s*({KEY_EXPR})\Z',re.I)
SHORTHAND = re.compile(rf'((?:<\^>!|[<>]?[+^!#])*)({FKEY})((?:\s*&\s*{FKEY})*)\s*&\s*({KEY_EXPR})\Z',re.I)
LAYER = re.compile(r'AHKMapV2CustomIsActive\("([A-Za-z][A-Za-z0-9_]{0,30})"\)\Z')


def conjunction(expr):
    """Split only top-level &&; quotes/parentheses cannot escape a term."""
    result=[]; start=0; depth=0; quote=''; i=0
    while i<len(expr):
        c=expr[i]
        if quote:
            if c=='`':i+=2;continue
            if c==quote:quote=''
        elif c in ('"',"'"):quote=c
        elif c=='(':depth+=1
        elif c==')':
            depth-=1
            if depth<0:return []
        elif depth==0 and expr[i:i+2]=='&&':
            result.append(expr[start:i].strip());i+=2;start=i;continue
        i+=1
    if quote or depth:return []
    result.append(expr[start:].strip())
    return result if all(result) else []


def held_terms(parts):
    if not parts or len(parts)>12 or any(term_key(p) is None for p in parts):return None
    keys=[term_key(p) for p in parts]
    if len(keys)!=len(set(keys)):return None
    return tuple(CANONICAL[re.sub(r'\s+','',p).casefold()] for p in parts)


def scope_parts(expr):
    """Return base app, bounded terms, optional named runtime layer."""
    if not expr or expr=='Global':return 'Global',(),None
    parts=conjunction(expr)
    if not parts:return None
    base='Global'; layer=None; held=[]
    for p in parts:
        if APP.fullmatch(p) and base=='Global':base=p
        elif LAYER.fullmatch(p) and layer is None:layer=LAYER.fullmatch(p)[1]
        elif term_key(p):held.append(p)
        else:return None
    terms=held_terms(held) if held else ()
    return (base,terms,layer) if terms is not None else None


def supported_trigger(lhs):
    return isinstance(lhs,str) and bool(allowed_trigger(lhs) or re.fullmatch('[A-Za-z0-9]',lhs) or native_chord(lhs)
                or altgr_trigger(lhs))


def native_chord(lhs):
    m=CHORD.fullmatch(lhs) if isinstance(lhs,str) else None
    # Bare semicolon is a comment, and identical keys cannot form a chord.
    return bool(m and ';' not in m.groups() and m[1].casefold()!=m[2].casefold())


def altgr_trigger(lhs):
    # Native AltGr is valid v2 syntax. Keep the same bounded suffix vocabulary,
    # disallow a second Ctrl/Alt declaration and duplicate Shift/Win.
    if not isinstance(lhs,str) or '<^>!' not in lhs or lhs.count('<^>!')!=1:return False
    value=lhs.replace('<^>!','',1)
    m=re.fullmatch(r'((?:[<>]?[+#]){0,2})('+KEY_EXPR+r')',value,re.I)
    if not m:return False
    tokens=re.findall(r'[<>]?[+#]',m[1]);return len({t[-1] for t in tokens})==len(tokens)


def unwrap_editor(text):
    text=text.strip('\n');terms=()
    lines=text.split('\n')
    if lines and re.match(r'(?i)^\s*#HotIf\s+',lines[0]):
        expr=re.sub(r'(?i)^\s*#HotIf\s+','',lines[0])
        terms=held_terms(conjunction(expr))
        if not terms or len(lines)<3 or not re.fullmatch(r'(?i)\s*#HotIf\s*',lines[-1]):
            raise TransactionError('Hotkey body cannot contain directives or reserved markers')
        text='\n'.join(lines[1:-1])
    return text,terms


def normalize_chord(lhs,terms):
    m=SHORTHAND.fullmatch(lhs)
    if m and (m[1] or m[3]):
        if terms:raise TransactionError('Duplicate conditional hotkey modifiers')
        tokens=re.findall(r'<\^>!|[<>]?[+^!#]',m[1])
        terms=tuple(dict.fromkeys([term(SYMBOLS[t]) for t in tokens]+[term(k.upper()) for k in re.findall(FKEY,m[3],re.I)]))
        lhs=m[2].upper()+' & '+m[4]
    m=CHORD.fullmatch(lhs)
    if terms and (not m or not re.fullmatch(FKEY,m[1],re.I)):raise TransactionError('Held-key conditions require a custom F-key combination')
    if m:
        if m[1].casefold()==m[2].casefold() or any(term_key(t).casefold() in {m[1].casefold(),m[2].casefold()} for t in terms):
            raise TransactionError('Duplicate conditional hotkey key')
        prefix=m[1].upper() if re.fullmatch(r'f(?:[1-9]|1[0-9]|2[0-4])',m[1],re.I) else m[1]
        lhs=prefix+' & '+(m[2].lower() if re.fullmatch('[A-Za-z]',m[2]) else m[2])
    return lhs,terms


def compose(base,terms,layer=None):
    return ' && '.join(([base] if base!='Global' else [])+([f'AHKMapV2CustomIsActive("{layer}")'] if layer else [])+list(terms)) or 'Global'


def project_scope(context, layers):
    parts=scope_parts(context)
    if not parts:return context or 'Global',[],None
    base,terms,layer=parts
    trigger=next((f for f,n in layers.items() if n==layer),None) if layer else None
    if layer and not trigger:return context or 'Global',[],None
    return base,[term_key(t) for t in terms],trigger


def conditional_precedes(candidate,existing):
    a=scope_parts(candidate);b=scope_parts(existing)
    if not a or not b or a[0].casefold()!=b[0].casefold() or a[2]!=b[2]:return False
    return strictly_more_specific(a[1],b[1])
