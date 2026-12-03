"""Read-only literal v1 blocker metadata for existing collision checks.

Shared policy editing, reservation inventory and rewrite preflight are retired.
"""
from __future__ import annotations
import re
from core.project_transactions import TransactionError

# Legacy default is a generic exclusion vocabulary, not personalized data.
DEFAULT_TOKENS = (
    '|'.join('F'+str(n) for n in range(1,25)) +
    '|Ctrl|LCtrl|RCtrl|Shift|LShift|RShift|Alt|LAlt|RAlt|LWin|RWin' +
    '|Tab|Enter|Backspace|Esc|Up|Down|Left|Right|Home|End|PgUp|PgDn' +
    '|Insert|Delete|PrintScreen|Pause|CtrlBreak|CapsLock|NumLock|ScrollLock|AppsKey|Sleep|NumpadEnter' +
    '|NumpadIns|NumpadEnd|NumpadDown|NumpadPgDn|NumpadLeft|NumpadClear|NumpadHome' +
    '|NumpadUp|NumpadDel|NumpadRight|NumpadPgUp'
)
ENABLED = re.compile(r'^    ; @keymaps-shared-block-enabled: (true|false)$')
RESERVED = re.compile(r'^    ; @keymaps-shared-block-reserved: ([A-Za-z0-9_|]*)$')
OWNED = re.compile(r'^    ; @keymaps-owned-block-policy: (F(?:1[3-9]|2[0-4]))$')
ORIGIN = re.compile(r'^    ; @keymaps-shared-block-origin: (auto|explicit)$')


def _tokens(text):
    values = text.split('|') if text else []
    if (len(values)>150 or len(text)>2048 or any(not re.fullmatch(r'[A-Za-z0-9_]+',v) for v in values)
            or len({v.casefold() for v in values})!=len(values)):
        raise TransactionError('Invalid shared blocker exclusion vocabulary')
    return values


def _setting(lines):
    markers_a=[(i,ENABLED.fullmatch(line)) for i,line in enumerate(lines)
               if '@keymaps-shared-block-enabled:' in line]
    markers_b=[(i,RESERVED.fullmatch(line)) for i,line in enumerate(lines)
               if '@keymaps-shared-block-reserved:' in line]
    if len(markers_a)>1 or len(markers_b)>1 or any(not m for _,m in markers_a+markers_b) or bool(markers_a)!=bool(markers_b):
        raise TransactionError('Ambiguous shared layer-block metadata')
    if markers_a and markers_b and markers_b[0][0]!=markers_a[0][0]+1:
        raise TransactionError('Shared blocker markers must be adjacent')
    markers_c=[(i,ORIGIN.fullmatch(line)) for i,line in enumerate(lines)
               if '@keymaps-shared-block-origin:' in line]
    if (len(markers_c)>1 or any(not m for _,m in markers_c) or
        (markers_c and (not markers_b or markers_c[0][0]!=markers_b[0][0]+1))):
        raise TransactionError('Ambiguous shared blocker origin')
    if markers_a:
        values=markers_b[0][1].group(1)
        _tokens(values)
        positions={markers_a[0][0],markers_b[0][0]}
        if markers_c:positions.add(markers_c[0][0])
        return markers_a[0][1].group(1)=='true',values,positions
    _tokens(DEFAULT_TOKENS)
    # C73: a brand-new project with no explicit setting starts OFF.
    # Legacy projects containing owned policy rows are inspected separately.
    return False,DEFAULT_TOKENS,set()


def _owned_rows(lines,parser):
    """Return validated policy triple indices, keyed by physical F-trigger."""
    owned={}
    for i,line in enumerate(lines):
        if '@keymaps-owned-block-policy:' not in line:
            continue
        marker=OWNED.fullmatch(line)
        if not marker or i+2>=len(lines):
            raise TransactionError('Noncanonical owned blocker marker')
        trigger=marker.group(1)
        if trigger in owned:raise TransactionError('Duplicate owned blocker')
        variable='Keymaps_Reserved'+trigger
        a=parser._KEYMAP_RESERVE_ASSIGNMENT_RE.fullmatch(lines[i+1])
        p=parser.KEYMAP_BLOCK_POLICY_RE.fullmatch(lines[i+2])
        if (not a or a.group('var')!=variable or a.group('op')!=':=' or a.group('tail')
            or not p or p.group('reserved')!=variable or p.group('prefix')!=trigger+' & '):
            raise TransactionError('Unrecognized owned blocker syntax')
        # No external references to writer-owned variables, in this same source.
        symbol=re.compile(r'\b'+re.escape(variable)+r'\b',re.I)
        if any(symbol.search(text) for j,text in enumerate(lines) if j not in (i+1,i+2)):
            raise TransactionError('Owned reservation referenced by another expression')
        owned[trigger]=(i,a,p)
    return owned
