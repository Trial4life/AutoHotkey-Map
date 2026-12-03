"""Read-only recognition of canonical retired v2 blocker sources.

Retain exact byte validation for source inventory; no editor or repair path.
"""
from __future__ import annotations
import base64, json, re
from core.project_transactions import TransactionError
from core.v2_custom_layers import NAME
from core.v2_output_identity import SCAN_CODES
from core.character_output_keys import TOKEN
from core.v2_exception_keys import key_pair

SOURCE='AHK/Features/MapV2CustomBlock.ahk'
MAIN='AHK/Main.ahk'
INCLUDE='#Include %A_ScriptDir%\\Features\\MapV2CustomBlock.ahk'
HEADER='; AutoHotkey Map v2 - managed custom unassigned combinations (do not hand edit).\n'
MANIFEST='; @AHKMAP-V2-CUSTOM-BLOCK-MANIFEST: '
HASH=re.compile(r'[a-fA-F0-9]{64}\Z')
KBD=re.compile(r'[A-Za-z0-9_.-]{1,80}\Z')
PID=re.compile(r'[A-Za-z0-9_.-]{1,80}\Z')
SCAN=re.compile(r'sc[0-9a-f]{3}\Z')


def _validate_manifest(data):
    if (not isinstance(data,dict) or type(data.get('schema')) is not int
        or data['schema'] not in (1,2,3) or type(data.get('enabled')) is not bool
        or not isinstance(data.get('keyboard_id'),str) or not KBD.fullmatch(data['keyboard_id'])
        or not isinstance(data.get('layout_sha256'),str) or not HASH.fullmatch(data['layout_sha256'])
        or type(data.get('keys')) is not list
        or type(data.get('exceptions')) is not list
        or type(data.get('layers')) is not list or type(data.get('assigned')) is not list
        or len(data['layers'])>12 or len(data['assigned'])>40):
        raise TransactionError('Invalid custom block manifest')
    is_v2=data['schema'] in (2,3)
    fields={'schema','enabled','keyboard_id','layout_sha256','exceptions','keys','layers','assigned'}
    if is_v2:fields.add('partial_exceptions')
    if set(data)!=fields or len(data['keys'])>(150 if is_v2 else 60):
        raise TransactionError('Invalid custom block schema')
    def check_unique(items):
        if items!=sorted(items) or len(items)!=len({json.dumps(x) for x in items}):
            raise TransactionError('Noncanonical duplicate custom block rows')
    for field in ('keys','exceptions','layers','assigned')+ (('partial_exceptions',) if is_v2 else ()):
        check_unique(data[field])
    for row in data['keys']:
        if not isinstance(row,list) or len(row) not in ((2,3) if is_v2 else (2,)):
            raise TransactionError('Invalid custom block key row')
        if is_v2:
            pair=key_pair(row[0]) if isinstance(row[0],str) else None
            normal=(pair is not None and row ==
                    [row[0],pair[0]]+([pair[1]] if pair[1] else []))
            # C73 direct F13..F24: validity is also pinned to the active
            # layout by _inspect's exact manifest comparison. No arbitrary
            # modifier names, labels or dynamic AHK syntax are accepted.
            direct=(len(row)==2 and isinstance(row[0],str) and
                    re.fullmatch(r'[A-Za-z0-9_.-]{1,80}',row[0]) and
                    isinstance(row[1],str) and re.fullmatch(r'F(?:1[3-9]|2[0-4])',row[1]))
            custom=(len(row)==2 and isinstance(row[0],str) and PID.fullmatch(row[0]) and isinstance(row[1],str) and TOKEN.fullmatch(row[1]) and key_pair(row[0]) is None)
            if not (normal or direct or custom):
                raise TransactionError('Invalid v2 exception physical identity')
        elif (not isinstance(row[0],str) or row[0] not in SCAN_CODES
              or row[1]!='sc'+SCAN_CODES[row[0]].lower()):
            raise TransactionError('Invalid custom block physical key')
    eligible={row[0] for row in data['keys']}
    if is_v2:
        grouped={}
        for row in data['keys']:
            for token in row[1:]:grouped.setdefault(token.casefold(),[]).append(row)
        for token,rows in grouped.items():
            if len(rows)<2:continue
            if (not re.fullmatch(r'f(?:1[3-9]|2[0-4])',token) or
                any(len(row)!=2 for row in rows) or
                len({row[0] in data['exceptions'] for row in rows})!=1):
                raise TransactionError('Duplicated direct F keys require one shared block state')
    if any(type(k) is not str or k not in eligible for k in data['exceptions']):
        raise TransactionError('Unknown custom block exception')
    if is_v2:
        partial=data['partial_exceptions']
        possible_partial={row[0] for row in data['keys'] if len(row)==3}
        # NumLock-OFF aliases are always excluded by this engine (same as v1).
        if (set(partial)!=(possible_partial-set(data['exceptions']))
            or set(data['exceptions']) & set(partial)):
            raise TransactionError('Invalid partial NumLock exceptions')
    for name in data['layers']:
        if not isinstance(name,str) or not NAME.fullmatch(name):
            raise TransactionError('Invalid custom block layer name')
    possible={row[1] for row in data['keys']}
    for row in data['assigned']:
        if (type(row) is not list or len(row)!=2 or row[0] not in data['layers']
            or not isinstance(row[1],str) or not (SCAN.fullmatch(row[1]) or (is_v2 and TOKEN.fullmatch(row[1])))
            or row[1] not in (({'sc'+k.lower() for k in SCAN_CODES.values()}|possible) if is_v2 else possible)):
            raise TransactionError('Invalid custom block output exemption')

def _render(data:dict)->bytes:
    _validate_manifest(data)
    wire=json.dumps(data,sort_keys=True,ensure_ascii=True,separators=(',',':')).encode('ascii')
    encoded=base64.urlsafe_b64encode(wire).decode('ascii').rstrip('=')
    lines=[HEADER, MANIFEST+encoded+'\n','#InputLevel 0\n',
           'AHKMapV2CustomBlockUnassigned(key) {\n',
           '    global AHKMapV2CustomHeld\n',
           '    active := false\n',
           '    for _, layerName in AHKMapV2CustomHeld {\n',
           '        active := true\n']
    by_name={n:[] for n in data['layers']}
    for name,key in data['assigned']:by_name[name].append(key)
    for name in data['layers']:
        output_keys=by_name[name]
        if not output_keys:continue
        expression=' || '.join('key = "'+key+'"' for key in output_keys)
        lines.extend([f'        if layerName = "{name}" && ({expression})\n',
                      '            return false\n'])
    lines.extend(['    }\n','    return active\n','}\n'])
    if data['enabled']:
        emitted=set()
        for row in data['keys']:
            physical,key=row[:2]
            if physical in data['exceptions'] or key.casefold() in emitted:continue
            emitted.add(key.casefold())
            # Schema 2 explicitly treats alternate NumLock-OFF names as
            # reserved; the NumLock-ON spelling is blockable (partial).
            lines.extend([f'#HotIf AHKMapV2CustomBlockUnassigned("{key}")\n',
                          f'$*{key}:: {{\n','    return\n','}\n','#HotIf\n'])
    return ''.join(lines).encode('utf-8')


def parse_v2_custom_block_source(blob:bytes)->dict:
    if len(blob)>128*1024:
        raise TransactionError('Managed custom block source exceeds limit')
    try:
        text=blob.decode('utf-8')
        beginning=HEADER+MANIFEST
        if not text.startswith(beginning):raise ValueError()
        line=text[len(beginning):].split('\n',1)[0]
        if len(line)>12000 or not re.fullmatch(r'[A-Za-z0-9_-]+',line):raise ValueError()
        raw=base64.urlsafe_b64decode(line+'='*(-len(line)%4))
        data=json.loads(raw.decode('ascii'))
        if _render(data)!=blob:raise ValueError()
        return data
    except (UnicodeError,ValueError,TypeError,KeyError,json.JSONDecodeError) as exc:
        raise TransactionError('Unrecognized or hand-edited v2 custom blocker source') from exc
