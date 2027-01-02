"""Read-only, conservative projection of Map entries. Never evaluate AHK."""
import argparse
import re

TABS = ('auto', 'application', 'global')
POSITIONS = ('top_left', 'top', 'top_right', 'left', 'center', 'right', 'bottom_left', 'bottom', 'bottom_right', 'cursor')


def options(argv):
    parser = argparse.ArgumentParser(allow_abbrev=False, add_help=False)
    parser.add_argument('project')
    parser.add_argument('hwnd', type=int)
    parser.add_argument('pid', type=int)
    parser.add_argument('tab', choices=TABS)
    parser.add_argument('position', choices=POSITIONS)
    for name in ('pin', 'close', 'follow'):
        parser.add_argument(name, choices=('on', 'off'))
    # Older saved shortcuts omit the trailing row count.
    parser.add_argument('rows',nargs='?',default='7',choices=tuple(map(str,range(3,21))))
    args = parser.parse_args(argv)
    args.rows = int(args.rows)
    if not (0 <= args.hwnd < 2**64 and 0 <= args.pid < 2**32):
        parser.error('Invalid foreground window')
    return args


def project_entry(directory):
    from project_store import _read_registry, _folder, _project
    from pathlib import Path
    path = Path(directory)
    for entry in _read_registry()['projects']:
        if path == _folder(entry) / 'AHK':
            info = _project(entry)
            if info['state'] == 'ready':
                return info
    raise ValueError('Unknown or unavailable project')


def application(scope):
    # Match literal positive conditions only. Class selectors are distinct
    # from executables, including windows owned by the same shell process.
    scope = scope.strip()
    if not scope or scope.casefold() in ('#ifwinactive','#if','#hotif'):
        return ''
    match = re.fullmatch(r'#IfWinActive(?:\s*,\s*|\s+)(.+)', scope, re.I)
    if match:
        selector = match[1]
    else:
        call = re.fullmatch(r"""(?:(?:#If|#HotIf)\s+)?WinActive\s*\(\s*(["'])(.+)\1\s*\)""", scope, re.I)
        if not call or call[1] in call[2]:
            return None
        selector = call[2]
    cls = re.fullmatch(r'ahk_class\s+([\w#.:+()-]+)', selector, re.I)
    if cls:
        return 'class:' + cls[1].casefold()
    exe = re.fullmatch(r'ahk_exe\s+([^\\/:"*?<>|%\x00-\x1f`]+?\.exe)', selector, re.I)
    if exe and not re.search(r'\sahk_(?:exe|class|pid|id|group)\s', exe[1], re.I):
        return exe[1].casefold()
    return None


def inventory(entries, linked, devices):
    linked = set(linked)
    seen = set()
    rows = []
    for e in entries:
        source = e.get('source', '').casefold()
        if (e.get('kind') != 'hotkey' or e.get('generated_from') or source not in linked):
            continue
        if any((e.get('required_' + plural) and devices.get(device) not in e['required_' + plural])
               or devices.get(device) in e.get('excluded_' + plural, [])
               for device, plural in [('keyboard', 'keyboards'), ('mouse', 'mice')]):
            continue
        raw = e['raw']
        scope = e.get('e3_context', e.get('source_context', ''))
        if e.get('e3_context') == 'Global':
            scope = ''
        if not scope and e.get('context') not in ('', None, 'Global'):
            scope = e['context']
        app = application(scope)
        if app is None:
            continue
        key = source, e.get('line'), raw, app
        if key in seen:
            continue
        seen.add(key)
        name = e.get('action_name') or e.get('e3_name') or e.get('action') or ''
        if name in ('', 'Macro', 'AHK v2', 'AHK v2 code'):
            name = e['source'].split('/')[-1] + ' · ' + str(e.get('line', ''))
        combo = e.get('combo') or raw
        # Preserve special AHK syntax except for the known AltGr prefix.
        altgr = re.fullmatch(r'(\+?)<\^>!([A-Za-z0-9_]+)',raw)
        if altgr:
            key = altgr[2]
            combo = ('Shift+' if altgr[1] else '') + 'AltGr+' + ('Space' if key.casefold()=='space' else key)
        elif raw.lower().endswith(' up') or any(x in raw for x in '<>*~$'):
            combo = raw
        rows.append((app, combo, name, raw, e['source'], e.get('line')))
    return sorted(rows, key=lambda row: row[1].casefold())


def groups(rows, exe, query='', window_class=''):
    targets = {exe.casefold()} if exe else set()
    if window_class:
        targets.add('class:' + window_class.casefold())
    app, base = [], []
    covered = {raw.casefold() for target, _, _, raw, *_ in rows if target and target in targets}
    for target, combo, name, raw, *location in rows:
        if query.casefold() not in ' '.join((combo, name, raw)).casefold():
            continue
        if not target:
            base.append((combo, name, raw.casefold() in covered, *location))
        elif target in targets:
            app.append((combo, name, False, *location))
    return app, base


def initial_tab(tab, contextual):
    return 'application' if tab == 'auto' and contextual else 'global' if tab == 'auto' else tab
