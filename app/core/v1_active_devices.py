"""Select an active project keyboard/mouse, never a system-global device.

The project-local Hardware/[Local]/active.ini is the same format the unchanged
legacy builder reads. No AHK source or layout JSON is changed by selection.
The selection is journaled by the existing per-project transaction manager.
"""
from __future__ import annotations
import configparser
from hashlib import sha256
import json
from pathlib import Path
import re

from core.project_transactions import commit_validated, _root_for_id, _path, TransactionError
from core.v1_hotkey_operations import _project_root

ACTIVE_REL='Hardware/[Local]/active.ini'
ID=re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}\Z')

class ActiveDeviceError(TransactionError):
    pass


def _catalog(root: Path, kind: str) -> dict[str,str]:
    folder=root/'Hardware'/'Layouts'/('Keyboards' if kind=='keyboard' else 'Mice')
    if not folder.is_dir() or folder.is_symlink() or getattr(folder,'is_junction',lambda:False)():
        raise ActiveDeviceError('Project has no safe device directory')
    output={}
    for file in sorted(folder.glob('*.json')):
        # Reject links, collisions and broken JSON: selection should never
        # silently choose a different layout because one is corrupt.
        _path(root, file.relative_to(root).as_posix())
        try:
            data=json.loads(file.read_text(encoding='utf-8-sig'))
        except (OSError, UnicodeError, ValueError) as exc:
            raise ActiveDeviceError('Project layout catalog contains damaged JSON') from exc
        ident=data.get('id') if isinstance(data,dict) else None
        if not isinstance(data,dict) or data.get('layout_schema')!=1 or data.get('type')!=kind or not isinstance(ident,str) or not ID.fullmatch(ident):
            raise ActiveDeviceError('Invalid layout in project catalog')
        if ident.casefold() in output:
            raise ActiveDeviceError('Duplicate layout IDs in project')
        output[ident.casefold()]=ident
    return output


def _previous_state(blob: bytes | None) -> dict[str,str]:
    values={'keyboard':'','mouse':''}
    if blob is None:return values
    if len(blob)>8192:raise ActiveDeviceError('Active device settings exceed the limit')
    try:
        text=blob.decode('utf-8-sig')
        cfg=configparser.ConfigParser(interpolation=None,strict=True)
        cfg.read_string(text)
        if not cfg.has_section('Devices'):
            raise ValueError('Devices section missing')
        for kind in values:
            val=cfg.get('Devices',kind,fallback='').strip()
            if val and not ID.fullmatch(val):raise ValueError('Invalid ID')
            values[kind]=val
    except (ValueError, UnicodeError, configparser.Error) as exc:
        raise ActiveDeviceError('Existing active-device settings are invalid') from exc
    return values


def choose_active_device(pid: str, *,kind: str,layout_id: str,expected_id: str) -> dict:
    if kind not in ('keyboard','mouse') or not isinstance(layout_id,str) or not ID.fullmatch(layout_id):
        raise ActiveDeviceError('Invalid device selection')
    if not isinstance(expected_id,str) or not ID.fullmatch(expected_id):
        raise ActiveDeviceError('Invalid previous active device')
    root=_project_root(pid)  # enforce registered and ready AHK v1 project
    catalog=_catalog(root,kind)
    if layout_id.casefold() not in catalog or expected_id.casefold() not in catalog:
        raise ActiveDeviceError('Device is no longer in this project; reopen the Map')
    path=_path(root,ACTIVE_REL)
    old=path.read_bytes() if path.exists() else None
    values=_previous_state(old)
    # A selector based on an old Map must not undo an externally changed
    # active.ini. With no explicit selection, the old UI used a fallback;
    # verify the current fallback matches the ID shown by that Map.
    if values[kind]:
        current=values[kind]
    else:
        layout_options=[]
        for file in (root/'Hardware'/'Layouts'/('Keyboards' if kind=='keyboard' else 'Mice')).glob('*.json'):
            info=json.loads(file.read_text(encoding='utf-8-sig'))
            layout_options.append((str(info.get('name') or info.get('id')),str(info['id'])))
        layout_options.sort(key=lambda x:x[0].casefold())
        current=layout_options[0][1]
    if current.casefold()!=expected_id.casefold():
        raise ActiveDeviceError('Active device changed since the Map opened; reopen the Map')
    values[kind]=catalog[layout_id.casefold()]
    new=('[Devices]\nkeyboard='+values['keyboard']+'\nmouse='+values['mouse']+'\n').encode('utf-8')
    # Preserve other configured device if it is still valid; otherwise keep
    # its old value, to avoid silently switching unrelated hardware.
    if old==new:
        return {'project_id':pid,'updated':[],'active_devices':values}
    def validate(stage:Path):
        settings=_previous_state((stage/ACTIVE_REL).read_bytes())
        if settings!=values:raise ActiveDeviceError('Staged active devices differ from requested')
        for device,ident in settings.items():
            if ident and ident.casefold() not in _catalog(stage,device):
                raise ActiveDeviceError('A selected device is not in the project')
    result=commit_validated(pid,{ACTIVE_REL:new},{ACTIVE_REL:sha256(old).hexdigest() if old is not None else None},validate)
    result['active_devices']=values
    return result
