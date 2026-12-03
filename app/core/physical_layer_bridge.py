"""Read-only inspection of retired physical chord adapters.

Canonical rendering remains solely for checking existing source identity.
No planner or launch-time regeneration remains. Modern remaps are independent.
"""
from __future__ import annotations
import re
import json
from core.project_transactions import TransactionError

MAIN='AHK/Main.ahk'
SOURCE='AHK/Features/MapPhysicalAliases.ahk'
CALL='AHKMap_RegisterPhysicalAliases()'
INCLUDE=r'#Include %A_ScriptDir%\Features\MapPhysicalAliases.ahk'
BEGIN='; @AHKMAP-PHYSICAL-ALIASES: begin'
END='; @AHKMAP-PHYSICAL-ALIASES: end'
HEADER='; AutoHotkey Map - derived physical aliases; do not hand edit.\n'
FKEY=r'F(?:1[3-9]|2[0-4])'
KEY=r'[A-Za-z0-9_]{1,80}'
# Bounded ordinary suffixes; never treat a second aliased F-key as a plain key.
SAFE_SUFFIX=re.compile(r'(?:[A-Za-z0-9]|Home|End|Enter|Space|Tab|Backspace|Esc|Up|Down|Left|Right|PgUp|PgDn|Insert|Delete|Numpad(?:[0-9]|Enter|Add|Sub|Mult|Div|Dot))\Z',re.I)
MARK=re.compile(r'; @AHKMAP-PHYSICAL-ALIAS: ('+KEY+r') ('+FKEY+r') (plain|custom|native) ('+KEY+r')')
CHORD=re.compile(r'('+FKEY+r')\s*&\s*('+KEY+r')',re.I)
MANAGED={SOURCE,'AHK/Features/KeymapsData.ahk','AHK/Features/MapV2VirtualInputs.ahk','AHK/Features/MapV2CustomLayers.ahk','AHK/Features/MapV2Modifiers.ahk','AHK/Features/MapV2CustomOutputs.ahk','AHK/Features/MapV2CustomBlock.ahk','AHK/Features/MapV2Outputs.ahk'}
UNSUPPORTED='Virtual target requires unsupported physical-state, contextual or dynamic hotkey semantics'


NATIVE_MARK=re.compile(r'; @AHKMAP-NATIVE-PREFIX: ('+FKEY+r') ('+KEY+r')')
AGGREGATE_MARK="; @AHKMAP-LOGICAL-SOURCES: "
MIXED_MARK=re.compile(r'; @AHKMAP-SHARED-DIRECT: ('+FKEY+r')')

# C14: exact writer-owned named maps only. Preserve the existing registration
# order, then retire the known prefix variants and dispatch once per suffix.
# No change to protected Keymaps, C9 native refresh or the v2 adapter.
def validate_aggregate(groups, rows, mixed):
    if not isinstance(groups,(list,tuple)) or not 1<=len(groups)<=12:
        raise TransactionError('Invalid logical source groups')
    seen=set();all_sources=set()
    from core.v1_virtual_source_c53 import VIRTUAL_SOURCES
    for g in groups:
        if not isinstance(g,dict) or set(g)!={'target','sources','actions','retire'}:raise TransactionError('Invalid logical source group')
        target=g['target'];src=g['sources'];actions=g['actions'];retire=g['retire']
        if not isinstance(target,str) or not re.fullmatch(FKEY,target) or target in seen:raise TransactionError('Invalid logical target')
        seen.add(target)
        if not isinstance(src,list) or not 2<=len(src)<=13 or any(not isinstance(x,str) for x in src) or src!=sorted(set(src),key=str.casefold) or target not in src or any(x not in VIRTUAL_SOURCES for x in src) or all_sources.intersection(src):raise TransactionError('Invalid logical sources')
        all_sources.update(src)
        if len(src)<3 and target not in mixed:raise TransactionError('Invalid single logical alias')
        if not isinstance(actions,list) or not isinstance(retire,list) or len(actions)>240 or len(retire)>240:raise TransactionError('Invalid logical suffix inventory')
        for item in actions+retire:
            if not isinstance(item,list) or len(item)!=2 or not isinstance(item[0],str) or not logical_key(item[0]) or item[1] not in ('output','chord','block'):raise TransactionError('Invalid logical suffix')
        if len({x[0].casefold() for x in actions})!=len(actions) or len({x[0].casefold() for x in retire})!=len(retire):raise TransactionError('Duplicate logical suffix')
        if any(x not in retire for x in actions):raise TransactionError('Logical suffix not retired')
        chords={s.casefold() for s,k in actions if k=='chord'}
        for source in src:
            if source==target:continue
            if {s.casefold() for a,t,k,s in rows if a==source and t==target}!=chords:raise TransactionError('Logical chord inventory mismatch')
    if any(s.casefold() in {a.casefold() for a in all_sources} for g in groups for s,k in g['actions']):raise TransactionError('Logical source and suffix overlap')


def logical_key(s):
    # The existing output editor may produce punctuation, localized letters,
    # or scan/VK names. Permit one literal key, never modifiers/expressions.
    return bool(re.fullmatch(KEY,s) or (len(s)==1 and s.isprintable() and s not in '"`%#^!+&*~$<>:;(){}[]'))


def render_aggregate(groups):
    def q(s):
        if not s.isascii():
            return '('+' . '.join('Chr('+str(ord(c))+')' for c in s)+')'
        return '"'+s.replace('`','``').replace('"','""')+'"'
    lines=['','; C14 aggregate logical sources (Probe 18).','AHKMap_LogicalInstall()','{',
           '    global AHKMap_LogicalHeld, AHKMap_LogicalOrder, AHKMap_LogicalActions, AHKMap_LogicalCaptured, AHKMap_LogicalReady, AHKMap_LogicalSerial, AHKMap_LogicalSourceTargets',
           '    global KeymapOutput','    AHKMap_LogicalHeld := {}','    AHKMap_LogicalSourceTargets := {}','    AHKMap_LogicalOrder := {}','    AHKMap_LogicalActions := {}','    AHKMap_LogicalCaptured := {}','    AHKMap_LogicalSerial := 0','    AHKMap_LogicalReady := false','    Hotkey, If']
    suffixes={}
    # Collect and validate first; failure cannot silently leave partial dispatch.
    for g in groups:
        t=g['target'];src=g['sources']
        for source in src:
            lines += [f'    AHKMap_LogicalHeld[{q(source)}] := 0',f'    AHKMap_LogicalSourceTargets[{q(source)}] := {q(t)}',f'    if GetKeyState({q(source)}, "P")','        throw Exception("Release shared layer sources before starting")']
        for key,kind in g['retire']:
            if kind=='output':lines += [f'    if (!IsObject(KeymapOutput) || !KeymapOutput.HasKey({q(t+" & "+key)}))','        throw Exception("Shared layer output ownership mismatch")']
            if kind=='chord':lines += [f'    if !IsLabel({q(t+" & "+key)})','        throw Exception("Shared layer requires an original callable label")']
            for source in src:
                lines += [f'    AHKMap_LogicalRetire({q(source+" & "+key)}, {str(kind=="block").lower()})']
        for key,kind in g['actions']:
            canonical=key.casefold();suffixes.setdefault(canonical,[key,True]);suffixes[canonical][1] &= kind=='block'
            lines += [f'    if !AHKMap_LogicalActions.HasKey({q(canonical)})',f'        AHKMap_LogicalActions[{q(canonical)}] := {{}}',f'    AHKMap_LogicalActions[{q(canonical)}][{q(t)}] := {{kind: {q(kind)}, label: {q(t+" & "+key)}}}']
    for g in groups:
        for source in g['sources']:
            lines += [f'    AHKMap_LogicalRegisterSource({q(source)}, {q(g["target"])})']
    for canonical,(key,optional) in suffixes.items():
        lines += [f'    AHKMap_LogicalRegisterSuffix({q(canonical)}, {q(key)}, {str(optional).lower()})']
    lines += ['    Hotkey, If','    AHKMap_LogicalReady := true','}']
    lines += LOGICAL_AHK.strip('\n').splitlines()
    return lines


LOGICAL_AHK=r'''
AHKMap_LogicalRetire(hk, optional)
{
    Hotkey, %hk%, Off, UseErrorLevel
    ; Protected blocker skips unsupported key names; mirror that exception.
    if (ErrorLevel && !(optional && (ErrorLevel = 2 || ErrorLevel = 5 || ErrorLevel = 6)))
        throw Exception("Could not retire shared layer prefix", -1, hk)
}
AHKMap_LogicalRegisterSource(source, target)
{
    Hotkey, If
    down := "*" source
    up := down " Up"
    fn := Func("AHKMap_LogicalSourceDown").Bind(source, target)
    Hotkey, %down%, %fn%, On I1 UseErrorLevel
    if (ErrorLevel)
        throw Exception("Shared source down registration failed", -1, down)
    fn := Func("AHKMap_LogicalSourceUp").Bind(source, target)
    Hotkey, %up%, %fn%, On I1 UseErrorLevel
    if (ErrorLevel)
        throw Exception("Shared source up registration failed", -1, up)
}
AHKMap_LogicalRegisterSuffix(key, literal, optional)
{
    global AHKMap_LogicalCaptured
    if GetKeyState(literal, "P")
        throw Exception("Release shared layer suffix before starting", -1, literal)
    AHKMap_LogicalCaptured[key] := 0
    predicate := Func("AHKMap_LogicalEligible").Bind(key)
    Hotkey, If, %predicate%
    down := "*" literal
    up := down " Up"
    fn := Func("AHKMap_LogicalSuffixDown").Bind(key)
    Hotkey, %down%, %fn%, On I1 UseErrorLevel
    if (ErrorLevel = 2 && optional)
        return
    if (ErrorLevel)
        throw Exception("Shared suffix down registration failed", -1, down)
    fn := Func("AHKMap_LogicalSuffixUp").Bind(key)
    Hotkey, %up%, %fn%, On I1 UseErrorLevel
    if (ErrorLevel)
        throw Exception("Shared suffix up registration failed", -1, up)
}
AHKMap_LogicalSourceDown(source, target, ignored := "")
{
    global AHKMap_LogicalHeld, AHKMap_LogicalOrder, AHKMap_LogicalSerial
    Critical
    if AHKMap_LogicalHeld[source]
        return
    AHKMap_LogicalSerial += 1
    AHKMap_LogicalHeld[source] := AHKMap_LogicalSerial
    AHKMap_LogicalOrder[target] := AHKMap_LogicalSerial
}
AHKMap_LogicalSourceUp(source, target, ignored := "")
{
    global AHKMap_LogicalHeld, AHKMap_LogicalOrder
    Critical
    AHKMap_LogicalHeld[source] := 0
    ; Each target's source list is generated in the canonical installer.
    AHKMap_LogicalRecount(target)
}
AHKMap_LogicalRecount(target)
{
    global AHKMap_LogicalHeld, AHKMap_LogicalOrder, AHKMap_LogicalSourceTargets
    newest := 0
    for source, owner in AHKMap_LogicalSourceTargets
        if (owner = target && AHKMap_LogicalHeld[source] > newest)
            newest := AHKMap_LogicalHeld[source]
    AHKMap_LogicalOrder[target] := newest
}
AHKMap_LogicalPick(key)
{
    global AHKMap_LogicalOrder, AHKMap_LogicalActions
    newest := 0
    result := ""
    for target, order in AHKMap_LogicalOrder
        if (order > newest && AHKMap_LogicalActions[key].HasKey(target)) {
            newest := order
            result := AHKMap_LogicalActions[key][target]
        }
    return result
}
AHKMap_LogicalEligible(key, ignored := "")
{
    global AHKMap_LogicalReady, AHKMap_LogicalCaptured
    return AHKMap_LogicalReady && (AHKMap_LogicalCaptured[key] || IsObject(AHKMap_LogicalPick(key)))
}
AHKMap_LogicalSuffixDown(key, ignored := "")
{
    global AHKMap_LogicalCaptured, KeymapOutput
    Critical
    if AHKMap_LogicalCaptured[key]
        return
    action := AHKMap_LogicalPick(key)
    if !IsObject(action)
        return
    AHKMap_LogicalCaptured[key] := true
    if (action.kind = "output") {
        output := KeymapOutput[action.label]
        SendLevel, 0
        SendRaw, %output%
    } else if (action.kind = "chord") {
        label := action.label
        SendLevel, 0
        Critical, Off
        Gosub, %label%
    }
}
AHKMap_LogicalSuffixUp(key, ignored := "")
{
    global AHKMap_LogicalCaptured
    Critical
    AHKMap_LogicalCaptured[key] := false
}
'''


def render(family, rows, native_rows=(), *, mixed_targets=(), aggregate=(), _legacy=False, _legacy_alias=False):
    rows=sorted(rows,key=lambda r:(r[0].casefold(),r[3].casefold()))
    native_rows=sorted(set(native_rows),key=lambda r:(r[0],r[1].casefold()))
    mixed_targets=sorted(set(mixed_targets))
    if (family not in ('v1','v2') or not (rows or native_rows or mixed_targets or aggregate) or len(rows)>120 or len(native_rows)>120
            or ((native_rows or mixed_targets or aggregate) and family!='v1') or len(mixed_targets)>12
            or any(not re.fullmatch(FKEY,t) for t in mixed_targets)):
        raise TransactionError('Invalid physical alias bridge')
    seen=set();groups={}
    for source,target,kind,suffix in rows:
        if (kind=='native' and family!='v1') or not MARK.fullmatch(f'; @AHKMAP-PHYSICAL-ALIAS: {source} {target} {kind} {suffix}') or (source.casefold(),suffix.casefold()) in seen:
            raise TransactionError('Invalid or duplicate physical alias chord')
        seen.add((source.casefold(),suffix.casefold()))
        if groups.setdefault(source,(target,kind))!=(target,kind):raise TransactionError('Ambiguous physical alias group')
    lines=[HEADER.rstrip('\n'),f'; family: {family}']
    lines += [f'; @AHKMAP-PHYSICAL-ALIAS: {s} {t} {k} {x}' for s,t,k,x in rows]
    for trigger,suffix in native_rows:
        marker=f'; @AHKMAP-NATIVE-PREFIX: {trigger} {suffix}'
        if not NATIVE_MARK.fullmatch(marker):raise TransactionError('Invalid native prefix bridge')
        lines.append(marker)
    lines += [f'; @AHKMAP-SHARED-DIRECT: {t}' for t in mixed_targets]
    if aggregate:
        validate_aggregate(aggregate,rows,mixed_targets)
        lines.append(AGGREGATE_MARK+json.dumps(aggregate,ensure_ascii=True,separators=(',',':'),sort_keys=True))
    if family=='v1':
        lines += ['AHKMap_PhysicalAliasNoop()','{','    return','}',CALL,'{','    Hotkey, If']
        for source,(target,kind) in groups.items():
            # Native modifier callbacks already own source down/up. Do not overwrite them.
            if kind=='native':continue
            for suffix in ('',' Up'):
                lines += [f'    Hotkey, *{source}{suffix}, AHKMap_PhysicalAliasNoop, On I1 UseErrorLevel', '    if (ErrorLevel)', '        throw Exception("Physical alias registration failed")']
        for source,target,kind,suffix in rows:
            lines += [f'    Hotkey, {"~" if kind=="native" else ""}{source} & {suffix}, {target} & {suffix}, On I0 UseErrorLevel','    if (ErrorLevel)','        throw Exception("Physical alias chord registration failed")']
        # Update only the tilde behavior of an existing global variant;
        # omitting Label preserves the registered handler. The standalone
        # non-tilde *F hotkey still suppresses the original F-key event.
        for trigger,suffix in native_rows:
            lines += [f'    Hotkey, ~{trigger} & {suffix}, , UseErrorLevel','    if (ErrorLevel)','        throw Exception("Native prefix registration failed")']
        refresh={t:t for t,_ in native_rows}
        if not _legacy_alias:
            refresh.update({source:target for source,(target,kind) in groups.items() if kind=='native'})
        if refresh and not _legacy:
            # Probe 14: tilde alone can leave AHK's prefix dispatch tables stale.
            # Refresh only known-enabled direct callbacks owned by Keymaps_Init,
            # once per trigger, after ALL tilde updates. Never toggle a user chord.
            lines += ['    ; Refresh only the runtime-owned direct down callbacks.',
                      '    global Keymaps_VirtualDownByHotkey, Keymaps_VirtualUpByHotkey, Keymaps_VirtualUpToDown']
            for source,trigger in sorted(refresh.items()):
                down=f'*{source}';up=f'{down} Up'
                lines += [f'    if (!IsObject(Keymaps_VirtualDownByHotkey) || !IsObject(Keymaps_VirtualUpByHotkey) || !IsObject(Keymaps_VirtualUpToDown) || Keymaps_VirtualDownByHotkey["{down}"] != "{trigger}" || Keymaps_VirtualUpByHotkey["{up}"] != "{trigger}" || Keymaps_VirtualUpToDown["{up}"] != "{down}")',
                          '        throw Exception("Native prefix callback ownership mismatch")',
                          f'    if GetKeyState("{source}", "P")',
                          '        throw Exception("Release native layer trigger before starting")']
            for trigger in sorted(refresh):
                for state in ('Off','On'):
                    lines += [f'    Hotkey, *{trigger}, {state}, UseErrorLevel',
                              '    if (ErrorLevel)',
                              f'        throw Exception("Native prefix callback refresh {state} failed")']
        if aggregate:lines.append('    AHKMap_LogicalInstall()')
        lines += ['}']
        if aggregate:lines += render_aggregate(aggregate)
    else:
        lines += ['AHKMap_PhysicalAliasNoop(*) {','    return','}',CALL+' {','    HotIf()']
        for source,(target,kind) in groups.items():
            for suffix in ('',' Up'):
                action=f'"*{target}{suffix}"' if kind=='custom' else 'AHKMap_PhysicalAliasNoop'
                lines.append(f'    Hotkey("*{source}{suffix}", {action}, "On I1")')
        for source,target,kind,suffix in rows:
            lines.append(f'    Hotkey("{source} & {suffix}", "{target} & {suffix}", "On I0")')
        lines += ['}']
    return ('\n'.join(lines)+'\n').encode('utf-8')


def parse(blob,family):
    try: text=blob.decode('utf-8')
    except UnicodeError as exc:raise TransactionError('Invalid physical alias bridge encoding') from exc
    rows=[m.groups() for line in text.splitlines() if (m:=MARK.fullmatch(line))]
    native_rows=[m.groups() for line in text.splitlines() if (m:=NATIVE_MARK.fullmatch(line))]
    # Exact C8 canonical helpers remain readable for transactional regeneration
    # after import/snapshot restore. Launch verification still requires C9 bytes.
    mixed=[m[1] for line in text.splitlines() if (m:=MIXED_MARK.fullmatch(line))]
    markers=[l[len(AGGREGATE_MARK):] for l in text.splitlines() if l.startswith(AGGREGATE_MARK)]
    if len(markers)>1:raise TransactionError('Duplicate logical source marker')
    try: aggregate=json.loads(markers[0]) if markers else ()
    except ValueError as exc:raise TransactionError('Invalid logical source marker') from exc
    canonical=render(family,rows,native_rows,mixed_targets=mixed,aggregate=aggregate)
    legacy=() if mixed or aggregate else (render(family,rows,native_rows,_legacy=True),render(family,rows,native_rows,_legacy_alias=True))
    if blob not in (canonical,*legacy):
        raise TransactionError('Managed physical alias bridge changed manually')
    return rows
