"""Local source formatting for individually verified hotkey ranges.

No whole-file normalization, no private source markers. One separator belongs
 to an inserted block; trailing pre-existing whitespace stays where it was.
"""
from __future__ import annotations
import re


def indent_block(lines, scoped):
    lines=list(lines)
    prefixes=[re.match(r'[ \t]*',s)[0] for s in lines if s.strip()]
    prefix=prefixes[0] if prefixes else ''
    for p in prefixes:
        while prefix and not p.startswith(prefix):prefix=prefix[:-1]
    return [('\t' if scoped else '')+s[len(prefix):] if s.strip() else '' for s in lines]


def deletion_start(lines,start,section_start=0):
    # Remove at most one preceding separator. Never consume a section's
    # original initial padding, or a run of deliberately empty lines.
    if start>section_start+1 and not lines[start-1].strip() and lines[start-2].strip():
        return start-1
    return start
