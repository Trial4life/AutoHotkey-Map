"""C52 — bounded native Ctrl/Win/AltGr/Shift+AltGr virtual triggers (AHK v1.1).

No reinterpretation of legacy manual layers. Only a literal, source-owned
registry is writable; runtime compatibility is strictly hash-guarded. Existing
virtual F-key aliases remain independent. Engine upgrades are not performed.
"""
from __future__ import annotations
from hashlib import sha256
from pathlib import Path
import re
from core.project_transactions import TransactionError, _path
from core.project_write_adapter import commit_v1_changes, ROOT
from core.v1_hotkey_operations import _builder_contract, _project_root, _read_source
from core.v1_keymap_outputs import REL, _active_keyboard
from core.fkey_trigger_identity import resolve_held_fkey
from core.v1_modifier_runtime_identity import verify_v1_modifier_runtime
from core.v1_standard_shift_trigger import inspect_owned_shift_bindings

# Match the bounded layer ownership scan; the transaction supports 1100
# read-only dependencies, distinct from its 20-file WRITE limit.
MAX_MODIFIER_SOURCE_DEPENDENCIES = 1024

FKEY = re.compile(r'F(?:1[3-9]|2[0-4])\Z')
HASH = re.compile(r'[a-fA-F0-9]{64}\Z')
KINDS = ('Ctrl', 'Alt', 'Win', 'AltGr', 'ShiftAltGr')
START = '    ; @keymaps-extra-modifiers:start'
END = '    ; @keymaps-extra-modifiers:end'
MARKER = re.compile(r'^    ; @keymaps-extra-modifier: (F(?:1[3-9]|2[0-4])) (Ctrl|Alt|Win|AltGr|ShiftAltGr)$')
LINE = re.compile(r'^    Keymaps_ExtraModifiers\.Push\(\{target: "(F(?:1[3-9]|2[0-4]))", kind: "(Ctrl|Alt|Win|AltGr|ShiftAltGr)"\}\)$')
ENGINE_REL = 'AHK/_runtime/Keymaps.ahk'


def inspect_extra(lines: list[str]) -> dict[str, str]:
    """Return owned F-trigger → semantic kind; reject partial/unowned blocks."""
    begins = [i for i, l in enumerate(lines) if '@keymaps-extra-modifiers:start' in l]
    ends = [i for i, l in enumerate(lines) if '@keymaps-extra-modifiers:end' in l]
    if not begins and not ends:
        if any('@keymaps-extra-modifier:' in l or 'Keymaps_ExtraModifiers' in l for l in lines):
            raise TransactionError('Unowned virtual modifier declaration')
        return {}
    if len(begins) != 1 or len(ends) != 1 or lines[begins[0]] != START or lines[ends[0]] != END:
        raise TransactionError('Ambiguous virtual modifier registry')
    start, stop = begins[0], ends[0]
    initializer = start + 1
    # Read the older canonical registry too, so it can be repaired on an
    # explicit owned modifier edit. Older writers accidentally used a local.
    if initializer < stop and lines[initializer] == '    global Keymaps_ExtraModifiers':
        initializer += 1
    if initializer >= stop or lines[initializer] != '    Keymaps_ExtraModifiers := []':
        raise TransactionError('Unrecognized virtual modifier initializer')
    owned = {}
    content = lines[initializer + 1:stop]
    if len(content) % 2:
        raise TransactionError('Unpaired virtual modifier marker')
    for offset in range(0, len(content), 2):
        marker, decl = MARKER.fullmatch(content[offset]), LINE.fullmatch(content[offset + 1])
        if not marker or not decl or marker.groups() != decl.groups() or marker.group(1) in owned:
            raise TransactionError('Invalid virtual modifier declaration')
        owned[marker.group(1)] = marker.group(2)
    for i, line in enumerate(lines):
        if not start <= i <= stop and ('@keymaps-extra-modifier' in line or 'Keymaps_ExtraModifiers' in line):
            raise TransactionError('Manual reference to owned modifier registry')
    return owned
