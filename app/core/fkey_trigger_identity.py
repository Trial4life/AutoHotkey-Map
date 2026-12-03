"""C67: resolve a held F13-F24 trigger to either one direct AHK input or
one writer-owned virtual alias, never to both. No source writes in this module.

A keyboard layout describes the AHK input expected from the hardware; changing
that field does not program the physical keyboard to emit a new key event.
"""
from __future__ import annotations
import re
from core.project_transactions import TransactionError

FKEY=re.compile(r'F(?:1[3-9]|2[0-4])\Z')

def resolve_held_fkey(keys: list[dict], aliases: list[dict], physical: str, trigger: str) -> str:
    if not isinstance(trigger,str) or not FKEY.fullmatch(trigger):
        raise TransactionError('Only F13-F24 may be held layer triggers')
    selected=[k for k in keys if isinstance(k,dict) and
              k.get('configurable') is not False and k.get('physical_id')==physical]
    if len(selected)!=1:
        raise TransactionError('Physical F-key source is missing or ambiguous')
    original=selected[0].get('input')
    if not isinstance(original,str) or original=='Pause':
        raise TransactionError('Unsupported held F-key source')
    direct=[k for k in keys if isinstance(k,dict) and k.get('configurable') is not False
            and k.get('input')==trigger]
    targets=[a for a in aliases if a.get('target')==trigger]
    # A direct F13 cannot coexist with an F13 virtual target, and a physical
    # key remapped by the virtual bridge cannot also be treated as direct.
    if original==trigger:
        # A direct F13 is one logical AHK event, even if several distinct
        # physical keys emit it. Alias overlap is still forbidden: virtual
        # releases and direct hardware releases cannot be disambiguated.
        if (not direct or targets or any(a.get('physical') in {k.get('physical_id') for k in direct}
                                      or a.get('source')==trigger for a in aliases)):
            raise TransactionError('Direct F-key overlaps a virtual alias')
        return 'direct'
    if sum(isinstance(k,dict) and k.get('configurable') is not False and
           k.get('input')==original for k in keys)!=1:
        raise TransactionError('Virtual source token is not unique in the active keyboard')
    matched=[a for a in aliases if a.get('physical')==physical and
             a.get('source')==original and a.get('target')==trigger]
    if len(matched)!=1 or len(targets)!=1 or direct:
        raise TransactionError('F-key is neither a unique direct input nor a verified virtual alias')
    return 'alias'
