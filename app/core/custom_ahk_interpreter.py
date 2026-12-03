"""Explicit native portable AHK executable selection; never execute the selection."""
from __future__ import annotations
from project_store import ProjectError
from core.ahk_binary_identity import checked_ahk_executable
from core.native_executable_picker import choose_executable


def choose_ahk_executable(family: str) -> str | None:
    if family not in ('v1', 'v2'):
        raise ProjectError('Unsupported interpreter family')
    title = 'Choose AutoHotkey ' + ('v1.1' if family == 'v1' else 'v2') + ' executable'
    selected = choose_executable(title)
    return str(checked_ahk_executable(selected, family)) if selected else None
