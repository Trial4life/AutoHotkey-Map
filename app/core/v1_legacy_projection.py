"""Literal v1 standard-map projections (including migrated F24).
A projection copies a dictionary to a prefix, not a native modifier.
Never delete shared outputs or change manual hotkeys as a side effect.
"""
from hashlib import sha256
import re
from core.project_transactions import TransactionError, _path
from core.v1_hotkey_operations import _builder_contract, _project_root, _read_source
from core.v1_keymap_outputs import REL, _active_keyboard
from map_engine import keymap_source
from core.project_write_adapter import commit_v1_changes
from core.fkey_trigger_identity import resolve_held_fkey

MAPS = {'ShiftMap':'Shift','AltGrMap':'AltGr','ShiftAltGrMap':'ShiftAltGr'}
FKEY = re.compile(r'F(?:1[3-9]|2[0-4])\Z')

def inspect_projections(lines, parser):
    """Only unambiguous literal bindings and literal reservations."""
    from core.v1_extra_standard_modifier import inspect_extra
    from core.v1_standard_shift_trigger import inspect_owned_shift_bindings
    owners=set(inspect_extra(lines))|set(inspect_owned_shift_bindings(lines))
    bindings=[]; policies=[]
    for i,line in enumerate(lines):
        if line.lstrip().startswith(';'):continue
        if 'Keymaps_LayerBindings.Push(' in line:
            m=parser.KEYMAP_CUSTOM_LINE_RE.fullmatch(line)
            if not m:raise TransactionError('Unrecognized layer binding')
            bindings.append((i,m))
        if 'Keymaps_BlockPolicies.Push(' in line:
            m=parser.KEYMAP_BLOCK_POLICY_RE.fullmatch(line)
            if not m:raise TransactionError('Unrecognized layer policy')
            policies.append((i,m))
    result={}
    for i,m in bindings:
        name,var,prefix,trigger=m.group('name','variable','prefix','layer')
        if name!=var or name not in MAPS or not FKEY.fullmatch(trigger) or prefix!=trigger+' & ' or trigger in owners:continue
        if sum(b.group('prefix')==prefix for _,b in bindings)!=1:continue
        if any('@keymaps-owned-block-policy: '+trigger in l for l in lines):continue
        matches=[(j,p) for j,p in policies if p.group('prefix')==prefix]
        if len(matches)>1:continue
        reserved=set();enabled=False
        if matches:
            _,p=matches[0]
            try:reserved=keymap_source._keymap_literal_reserved_keys(parser,lines,p.group('reserved'))
            except (ValueError,RuntimeError):continue
            enabled=p.group('enabled') is None or p.group('enabled').lower()=='true'
        result[trigger]={'map':name,'index':i,'binding':m,'policy':matches[0] if matches else None,'reserved':reserved,'enabled':enabled}
    return result


