"""C53: additions to virtual input SOURCE vocabulary without modifying legacy builder.

Pause does not reliably produce key-up: only the one-shot Fxx bridge is permitted.
Runtime and UI must never advertise Pause as a held custom-layer prefix.
"""
# Dedicated named keyboard keys with a normal down/up contract. Do not
# advertise character/output keys, native modifiers, primary editing keys,
# CapsLock/NumLock, Pause/Sleep, mouse controls or unknown custom tokens.
SPECIAL_SOURCES = frozenset({'PrintScreen', 'ScrollLock', 'Pause', 'AppsKey',
    'Up', 'Down', 'Left', 'Right', 'Media_Play_Pause', 'Media_Stop',
    'Media_Next', 'Media_Prev', 'Volume_Mute', 'Volume_Up', 'Volume_Down',
    'Browser_Back', 'Browser_Forward', 'Browser_Refresh', 'Browser_Stop',
    'Browser_Search', 'Browser_Favorites', 'Browser_Home',
    'Launch_Mail', 'Launch_Media', 'Launch_App1', 'Launch_App2',
    *(f'F{i}' for i in range(13,25))})
VIRTUAL_SOURCES = frozenset({'Home','End','PgUp','PgDn','Insert','Delete',
    *(f'F{i}' for i in range(1,13))}) | (SPECIAL_SOURCES - {'Pause'})
ONE_SHOT_SOURCES = frozenset({'Pause'})

def preview_extend_sources(builder):
    current = builder.VIRTUAL_INPUT_SOURCES
    if not isinstance(current, set) or not {'F12','Home','Delete'}.issubset(current):
        raise RuntimeError('Unexpected legacy virtual-input source contract')
    builder.VIRTUAL_INPUT_SOURCES = current | SPECIAL_SOURCES


def shared_named_targets(builder, lines):
    """A custom map dispatches by the physical prefix, without sending a held F.
    Only exact writer-owned named map bindings qualify for shared sources.
    """
    named={x['map'] for x in builder.keymap_named_layer_definitions(lines)}
    from collections import Counter
    all_bindings=Counter(); candidates=set()
    for line in lines:
        m=builder.KEYMAP_CUSTOM_LINE_RE.fullmatch(line)
        if not m:continue
        t=m.group('layer')
        if m.group('prefix')!=t+' & ':continue
        all_bindings[t]+=1
        if m.group('name') in named and m.group('variable')==m.group('name') and t in {f'F{i}' for i in range(13,25)}:
            candidates.add(t)
    from core.v1_extra_standard_modifier import inspect_extra
    return {t for t in candidates if all_bindings[t]==1 and t not in inspect_extra(lines)}


def extend_shared_alias_parser(builder):
    """Keep the original strict parser for ordinary projects; validate each
    record with that parser if the sole issue is a repeated logical target.
    Source uniqueness, canonical grammar, bounded size and no chains remain.
    """
    original=builder.parse_virtual_inputs
    def parse(lines):
        try:return original(lines)
        except ValueError as exc:
            if str(exc)!='Alias AHK duplicato.':raise
        start=[i for i,l in enumerate(lines) if l.strip()==builder.VIRTUAL_INPUT_BEGIN.strip()]
        end=[i for i,l in enumerate(lines) if l.strip()==builder.VIRTUAL_INPUT_END.strip()]
        if len(start)!=1 or len(end)!=1 or start[0]>=end[0]:raise ValueError('Invalid shared alias markers')
        block=lines[start[0]:end[0]+1];records=[]
        if len(block)<5 or len(block)>16:raise ValueError('Invalid shared alias count')
        for row in block[3:-1]:
            records.extend(original(block[:3]+[row]+block[-1:]))
        if len({a['physical'] for a in records})!=len(records) or len({a['source'].casefold() for a in records})!=len(records):
            raise ValueError('Alias AHK duplicato.')
        from collections import Counter
        counts=Counter(a['target'] for a in records)
        if any(counts[a['target']]>1 and a['source'] not in VIRTUAL_SOURCES for a in records) or not {t for t,n in counts.items() if n>1}<=shared_named_targets(builder,lines) or set(t.casefold() for t in counts)&{a['source'].casefold() for a in records}:
            raise ValueError('Alias AHK duplicato.')
        return records
    builder.parse_virtual_inputs=parse
