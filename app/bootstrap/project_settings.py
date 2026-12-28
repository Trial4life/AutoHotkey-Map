"""Project settings: dedicated validated write, followed by explicit runtime/startup effects."""
import hashlib, json
import project_store as store
from project_tray import settings, update, check_other_sources, update_menu, check_menu_sources

def validate_stage(stage, family):
    if family=='v1':
        from core.v1_interpreter import resolve_v1_executable
        from core.project_write_adapter import validate_v1_stage
        validate_v1_stage(stage,resolve_v1_executable(),direct_main=True)
    else:
        from core.v2_interpreter import validate_v2_staged_main
        validate_v2_staged_main(stage)

def save_content(pid,name,tip,expected,*,tray_open_map=None):
    pid=store._id(pid); name=store._name(name); tip=settings(tip)
    reg=store._read_registry(); entry=next((e for e in reg['projects'] if e['id']==pid),None)
    if entry is None: raise store.ProjectError('Project not registered')
    current=store._project(entry)
    if current.get('state')!='ready' or not isinstance(expected,str) or current['settings_token']!=expected:
        raise store.ProjectError('Project settings changed; reopen the dialog')
    store._check_display_name_available(name,reg,exclude_id=pid)
    from core.project_transactions import commit_validated, sha256, _path
    root=store._folder(entry); main=_path(root,'AHK/Main.ahk'); meta_path=_path(root,'project.json',settings_metadata=True)
    raw=main.read_bytes(); meta_raw=meta_path.read_bytes()
    if hashlib.sha256(meta_raw+b'\x00'+raw).hexdigest()!=expected:
        raise store.ProjectError('Project settings changed; reopen the dialog')
    meta=json.loads(meta_raw); old= settings(meta.get('tray_tooltip'))
    new=update(raw,current['family'],meta['name'],old,name,tip)
    if tray_open_map is not None and type(tray_open_map) is not bool:
        raise store.ProjectError('Invalid tray menu setting')
    menu_changed = tray_open_map is not None and tray_open_map != current['tray_open_map']
    if menu_changed:
        new=update_menu(new,current['family'],tray_open_map)
    if name==meta['name'] and tip==old and not menu_changed: return current
    meta['name']=name
    if tip['mode']=='default': meta.pop('tray_tooltip',None)
    else: meta['tray_tooltip']=tip
    changes={'project.json':(json.dumps(meta,indent=2,ensure_ascii=False)+'\n').encode('utf-8')}
    if name==current['name'] and tip==old:
        changes['project.json']=meta_raw
    expected_hash={'project.json':sha256(meta_raw)}
    if new!=raw:
        changes['AHK/Main.ahk']=new; expected_hash['AHK/Main.ahk']=sha256(raw)
    # Metadata-only rename does not require an interpreter, but still journals
    # and checks the exact Main as a read-only dependency.
    if new!=raw:
        from project_process_manager import _stage_for_validation
        tree_before=_stage_for_validation(root,None)
    def validate(stage):
        if new!=raw:
            if old['mode']=='default' and tip['mode']!='default': check_other_sources(stage)
            if menu_changed and tray_open_map:
                check_menu_sources(stage)
            validate_stage(stage,current['family'])
            if _stage_for_validation(root,None)!=tree_before:
                raise store.ProjectError('Project sources changed during settings validation')
    commit_validated(pid,changes,expected_hash,validate,
                     dependencies={} if new!=raw else {'AHK/Main.ahk':sha256(raw)},settings_metadata=True)
    return store._project(entry)

def startup_effect(pid, enabled, expected):
    from app_preferences import read_preferences
    from windows_startup import set_windows_startup
    current=(read_preferences() or {}).get('windows_startup_project_id')
    if (enabled and current==pid) or (not enabled and current!=pid): return None
    if current!=expected: raise store.ProjectError('Windows startup setting changed; reopen the dialog')
    return set_windows_startup(pid,enabled)
