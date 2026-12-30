"""Persistent application-wide preferences for the multi-project shell.

Unlike browser localStorage, this file follows a portable installation when its
localhost port changes. It is confined to the ignored data/ directory.
No project scripts, passwords, or browser tokens are stored here. Explicit
editor and AHK interpreter executable paths remain solely in ignored data/
settings.json and are never exposed in browser preferences.
"""
from __future__ import annotations
import json
import uuid
from pathlib import Path, PureWindowsPath
from project_store import DATA, ProjectError, atomic_json

LANGUAGES = frozenset(('en-US','it-IT','es-ES','de-DE','fr-FR','pt-BR','zh-CN','ja-JP','ru-RU','ko-KR','pl-PL'))
CODE_FONTS = frozenset(('consolas','courier','lucida','cascadia','liberation','source-code-pro'))
SETTINGS = DATA / 'settings.json'


def _safe_location() -> None:
    if DATA.is_symlink() or getattr(DATA,'is_junction',lambda:False)():
        raise ProjectError('Unsafe settings directory')
    if SETTINGS.is_symlink() or getattr(SETTINGS,'is_junction',lambda:False)():
        raise ProjectError('Unsafe settings file')


def _verify(value: object) -> dict:
    """Migrate schema 1 and earlier schema 2, retaining an explicit OFF.

    A legacy last_project_id is the only available navigation evidence: if
    present it is interpreted as project until the first explicit Home visit.
    """
    if not isinstance(value, dict) or value.get('schema_version') not in (1, 2):
        raise ProjectError('Invalid application settings; restore data/settings.json from a backup')
    allowed = {'schema_version','language','code_font','restore_session','last_project_id','last_view','editor_executable','ahk_v1_executable','ahk_v2_executable','auto_restart_main','windows_startup_project_id','highlight_outputs','hotkey_view'}
    if not {'schema_version','language','code_font'} <= set(value) or set(value) - allowed:
        raise ProjectError('Invalid application settings; restore data/settings.json from a backup')
    value = {**value, 'schema_version':2}
    value.setdefault('editor_executable', None)
    value.setdefault('ahk_v1_executable', None)
    value.setdefault('ahk_v2_executable', None)
    value.setdefault('restore_session', True)
    value.setdefault('auto_restart_main', True)
    value.setdefault('highlight_outputs', True)
    if 'hotkey_view' in value and value['hotkey_view'] not in ('body', 'source'):
        value['hotkey_view'] = 'body'
    value.setdefault('windows_startup_project_id', None)
    value.setdefault('last_project_id', None)
    value.setdefault('last_view', 'project' if value['last_project_id'] else 'home')
    if (value.get('language') not in LANGUAGES
        or value.get('code_font') not in CODE_FONTS
        or type(value['restore_session']) is not bool
        or type(value['auto_restart_main']) is not bool
        or type(value['highlight_outputs']) is not bool
        or value['last_view'] not in ('home','project')):
        raise ProjectError('Invalid application settings; restore data/settings.json from a backup')
    executable=value['editor_executable']
    if executable is not None:
        # Only absolute, local Windows executable paths belong in ignored data/.
        win=PureWindowsPath(executable) if isinstance(executable,str) else None
        if (not win or len(executable)>1024 or not win.is_absolute() or
            executable.startswith('\\\\') or win.suffix.lower()!='.exe' or
            any(component in ('.','..') for component in win.parts)):
            raise ProjectError('Invalid configured editor path; settings unchanged')
    for family in ('v1','v2'):
        executable=value['ahk_'+family+'_executable']
        if executable is not None:
            win=PureWindowsPath(executable) if isinstance(executable,str) else None
            if (not win or len(executable)>1024 or not win.is_absolute() or
                executable.startswith('\\\\') or win.suffix.lower()!='.exe' or
                any(component in ('.','..') for component in win.parts)):
                raise ProjectError('Invalid configured AutoHotkey executable path')
    identifier = value['last_project_id']
    if identifier is not None:
        try:
            if not isinstance(identifier,str) or str(uuid.UUID(identifier)) != identifier:
                raise ValueError('Noncanonical ID')
        except (ValueError, AttributeError) as e:
            raise ProjectError('Invalid saved session ID; settings unchanged') from e
    startup=value['windows_startup_project_id']
    if startup is not None:
        try:
            if not isinstance(startup,str) or str(uuid.UUID(startup)) != startup:
                raise ValueError('Noncanonical startup project ID')
        except (ValueError, AttributeError) as e:
            raise ProjectError('Invalid Windows startup project ID') from e
    if value['last_view']=='project' and identifier is None:
        raise ProjectError('Project session has no project ID')
    return value


def read_hotkey_view() -> str:
    settings = read_preferences() or _defaults()
    if 'hotkey_view' in settings:
        return settings['hotkey_view']
    # Migrate only the known legacy value. Never delete an unrecognized file.
    legacy = DATA / 'hotkey-view.json'
    try:
        if legacy.is_symlink() or not legacy.is_file() or legacy.stat().st_size > 64:
            return 'body'
        raw = legacy.read_bytes()
        view = json.loads(raw.decode('utf-8'))
    except (OSError, ValueError):
        return 'body'
    if view not in ('body', 'source'):
        return 'body'
    try:
        write_hotkey_view(view)
        if not legacy.is_symlink() and legacy.read_bytes() == raw:
            legacy.unlink()
    except OSError:
        pass  # Keep the existing choice if migration cannot finish.
    return view


def write_hotkey_view(view: str) -> str:
    if view not in ('body', 'source'):
        raise ProjectError('Invalid hotkey view')
    current = read_preferences() or _defaults()
    atomic_json(SETTINGS, _verify({**current, 'hotkey_view': view}))
    return view


def read_preferences() -> dict | None:
    _safe_location()
    if not SETTINGS.exists():
        return None
    try:
        if SETTINGS.stat().st_size > 16 * 1024:
            raise ValueError('Oversized settings')
        return _verify(json.loads(SETTINGS.read_text(encoding='utf-8')))
    except (OSError, ValueError, TypeError, UnicodeError) as error:
        raise ProjectError('Invalid application settings; they were not overwritten') from error


def _defaults() -> dict:
    return {'schema_version':2,'language':'en-US','code_font':'consolas',
            'restore_session':True,'auto_restart_main':True,'highlight_outputs':True,'windows_startup_project_id':None,'last_project_id':None,'last_view':'home','editor_executable':None,
            'ahk_v1_executable':None,'ahk_v2_executable':None}


def update_preferences(language: str, code_font: str) -> dict:
    _safe_location()
    current=read_preferences() or _defaults()
    value=_verify({**current,'language':language,'code_font':code_font})
    atomic_json(SETTINGS,value)
    return value


def update_session(*, restore_session: bool | None = None,
                   last_project_id: str | None = None,
                   last_view: str | None = None) -> dict:
    """Persist the actual application view, not the last visited ID alone.

    An ID-only update remains supported for older shell consumers. The HTTP
    boundary must validate that a project is registered, ready and v1/v2.
    """
    if restore_session is None and last_project_id is None and last_view is None:
        raise ProjectError('Missing session preference')
    if restore_session is not None and type(restore_session) is not bool:
        raise ProjectError('Invalid session preference')
    if last_view is not None and last_view not in ('home','project'):
        raise ProjectError('Invalid session view')
    if last_view=='project' and last_project_id is None:
        raise ProjectError('Project view requires a project ID')
    _safe_location()
    current=read_preferences() or _defaults()
    if restore_session is not None:
        current['restore_session']=restore_session
    if last_project_id is not None:
        current['last_project_id']=last_project_id
        if last_view is None:  # compatibility with the old project-only route
            current['last_view']='project'
    if last_view is not None:
        current['last_view']=last_view
    value=_verify(current)
    atomic_json(SETTINGS,value)
    return value


def update_auto_restart_main(enabled: bool) -> dict:
    """Explicit global opt-in. Never launches a script merely by toggling it."""
    if type(enabled) is not bool:
        raise ProjectError('Invalid automatic-restart preference')
    _safe_location()
    value=_verify({**(read_preferences() or _defaults()),'auto_restart_main':enabled})
    atomic_json(SETTINGS,value)
    return value


def update_highlight_outputs(enabled: bool) -> dict:
    if type(enabled) is not bool:raise ProjectError('Invalid character output highlighting preference')
    _safe_location()
    value=_verify({**(read_preferences() or _defaults()),'highlight_outputs':enabled})
    atomic_json(SETTINGS,value)
    return value


def public_preferences() -> dict | None:
    """Send only the friendly editor name, never private installation paths."""
    value=read_preferences()
    if value is None:return None
    return {k:v for k,v in value.items() if k not in (
        'editor_executable','ahk_v1_executable','ahk_v2_executable','hotkey_view')} | {
        'editor_name':(PureWindowsPath(value['editor_executable']).stem if value.get('editor_executable') else None),
        'ahk_v1_name':(PureWindowsPath(value['ahk_v1_executable']).name if value.get('ahk_v1_executable') else None),
        'ahk_v2_name':(PureWindowsPath(value['ahk_v2_executable']).name if value.get('ahk_v2_executable') else None)}


def set_editor_executable(executable: str | None) -> dict:
    """Called only after native user selection or explicit reset."""
    _safe_location()
    current=read_preferences() or _defaults()
    value=_verify({**current,'editor_executable':executable})
    atomic_json(SETTINGS,value)
    return {'editor_name':PureWindowsPath(executable).stem if executable else None}


def set_ahk_executable(family: str, executable: str | None) -> dict:
    """Store only an explicitly verified v1/v2 interpreter, or reset to detection."""
    if family not in ('v1','v2'):
        raise ProjectError('Invalid AHK family')
    if executable is not None:
        from core.ahk_binary_identity import checked_ahk_executable
        executable=str(checked_ahk_executable(executable,family))
    _safe_location()
    current=read_preferences() or _defaults()
    value=_verify({**current,'ahk_'+family+'_executable':executable})
    atomic_json(SETTINGS,value)
    return {'family':family,'name':PureWindowsPath(executable).name if executable else None}
