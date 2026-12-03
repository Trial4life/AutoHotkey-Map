"""C34: bounded global v2 static-hotkey overlap, including source-side flags.

Managed editor input is intentionally narrower than the source index. A manual
hotkey written with ~ (pass-through), $ (hook) or * (wildcard) can still occupy
the physical combination of a managed trigger. The flags cannot make such a
collision disappear. Unknown expressions remain outside this static index.
"""
from __future__ import annotations
import re
from core.v2_static_writer import KEY_EXPR, allowed_trigger
from core.v2_output_identity import hotkey_identity_set

_KEY = re.compile(KEY_EXPR + r'$', re.IGNORECASE)
_MOD = re.compile(r'([<>]?)([\^!+#])')
_ALL = frozenset(('L', 'R'))
_FLAGS = frozenset('~$*')


def _parts(trigger: str, aliases=None):
    if not isinstance(trigger, str) or not trigger:
        return None
    pos = 0
    while pos < len(trigger)-1 and trigger[pos] in _FLAGS:
        pos += 1
    flags = trigger[:pos]
    if len(flags) != len(set(flags)):
        return None
    raw = trigger[pos:]
    # Source-only bare A-Z and 0-9 may be created by the E3 file writer. They are
    # still intentionally unsupported by the legacy C17 *managed* writer,
    # but MUST participate in duplicate/overlap checks like manual labels.
    if not allowed_trigger(raw):
        if not re.fullmatch(r'[A-Z0-9]',raw,re.I) and (not flags or not _KEY.fullmatch(raw)):
            return None
    key = _KEY.search(raw)
    if key is None:
        return None
    head = raw[:key.start()]
    symbols = _MOD.findall(head)
    if ''.join(side + mod for side, mod in symbols) != head:
        return None
    return (hotkey_identity_set(key.group(),aliases),
            {mod: (_ALL if not side else frozenset(('L' if side == '<' else 'R',)))
             for side, mod in symbols}, '*' in flags)


def static_global_overlap(first: str, second: str, aliases=None) -> bool:
    """Prove overlap for literal global definitions; wildcard is conservative.

    For a wildcard hotkey, AHK permits extra modifiers. Since side effects and
    hook ordering may vary, *two indexed bindings with an identical supported
    key suffix are conservatively treated as overlapping* if either uses *.
    In particular this refuses writes rather than guessing when the wildcard
    is present in manually maintained code.
    """
    from core.v2_conditional_hotkeys import CHORD, altgr_trigger
    def chord_parts(value):
        match=CHORD.fullmatch(value.lstrip('~*$'))
        return (hotkey_identity_set(match[1],aliases),hotkey_identity_set(match[2],aliases)) if match else None
    ca,cb=chord_parts(first),chord_parts(second)
    if ca or cb:return bool(ca and cb and ca[0]&cb[0] and ca[1]&cb[1])
    if altgr_trigger(first) or altgr_trigger(second):
        if not (altgr_trigger(first) and altgr_trigger(second)):return False
        first=first.replace('<^>!','');second=second.replace('<^>!','')
    a, b = _parts(first,aliases), _parts(second,aliases)
    if a is None or b is None:
        return False
    key_a, mods_a, wildcard_a = a
    key_b, mods_b, wildcard_b = b
    if not key_a.intersection(key_b):
        return False
    if wildcard_a or wildcard_b:
        return True
    return (mods_a.keys() == mods_b.keys()
            and all(mods_a[mod] & mods_b[mod] for mod in mods_a))
