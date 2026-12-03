"""Authenticated bounded writer-owned v2 hotkey contract (C11–C17).

No manual file is writable and the v1 writer is never invoked on v2 projects.
The original text-only contract remains byte-compatible after code support.
"""
from __future__ import annotations
from core.project_transactions import TransactionError
from core.v2_hotkey_managed import preview_hotkeys, write_hotkey


def preview_v2_managed_hotkeys(pid: str) -> dict:
    return preview_hotkeys(pid)


def change_v2_managed_hotkey(pid: str, *, op: str, main_sha256: str,
                             source_sha256: str | None,
                             trigger: str | None = None, text: str | None = None,
                             old_trigger: str | None = None,
                             kind: str = 'text', code: str | None = None) -> dict:
    preview=preview_hotkeys(pid)
    if preview['main_sha256']!=main_sha256 or preview['source_sha256']!=source_sha256:
        raise TransactionError('Managed v2 hotkey sources changed; reopen Map')
    if op in ('edit','delete'):
        if not isinstance(old_trigger,str) or not any(
            e['trigger'].casefold()==old_trigger.casefold() for e in preview['entries']):
            raise TransactionError('Only writer-owned managed v2 hotkeys may be changed')
    return write_hotkey(pid,op=op,main_sha256=main_sha256,source_sha256=source_sha256,
        trigger=trigger,text=text,code=code,kind=kind,old_trigger=old_trigger)
