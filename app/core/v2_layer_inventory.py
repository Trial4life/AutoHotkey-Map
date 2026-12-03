"""C29: bounded read-only inventory of literal AHK v2 layer-style hotkeys.

This is NOT a v2 custom-layer writer or an interpretation of v1 KeymapsData.
Only definitions observed by the v2 static source index are included.
"""
from __future__ import annotations

import re
from core.v2_output_identity import HOTKEY_LITERAL_EXPR

STANDARD = ('Base', 'Shift', 'AltGr', 'Shift+AltGr')
# Deliberately bounded to the physical custom-trigger range supported by the
# v1 layer backend; a source prefix alone does not establish a custom layer.
CUSTOM = re.compile(r'^(F(?:1[3-9]|2[0-4]))\s*&\s*\w+$', re.I)
KEY = re.compile(r'^(?:[a-z0-9]|vk[0-9a-f]{2}|sc[0-9a-f]{3}|Numpad\w+|F(?:[1-9]|1\d|2[0-4])|\w+|'+HOTKEY_LITERAL_EXPR+r')$', re.I)


def classify(trigger: str) -> tuple[str, str] | None:
    """('standard', layer) or ('prefix', F13..F24); otherwise no assertion."""
    if not isinstance(trigger, str):
        return None
    lhs = trigger.strip()
    while len(lhs)>1 and lhs.startswith(('~', '$', '*')):
        lhs = lhs[1:]
    custom = CUSTOM.fullmatch(lhs)
    if custom:
        return ('prefix', custom[1].upper())
    # Exact directional Shift aliases plus regular Shift and AltGr.
    # AHK flags ^ ! # and other chord components are not these four levels.
    prefixes = (('+<^>!', 'Shift+AltGr'), ('<^>!', 'AltGr'),
                ('<+', 'Shift'), ('>+', 'Shift'), ('+', 'Shift'))
    layer = 'Base'
    for symbol, candidate in prefixes:
        if lhs.startswith(symbol) and len(lhs)>len(symbol):
            layer = candidate
            lhs = lhs[len(symbol):]
            break
    if KEY.fullmatch(lhs):
        return ('standard', layer)
    return None


def inventory(entries: list[dict]) -> dict:
    """Aggregate before the public v2 index applies its bounded binding limit."""
    standard = {name: {} for name in STANDARD}
    prefixes: dict[str, dict[str, int]] = {}
    for entry in entries:
        if entry.get('kind') != 'hotkey':
            continue
        category = classify(entry.get('trigger'))
        if category is None:
            continue
        family, name = category
        path = str(entry['file'])
        target = standard[name] if family == 'standard' else prefixes.setdefault(name, {})
        target[path] = target.get(path, 0) + 1
    # No invented ownership: definitions are still attributed to their source.
    return {'standard_by_source': standard, 'prefixes_by_source': prefixes}
