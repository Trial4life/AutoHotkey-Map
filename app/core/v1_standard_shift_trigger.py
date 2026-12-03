"""C46: safe source-owned additional native Shift binding via virtual F13-F24.

This does not redefine the canonical ShiftMap or assign a physical F-key the
semantics of Shift. It only supports an existing writer-owned held-key virtual
bridge, for which the shipped v1 Keymaps runtime reproduces LShift down/up.
"""
from __future__ import annotations
from hashlib import sha256
from pathlib import Path
import re
from core.v1_hotkey_operations import _builder_contract, _project_root, _read_source
from core.v1_keymap_outputs import REL, _active_keyboard
from core.fkey_trigger_identity import resolve_held_fkey
from core.v1_modifier_runtime_identity import verify_v1_modifier_runtime
from core.project_transactions import TransactionError, _path
from core.project_write_adapter import commit_v1_changes

FKEY = re.compile(r'F(?:1[3-9]|2[0-4])\Z')
HASH = re.compile(r'[a-fA-F0-9]{64}\Z')
MARKER = re.compile(r'^\s*;\s*@keymaps-standard-shift-trigger:\s*(F(?:1[3-9]|2[0-4]))\s*$')


def inspect_owned_shift_bindings(lines: list[str]) -> list[str]:
    result = []
    with _builder_contract() as parser:
        for index, line in enumerate(lines):
            match = MARKER.fullmatch(line)
            if not match:
                if '@keymaps-standard-shift-trigger:' in line:
                    raise TransactionError('Malformed source-owned Shift marker')
                continue
            if index + 1 >= len(lines):
                raise TransactionError('Unpaired source-owned Shift marker')
            decl = parser.KEYMAP_CUSTOM_LINE_RE.fullmatch(lines[index + 1])
            prefix = match.group(1) + ' & '
            if not decl or (decl.group('name'),decl.group('variable'),
                 decl.group('prefix'),decl.group('layer')) != ('ShiftMap','ShiftMap',prefix,match.group(1)):
                raise TransactionError('Unrecognized source-owned Shift binding')
            if match.group(1) in result:
                raise TransactionError('Duplicate source-owned Shift binding')
            result.append(match.group(1))
    return result
