"""Windows-BAT-only ephemeral interpreter pins, NEVER runtime configuration.

Only the BAT sets AHKMAP_BAT_PIN_FILE (a temporary JSON file outside the
release directory). A missing/altered pin fails closed; every caller still
verifies the real AHK binary identity independently. Paths remain Unicode.
"""
from __future__ import annotations
import json
import os
from pathlib import Path
import stat
from project_store import ProjectError

PIN_ENV='AHKMAP_BAT_PIN_FILE'


def bat_pinned_executable(family: str) -> str | None:
    """Return an explicitly pinned path, or None outside the Windows BAT."""
    if family not in ('v1','v2'):
        raise ProjectError('Invalid AHK family')
    supplied=os.environ.get(PIN_ENV,'').strip()
    if not supplied:
        return None
    try:
        path=Path(supplied)
        if not path.is_absolute() or path.is_symlink() or not stat.S_ISREG(path.stat().st_mode):
            raise ValueError('Unsafe BAT pin file')
        if path.stat().st_size > 8192:
            raise ValueError('BAT pin file too large')
        record=json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(record,dict) or set(record)!={'schema','v1','v2'} or record['schema']!=1:
            raise ValueError('Invalid BAT pin format')
        value=record[family]
        if not isinstance(value,str) or not value or len(value)>2048:
            raise ValueError('Invalid BAT interpreter path')
        return value
    except (OSError,ValueError,TypeError,UnicodeError) as exc:
        raise ProjectError('Windows BAT verified interpreter pin is missing or invalid') from exc
