"""Synthetic release regression contracts; no native AHK execution or user data."""
from contextlib import contextmanager, ExitStack
from copy import deepcopy
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'app/bootstrap'), str(ROOT / 'app')]
import project_store as store
from core.project_analysis import analyze_project, render_project_preview, LayoutPreviewError
from core import native_remaps as rem, project_write_adapter as adapter
from core import v2_interpreter, v2_hardware_manage
from core.project_transactions import TransactionError, hotstring_base, hotstring_termination_options
from core.v1_active_devices import choose_active_device
from shell_core import LocalServer

EXPECTED = Path(__file__).with_name('expected_stable_candidate.json')
LAYER = {'id': '00000000-0000-4000-8000-000000000001', 'name': 'Navigation', 'trigger': 'F14'}


def digest(raw):
    return sha256(raw).hexdigest()


def files(root):
    return {p.relative_to(root).as_posix(): digest(p.read_bytes())
            for p in root.rglob('*') if p.is_file()}


def assert_restored_project(test, root, before, previous_activity, pid):
    """Compare every project file except the intentional activity timestamp."""
    from datetime import datetime
    relative='.map/last_modified.json'
    current=json.loads((root/relative).read_text('utf-8'))
    test.assertEqual(set(current), {'project_id','modified_at'})
    test.assertEqual(current['project_id'], pid)
    test.assertEqual(previous_activity['project_id'], pid)
    stamp=datetime.fromisoformat(current['modified_at'])
    old_stamp=datetime.fromisoformat(previous_activity['modified_at'])
    test.assertIsNotNone(stamp.tzinfo)
    test.assertGreaterEqual(stamp, old_stamp)
    after=files(root)
    test.assertIn(relative,before)
    test.assertEqual({k:v for k,v in after.items() if k!=relative},
                     {k:v for k,v in before.items() if k!=relative})


@contextmanager
def disposable():
    with tempfile.TemporaryDirectory(prefix='ahkmap-regression-') as td:
        data = Path(td) / 'data'
        with patch.multiple(store, DATA=data, PROJECTS=data / 'projects', REGISTRY=data / 'projects.json'):
            yield


def project(family):
    p = store.create_project('Baseline ' + family, family)
    return p['id'], store.PROJECTS / p['folder']


def row(source, target, keyboard=None):
    result = {'physical': source, 'source': source, 'target': target}
    if keyboard is not None:
        result['keyboard_id'] = keyboard
    return result


def add_layouts(root):
    for kind, filename, ids in [('Keyboards', '105-ISO-fullsize', ['Laptop', 'Desktop']),
                                ('Mice', 'standard', ['Mouse'])]:
        template = json.loads((ROOT / f'app/defaults/layouts/{kind}/{filename}.json').read_text('utf-8'))
        template.pop('template', None)
        for ident in ids:
            model = deepcopy(template)
            model.update(id=ident, name=ident, created_from_template=filename)
            if kind == 'Keyboards':
                model['input_profile'] = 'windows-us'
            (root / f'Hardware/Layouts/{kind}/{ident}.json').write_bytes(json.dumps(model, ensure_ascii=False).encode())
    active = root / 'Hardware/[Local]/active.ini'
    active.parent.mkdir(exist_ok=True)
    active.write_bytes(b'[Devices]\nkeyboard=Laptop\nmouse=Mouse\n')


def mouse_request(data, target, control='rbutton', scoped=True):
    state=data['native_remap_state']
    return dict(control_id=control,target=target,layout_only=scoped,main_hash=state['main_hash'],
                source_hash=state['source_hash'],mouse_id=data['active_devices']['mouse'],mouse_layout_hash=data['mouse_layout_hash'])


def extend_mouse_fixture(root):
    model=json.loads((ROOT/'app/defaults/layouts/Mice/standard-4-buttons.json').read_text('utf-8'))
    model.pop('template',None);model.update(id='Mouse',name='Mouse',created_from_template='standard-4-buttons')
    for i, direction in enumerate(('Left','Right')):
        model['controls'].append(dict(id='wheel-'+direction.lower(),input='Wheel'+direction,label='Wheel '+direction,x=450,y=i*75,w=90,h=65))
    model['controls'].append(dict(id='firmware',input='',label='Firmware',x=450,y=150,w=90,h=65,configurable=False))
    (root/'Hardware/Layouts/Mice/Mouse.json').write_text(json.dumps(model,ensure_ascii=False),encoding='utf-8')


def seed_body_edits(root, family):
    """Writer-formatted blocks plus editable examples that need full source."""
    cases = []
    for scoped in (False, True):
        category = 'Apps' if scoped else 'Hotkeys'
        rel = f'AHK/{category}/BodyTrial.ahk'
        pad = '\t' if scoped else ''
        v2 = family == 'v2'
        lines = ['; Before', '']
        if scoped:
            lines.append('#HotIf WinActive("ahk_exe notepad.exe")' if v2 else '#IfWinActive ahk_exe notepad.exe')
        lines.extend([pad+'; Body café', pad+'^a::'+('{' if v2 else ''),
                      pad+'    ; Keep this comment', '',
                      pad+'    '+('MsgBox("}")' if v2 else 'MsgBox, OK'), pad+('}' if v2 else 'return'), ''])
        if v2:
            lines.extend(['^i::MsgBox("Inline")', '^j::', '{', '\tMsgBox("Next line")', '}',
                          '^k::{ ; keep', '    MsgBox("Comment")', '}',
                          '^m::{', '    if (x) {', '        return', '    }', '    MsgBox("}")', '}'])
        else:
            lines.extend(['^i::MsgBox, Inline', '^j::', '\t  MsgBox, Mixed', 'return',
                          '^k::', '    MsgBox, Test', 'return ; keep',
                          '^m::', '    if (x) {', '        return', '    }', '    MsgBox, End', 'return'])
        if scoped:
            lines.append('#HotIf' if v2 else '#IfWinActive')
        lines.extend(['', '; After'])
        raw = ('\r\n' if not scoped else '\n').join(lines).encode()
        (root/rel).write_bytes((b'\xef\xbb\xbf' if not scoped else b'') + raw)
        main = root/'AHK/Main.ahk'
        main.write_bytes(main.read_bytes() + f'\n#Include %A_ScriptDir%\\{category}\\BodyTrial.ahk\n'.encode())
        cases.append((rel, scoped))
    return cases


def seed_named_hotkeys(root,family):
    """Ordinary UTF-8 CRLF named hotkeys, one global and one contextual."""
    fixtures=[]
    for category,trigger,description in (('Hotkeys','^!j','Open café'),('Apps','^!k','Command prompt')):
        rel=f'AHK/{category}/NamedTrial.ahk';source=root/rel
        scope='' if category=='Hotkeys' else ('#IfWinActive ahk_exe notepad.exe\r\n' if family=='v1' else '#HotIf WinActive("ahk_exe notepad.exe")\r\n')
        reset='' if not scope else ('#IfWinActive\r\n' if family=='v1' else '#HotIf\r\n')
        code=trigger+('::MsgBox, Original\r\n' if family=='v1' else '::{\r\n    MsgBox("Original")\r\n}\r\n')
        source.write_bytes(('\ufeff; Unrelated note\r\n\r\n'+scope+'; '+description+'\r\n'+code+reset+'\r\n; End of file\r\n').encode('utf-8'))
        main=root/'AHK/Main.ahk'
        main.write_bytes(main.read_bytes()+('\n#Include %A_ScriptDir%\\'+category+'\\NamedTrial.ahk\n').encode())
        fixtures.append((rel,trigger,description))
    return fixtures


def named_hotkey_entry(data,rel,trigger):
    matches=[e for e in data['entries'] if e.get('source')==rel and e.get('raw')==trigger and e.get('kind')=='hotkey']
    assert len(matches)==1,(rel,trigger,matches)
    return matches[0]


def configure(root, family, legacy=False):
    add_layouts(root)
    main = root / 'AHK/Main.ahk'
    base = root / 'AHK/Features/Hotstrings.ahk'
    if legacy:
        old = base.with_name('Snippets.ahk')
        base.rename(old)
        base = old
        main.write_bytes(main.read_bytes().replace(b'Features\\Hotstrings.ahk', b'Features\\Snippets.ahk'))
    base.write_bytes('::hello::Hello world\n:*:bye::Goodbye é\n::markup::</script>\n'.encode())
    if family == 'v1':
        contextual = '#IfWinActive ahk_exe notepad.exe\n^!j::MsgBox, Example\n#IfWinActive\n'
        global_code = '\nF14 & k::MsgBox, Navigation\nXButton1::MsgBox, Mouse\n'
    else:
        contextual = '#HotIf WinActive("ahk_exe notepad.exe")\n^!j::MsgBox("Example")\n#HotIf\n'
        global_code = '\nF14 & k::MsgBox("Navigation")\nXButton1::MsgBox("Mouse")\n'
    (root / 'AHK/Apps/Example.ahk').write_bytes(contextual.encode())
    main.write_bytes(main.read_bytes() + b'\n#Include %A_ScriptDir%\\Apps\\Example.ahk\n' + global_code.encode())
    meta = root / 'project.json'
    value = json.loads(meta.read_bytes())
    value['visual_layers'] = [LAYER]
    meta.write_bytes(json.dumps(value).encode())
    records = [row('End', 'F14', 'Laptop'), row('End', 'F15', 'Desktop'), row('Home', 'F16')]
    (root / rem.SOURCE).write_bytes(rem.render(records, family))
    main.write_bytes(main.read_bytes() + b'\n' + rem.INCLUDE.encode() + b'\n')


def preview(pid):
    html = render_project_preview(pid).decode('utf-8')
    assert html.count('const DATA = ') == 1
    prefix, tail = html.split('const DATA = ', 1)
    data, end = json.JSONDecoder().raw_decode(tail)
    assert tail[end:].startswith(';')
    assert '</script' not in tail[:end].lower(), 'Embedded DATA must not terminate its script element'
    return html, data, prefix, tail[end:]


def generated_scripts():
    # Generate only in a synthetic tree, never execute generated scripts.
    # Empty LOCALAPPDATA disables the legacy registered-handler refresh.
    with tempfile.TemporaryDirectory(prefix='ahkmap-output-') as td:
        root = Path(td)
        engine = root / 'Hotkey Map'
        shutil.copyfile(ROOT / 'VERSION.ini', root / 'VERSION.ini')
        shutil.copytree(ROOT / 'app/map_engine', engine, ignore=shutil.ignore_patterns('__pycache__'))
        (root / 'AHK/Features').mkdir(parents=True)
        (root / 'AHK/Features/Hotstrings.ahk').write_bytes(b'::hello::Hello\n')
        (root / 'Main.ahk').write_bytes(b'; synthetic source\n')
        spec = spec_from_file_location('regression_staged_builder', engine / 'build_hotkey_map.py')
        module = module_from_spec(spec)
        sys.modules[spec.name] = module
        try:
            spec.loader.exec_module(module)
            module.OUTPUT_DIR.mkdir()
            from map_engine.project_parser import isolated_parser
            with isolated_parser(engine) as parser, patch.dict(os.environ, {'LOCALAPPDATA': ''}):
                module.write_source_launcher(parser)
            result = {}
            for name in ('open_ahk_source.py', 'open_hotkey_map.pyw', 'register_ahkmap_protocol.py'):
                code = (module.OUTPUT_DIR / name).read_text('utf-8')
                compile(code, name, 'exec')
                result[name] = digest(code.encode())
            return result
        finally:
            sys.modules.pop(spec.name, None)


def json_member_span(text, path):
    """Find one member's raw JSON value without reserializing other members."""
    decoder = json.JSONDecoder()
    def whitespace(i):
        while i < len(text) and text[i].isspace():
            i += 1
        return i
    i = whitespace(0)
    for component in path:
        assert text[i] == '{', path
        i = whitespace(i + 1)
        while text[i] != '}':
            key, end = decoder.raw_decode(text, i)
            i = whitespace(end)
            assert text[i] == ':', path
            start = whitespace(i + 1)
            _, end = decoder.raw_decode(text, start)
            if key == component:
                i = start
                break
            i = whitespace(end)
            if text[i] == '}':
                raise AssertionError(f'Missing JSON member: {path}')
            assert text[i] == ',', path
            i = whitespace(i + 1)
        else:
            raise AssertionError(f'Missing JSON member: {path}')
    return i, decoder.raw_decode(text, i)[1]


def golden_fingerprints(html, data, prefix, suffix, summary):
    """Normalize only the timestamp and two set-derived lookup maps.

    Preserve the HTML outside DATA, JSON formatting, escaping, all other
    object order, all array order and every value. No candidate-dependent
    baseline rewriting.
    """
    data = deepcopy(data)
    marker = '"generated_at": ' + json.dumps(data['generated_at'])
    assert html.count(marker) == 1, 'Expected one render timestamp'
    normalized_html = html.replace(marker, '"generated_at": "<render timestamp>"', 1)
    data['generated_at'] = '<render timestamp>'
    # Scope the substitutions to the parsed DATA payload, not the JS/CSS.
    head = prefix + 'const DATA = '
    assert normalized_html.startswith(head) and normalized_html.endswith(suffix)
    embedded = normalized_html[len(head):len(normalized_html)-len(suffix)]
    for mapping, key, path in ((data.get('keymap_editor', {}), 'outputs', ('keymap_editor', 'outputs')),
                               (data, 'ahkmap_context_labels', ('ahkmap_context_labels',))):
        value = mapping.get(key)
        if not isinstance(value, dict):
            continue
        ordered = dict(sorted(value.items()))
        if list(value) != list(ordered):
            def fragment(obj):
                return json.dumps(obj, ensure_ascii=False).replace('</', '<\\/')
            start, end = json_member_span(embedded, path)
            assert embedded[start:end] == fragment(value), f'Unexpected golden lookup serialization: {path}'
            embedded = embedded[:start] + fragment(ordered) + embedded[end:]
        mapping[key] = ordered
    assert json.loads(embedded) == data, 'Golden normalization changed data'
    normalized_html = head + embedded + suffix
    return {
        'strict_html_sha256': digest(normalized_html.replace('\r\n', '\n').encode()),
        'data_sha256': digest(json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode()),
        'html_envelope_sha256': digest((prefix + '<DATA>' + suffix).replace('\r\n', '\n').encode()),
        'summary_sha256': digest(json.dumps(summary, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode())}


def capture():
    result = {'previews': {}, 'generated_scripts': generated_scripts()}
    for family in ('v1', 'v2'):
        for mode in ('blank', 'configured', 'legacy'):
            with disposable():
                # Preserve the pre-menu golden corpus, including exact Main hashes
                # and line numbers. Other fixtures use the new project default.
                item = store.create_project('Baseline ' + family, family, tray_open_map=False)
                pid, root = item['id'], store.PROJECTS / item['folder']
                if mode != 'blank':
                    configure(root, family, mode == 'legacy')
                before = files(root)
                html, data, prefix, suffix = preview(pid)
                summary = analyze_project(pid)
                assert files(root) == before, 'Read-only analysis changed source files'
                if mode != 'blank':
                    assert data['active_devices'] == {'keyboard': 'Laptop', 'mouse': 'Mouse'}
                    assert data['visual_layer_state']['rows'] == [LAYER]
                    assert {r['native_target'] for r in data['native_remap_state']['active_rows']} == {'F14', 'F16'}
                    assert {s['trigger']: s['options'] for s in data['snippets']} == {'hello': '::', 'bye': ':*:', 'markup': '::'}
                    assert data['hotstrings_base'].endswith('Snippets.ahk' if mode == 'legacy' else 'Hotstrings.ahk')
                    assert any(e.get('key') == 'j' for e in data['entries'])
                # The staged legacy Main uses uppercase .AHK. It must not be
                # silently omitted by a case-sensitive host (including v2's
                # harmless v1 projection, not the actual v2 Main).
                assert 'AutoHotkey_Main.AHK' in data['source_file_hashes']
                if family == 'v1':
                    assert 'AutoHotkey_Main.AHK' in data['files']
                    if mode != 'blank':
                        main_hotkeys = {e['raw'] for e in data['entries']
                                        if e.get('source') == 'AutoHotkey_Main.AHK'}
                        assert {'F14 & k', 'XButton1'} <= main_hotkeys, main_hotkeys
                result['previews'][family + '-' + mode] = golden_fingerprints(
                    html, data, prefix, suffix, summary)
    return result


@contextmanager
def simulated_ahk():
    with ExitStack() as stack:
        stack.enter_context(patch.object(adapter, 'validate_v1_stage', side_effect=lambda stage, *a, **kw: adapter._check_includes(stage)))
        stack.enter_context(patch.object(v2_interpreter, 'validate_v2_staged_main', return_value=None))
        stack.enter_context(patch.object(v2_hardware_manage, '_validate_v2_hardware', return_value=None))
        yield


def remap_request(data, target, scoped=True):
    state = data['native_remap_state']
    return dict(physical_id='End', target=target, layout_only=scoped, main_hash=state['main_hash'],
                source_hash=state['source_hash'], keyboard_id=data['active_devices']['keyboard'],
                keyboard_layout_hash=data['keymap_editor']['keyboard_layout_hash'])


@contextmanager
def live_shell(family):
    """Real loopback service with disposable projects and preferences.

    No native interpreter discovery, validation or execution. The HTTP handler,
    parser, transaction writer and browser-facing assets are not mocked.
    """
    import secrets
    import app_preferences as prefs
    import project_process_manager as processes
    import shell_core

    with disposable(), simulated_ahk(), ExitStack() as stack:
        stack.enter_context(patch.multiple(prefs, DATA=store.DATA, SETTINGS=store.DATA / 'settings.json'))
        stack.enter_context(patch.object(shell_core, 'resolve_v1_executable', return_value=Path('mock')))
        stack.enter_context(patch.object(processes, '_possible_unmanaged', return_value=False))
        stack.enter_context(patch.object(processes.ManagedProjects, '_spawn', side_effect=AssertionError('Native launch forbidden')))
        pid, root = project(family)
        other = store.create_project('Other ' + family, family)
        other_id, other_root = other['id'], store.PROJECTS / other['folder']
        add_layouts(root)
        add_layouts(other_root)
        store.select_project(pid)
        prefs.update_preferences('en-US', 'consolas')
        server = LocalServer(secrets.token_hex(24))
        # Join request handlers before restoring patched globals or removing files.
        server.daemon_threads = False
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        origin = f'http://127.0.0.1:{server.server_port}'
        url = f'{origin}/app/{server.instance_token}/'
        try:
            yield pid, root, other_id, other_root, origin, url
        except Exception as error:
            # Browser exceptions may print the per-instance URL. Never leak its token.
            if server.instance_token in str(error):
                raise AssertionError(str(error).replace(server.instance_token, '<session-token>')) from None
            raise
        finally:
            server.shutdown()
            server.server_close()
            thread.join(5)


def assert_remap_commit(test, root, family, before):
    """The exact intended native source and only two changed AHK paths."""
    test.assertEqual((root / rem.SOURCE).read_bytes(), rem.render([row('End', 'F14', 'Laptop')], family))
    after = files(root)
    ahk_delta = {name for name in before.keys() | after.keys()
                 if name.startswith('AHK/') and before.get(name) != after.get(name)}
    test.assertEqual(ahk_delta, {rem.SOURCE, rem.MAIN})
    return after


def commented_library(family):
    """Synthetic equivalent of a multi-function next-line-brace user Lib."""
    body = '    if (value)\n    {\n        return 1\n    }\n    if (!value)\n    {\n        return 0\n    }\n    return -1\n'
    second = '    return value\n'
    return ('; Sample usage: F14 & n::NormalizeExample()\n'
            '; #Include %A_ScriptDir%\\Lib\\Example.ahk\n'
            'NormalizeExample(value := 1)\n{\n'+body+'}\n\n'
            'NormalizeHelper(value) {\n'+second+'}\n').encode('utf-8-sig')


class Contracts(unittest.TestCase):
    def test_marker_free_v1_library_slot(self):
        import base64
        from core import v1_include_operations as writer
        # Synthetic Main shaped like the old standard with section headings,
        # CRLF/BOM, a hardware-init call and existing local includes.
        with disposable(), simulated_ahk():
            pid, root = project('v1')
            main = root/'AHK/Main.ahk'
            existing = {'Lib/Old.ahk': b'Old() {\n}\n',
                        'Hotkeys/Existing.ahk': b'^!a::MsgBox, Example\n',
                        'Apps/Context.ahk': b'^!b::MsgBox, Example\n'}
            for rel,raw in existing.items():(root/'AHK'/rel).write_bytes(raw)
            original = main.read_text('utf-8-sig')
            for marker in (*writer.MARKERS.values(),writer.LIB_MARKER):original=original.replace(marker+'\n','')
            original=original.replace('Keymaps_Init()','CoordMode, Mouse, Screen\nGui, +ToolWindow\nDevices_Init()\nKeymaps_Init()')
            original=original.replace(writer.LIB_HEADING,writer.LIB_HEADING+'\n; ====\n#Include %A_ScriptDir%\\Lib\\Old.ahk')
            original=original.replace('; GLOBAL / CONTEXTUAL HOTKEYS','; GLOBAL / CONTEXTUAL HOTKEYS\n#Include %A_ScriptDir%\\Hotkeys\\Existing.ahk')
            original=original.replace('; APPLICATION-SPECIFIC HOTKEYS','; APPLICATION-SPECIFIC HOTKEYS\n#Include %A_ScriptDir%\\Apps\\Context.ahk')
            def put(text):main.write_bytes(b'\xef\xbb\xbf'+text.replace('\n','\r\n').encode())
            def upload(name='New.ahk', stale=None):
                return writer.include_upload(pid,main_hash=stale or digest(main.read_bytes()),uploads=[dict(name=name,folder='LibExplicit',content=base64.b64encode(commented_library('v1')).decode())],interpreter=Path('mock'),acknowledged=True)
            for bad in (original.replace(writer.LIB_HEADING,'/*\n'+writer.LIB_HEADING),
                        original.replace(writer.LIB_HEADING,writer.LIB_HEADING+'\n'+writer.LIB_HEADING),
                        original.replace(writer.LIB_HEADING,'; Unknown heading'),
                        original.replace('Keymaps_Init()','Keymaps_Init()\nreturn'),
                        original.replace('Keymaps_Init()','Keymaps_Init()\n#If WinActive("x")'),
                        original.replace('Keymaps_Init()','Keymaps_Init()\n(Join'),
                        original.replace('Keymaps_Init()','Keymaps_Init()\nKeymaps_Init()'),
                        original.replace(writer.LIB_HEADING,writer.LIB_HEADING+'\n'+writer.LIB_MARKER),
                        original.replace('Lib\\Old.ahk','Apps\\Context.ahk'),
                        original.replace('Lib\\Old.ahk','Lib\\Old.ahk\n#Include %A_ScriptDir%\\Lib\\Old.ahk')):
                put(bad);before=files(root)
                with self.assertRaises(TransactionError):upload()
                self.assertEqual(files(root),before)
            put(original);before=files(root);old=main.read_bytes();old_hash=digest(old)
            upload()
            inserted=b'#Include %A_ScriptDir%\\Lib\\New.ahk\r\n'
            self.assertEqual(main.read_bytes(),old.replace(b'#Include %A_ScriptDir%\\Lib\\Old.ahk',inserted+b'#Include %A_ScriptDir%\\Lib\\Old.ahk',1))
            self.assertEqual((root/'AHK/Lib/New.ahk').read_bytes(),commented_library('v1'))
            after=files(root)
            self.assertEqual({name for name in before.keys()|after.keys() if name.startswith('AHK/') and before.get(name)!=after.get(name)}, {'AHK/Main.ahk','AHK/Lib/New.ahk'})
            for name,stale in [('New.ahk',None),('Other.ahk',old_hash)]:
                with self.assertRaises(TransactionError):upload(name,stale)
                self.assertEqual(files(root),after)
            self.assertFalse(next(i for i in writer.include_inventory(pid)['files'] if i['path']=='AHK/Lib/New.ahk')['removable'])
            print('Marker-free v1 Lib: BOM/CRLF, byte-preserving insertion, stale/duplicate/scope/ambiguous refusal PASS',flush=True)

    def test_english_profiles_and_physical_identities(self):
        from core import v1_layout_operations as v1, v2_hardware_create as v2
        from core.v1_hotkey_operations import _builder_contract
        from core.v2_output_identity import active_hotkey_aliases, hotkey_identity_set, uk_vk_aliases
        from core.v2_overlap import hotkey_occupies_output
        from core.output_hotkey_collision import active_uk_aliases, source_has_global_hotkey
        from core.v2_conditional_hotkeys import supported_trigger
        path=ROOT/'app/defaults/input_profiles'
        us=json.loads((path/'windows-en-US.json').read_text('utf-8'))
        uk=json.loads((path/'windows-en-GB.json').read_text('utf-8'))
        self.assertEqual((uk['id'],uk['locale']),('windows-uk','en-GB'))
        # Full independently specified Windows printable position table.
        expected={}
        for names,bases,shifts in (
            (['Backquote',*['Digit'+c for c in '1234567890'],'Minus','Equal'], '`1234567890-=', '¬!"£$%^&*()_+'),
            ([*['Key'+c for c in 'QWERTYUIOP'],'BracketLeft','BracketRight'],'qwertyuiop[]','QWERTYUIOP{}'),
            ([*['Key'+c for c in 'ASDFGHJKL'],'Semicolon','Quote','Backslash'],"asdfghjkl;'#",'ASDFGHJKL:@~'),
            (['IntlBackslash',*['Key'+c for c in 'ZXCVBNM'],'Comma','Period','Slash'],'\\zxcvbnm,./','|ZXCVBNM<>?')):
            self.assertEqual(len(names),len(bases));self.assertEqual(len(names),len(shifts))
            expected.update({name:{'base':base,'shift':shift} for name,base,shift in zip(names,bases,shifts)})
        expected['Backquote']['altgr']='¦';expected['Digit4']['altgr']='€';expected['Backslash'].update(altgr='\\',shift_altgr='|')
        for key,lower,upper in zip('AEIOU','áéíóú','ÁÉÍÓÚ'):expected['Key'+key].update(altgr=lower,shift_altgr=upper)
        self.assertEqual(uk['keys'],expected)
        self.assertEqual(uk['hide_native_altgr_legends'],['Key'+c for c in 'AEIOU'])
        self.assertNotIn('hide_native_altgr_legends',us)
        self.assertEqual(us['keys']['Backslash'],us['keys']['IntlBackslash'])
        self.assertEqual({k for k in expected if expected[k]!=us['keys'][k]}, {'Backquote','Digit2','Digit3','Digit4','Quote','Backslash',*['Key'+c for c in 'AEIOU']})
        self.assertTrue(supported_trigger('^vkDF'));self.assertTrue(supported_trigger('^sc02b'))
        for family in ('v1','v2'):
            with self.subTest(family=family), disposable(),simulated_ahk(),patch.object(v2,'validate_v2_staged_main',return_value=None):
                pid,root=project(family)
                for geometry in ('105-ISO-fullsize','104-ANSI-fullsize'):
                    for profile in ('windows-us','windows-uk'):
                        ident=geometry[:3]+profile[-2:];args=dict(kind='keyboard',template_id=geometry,profile_id=profile,name=ident,layout_id=ident)
                        if family=='v1':v1.create_layout_from_template(pid,interpreter=Path('mock'),**args)
                        else:v2.create_first_v2_layout(pid,**args)
                        model=json.loads((root/f'Hardware/Layouts/Keyboards/{ident}.json').read_text('utf-8-sig'))
                        self.assertEqual(model['input_profile'],profile)
                        right=next(k for k in model['keys'] if k['physical_id']=='AltRight')
                        self.assertEqual(right['alt_gr'],profile=='windows-uk')
                        self.assertEqual(right['label'],'Alt Gr' if profile=='windows-uk' else 'Alt')
                # Explicitly choose UK ISO. Do not silently change existing data.
                active=preview(pid)[1]['active_devices']['keyboard']
                if active!='105uk':
                    select=choose_active_device if family=='v1' else v2_hardware_manage.select_v2_hardware
                    select(pid,kind='keyboard',layout_id='105uk',expected_id=active)
                before=files(root);_,data,_,_=preview(pid);self.assertEqual(files(root),before)
                self.assertEqual(data['input_profile']['keys'],expected)
                self.assertEqual(data['keymap_editor']['physical_output_keys']['IntlBackslash'].lower(),'sc056')
                self.assertEqual(data['keymap_editor']['physical_output_keys']['Backslash'].lower(),'sc02b')
                aliases=active_hotkey_aliases(root)
                for vk,scan in [('vkDC','sc056'),('vkDE','sc02b'),('vkDF','sc029'),('vkC0','sc028')]:
                    self.assertTrue(hotkey_identity_set(vk,aliases)&hotkey_identity_set(scan,aliases))
                self.assertFalse(hotkey_identity_set('vkE2',aliases)&hotkey_identity_set('sc056',aliases))
                self.assertFalse(hotkey_identity_set('vkDC',aliases)&hotkey_identity_set('sc02b',aliases))
                self.assertTrue(hotkey_identity_set('\\',aliases)&hotkey_identity_set('sc056',aliases))
                if family=='v1':
                    (root/'AHK/Hotkeys/Alias.ahk').write_text('vkDC::MsgBox, Example\n','utf-8')
                    with _builder_contract() as parser:
                        a=active_uk_aliases(root)
                        self.assertTrue(source_has_global_hotkey(parser,root,'BaseMap','sc056',a))
                        self.assertFalse(source_has_global_hotkey(parser,root,'BaseMap','sc02B',a))
                else:
                    self.assertTrue(hotkey_occupies_output('vkDC','Base',{'sc056'},uk_vk_aliases()))
                    self.assertFalse(hotkey_occupies_output('vkDC','Base',{'sc02b'},uk_vk_aliases()))
                print(f'English profiles {family}: full glyph table, ISO/ANSI creation, role, preview, scan/VK identities PASS',flush=True)

    def test_explicit_library_upload_comments_braces_and_guards(self):
        import base64
        from core import v1_include_operations as v1, v2_include_operations as v2
        for family in ('v1','v2'):
            with self.subTest(family=family),disposable(),simulated_ahk(),patch.object(v2,'validate_v2_staged_main',return_value=None):
                pid,root=project(family);main=root/'AHK/Main.ahk';other=store.PROJECTS / store.create_project('Other '+family,family)['folder'];other_before=files(other)
                original=commented_library(family)
                def request(raw,name='Example.ahk',folder='LibExplicit',main_hash=None):
                    args=dict(main_hash=main_hash or digest(main.read_bytes()),uploads=[dict(name=name,folder=folder,content=base64.b64encode(raw).decode())],acknowledged=True)
                    return v1.include_upload(pid,interpreter=Path('mock'),**args) if family=='v1' else v2.include_upload_v2(pid,**args)
                before=files(root)
                # Actual directives, hotkeys, top-level statements and missing
                # braces must remain rejected, with no staged writes committed.
                for invalid in (b'#Include C:\\unsafe.ahk\n'+original[3:],
                                original+b'\n#p::Return\n',original+b'\nMsgBox(1)\n',
                                b'Foo()\n#Include %A_ScriptDir%\\Lib\\Leaf.ahk\n{\n}\n',
                                b'Foo()\n{\n',b'Foo()\n{\n} MsgBox(1)\n',
                                b'Foo()\n{\n/*\n}\n*/\n'):
                    with self.assertRaises(TransactionError):request(invalid)
                    self.assertEqual(files(root),before)
                with self.assertRaises(TransactionError):request(original,name='Example(1).ahk')
                self.assertEqual(files(root),before)
                if family=='v1':
                    with self.assertRaises(TransactionError):request(original,folder='Lib')
                    self.assertEqual(files(root),before)
                old_hash=digest(main.read_bytes());request(original)
                self.assertEqual((root/'AHK/Lib/Example.ahk').read_bytes(),original)
                self.assertIn(b'#Include %A_ScriptDir%\\Lib\\Example.ahk',main.read_bytes())
                after=files(root)
                self.assertEqual({name for name in before.keys()|after.keys() if name.startswith('AHK/') and before.get(name)!=after.get(name)}, {'AHK/Main.ahk','AHK/Lib/Example.ahk'})
                for name,stale in [('Example.ahk',None),('Second.ahk',old_hash)]:
                    with self.assertRaises(TransactionError):request(original,name=name,main_hash=stale)
                    self.assertEqual(files(root),after)
                if family=='v2':
                    with self.assertRaises(TransactionError):request(original,name='Duplicate.ahk')
                    self.assertEqual(files(root),after)
                self.assertEqual(files(other),other_before)
                print(f'Explicit Lib {family}: comment examples, next-line braces, outer declarations, byte-exact upload and negative guards PASS',flush=True)

    def test_editor_bootstrap_import(self):
        # launch.pyw initially adds only bootstrap. The shared core becomes
        # importable later, after the shell imports snapshot_file_viewer.
        command = "import sys; sys.path.insert(0,sys.argv[1]); import shell_core"
        subprocess.run([sys.executable, '-I', '-B', '-c', command,
                        str(ROOT / 'app/bootstrap')], check=True, timeout=30)

    def test_editor_foreground(self):
        from core import editor_foreground as fg
        exe = r'C:\Editors\Code.exe'
        doc = r'C:\Data\Main.ahk'
        images = {2: exe, 3: r'C:\Other\Code.exe'}
        def choose(*rows):
            return fg._choose(rows, 1, exe, doc, images.get)
        launched = (10, 1, 'Editor')
        handed = (20, 2, 'Main.ahk - Visual Studio Code')
        self.assertEqual(choose(launched, handed), launched)
        self.assertEqual(choose(handed), handed)
        self.assertIsNone(choose((31, 3, 'Main.ahk')))
        self.assertIsNone(choose((32, 2, 'NotMain.ahk')))
        self.assertIsNone(choose((33, 2, 'Main.ahk.bak')))
        self.assertIsNone(choose((34, 2, r'C:\Other\Main.ahk')))
        self.assertIsNone(choose(handed, (35, 2, 'Main.ahk')))
        exact = (36, 2, doc + ' - editor')
        self.assertEqual(choose(handed, exact), exact)
        self.assertIsNone(fg._choose([handed], 1, None, None, images.get))
        with patch.dict(os.environ, {'SystemRoot': r'C:\Windows'}):
            self.assertTrue(fg._same_editor(r'C:\Windows\System32\notepad.exe',
                r'C:\Program Files\WindowsApps\Microsoft.WindowsNotepad_11.0_x64__8wekyb3d8bbwe\Notepad\Notepad.exe'))

    def test_editor_launch_command(self):
        from core import editor_foreground as fg
        from core.project_source_open import source_editor_arguments
        from unittest.mock import Mock
        doc = Path('My Folder/Main.ahk')
        for exe, tail in [('Code.exe', ['--goto', str(doc)+':19']),
                          ('notepad++.exe', ['-n19', str(doc)]),
                          ('sublime_text.exe', [str(doc)+':19']),
                          ('notepad.exe', [str(doc)])]:
            editor = Path('My Apps') / exe
            args = source_editor_arguments(editor, doc, 19)
            stub = Mock(STARTF_USESHOWWINDOW=1, CREATE_NO_WINDOW=0x08000000)
            stub.STARTUPINFO.return_value.dwFlags = 0
            stub.Popen.return_value.pid = 88
            with patch.object(fg, 'subprocess', stub), patch.object(fg, 'request_foreground') as focus:
                fg.launch_editor(args, doc)
                self.assertEqual(stub.Popen.call_args.args[0], [str(editor), *tail])
                self.assertFalse(stub.Popen.call_args.kwargs['shell'])
                self.assertEqual(stub.Popen.call_args.kwargs['startupinfo'].wShowWindow, 1)
                focus.assert_called_once_with(88, str(editor), doc)
                focus.reset_mock()
                stub.Popen.side_effect = OSError('launch error')
                with self.assertRaises(OSError):
                    fg.launch_editor(args, doc)
                focus.assert_not_called()

    def test_editor_focus_worker(self):
        from core import editor_foreground as fg
        from unittest.mock import Mock
        with patch.object(fg, 'os', Mock(name='windows')) as platform, \
                patch.object(fg.threading, 'Thread') as thread, \
                patch.object(fg, '_activate', side_effect=OSError('denied')) as activate:
            platform.name = 'nt'
            fg.request_foreground(0)
            thread.assert_not_called()
            fg.request_foreground(105, 'editor', 'doc')
            thread.return_value.start.assert_called_once()
            self.assertTrue(thread.call_args.kwargs['daemon'])
            thread.call_args.kwargs['target']()
            activate.assert_called_once_with(105, 'editor', 'doc')
            thread.return_value.start.side_effect = RuntimeError('shutdown')
            fg.request_foreground(105)

    def test_preset_browse(self):
        """Authenticated selection returns a path only. No project or preference writes."""
        import shell_core
        import app_preferences as prefs
        for family in ('v1', 'v2'):
            with self.subTest(family=family), live_shell(family) as fixture:
                _, root, _, other, origin, url = fixture
                def snapshot():
                    return files(root), files(other), prefs.SETTINGS.read_bytes()
                before = snapshot()
                def browse(payload):
                    req = Request(url+'projects/preset-browse', data=json.dumps(payload).encode(),
                        headers={'Origin': origin, 'X-AHKMap-Control': 'close', 'Content-Type': 'application/json'})
                    with urlopen(req, timeout=20) as r:
                        return json.load(r)['project']
                with patch.object(shell_core, 'choose_file', return_value=r'C:\My App.exe') as file, \
                     patch.object(shell_core, 'choose_folder', return_value=r'C:\My Folder') as folder:
                    for invalid in ({}, {'kind':'unknown'}, {'kind':'app','path':'x'}):
                        with self.assertRaises(HTTPError):
                            browse(invalid)
                    file.assert_not_called()
                    folder.assert_not_called()
                    for kind in ('app','file'):
                        self.assertEqual(browse({'kind':kind}), {'path':file.return_value})
                        self.assertEqual(file.call_args.kwargs, {'programs_only':kind=='app'})
                    self.assertEqual(browse({'kind':'folder'}), {'path':folder.return_value})
                    folder.return_value = None
                    self.assertEqual(browse({'kind':'folder'}), {'cancelled':True})
                self.assertEqual(before, snapshot())

    def test_hotkey_view_preference(self):
        """Only explicit view choices persist, independently of the project and port."""
        import app_preferences as prefs
        for family in ('v1', 'v2'):
            with self.subTest(family=family), live_shell(family) as fixture:
                _, root, _, other, origin, url = fixture
                original = files(root), files(other), prefs.SETTINGS.read_bytes()
                def status():
                    with urlopen(url+'status.json', timeout=20) as r:
                        return json.load(r)['hotkey_view']
                def choose(payload):
                    req = Request(url+'settings/hotkey-view', data=json.dumps(payload).encode(),
                        headers={'Origin': origin, 'X-AHKMap-Control': 'close', 'Content-Type': 'application/json'})
                    with urlopen(req, timeout=20) as r:
                        self.assertTrue(json.load(r)['ok'])
                self.assertEqual(status(), 'body')
                path = prefs.DATA / 'hotkey-view.json'
                self.assertFalse(path.exists())
                path.write_bytes(b'"source"')
                with patch.object(prefs, 'atomic_json', side_effect=OSError('read only')):
                    self.assertEqual(status(), 'source')
                self.assertTrue(path.exists())
                self.assertEqual(status(), 'source')
                self.assertFalse(path.exists())
                self.assertEqual(prefs.read_preferences()['hotkey_view'], 'source')
                self.assertNotIn('hotkey_view', prefs.public_preferences())
                choose({'view': 'source'})
                for bad in ({'view': 'source', 'code': 'x'}, {'view': True}, {'view': 'invalid'}):
                    with self.assertRaises(HTTPError):
                        choose(bad)
                self.assertEqual(status(), 'source')
                choose({'view': 'body'})
                self.assertFalse(path.exists())
                path.write_bytes(b'"source"')
                self.assertEqual(status(), 'body')
                self.assertEqual(path.read_bytes(), b'"source"')
                prefs.update_preferences('en-US', 'consolas')
                saved = json.loads(prefs.SETTINGS.read_bytes())
                self.assertEqual(saved.pop('hotkey_view'), 'body')
                self.assertEqual(saved, json.loads(original[2]))
                self.assertEqual((files(root), files(other)), original[:2])

    def test_hotkey_body_edit_boundaries(self):
        """Real indexed units, unchanged file surroundings and staged refusal."""
        from core import v1_hotkey_operations as v1, v2_file_hotkeys as v2
        from legacy_hotkey import compressed
        for family in ('v1', 'v2'):
            with self.subTest(family=family), disposable(), simulated_ahk(), patch.object(v2, 'validate_v2_staged_main', return_value=None):
                pid, root = project(family)
                add_layouts(root)
                main = root / 'AHK/Main.ahk'
                if family == 'v1':
                    mapping = root / 'AHK/Features/KeymapsData.ahk'
                    text = mapping.read_text('utf-8')
                    mapping.write_text(text.replace('    ShiftAltGrMap := {}',
                        '    ShiftAltGrMap := {}\n    BaseMap["g"] := Chr(233)'), encoding='utf-8')
                cases = seed_body_edits(root, family)
                before = files(root)
                html, data, _, _ = preview(pid)
                self.assertEqual(files(root), before)
                self.assertEqual(html.count('hotkeyDraft.install();'), 1)
                self.assertEqual(html.count('id="hotkeyTrigger"'), 1)
                self.assertEqual(html.count('id="hotkeyChooser"'), 1)
                self.assertEqual(html.count('id="hotkeyChange"'), 1)
                chooser = html.split('<dialog class="modalBox" id="hotkeyChooser"', 1)[1].split('</dialog>', 1)[0]
                self.assertIn('id="hotkeyTrigger"', chooser)
                self.assertIn('<svg id="hotkeyKey"', chooser)
                self.assertNotIn('<select', chooser)
                self.assertIn('renderMousePicker(grid,', html)
                self.assertIn('renderPickerLegends(g,item,w,h,!!alias,KEYBOARD_LAYOUT)', html)
                self.assertIn('addPickerLabels(g,item,w,h,false,alias)', html)
                self.assertIn('addPickerLabels(g,item,Number(item.w),Number(item.h),true,pickerAlias(item))', html)
                for rel, scope in cases:
                    source = root / rel
                    original = source.read_bytes()
                    entry = named_hotkey_entry(data, rel, '^a')
                    self.assertEqual(entry['edit_mode'], 'static_block')
                    self.assertEqual(entry.get('e3_name') or entry.get('action_name'), 'Body café')
                    if family == 'v2':
                        target = data['v2_file_hotkey_targets'][rel]
                        self.assertIn(entry['line'], target['body_view_lines'])
                        for other in ('^i', '^j', '^k'):
                            projected = named_hotkey_entry(data, rel, other)
                            self.assertTrue(projected['e3_owned'])
                            self.assertNotIn(projected['line'], target['body_view_lines'])
                    def edit(trigger):
                        code = entry['source_code']
                        if family == 'v1':
                            code = code.split('\n', 1)[1].replace('^a::', trigger+'::', 1)
                            return v1.update_static_hotkey(pid, op='edit', source=rel,
                                start_line=entry['source_start_line'], end_line=entry['source_end_line'],
                                source_hash=entry['source_hash'], source_file_hash=entry['source_file_hash'],
                                encoded_payload=compressed(code), action_name='Body café', interpreter=Path('mock'))
                        return v2.write_file_hotkey(pid, op='edit', source=rel,
                            main_sha256=digest(main.read_bytes()), source_sha256=entry['source_file_hash'],
                            context=entry['e3_context'], old_trigger=entry['e3_trigger'],
                            code=code.replace('^a::', trigger+'::', 1), action_name='Body café',
                            folder=None, filename=None, include=True)
                    old = files(root/'AHK')
                    if not scope:
                        # Real v1 managed output / v2 existing binding. Do not rely
                        # on simulated interpreter checks to reject duplicates.
                        with self.assertRaisesRegex(TransactionError, 'custom output|Duplicate|overlaps'):
                            edit('g' if family == 'v1' else '^i')
                        self.assertEqual(files(root/'AHK'), old)
                    validator = (adapter, 'validate_v1_stage') if family == 'v1' else (v2, 'validate_v2_staged_main')
                    with patch.object(*validator, side_effect=TransactionError('staged refusal')) as rejected:
                        with self.assertRaisesRegex(TransactionError, 'staged refusal'):
                            edit('^b')
                        rejected.assert_called_once()
                    self.assertEqual(files(root/'AHK'), old)
                    edit('^b')
                    self.assertEqual(source.read_bytes(), original.replace(b'^a::', b'^b::', 1))
                    after = files(root/'AHK')
                    self.assertEqual({k for k in old.keys() | after.keys() if old.get(k)!=after.get(k)}, {rel[4:]})
                    with self.assertRaises(TransactionError):
                        edit('^c')
                    self.assertEqual(files(root/'AHK'), after)
                    updated = named_hotkey_entry(preview(pid)[1], rel, '^b')
                    self.assertEqual(updated['context'], entry['context'])
                    self.assertEqual(updated.get('e3_name') or updated.get('action_name'), 'Body café')
                    print(f'{family} {rel}: only ^a -> ^b, name, scope, bytes, rejection and stale checks PASS', flush=True)

    def test_win_hotkey_owned_writes(self):
        from legacy_hotkey import compressed
        from core import v1_hotkey_operations as v1, v2_file_hotkeys as v2
        with v1._builder_contract() as parser:
            for trigger in ('#p','#^p','#XButton1','#+F10','<#p','>#p','^#p','#sc01e','#vk41','#<^>!p'):
                v1._validate_candidate(parser,[trigger+'::MsgBox, Win'])
            for code in ('#Include foo::bar','#If WinActive::bad','#Unknown::bad','#p::\n#Include bad.ahk\nreturn','#p::\nMsgBox, Win\n#Warn\nreturn','#p::#Include bad.ahk'):
                with self.assertRaises(TransactionError):v1._validate_candidate(parser,code.splitlines())
        for family in ('v1','v2'):
            with self.subTest(family=family),disposable(),simulated_ahk(),patch.object(v2,'validate_v2_staged_main',return_value=None):
                pid,root=project(family);add_layouts(root);cases=seed_named_hotkeys(root,family)
                main=root/'AHK/Main.ahk'
                def body(trigger,word='Win'):
                    return trigger+('::MsgBox, '+word if family=='v1' else '::{\n    MsgBox("'+word+'")\n}')
                for idx,(rel,trigger,_) in enumerate(cases):
                    source=root/rel;entry=named_hotkey_entry(preview(pid)[1],rel,trigger);win=('#^p' if idx==0 else '#XButton1')
                    if family=='v1':
                        v1.add_static_hotkey(pid,source=rel,context=entry['context'],source_file_hash=digest(source.read_bytes()),encoded_payload=compressed(body(win)),action_name='Win probe',interpreter=Path('mock'))
                    else:
                        v2.write_file_hotkey(pid,op='add',main_sha256=digest(main.read_bytes()),source=rel,source_sha256=digest(source.read_bytes()),folder=None,filename=None,include=True,context=entry['e3_context'],code=body(win),action_name='Win probe')
                    item=named_hotkey_entry(preview(pid)[1],rel,win)
                    self.assertEqual(item.get('action_name') or item.get('e3_name'),'Win probe')
                    self.assertEqual(item['context'],entry['context'])
                    before=files(root);replacement=('#+F10' if idx==0 else '#p')
                    if family=='v1':
                        args=dict(source=rel,start_line=item['source_start_line'],end_line=item['source_end_line'],source_hash=item['source_hash'],source_file_hash=item['source_file_hash'],interpreter=Path('mock'))
                        with self.assertRaises(TransactionError):v1.update_static_hotkey(pid,op='edit',encoded_payload=compressed('#Include malicious::fake'),**args)
                        self.assertEqual(files(root),before)
                        v1.update_static_hotkey(pid,op='edit',encoded_payload=compressed(body(replacement,'Changed')),action_name='Win probe',**args)
                        with self.assertRaises(TransactionError):v1.update_static_hotkey(pid,op='delete',**args)
                    else:
                        args=dict(main_sha256=digest(main.read_bytes()),source=rel,source_sha256=item['source_file_hash'],folder=None,filename=None,include=True,context=item['e3_context'],old_trigger=item['e3_trigger'])
                        with self.assertRaises(TransactionError):v2.write_file_hotkey(pid,op='edit',code='#Include malicious::fake',**args)
                        self.assertEqual(files(root),before)
                        v2.write_file_hotkey(pid,op='edit',code=body(replacement,'Changed'),action_name='Win probe',**args)
                        with self.assertRaises(TransactionError):v2.write_file_hotkey(pid,op='delete',code=None,**args)
                    item=named_hotkey_entry(preview(pid)[1],rel,replacement)
                    self.assertEqual(item.get('action_name') or item.get('e3_name'),'Win probe')
                    if family=='v1':
                        v1.update_static_hotkey(pid,op='delete',source=rel,start_line=item['source_start_line'],end_line=item['source_end_line'],source_hash=item['source_hash'],source_file_hash=item['source_file_hash'],interpreter=Path('mock'))
                    else:
                        v2.write_file_hotkey(pid,op='delete',main_sha256=digest(main.read_bytes()),source=rel,source_sha256=item['source_file_hash'],folder=None,filename=None,include=True,context=item['e3_context'],old_trigger=item['e3_trigger'],code=None)
                    self.assertNotIn(replacement+'::',source.read_text('utf-8-sig'))
                    self.assertIn(trigger+'::',source.read_text('utf-8-sig'))
                for filename,trigger in [('WinOne.ahk','#p'),('WinTwo.ahk','#^p')]:
                    if family=='v1':
                        v1.add_new_static_hotkey(pid,folder='AHK/Hotkeys',filename=filename,context='Global',include='1',main_source_hash=digest(main.read_bytes()),encoded_payload=compressed(body(trigger)),action_name='Win new',interpreter=Path('mock'))
                    else:
                        v2.write_file_hotkey(pid,op='add-new',main_sha256=digest(main.read_bytes()),source=None,source_sha256=None,folder='AHK/Hotkeys',filename=filename,include=True,context='Global',code=body(trigger),action_name='Win new')
                    self.assertIn(filename,main.read_text('utf-8-sig'))
                    self.assertIn(trigger+'::',(root/'AHK/Hotkeys'/filename).read_text('utf-8-sig'))
                print(f'Win hotkey {family}: global/context add, edit, delete, stale, directive rejection and new-file links PASS',flush=True)

    def test_shared_v1_hotstring_source(self):
        from map_engine import hotstring_source as source
        from core import v1_snippet_operations as writer

        self.assertIs(writer.hotstring_source, source)
        lines = [';====', '; GENERAL', ';====', '', '::z::Last', '']
        block = source._build_snippet_block(':*:', 'a', 'text', 'First')
        lines = source._insert_snippet(lines, 'General', block, 'a')
        lines = source._sort_snippet_section(lines, 'General')
        parsed = source._parse_snippet_blocks(lines)
        self.assertEqual([(b['trigger'], b['options']) for b in parsed],
                         [('a', ':*:'), ('z', '::')])
        lines = source._remove_snippet_block(lines, parsed[0])
        self.assertEqual([b['trigger'] for b in source._parse_snippet_blocks(lines)], ['z'])
        self.assertEqual(source._build_snippet_block('::', 'multi', 'text', 'one\r\ntwo'),
                         ['::multi::', '(', 'one', 'two', ')'])
        self.assertEqual(source._build_snippet_block('::', 'script', 'script', '\nMsgBox, Test\n'),
                         ['::script::', 'MsgBox, Test', 'return'])
        with self.assertRaises(ValueError):
            source._build_snippet_block('::', 'invalid::trigger', 'text', 'bad')

    def test_shared_v1_keymap_source(self):
        from map_engine import keymap_source as source
        from core import v1_keymap_outputs as writer
        from core.v1_output_literals import encode_v1_output
        from core.v1_hotkey_operations import _builder_contract

        from core import v1_legacy_projection as projection

        self.assertIs(writer.keymap_source, source)
        self.assertIs(projection.keymap_source, source)
        self.assertIs(source._keymap_encode_string, encode_v1_output)
        with disposable():
            _, root = project('v1')
            lines = (root / writer.REL).read_text('utf-8-sig').splitlines()
            with _builder_contract() as parser:
                before = parser._output_source_map(lines)
                requested = {name: values.get('g', '') for name, values in before.items()}
                requested['BaseMap'] = 'quote " and ; ` literal'
                edited = writer._edit_only_changed_outputs(parser, lines, 'g', requested)
                expected = deepcopy(before)
                expected['BaseMap']['g'] = requested['BaseMap']
                self.assertEqual(parser._output_source_map(edited), expected)
                self.assertIn('BaseMap["g"] := ' + encode_v1_output(requested['BaseMap']),
                              [line.strip() for line in edited])
                self.assertEqual(writer._edit_only_changed_outputs(parser, edited, 'g', requested), edited)
                requested['BaseMap'] = ''
                self.assertEqual(writer._edit_only_changed_outputs(parser, edited, 'g', requested), lines)
                reserved = source._keymap_literal_reserved_keys
                self.assertEqual(reserved(parser, ['Keys := " A |b"', 'Keys .= "| F14 "'], 'Keys'),
                                 {'a', 'b', 'f14'})
                projection_lines = [
                    'Keys := "a|b"',
                    'Keymaps_LayerBindings.Push({name: "ShiftMap", map: ShiftMap, prefix: "F24 & ", layer: "F24"})',
                    'Keymaps_BlockPolicies.Push({prefix: "F24 & ", reserved: Keys})',
                ]
                projected = projection.inspect_projections(projection_lines, parser)
                self.assertEqual(projected['F24']['reserved'], {'a', 'b'})
                self.assertTrue(projected['F24']['enabled'])
                projection_lines[0] = 'Keys := Func()'
                self.assertEqual(projection.inspect_projections(projection_lines, parser), {})
                for invalid in ([], ['Keys .= "a"'], ['Keys := Func()'],
                                ['Keys := "a"', 'Keys := "b"']):
                    with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                        reserved(parser, invalid, 'Keys')

    def test_explicit_v1_output_grammar(self):
        from core.v1_output_literals import configure_managed_output_literals, encode_v1_output
        from core.v1_hotkey_operations import _builder_contract
        from core.visual_custom_outputs import render, parse
        from core import v1_keymap_outputs as writer

        with disposable():
            _, root = project('v1')
            lines = (root / writer.REL).read_text('utf-8-sig').splitlines()
            samples = ['a"b', '`n', 'x ; y', 'é', '\\', 'literal `"']
            with _builder_contract() as managed:
                before = managed._output_source_map
                entries = managed.parse_map_assignments
                configure_managed_output_literals(managed)
                self.assertIs(managed._output_source_map, before)
                self.assertIs(managed.parse_map_assignments, entries)
                # Use both the editor's strict parser and the rendered entries.
                for value in samples:
                    with self.subTest(value=value):
                        assignment = 'BaseMap["g"] := ' + encode_v1_output(value)
                        self.assertEqual(managed._output_source_map(lines + [assignment])['BaseMap']['g'], value)
                        output = managed.parse_map_assignments(managed.PROJECT_ROOT / 'test.ahk',
                                                                [assignment], {'BaseMap': [('Base', '$')]})
                        self.assertEqual([entry.output for entry in output], [value])
                for assignment in ('BaseMap["g"] := Func()', 'BaseMap["g"] := "x" garbage'):
                    with self.assertRaises(RuntimeError):
                        managed._output_source_map(lines + [assignment])
                with self.assertRaises(RuntimeError):
                    managed._output_source_map(lines + ['BaseMap["g"] := "x"'] * 2)
                self.assertEqual(managed._output_source_map(lines + ['BaseMap["g"] := Chr(233)'])['BaseMap']['g'], 'é')
                # A separately loaded standalone instance retains the original grammar.
                spec = spec_from_file_location('regression_standalone_literals', managed.__file__)
                standalone = module_from_spec(spec)
                sys.modules[spec.name] = standalone
                try:
                    spec.loader.exec_module(standalone)
                    standalone.configure_project(Path(managed.__file__).parent)
                    assignment = 'BaseMap["g"] := "a""b"'
                    with self.assertRaises(RuntimeError):
                        standalone._output_source_map(lines + [assignment])
                    self.assertEqual(managed._output_source_map(lines + [assignment])['BaseMap']['g'], 'a"b')
                    self.assertEqual(standalone._output_source_map(lines + ['BaseMap["g"] := "abc"'])['BaseMap']['g'], 'abc')
                finally:
                    sys.modules.pop(spec.name, None)
            rows = {('f14', 'g'): 'quote " and ; ` literal'}
            self.assertEqual(parse(render(rows, 'v1'), 'v1')[0], rows)

    def test_isolated_parser_without_renderer(self):
        from map_engine import project_parser
        from core.v1_hotkey_operations import _builder_contract
        from core.v1_output_literals import configure_managed_output_literals

        # No frontend, localization, helper or builder is staged by the writer.
        with _builder_contract() as managed:
            engine = Path(managed.__file__).parent
            self.assertEqual({p.name for p in engine.iterdir() if p.is_file()},
                             {'project_parser.py'})
            self.assertFalse(hasattr(managed, 'HTML_TEMPLATE'))
            self.assertFalse(hasattr(managed, 'write_source_launcher'))
            self.assertEqual(managed.parse_hotkey_lhs('^!j')[1], 'j')
            with project_parser.isolated_parser(engine) as standalone:
                self.assertIsNot(standalone, managed)
                self.assertIsNot(standalone.GETKEYSTATE_MODIFIERS, managed.GETKEYSTATE_MODIFIERS)
                managed.GETKEYSTATE_MODIFIERS['test-only'] = 'Test'
                self.assertNotIn('test-only', standalone.GETKEYSTATE_MODIFIERS)
                name = standalone.__name__
                self.assertIn(name, sys.modules)
                configure_managed_output_literals(managed)
                self.assertNotEqual(managed.KEYMAP_OUTPUT_ASSIGN_RE.pattern,
                                    standalone.KEYMAP_OUTPUT_ASSIGN_RE.pattern)
            self.assertNotIn(name, sys.modules)
            self.assertIn(managed.__name__, sys.modules)
            managed_name = managed.__name__
        self.assertNotIn(managed_name, sys.modules)
        # Importing the shared loader does not implicitly bind an actual project.
        self.assertFalse(hasattr(project_parser, 'PROJECT_ROOT'))

    def test_helper_projection(self):
        from core.helper_model import groups, initial_tab, project_entry
        from core.project_analysis import helper_hotkeys
        for family in ('v1', 'v2'):
            with self.subTest(family=family), disposable(), simulated_ahk():
                pid, root = project(family)
                seed_named_hotkeys(root, family)
                orphan = root/'AHK/Hotkeys/Orphan.ahk'
                orphan.write_text('F7::Return\n', encoding='utf-8')
                self.assertEqual(project_entry(str(root/'AHK'))['id'], pid)
                with self.assertRaises(ValueError):
                    project_entry(str(root/'AHK/Apps'))
                before = files(root)
                rows = helper_hotkeys(pid)
                self.assertEqual(before, files(root))
                app, base = groups(rows, 'NOTEPAD.EXE')
                self.assertEqual(app, [('Ctrl+Alt+k', 'Command prompt', False)])
                self.assertEqual(base, [('Ctrl+Alt+j', 'Open café', False)])
                self.assertEqual(groups(rows, 'Other.exe'), ([], base))
                self.assertEqual(groups(rows, '', 'CAFÉ'), ([], base))
                self.assertEqual(groups(rows, 'notepad.exe', '^!k'), (app, []))
                self.assertEqual(initial_tab('auto', app), 'application')
                self.assertEqual(initial_tab('auto', []), 'global')
                self.assertEqual(initial_tab('application', []), 'application')
                self.assertEqual(initial_tab('global', app), 'global')
                source = root/'AHK/Hotkeys/NamedTrial.ahk'
                source.write_bytes(source.read_bytes().replace(b'Open caf', b'Changed caf'))
                self.assertEqual(groups(helper_hotkeys(pid), '')[1][0][1], 'Changed café')

    def test_helper_scope(self):
        from core.helper_model import application, groups, inventory, options
        for value in ('!WinActive("ahk_exe a.exe")', '#If F()', '#IfWinNotActive ahk_exe a.exe',
                      'WinActive("ahk_exe a.exe") && Foo()', '#IfWinActive ahk_exe %x%.exe'):
            self.assertIsNone(application(value))
        self.assertEqual(application('#IfWinActive, ahk_exe A B.exe'), 'a b.exe')
        row = dict(source='x', raw='^j', combo='Ctrl+j', line=1, kind='hotkey')
        app = dict(row, line=2, source_context='#IfWinActive ahk_exe test.exe')
        items = [row, row, app, dict(row, line=3, generated_from='a'),
                 dict(row, line=4, required_keyboards=['Other']), dict(row, kind='hotstring'),
                 dict(row, line=6, excluded_mice=['Mouse']), dict(row, line=7, source_context='#If foo()')]
        entries = inventory(items, ['x'], {'mouse':'Mouse'})
        self.assertEqual(len(entries), 2)
        self.assertTrue(groups(entries, 'test.exe')[1][0][2])
        self.assertFalse(groups(entries, 'other.exe')[1][0][2])
        argv = ['folder', '123', '345', 'auto', 'right', 'on', 'on', 'off']
        self.assertEqual(options(argv).hwnd, 123)
        import io
        with patch('sys.stderr', io.StringIO()):
            for bad in (argv+['--run'], argv[:-1]+['maybe'], argv[:4]+['here']+argv[5:]):
                with self.assertRaises(SystemExit):
                    options(bad)

    def test_helper_preset_save(self):
        from core import v1_hotkey_operations as v1, v2_file_hotkeys as v2
        from legacy_hotkey import compressed
        from core.project_analysis import helper_hotkeys
        from map_engine.map_rendering import _preset_data
        preset = next(x for x in json.loads(_preset_data(ROOT/'app/map_engine')) if x['id']=='helper')
        for family in ('v1', 'v2'):
            with self.subTest(family=family), disposable(), simulated_ahk(), patch.object(v2, "validate_v2_staged_main"):
                pid, root = project(family)
                body = preset[family]
                for spec in preset['parameters']:
                    replacement = spec['default'] if spec['type']=='integer' else json.dumps(spec['default'])
                    body = body.replace('{{'+spec['id']+'}}', replacement)
                code = '^F7::'+('{' if family=='v2' else '')+'\n    '+body.replace('\n','\n    ')
                code += '\n'+('}' if family=='v2' else 'return')
                args = dict(folder='AHK/Hotkeys', filename='Guide.ahk', context='Global', action_name='Guide')
                checksum = digest((root/'AHK/Main.ahk').read_bytes())
                if family == 'v1':
                    v1.add_new_static_hotkey(pid, include='1', main_source_hash=checksum,
                        encoded_payload=compressed(code), interpreter=Path('mock'), **args)
                else:
                    v2.write_file_hotkey(pid, op='add-new', main_sha256=checksum, source=None,
                        source_sha256=None, include=True, code=code, **args)
                entry = named_hotkey_entry(preview(pid)[1], 'AHK/Hotkeys/Guide.ahk', '^F7')
                self.assertEqual(entry['edit_mode'], 'static_block')
                self.assertIn(['', 'Ctrl+F7', 'Guide', '^F7'], helper_hotkeys(pid))

    def test_command_preset_templates(self):
        from core.map_engine_stage import stage_engine
        from map_engine.map_rendering import load_html_template
        engine = ROOT / 'app/map_engine'
        with tempfile.TemporaryDirectory() as td:
            staged = Path(td) / 'engine'
            stage_engine(engine / 'build_hotkey_map.py', staged)
            self.assertEqual(load_html_template(engine, managed=True),
                             load_html_template(staged, managed=True))
            folder = staged / 'presets'
            template = folder / 'v2/message.ahk.template'
            template.write_text('MsgBox({{missing}})', encoding='utf-8')
            with self.assertRaises(ValueError):
                load_html_template(staged, managed=True)
            template.write_text('MsgBox({{value}}) ; </script>', encoding='utf-8')
            self.assertNotIn(' ; </script>', load_html_template(staged, managed=True))
            path = folder / 'catalog.json'
            items = json.loads(path.read_text('utf-8'))
            self.assertEqual([(a['id'], a['group']) for a in items[-3:]],
                             [('map', 'ahkmap'), ('restart', 'ahkmap'), ('helper', 'ahkmap')])
            from core.helper_model import TABS, POSITIONS, options
            params = items[-1]['parameters']
            self.assertEqual(tuple(params[0]['options']), TABS)
            self.assertEqual(tuple(params[1]['options']), POSITIONS)
            defaults = [f['default'] for f in params]
            self.assertEqual(defaults, ['auto', 'center', 'off', 'on', 'on', '7'])
            self.assertEqual((params[-1]['min'],params[-1]['max']),(3,20))
            self.assertEqual(options(['folder','0','0',*defaults[:-1]]).rows,7)
            for value in ('3','20'):
                self.assertEqual(options(['folder','0','0',*defaults[:-1],value]).rows,int(value))
            options(['folder', '0', '0', *defaults])
            for family in ('v1', 'v2'):
                launch = (folder / family / 'map.ahk.template').read_text('utf-8')
                restart = (folder / family / 'restart.ahk.template').read_text('utf-8')
                helper = (folder / family / 'helper.ahk.template').read_text('utf-8')
                self.assertLess(helper.index('GetForegroundWindow'), helper.index('helper_window.pyw'))
                self.assertIn('GetWindowThreadProcessId', helper)
                self.assertNotIn('--restart-managed', helper)
                for body in (launch, restart):
                    for marker in ('A_ScriptDir', 'pythonw.exe', 'launch.pyw', 'Hide', 'FileExist'):
                        self.assertIn(marker, body)
                    self.assertNotIn('AHKMap_OpenFromTray', body)
                self.assertNotIn('--restart-managed', launch)
                self.assertLess(restart.index('KeyWait'), restart.index('--restart-managed'))
                for marker in ('A_ThisHotkey', 'GetCurrentProcessId', '--expected-pid', '--notify-restart'):
                    self.assertIn(marker, restart)
                self.assertNotIn('Reload', restart)
            items[0]['id'] = '../outside'
            path.write_text(json.dumps(items), encoding='utf-8')
            with self.assertRaises(ValueError):
                load_html_template(staged, managed=True)
            self.assertNotIn('const commandPresets=', load_html_template(staged))

    def test_explicit_frontend_variants(self):
        from map_engine.map_rendering import load_html_template, select_frontend_variant
        engine = ROOT / 'app/map_engine'
        standalone = load_html_template(engine)
        managed = load_html_template(engine, managed=True)
        for document in (standalone, managed):
            self.assertNotIn('MAP_VARIANT_', document)
            self.assertEqual(document.count('__DATA__'), 1)
            self.assertEqual(document.count('__UI_MESSAGES__'), 1)
        # The managed document owns the shell settings controls and the
        # all-layers base-key exception; the standalone document does not.
        self.assertNotIn('id="hotkeyBodyView"', standalone)
        self.assertNotIn('hotkeyDraft.', standalone)
        for marker in ('const commandPresets=', 'id="presetPanel"', 'id="presetUse"'):
            self.assertNotIn(marker, standalone)
            self.assertEqual(managed.count(marker), 1)
        self.assertNotIn('MAP_INLINE_COMMAND_PRESETS', managed)
        self.assertNotIn('id="hotkeyChooser"', standalone)
        self.assertIn('id="hotkeyBodyView"', managed)
        self.assertNotIn('id="ahkmapRestoreSession"', standalone)
        self.assertIn('id="ahkmapRestoreSession"', managed)
        self.assertIn('id="ahkmapAutoRestartMain"', managed)
        self.assertIn('id="ahkmapHighlightOutputs"', managed)
        self.assertLess(managed.index('for="generalLanguage"'), managed.index('for="generalCodeFont"'))
        self.assertGreater(standalone.index('for="generalLanguage"'), standalone.index('for="generalCodeFont"'))
        self.assertIn('if(allLayersToggle.checked&&activeModifiers.size)return [];', managed)
        self.assertIn('if(allLayersToggle.checked)return [];', standalone)
        self.assertIn("const mapLang=new URLSearchParams", managed)
        self.assertNotIn("const mapLang=new URLSearchParams", standalone)
        # Scroll locking is a managed-only context dialog lifecycle behavior.
        self.assertNotIn('__AHKMAP_CONTEXT_SCROLL_LOCK__', standalone)
        self.assertEqual(managed.count('__AHKMAP_CONTEXT_SCROLL_LOCK__'), 3)
        self.assertIn('function openContextModal(){\n  window.__AHKMAP_CONTEXT_SCROLL_LOCK__(true);', managed)
        self.assertIn('function closeContextModal(){\n  window.__AHKMAP_CONTEXT_SCROLL_LOCK__(false);', managed)
        self.assertIn('window.__AHKMAP_CONTEXT_SCROLL_LOCK__=function(locked)', managed)
        self.assertNotIn('nativeRemapControls(false);', standalone)
        self.assertIn('function openVirtualInputModal(item){\n  nativeRemapControls(false);', managed)
        for kind, start, middle, end in (
                ('html', '<!-- MAP_VARIANT_MANAGED -->', '<!-- MAP_VARIANT_STANDALONE ', ' MAP_VARIANT_END -->'),
                ('js', '/* MAP_VARIANT_MANAGED */', '/* MAP_VARIANT_STANDALONE ', ' MAP_VARIANT_END */')):
            valid = 'a' + start + 'M' + middle + 'S' + end + 'z'
            self.assertEqual(select_frontend_variant(valid, kind=kind, managed=True), 'aMz')
            self.assertEqual(select_frontend_variant(valid, kind=kind, managed=False), 'aSz')
            for broken in (start, middle, end, start + start + middle + end, start + middle,
                           start + middle + ("*/" if kind == "js" else "-->") + end):
                for flag in (True, False):
                    with self.assertRaises(RuntimeError):
                        select_frontend_variant(broken, kind=kind, managed=flag)

    def test_mouse_configurator_source_assembly(self):
        from core.map_engine_stage import stage_engine, stage_parser
        from map_engine.map_rendering import load_html_template
        engine = ROOT / 'app/map_engine'
        slot = '/* MAP_INLINE_MOUSE_CONFIGURATOR */'
        fragment = 'frontend/mouse_configurator.js'
        source = (engine / 'frontend/map.js').read_text('utf-8')
        mouse = (engine / fragment).read_text('utf-8')
        self.assertEqual(source.count(slot), 1)
        self.assertNotIn('function initMouseConfigurator(){', source)
        self.assertIn('function initMouseConfigurator(){', mouse)
        with tempfile.TemporaryDirectory() as td:
            staged = Path(td) / 'engine'
            parser_only = Path(td) / 'parser'
            parser_only.mkdir()
            stage_engine(engine / 'build_hotkey_map.py', staged)
            stage_parser(engine / 'build_hotkey_map.py', parser_only)
            self.assertEqual((staged / fragment).read_bytes(), (engine / fragment).read_bytes())
            self.assertFalse((parser_only / 'frontend').exists())
            for managed in (False, True):
                document = load_html_template(staged, managed=managed)
                self.assertEqual(document, load_html_template(engine, managed=managed))
                self.assertNotIn(slot, document)
                self.assertEqual(document.count('function initMouseConfigurator(){'), 1)
                self.assertLess(document.index('function keyboardFinalizeDraftIds('),
                                document.index('function initMouseConfigurator(){'))
                self.assertLess(document.index('function initMouseConfigurator(){'),
                                document.index('function openKeyboardConfigurator(){'))
            main = staged / 'frontend/map.js'
            for broken in (source.replace(slot, ''), source + slot):
                main.write_text(broken, encoding='utf-8')
                with self.assertRaises(RuntimeError):
                    load_html_template(staged)
            main.write_text(source, encoding='utf-8')
            (staged / fragment).write_text(mouse + slot, encoding='utf-8')
            with self.assertRaises(RuntimeError):
                load_html_template(staged)
            (staged / fragment).unlink()
            with self.assertRaises(FileNotFoundError):
                load_html_template(staged)

    def test_keyboard_configurator_source_assembly(self):
        from core.map_engine_stage import stage_engine, stage_parser
        from map_engine.map_rendering import load_html_template
        engine = ROOT / 'app/map_engine'
        slot = '/* MAP_INLINE_KEYBOARD_CONFIGURATOR */'
        mouse_slot = '/* MAP_INLINE_MOUSE_CONFIGURATOR */'
        fragment = 'frontend/keyboard_configurator.js'
        source = (engine / 'frontend/map.js').read_text('utf-8')
        keyboard = (engine / fragment).read_text('utf-8')
        self.assertEqual(source.count(slot), 1)
        self.assertNotIn('function renderKeyboardEditor(){', source)
        self.assertIn('function renderKeyboardEditor(){', keyboard)
        self.assertIn('function initKeyboardConfigurator(){', source)
        with tempfile.TemporaryDirectory() as td:
            staged = Path(td) / 'engine'
            parser_only = Path(td) / 'parser'
            parser_only.mkdir()
            stage_engine(engine / 'build_hotkey_map.py', staged)
            stage_parser(engine / 'build_hotkey_map.py', parser_only)
            self.assertEqual((staged / fragment).read_bytes(), (engine / fragment).read_bytes())
            self.assertFalse((parser_only / 'frontend').exists())
            for managed in (False, True):
                document = load_html_template(staged, managed=managed)
                self.assertEqual(document, load_html_template(engine, managed=managed))
                self.assertNotIn(slot, document)
                self.assertNotIn(mouse_slot, document)
                self.assertEqual(document.count('function renderKeyboardEditor(){'), 1)
                self.assertLess(document.index('function renderMouseEditorOverview('),
                                document.index('function renderKeyboardEditor(){'))
                self.assertLess(document.index('function renderKeyboardEditor(){'),
                                document.index('function draftKeySlug('))
            main = staged / 'frontend/map.js'
            for broken in (source.replace(slot, ''), source + slot):
                main.write_text(broken, encoding='utf-8')
                with self.assertRaises(RuntimeError):
                    load_html_template(staged)
            main.write_text(source, encoding='utf-8')
            for nested in (slot, mouse_slot):
                (staged / fragment).write_text(keyboard + nested, encoding='utf-8')
                with self.assertRaises(RuntimeError):
                    load_html_template(staged)
            (staged / fragment).unlink()
            with self.assertRaises(FileNotFoundError):
                load_html_template(staged)


    def test_golden_rendering_and_generated_scripts(self):
        actual = capture()
        expected = json.loads(EXPECTED.read_text('utf-8'))
        # Prospective reference: exact RC4 baseline plus the separately
        # recorded legend and English-profile catalog/HTML differences.
        # Never regenerate to hide a failure.
        self.assertEqual(set(actual), set(expected))
        for group in ('previews', 'generated_scripts'):
            self.assertEqual(set(actual[group]), set(expected[group]), group)
            for name, reference in expected[group].items():
                with self.subTest(group=group, name=name):
                    if isinstance(reference, dict):
                        self.assertEqual(set(actual[group][name]), set(reference))
                        for field, checksum in reference.items():
                            with self.subTest(field=field):
                                self.assertEqual(actual[group][name][field], checksum)
                    else:
                        self.assertEqual(actual[group][name], reference)

    def test_golden_normalization_scope(self):
        # Reordering the two lookup maps is allowed; changing a value, a
        # different object's key order, an array order, or HTML is not.
        original = {'generated_at': 'now', 'keymap_editor': {'outputs': {'B': {}, 'A': {}}},
                    'ahkmap_context_labels': {'Z': 'z', 'A': 'a'},
                    'ordered': {'b': 1, 'a': 2}, 'entries': ['x', 'y'],
                    'unrelated': {'outputs': {'B': {}, 'A': {}}}}
        def hashes(data, prefix=''):
            suffix = ';'
            return golden_fingerprints(prefix + 'const DATA = ' + json.dumps(data) + suffix, data, prefix, suffix, {})
        reference = hashes(original)
        changed = deepcopy(original)
        changed['generated_at'] = 'later'
        changed['keymap_editor']['outputs'] = {'A': {}, 'B': {}}
        changed['ahkmap_context_labels'] = {'A': 'a', 'Z': 'z'}
        self.assertEqual(hashes(changed), reference)
        for key in ('entries', 'ordered', 'ahkmap_context_labels', 'keymap_editor', 'unrelated'):
            changed = deepcopy(original)
            if key == 'entries':
                changed[key].reverse()
            elif key == 'ordered':
                changed[key] = dict(reversed(list(changed[key].items())))
            elif key == 'ahkmap_context_labels':
                changed[key]['A'] = 'different'
            elif key == 'keymap_editor':
                changed[key]['outputs']['A'] = {'x': 'different'}
            else:
                changed[key]['outputs'] = {'A': {}, 'B': {}}
            self.assertNotEqual(hashes(changed)['strict_html_sha256'], reference['strict_html_sha256'])
            self.assertNotEqual(hashes(changed)['data_sha256'], reference['data_sha256'])
        self.assertNotEqual(hashes(original, prefix='<!-- change -->')['html_envelope_sha256'],
                            reference['html_envelope_sha256'])

    def test_private_projection_reserves_native_remap_target(self):
        from core.v1_keymap_outputs import REL
        with disposable(), simulated_ahk():
            pid, root = project('v1')
            add_layouts(root)
            _, data, _, _ = preview(pid)
            self.assertIn('F24', data['native_remap_state']['eligible']['End']['scoped_targets'])
            source = root / REL
            original = source.read_bytes()
            anchor = b'    Keymaps_LayerBindings.Push({name: "ShiftAltGrMap", map: ShiftAltGrMap, prefix: "+<^>!", layer: "Shift+AltGr"})'
            self.assertEqual(original.count(anchor), 1)
            sep = b'\r\n' if b'\r\n' in original else b'\n'
            private = b'    Keymaps_LayerBindings.Push({name: "ShiftAltGrMap", map: ShiftAltGrMap, prefix: "F24 & ", layer: "F24"})'
            source.write_bytes(original.replace(anchor, anchor + sep + private))
            _, data, _, _ = preview(pid)
            self.assertIn({'trigger': 'F24', 'map': 'ShiftAltGrMap'}, data['keymap_editor']['standard_projections'])
            state = data['native_remap_state']
            self.assertTrue(state['writable'])
            self.assertNotIn('F24', state['targets'])
            self.assertIn('F14', state['eligible']['End']['scoped_targets'])
            before = files(root / 'AHK')
            for scoped in (True, False):
                with self.assertRaisesRegex(TransactionError, 'source or target unavailable'):
                    rem.write(pid, remap_request(data, 'F24', scoped), interpreter=Path('mock'))
                self.assertEqual(files(root / 'AHK'), before)
            mouse_request=dict(control_id='rbutton',target='F24',layout_only=True,
                               main_hash=state['main_hash'],source_hash=state['source_hash'],
                               mouse_id=data['active_devices']['mouse'],mouse_layout_hash=data['mouse_layout_hash'])
            with self.assertRaisesRegex(TransactionError,'reserved by existing project inputs'):
                rem.write_mouse(pid,mouse_request,interpreter=Path('mock'))
            self.assertEqual(files(root / 'AHK'),before)
            rem.write(pid, remap_request(data, 'F14'), interpreter=Path('mock'))
            self.assertEqual(source.read_bytes(), original.replace(anchor, anchor + sep + private))
            self.assertEqual(rem.parse((root / rem.SOURCE).read_bytes(), 'v1'), [row('End', 'F14', 'Laptop')])

    def test_strict_python_source_check(self):
        spec = spec_from_file_location('check_python_sources', ROOT / 'build/check_python_sources.py')
        checker = module_from_spec(spec)
        spec.loader.exec_module(checker)
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'probe.pyw'
            path.write_bytes(b'x = 1\n')
            checker.check_source(path)
            for invalid in (b'x = (\n', b'x = "' + bytes([92]) + b's"\n'):
                path.write_bytes(invalid)
                with self.assertRaises((SyntaxError, Warning)):
                    checker.check_source(path)
            self.assertFalse((Path(td) / '__pycache__').exists())

    def test_remap_canonical_and_conflicts(self):
        for family in ('v1', 'v2'):
            with self.subTest(family=family):
                for rows in ([], [row('End', 'F14')],
                             [row('End', 'F14', 'Laptop'), row('End', 'F15', 'Desktop')],
                             [row('End', 'F14', 'Laptop'), row('F14', 'End', 'Desktop')]):
                    raw = rem.render(rows, family)
                    self.assertEqual(rem.render(rem.parse(raw, family), family), raw)
                    with self.assertRaises(TransactionError):
                        rem.parse(raw + b'; manual change\n', family)
                for rows in ([row('End', 'F14'), row('End', 'F15', 'Laptop')],
                             [row('End', 'F14', 'Laptop'), row('End', 'F15', 'laptop')],
                             [row('End', 'F14', 'Laptop'), row('sc14F', 'F15', 'Laptop')],
                             [row('End', 'F14', 'Laptop'), row('F14', 'F15')],
                             [row('End', 'F14', 'Laptop'), row('F14', 'End', 'Laptop')],
                             [row('End', 'F14', 'bad"')]):
                    with self.assertRaises(TransactionError):
                        rem.render(rows, family)

    def test_compound_remap_thread_delay_and_rc4_compatibility(self):
        """The RC4 bodies remain readable, but new saves emit local delays."""
        for family in ('v1','v2'):
            with self.subTest(family=family), disposable(), simulated_ahk():
                pid,root=project(family);add_layouts(root);extend_mouse_fixture(root)
                path=root/'Hardware/Layouts/Keyboards/Laptop.json'
                model=json.loads(path.read_bytes());model['input_profile']='windows-it'
                model['keys'].append(dict(id='fn',physical_id='Custom.fn',input='F24',label='Fn',x=0,y=8,w=1,h=1))
                path.write_text(json.dumps(model),encoding='utf-8')
                rows=[dict(physical='Custom.fn',source='F24',target='Shift+AltGr',keyboard_id='Laptop'),row('End','F14'),dict(physical='xbutton1',source='XButton1',target='Ctrl+Shift',device='mouse',mouse_id='Mouse')]
                command=b'SetKeyDelay, -1, -1' if family=='v1' else b'SetKeyDelay(-1, -1)'
                old=rem.render(rows,family,legacy_compound_delay=True)
                # Explicit RC4 body, not a permissive parser or synthesized metadata.
                expected=(b'*F24::SendEvent, {Blind}{LShift DownR}{LCtrl DownR}{RAlt DownR}\n*F24 Up::SendEvent, {Blind}{RAlt Up}{LCtrl Up}{LShift Up}\n' if family=='v1' else b'*F24::SendEvent("{Blind}{LShift DownR}{LCtrl DownR}{RAlt DownR}")\n*F24 Up::SendEvent("{Blind}{RAlt Up}{LCtrl Up}{LShift Up}")\n')
                self.assertIn(expected,old);self.assertNotIn(command,old)
                new=rem.render(rows,family)
                self.assertEqual(new.count(command),4)
                self.assertIn(b'{Blind}{LShift DownR}{LCtrl DownR}{RAlt DownR}',new)
                self.assertIn(b'{Blind}{RAlt Up}{LCtrl Up}{LShift Up}',new)
                self.assertIn(b'#InputLevel 1\n',new);self.assertTrue(new.endswith(b'#InputLevel 0\n'))
                self.assertCountEqual(rem.parse(old,family),rows);self.assertCountEqual(rem.parse(new,family),rows)
                self.assertCountEqual(rem.parse(rem.render(rows,family,legacy_fkeys=True,legacy_compound_delay=True),family),rows)
                # No change in source/target order, ordinary remaps, click guard or scopes.
                self.assertEqual(rem.remap_lines('End','F14',family),rem.remap_lines('End','F14',family,legacy_compound_delay=True))
                self.assertEqual(rem.remap_lines('F1','RButton',family),rem.remap_lines('F1','RButton',family,legacy_compound_delay=True))
                for altered in (new.replace(command,command.replace(b'-1',b'0'),1),new+b'; manual\n',new.replace(b'{RAlt Up}',b'{RAlt DownR}',1)):
                    with self.assertRaises(TransactionError):rem.parse(altered,family)
                source=root/rem.SOURCE;source.write_bytes(old)
                main=root/rem.MAIN;main.write_bytes(main.read_bytes()+b'\n'+rem.INCLUDE.encode()+b'\n')
                before=files(root/'AHK');data=preview(pid)[1]
                self.assertTrue(data['native_remap_state']['writable'])
                self.assertEqual(files(root/'AHK'),before)
                # An explicit mouse save upgrades timing without regressing an
                # existing keyboard F-key to shorthand (old-timing != old-F-key).
                rem.write_mouse(pid,mouse_request(data,'Ctrl+Shift','xbutton1',True),interpreter=Path('mock'))
                self.assertEqual(source.read_bytes(),new)
                self.assertEqual({k:v for k,v in files(root/'AHK').items() if k!='Features/MapNativeRemaps.ahk'}, {k:v for k,v in before.items() if k!='Features/MapNativeRemaps.ahk'})
                # Reproduce the maintainer's explicit re-save of an existing
                # F24 -> Shift+AltGr rule, using a fresh RC4 body and hashes.
                source.write_bytes(old)
                data=preview(pid)[1];self.assertTrue(data['native_remap_state']['writable'])
                rem.write(pid,dict(remap_request(data,'Shift+AltGr',True),physical_id='Custom.fn'),interpreter=Path('mock'))
                self.assertEqual(source.read_bytes(),new)
                data=preview(pid)[1]
                rem.write(pid,dict(remap_request(data,'AltGr',True),physical_id='Custom.fn'),interpreter=Path('mock'))
                updated=source.read_bytes();self.assertEqual(updated.count(command),4)
                self.assertIn(b'{Blind}{LCtrl DownR}{RAlt DownR}',updated)
                self.assertIn(b'{Blind}{RAlt Up}{LCtrl Up}',updated)
                data=preview(pid)[1]
                rem.write(pid,dict(remap_request(data,'',True),physical_id='Custom.fn'),interpreter=Path('mock'))
                self.assertCountEqual(rem.parse(source.read_bytes(),family),rows[1:])
                print(f'Compound timing and RC4 compatibility {family}: PASS',flush=True)

    def test_four_space_hotkey_body_writes(self):
        """The editor's 4-space body is preserved relative to the owned scope."""
        import re
        from legacy_hotkey import compressed
        from core.v1_hotkey_operations import add_static_hotkey
        from core import v2_file_hotkeys
        for family in ('v1','v2'):
            with self.subTest(family=family),disposable(),simulated_ahk(),patch.object(v2_file_hotkeys,'validate_v2_staged_main',return_value=None):
                pid,root=project(family);add_layouts(root)
                cases=seed_named_hotkeys(root,family)
                for index,(rel,trigger,_) in enumerate(cases):
                    source=root/rel;original=source.read_bytes()
                    entry=named_hotkey_entry(preview(pid)[1],rel,trigger)
                    before=files(root/'AHK')
                    new_trigger='^!p' if index==0 else '^!o'
                    body=['MsgBox, IndentA','MsgBox, IndentB'] if family=='v1' else ['MsgBox("IndentA")','MsgBox("IndentB")']
                    opening=new_trigger+'::'+('{' if family=='v2' else '')
                    closing='return' if family=='v1' else '}'
                    code='\n'.join([opening,*['    '+line for line in body],closing])
                    if family=='v1':
                        add_static_hotkey(pid,source=rel,context=entry['context'],source_file_hash=digest(original),encoded_payload=compressed(code),action_name='Indent probe',interpreter=Path('mock'))
                    else:
                        v2_file_hotkeys.write_file_hotkey(pid,op='add',main_sha256=digest((root/'AHK/Main.ahk').read_bytes()),source=rel,source_sha256=digest(original),folder=None,filename=None,include=True,context=entry['e3_context'],code=code,action_name='Indent probe')
                    raw=source.read_bytes();self.assertTrue(raw.startswith(b'\xef\xbb\xbf'))
                    self.assertNotIn(b'\n',raw.replace(b'\r\n',b''))
                    lines=raw.decode('utf-8-sig').splitlines()
                    # Scope indentation remains writer-owned (may contain a tab).
                    # The newly typed body must add exactly four spaces to it.
                    matches=[i for i,line in enumerate(lines) if line.lstrip(' \t').casefold()==opening.casefold()]
                    self.assertEqual(len(matches),1,lines)
                    at=matches[0];prefix=re.match(r'[ \t]*',lines[at])[0]
                    self.assertEqual(lines[at+1:at+4],[prefix+'    '+body[0],prefix+'    '+body[1],prefix+closing])
                    # No rewriting of original bindings, comments or unrelated files.
                    original_lines=original.decode('utf-8-sig').splitlines();remaining=iter(lines)
                    self.assertTrue(all(any(old_line==new_line for new_line in remaining) for old_line in original_lines),lines)
                    after=files(root/'AHK');self.assertEqual({k for k in before.keys()|after.keys() if before.get(k)!=after.get(k)},{rel[4:]})
                    self.assertEqual(named_hotkey_entry(preview(pid)[1],rel,new_trigger)['context'],entry['context'])
                print(f'Four-space hotkey bodies {family}: global/context relative indentation and source preservation PASS',flush=True)

    def test_named_hotkey_http_edit_roundtrip(self):
        """Edit, rename and intentionally clear names without losing adjacent source."""
        from legacy_hotkey import compressed
        from core import v2_file_hotkeys
        for family in ('v1','v2'):
            with self.subTest(family=family),live_shell(family) as fixture,patch.object(v2_file_hotkeys,'validate_v2_staged_main',return_value=None):
                pid,root,_,other_root,origin,url=fixture
                cases=seed_named_hotkeys(root,family);other_before=files(other_root)
                headers={'Origin':origin,'X-AHKMap-Control':'close','Content-Type':'application/json'}
                def submit(endpoint,req):
                    request=Request(url+'projects/'+endpoint,data=json.dumps(dict(req,id=pid)).encode(),headers=headers)
                    with urlopen(request,timeout=90) as response:self.assertTrue(json.load(response)['ok'])
                for rel,trigger,description in cases:
                    source=root/rel
                    for name,body in ((description,'Updated'),('Renamed action','Renamed'),('','Cleared')):
                        data=preview(pid)[1];entry=named_hotkey_entry(data,rel,trigger)
                        self.assertEqual(entry['edit_mode'],'static_block')
                        if family=='v1':
                            endpoint='hotkey-write'
                            req=dict(op='edit',file=rel,start_line=entry['source_start_line'],end_line=entry['source_end_line'],source_hash=entry['source_hash'],source_file_hash=entry['source_file_hash'],payload=compressed(trigger+'::MsgBox, '+body),action_name=name)
                        else:
                            self.assertTrue(entry.get('e3_owned'),entry)
                            endpoint='v2-file-hotkey-write'
                            req=dict(op='edit',file=rel,source_sha256=entry['source_file_hash'],main_sha256=data['v2_file_hotkey_state']['main_sha256'],context=entry['e3_context'],old_trigger=entry['e3_trigger'],code=trigger+'::{\n    MsgBox("'+body+'")\n}',action_name=name,include=True)
                        before=files(root/'AHK')
                        with self.assertRaises(HTTPError):submit(endpoint,dict(req,action_name='Injected\n#Include malicious.ahk'))
                        self.assertEqual(files(root/'AHK'),before)
                        submit(endpoint,req)
                        text=source.read_bytes().decode('utf-8-sig')
                        self.assertIn(body,text)
                        self.assertIn('; Unrelated note\r\n',text);self.assertIn('; End of file\r\n',text)
                        self.assertTrue(source.read_bytes().startswith(b'\xef\xbb\xbf'))
                        self.assertNotIn('\n',text.replace('\r\n',''))
                        if name:self.assertEqual(text.count('; '+name+'\r\n'),1)
                        else:self.assertNotIn('; Renamed action',text)
                        after=files(root/'AHK')
                        self.assertEqual({k for k in before.keys()|after.keys() if before.get(k)!=after.get(k)},{rel[4:]})
                        updated=named_hotkey_entry(preview(pid)[1],rel,trigger)
                        self.assertEqual(updated.get('action_name') or updated.get('e3_name') or '',name)
                        self.assertEqual(updated['context'],entry['context'])
                        with self.assertRaises(HTTPError):submit(endpoint,req)
                        self.assertEqual(files(root/'AHK'),after)
                    self.assertEqual(files(other_root),other_before)
                print(f'Named hotkey HTTP roundtrip {family}: global/context preserve, rename, clear, stale, invalid name PASS',flush=True)

    def test_remap_writes_scope_and_stale_rejection(self):
        for family in ('v1', 'v2'):
            with self.subTest(family=family), disposable(), simulated_ahk():
                pid, root = project(family)
                add_layouts(root)
                _, data, _, _ = preview(pid)
                req = remap_request(data, 'F14')
                rem.write(pid, req, interpreter=Path('mock'))
                raw = (root / rem.SOURCE).read_bytes()
                self.assertEqual(rem.parse(raw, family), [row('End', 'F14', 'Laptop')])
                before = files(root / 'AHK')
                with self.assertRaises(TransactionError):
                    rem.write(pid, req, interpreter=Path('mock'))
                self.assertEqual(files(root / 'AHK'), before)
                with self.assertRaises(TransactionError):
                    rem.guard_layout_delete(pid, family, 'Laptop')
                select = choose_active_device if family == 'v1' else v2_hardware_manage.select_v2_hardware
                select(pid, kind='keyboard', layout_id='Desktop', expected_id='Laptop')
                self.assertEqual(files(root / 'AHK'), before)
                _, data, _, _ = preview(pid)
                self.assertFalse(data['native_remap_state']['active_rows'])
                with self.assertRaises(TransactionError):
                    rem.write(pid, remap_request(data, 'F15', False), interpreter=Path('mock'))
                self.assertEqual(files(root / 'AHK'), before)
                rem.write(pid, remap_request(data, 'F15'), interpreter=Path('mock'))
                _, data, _, _ = preview(pid)
                self.assertEqual(data['native_remap_state']['active_rows'][0]['native_target'], 'F15')
                rem.write(pid, remap_request(data, ''), interpreter=Path('mock'))
                self.assertEqual((root / rem.SOURCE).read_bytes(), raw)

    def test_native_mouse_remap_records(self):
        def mouse(source, target, ident=None):
            record = dict(device='mouse', physical=source.lower(), source=source, target=target)
            if ident is not None:
                record['mouse_id'] = ident
            return record

        for family in ('v1', 'v2'):
            with self.subTest(family=family):
                keyboard = row('End', 'F14', 'Laptop')
                rows = [keyboard, mouse('RButton', 'F15', 'Mouse'), mouse('RButton', 'F16', 'Other'),
                        mouse('MButton', 'F17'), mouse('XButton1', 'F18'), mouse('XButton2', 'F19')]
                for legacy in (False, True):
                    raw = rem.render(rows, family, legacy_fkeys=legacy)
                    parsed = rem.parse(raw, family)
                    self.assertEqual(rem.render(parsed, family, legacy_fkeys=legacy), raw)
                    self.assertIn(b'AHKMapNativeRemapKeyboard()', raw)
                    self.assertIn(b'AHKMapNativeRemapMouse()', raw)
                    self.assertIn(b'*RButton Up::SendEvent', raw)
                    self.assertIn(b'{F15 DownR}', raw)
                    self.assertIn(b'{F15 Up}', raw)
                    self.assertIn(b'@AHKMAP-NATIVE-REMAP: End End F14 Laptop', raw)
                    self.assertIn(b'@AHKMAP-NATIVE-MOUSE-REMAP: rbutton RButton F15 Mouse', raw)
                    for edited in (raw+b'; manual\n', raw.replace(b'{F15 Up}',b'{F14 Up}'), raw.replace(b'MOUSE-REMAP:',b'REMAP:',1)):
                        with self.assertRaises(TransactionError):rem.parse(edited,family)
                for invalid in [mouse(button,'F14') for button in ('LButton','WheelUp','WheelDown','WheelLeft','WheelRight')]:
                    with self.assertRaises(TransactionError):rem.render([invalid],family)
                for target in ('WheelUp','WheelDown','WheelLeft','WheelRight','F25','Pause','F14\n#Include bad'):
                    with self.assertRaises(TransactionError):rem.render([mouse('RButton',target)],family)
                # A keyboard-class destination is not itself an owned source.
                for alternatives in ([keyboard, mouse('MButton','F14','Mouse')],
                                     [mouse('RButton','F14','Mouse'), mouse('MButton','F14','mouse')],
                                     [row('F24','Shift+AltGr'),mouse('XButton1','Shift+AltGr')],
                                     [row('End','F14'),mouse('RButton','Numpad1')]):
                    self.assertCountEqual(rem.parse(rem.render(alternatives,family),family),alternatives)
                for conflict in ([row('F14','End','Laptop'), mouse('RButton','F14','Mouse')],
                                 [mouse('RButton','F14'), mouse('RButton','F15','Mouse')],
                                 [row('F11','RButton'), mouse('MButton','RButton')]):
                    with self.assertRaises(TransactionError):rem.render(conflict,family)
                for target in ('a','Numpad1','F13','Shift','Space','Enter','NumpadEnter','Tab','CapsLock','NumLock','ScrollLock','RButton'):
                    if target=='RButton':continue
                    rows=[mouse('RButton',target)]
                    self.assertEqual(rem.parse(rem.render(rows,family),family),rows)
                # Previously saved primary-click destinations remain readable.
                old=[mouse('RButton','LButton')]
                self.assertEqual(rem.parse(rem.render(old,family),family),old)
                keyboard_mouse=row('F1','RButton','Laptop')
                raw=rem.render([keyboard_mouse],family)
                self.assertEqual(rem.parse(raw,family),[keyboard_mouse])
                self.assertIn(b'GetKeyState("RButton")',raw)
                self.assertIn(b'{RButton DownR}',raw);self.assertIn(b'{RButton Up}',raw)
                with self.assertRaises(TransactionError):rem.render([keyboard_mouse,mouse('RButton','F14')],family)
                with self.assertRaises(TransactionError):rem.render([keyboard_mouse,row('F2','RButton')],family)
                self.assertTrue(rem.overlaps(keyboard,mouse('RButton','F15','Desktop')))
                self.assertTrue(rem.overlaps(keyboard,mouse('RButton','F15','Laptop')))
                self.assertFalse(rem.overlaps(mouse('RButton','F14','Mouse'),mouse('RButton','F15','Other')))

    def test_native_mouse_remap_transactions(self):
        from core.v1_layout_operations import delete_existing_layout
        def request(data, target, control='rbutton', scoped=True):
            state = data['native_remap_state']
            return dict(control_id=control, target=target, layout_only=scoped,
                        main_hash=state['main_hash'], source_hash=state['source_hash'],
                        mouse_id=data['active_devices']['mouse'], mouse_layout_hash=data['mouse_layout_hash'])
        def reject(pid, root, req):
            before=files(root)
            with self.assertRaises(TransactionError):rem.write_mouse(pid,req,interpreter=Path('mock'))
            self.assertEqual(files(root),before)
        for family in ('v1','v2'):
            with self.subTest(family=family), disposable(), simulated_ahk():
                pid,root=project(family);add_layouts(root)
                layout_path=root/'Hardware/Layouts/Mice/Mouse.json'
                other=deepcopy(json.loads(layout_path.read_bytes()));other.update(id='Other',name='Other')
                (layout_path.parent/'Other.json').write_text(json.dumps(other),encoding='utf-8')
                _,data,_,_=preview(pid)
                rem.write(pid,remap_request(data,'F14'),interpreter=Path('mock'))
                original=rem.render([row('End','F14','Laptop')],family,legacy_fkeys=True)
                source=root/rem.SOURCE;source.write_bytes(original)
                _,data,_,_=preview(pid)
                for scoped in (True,False):
                    rem.write_mouse(pid,request(data,'F14',scoped=scoped),interpreter=Path('mock'))
                    self.assertEqual(len(rem.parse(source.read_bytes(),family)),2)
                    _,data,_,_=preview(pid);rem.write_mouse(pid,request(data,'',scoped=scoped),interpreter=Path('mock'))
                    self.assertEqual(source.read_bytes(),original)
                    _,data,_,_=preview(pid)
                for bad in (request(data,'End'),request(data,'End',scoped=False),request(data,'F15','lbutton'),
                            request(data,'F15','wheel-up'),request(data,'WheelLeft'),request(data,'F15','missing'),
                            dict(request(data,'F15'),mouse_layout_hash='0'*64),dict(request(data,'F15'),mouse_id='Other')):
                    reject(pid,root,bad)
                manual=root/'AHK/Apps/Reserved.AHK'
                manual.write_text('~*vk02 Up::return\n',encoding='utf-8')
                _,data,_,_=preview(pid);reject(pid,root,request(data,'F15'));manual.unlink()
                _,data,_,_=preview(pid);req=request(data,'F15')
                main_before=(root/rem.MAIN).read_bytes()
                rem.write_mouse(pid,req,interpreter=Path('mock'))
                raw=source.read_bytes();rows=rem.parse(raw,family)
                self.assertEqual(rows,[row('End','F14','Laptop'),dict(device='mouse',physical='rbutton',source='RButton',target='F15',mouse_id='Mouse')])
                self.assertIn(b'End::F14',raw);self.assertEqual((root/rem.MAIN).read_bytes(),main_before)
                reject(pid,root,req)
                _,data,_,_=preview(pid)
                self.assertIn('F15',data['native_remap_state']['targets'])
                self.assertEqual([x['native_target'] for x in data['native_remap_state']['active_rows']],['F14'])
                delete=delete_existing_layout if family=='v1' else v2_hardware_manage.delete_v2_hardware
                kwargs={'interpreter':Path('mock')} if family=='v1' else {}
                before=files(root)
                with self.assertRaisesRegex(TransactionError,'layout-specific remaps'):
                    delete(pid,kind='mouse',layout_id='Mouse',source_hash=digest(layout_path.read_bytes()),**kwargs)
                self.assertEqual(files(root),before)
                select=choose_active_device if family=='v1' else v2_hardware_manage.select_v2_hardware
                select(pid,kind='mouse',layout_id='Other',expected_id='Mouse')
                _,data,_,_=preview(pid)
                self.assertEqual(data['active_devices'],{'keyboard':'Laptop','mouse':'Other'})
                reject(pid,root,request(data,'F16',scoped=False))
                rem.write_mouse(pid,request(data,'F16'),interpreter=Path('mock'))
                _,data,_,_=preview(pid)
                rem.write_mouse(pid,request(data,''),interpreter=Path('mock'))
                self.assertEqual(source.read_bytes(),raw)
                select(pid,kind='mouse',layout_id='Mouse',expected_id='Other')
                _,data,_,_=preview(pid)
                rem.write_mouse(pid,request(data,'F17',scoped=False),interpreter=Path('mock'))
                self.assertEqual(rem.parse(source.read_bytes(),family)[1]['target'],'F17')
                self.assertNotIn('mouse_id',rem.parse(source.read_bytes(),family)[1])
                _,data,_,_=preview(pid)
                rem.write_mouse(pid,request(data,''),interpreter=Path('mock'))
                self.assertEqual(source.read_bytes(),original)
                self.assertEqual((root/rem.MAIN).read_bytes(),main_before)
                delete(pid,kind='mouse',layout_id='Mouse',source_hash=digest(layout_path.read_bytes()),**kwargs)
                self.assertFalse(layout_path.exists())

    def test_native_mouse_remap_initial_write(self):
        for family in ('v1','v2'):
            with self.subTest(family=family), disposable(), simulated_ahk():
                pid,root=project(family);add_layouts(root)
                _,data,_,_=preview(pid);state=data['native_remap_state']
                req=dict(control_id='mbutton',target='F19',layout_only=False,
                         main_hash=state['main_hash'],source_hash=state['source_hash'],
                         mouse_id=data['active_devices']['mouse'],mouse_layout_hash=data['mouse_layout_hash'])
                before=files(root)
                validator=patch.object(adapter,'validate_v1_stage',side_effect=TransactionError('synthetic validation rejection')) if family=='v1' else patch.object(v2_interpreter,'validate_v2_staged_main',side_effect=TransactionError('synthetic validation rejection'))
                with validator, self.assertRaisesRegex(TransactionError,'synthetic validation rejection'):
                    rem.write_mouse(pid,req,interpreter=Path('mock'))
                self.assertEqual(files(root),before)
                rem.write_mouse(pid,req,interpreter=Path('mock'))
                source=root/rem.SOURCE
                self.assertEqual(rem.parse(source.read_bytes(),family),[dict(device='mouse',physical='mbutton',source='MButton',target='F19')])
                self.assertEqual((root/rem.MAIN).read_bytes().count(rem.INCLUDE.encode('ascii')),1)
                before_ahk={k:v for k,v in before.items() if k.startswith('AHK/') and k!=rem.MAIN}
                self.assertEqual({k:v for k,v in files(root).items() if k in before_ahk},before_ahk)

    def test_mouse_remap_http_and_reverse_conflicts(self):
        from core.project_transactions import commit_validated
        for family in ('v1','v2'):
            with self.subTest(family=family),live_shell(family) as fixture:
                pid,root,_,other_root,origin,url=fixture
                extend_mouse_fixture(root);other_before=files(other_root)
                headers={'Origin':origin,'X-AHKMap-Control':'close','Content-Type':'application/json'}
                endpoint=url+'projects/native-remap-write'
                def submit(req,code=200):
                    body=json.dumps(dict(req,id=pid)).encode()
                    call=Request(endpoint,data=body,headers=headers)
                    if code==200:
                        with urlopen(call,timeout=90) as response:self.assertTrue(json.load(response)['ok'])
                    else:
                        before=files(root)
                        with self.assertRaises(HTTPError) as err:urlopen(call,timeout=90)
                        with err.exception as response:self.assertEqual(response.code,code)
                        self.assertEqual(files(root),before)
                _,data,_,_=preview(pid);mouse=data['native_remap_state']['mouse']
                self.assertEqual(set(mouse['eligible']),{'rbutton','mbutton','xbutton1','xbutton2'})
                self.assertEqual(mouse['source_reasons']['lbutton'],'primary')
                for name in ('wheel-up','wheel-down','wheel-left','wheel-right'):
                    self.assertEqual(mouse['source_reasons'][name],'wheel')
                for name in ('lbutton','wheel-up','wheel-down','wheel-left','wheel-right','firmware'):
                    submit(mouse_request(data,'F14',name),400)
                for target in ('WheelUp','WheelDown','WheelLeft','WheelRight','LButton','Pause'):
                    submit(mouse_request(data,target),400)
                    submit(remap_request(data,target),400)
                self.assertIn('a',mouse['targets']);self.assertIn('Numpad1',mouse['targets'])
                for target in ('Space','Enter','NumpadEnter','Tab','CapsLock','NumLock','ScrollLock'):
                    self.assertIn(target,mouse['eligible']['mbutton']['targets'])
                    self.assertIn(target,data['native_remap_state']['targets'])
                # Destination policy is not the physical-source blacklist.
                submit(mouse_request(data,'Space','mbutton',scoped=False))
                self.assertIn(b'{Space DownR}',(root/rem.SOURCE).read_bytes())
                self.assertIn(b'{Space Up}',(root/rem.SOURCE).read_bytes())
                _,data,_,_=preview(pid);submit(mouse_request(data,'','mbutton',scoped=False))
                _,data,_,_=preview(pid)
                self.assertIn('RButton',data['native_remap_state']['targets'])
                req=mouse_request(data,'F12',scoped=False)
                submit(req);submit(req,400)
                src=root/rem.SOURCE
                self.assertEqual(rem.parse(src.read_bytes(),family),[dict(device='mouse',physical='rbutton',source='RButton',target='F12')])
                # Reverse writes must not silently intercept a managed source.
                path='AHK/Apps/Reverse.AHK';before=files(root)
                with self.assertRaisesRegex(TransactionError,'native mouse remap conflicts'):
                    commit_validated(pid,{path:b'~*vk02 Up::return\n'},{path:None},lambda stage:None)
                self.assertEqual(files(root),before)
                # A logical destination may be used as a prefix after the remap.
                # The actual source, including a VK spelling, remains protected.
                code=b'F12 & p::MsgBox, Example\n' if family=='v1' else b'F12 & p::MsgBox("Example")\n'
                commit_validated(pid,{path:code},{path:None},lambda stage:None)
                _,data,_,_=preview(pid)
                self.assertIn('F12',data['native_remap_state']['mouse']['eligible']['rbutton']['scoped_targets'])
                # Old LButton destination records can be removed, but the new
                # editor and write API no longer create them.
                _,data,_,_=preview(pid);submit(mouse_request(data,'MButton',scoped=True))
                records=rem.parse(src.read_bytes(),family)
                self.assertEqual(records,[dict(device='mouse',physical='rbutton',source='RButton',target='MButton',mouse_id='Mouse')])
                self.assertIn(b'{MButton DownR}',src.read_bytes());self.assertIn(b'{MButton Up}',src.read_bytes())
                _,data,_,_=preview(pid);submit(mouse_request(data,''))
                self.assertEqual(rem.parse(src.read_bytes(),family),[])
                self.assertEqual(files(other_root),other_before)
                print(f'Mouse HTTP writes {family}: guarded sources/destinations, reverse conflict, stale, global/scoped, restore PASS',flush=True)

    def test_unified_remaps_and_mouse_layers(self):
        import time
        from core.visual_layers import read_visual_layers, write_visual_layer
        from core.v1_hotkey_operations import add_static_hotkey
        from core.v2_file_hotkeys import write_file_hotkey
        from legacy_hotkey import compressed
        from unittest.mock import patch
        from core import v2_file_hotkeys
        for family in ('v1','v2'):
            with self.subTest(family=family),live_shell(family) as fixture:
                pid,root,_,other_root,origin,url=fixture
                extend_mouse_fixture(root);other_before=files(other_root)
                headers={'Origin':origin,'X-AHKMap-Control':'close','Content-Type':'application/json'}
                def submit(action,req):
                    call=Request(url+'projects/'+action,data=json.dumps(dict(req,id=pid)).encode(),headers=headers)
                    with urlopen(call,timeout=90) as response:self.assertTrue(json.load(response)['ok'])
                _,data,_,_=preview(pid);submit('native-remap-write',remap_request(data,'RButton'))
                stable=files(root);activity=json.loads((root/'.map/last_modified.json').read_text('utf-8'))
                _,data,_,_=preview(pid);state=data['native_remap_state']
                self.assertEqual(state['active_rows'][0]['native_target'],'RButton')
                self.assertNotIn('rbutton',state['mouse']['eligible'])
                submit('native-remap-write',mouse_request(data,'F13','mbutton'))
                # Ensure the activity timestamp really changes, not a same-second coincidence.
                time.sleep(1.05)
                _,data,_,_=preview(pid);submit('native-remap-write',mouse_request(data,'','mbutton'))
                assert_restored_project(self,root,stable,activity,pid)
                self.assertNotEqual(files(root)['.map/last_modified.json'],stable['.map/last_modified.json'])
                _,data,_,_=preview(pid);submit('native-remap-write',remap_request(data,''))
                _,data,_,_=preview(pid);submit('native-remap-write',mouse_request(data,'F13'))
                # Real existing hotkey writer, not a direct text-only simulation.
                rel='AHK/Hotkeys/Example.ahk';source=root/rel
                main=root/rem.MAIN
                source.write_text('; Example\n',encoding='utf-8')
                main.write_bytes(main.read_bytes()+b'\n#Include %A_ScriptDir%\\Hotkeys\\Example.ahk\n')
                if family=='v1':
                    add_static_hotkey(pid,source=rel,context='Global',source_file_hash=digest(source.read_bytes()),encoded_payload=compressed('F13 & p::MsgBox, Example'),action_name='',interpreter=Path('mock'))
                else:
                    with patch.object(v2_file_hotkeys,'validate_v2_staged_main',return_value=None):
                        write_file_hotkey(pid,op='add',main_sha256=digest(main.read_bytes()),source=rel,source_sha256=digest(source.read_bytes()),folder=None,filename=None,include=True,context='Global',code='F13 & p::{\n    MsgBox("Example")\n}')
                self.assertIn(b'F13 & p::',source.read_bytes())
                # Visual metadata may follow the logical destination, or a
                # direct compatible mouse button. No AHK source is modified.
                for control,trigger,name in [('rbutton','F13','Navigation'),('mbutton','MButton','Mouse direct')]:
                    current=read_visual_layers(pid);before_ahk=files(root/'AHK')
                    request={'op':'create','token':current['token'],'layer_id':None,'name':name,'physical_id':None,'control_id':control,'trigger':trigger}
                    submit('visual-layer-write',request)
                    self.assertEqual(files(root/'AHK'),before_ahk)
                    self.assertIn(trigger,[x['trigger'] for x in read_visual_layers(pid)['rows']])
                for control,trigger in [('lbutton','LButton'),('wheel-up','WheelUp')]:
                    current=read_visual_layers(pid);before=files(root)
                    with self.assertRaises(Exception):write_visual_layer(pid,{'op':'create','token':current['token'],'layer_id':None,'name':'Denied','physical_id':None,'control_id':control,'trigger':trigger})
                    self.assertEqual(files(root),before)
                self.assertEqual(files(other_root),other_before)
                print(f'Unified remaps {family}: keyboard-to-mouse, exact restoration, destination prefix, mouse layers PASS',flush=True)

    def test_shared_mouse_layout_inputs(self):
        """One logical remap across all visual aliases; original scope and safety survive."""
        from core.project_transactions import commit_validated
        from core.v1_layout_operations import save_existing_layout
        from core.v2_hardware_save import save_existing_v2_hardware
        from core import v2_hardware_create
        from legacy_hotkey import compressed
        for family in ('v1','v2'):
            with self.subTest(family=family), disposable(), simulated_ahk(), patch.object(v2_hardware_create,'validate_v2_staged_main',return_value=None):
                pid,root=project(family);add_layouts(root)
                keyfile=root/'Hardware/Layouts/Keyboards/Laptop.json'
                keys=json.loads(keyfile.read_bytes())
                mousefile=root/'Hardware/Layouts/Mice/Mouse.json'
                mouse=json.loads(mousefile.read_bytes())
                inputs=['F15','F16','F17','F18','f17','Help','Sleep','LButton','WheelUp','Tab','UnknownKey','Media_Play_Pause']
                for i,src in enumerate(inputs):
                    keys['keys'].append(dict(id=f'custom{i}',physical_id=f'Custom.custom{i}',input=src,label=src,x=i,y=8))
                    mouse['controls'].append(dict(id=f'custom{i}',input=src,label=src,x=0,y=i*20,w=20,h=20))
                keyfile.write_text(json.dumps(keys),encoding='utf-8')
                first=next(c for c in mouse['controls'] if c['input']=='RButton')
                mouse['controls'].append({**first,'id':'rbutton-alt','label':'Alternate right click','input':'rbutton'})
                def save(model):
                    params=dict(kind='mouse',mode='save',source_id='Mouse',source_hash=digest(mousefile.read_bytes()),payload=compressed(json.dumps(model)))
                    if family=='v1':
                        with patch.object(adapter,'validate_v1_stage',side_effect=lambda stage,*a,**kw:(adapter._check_includes(stage),adapter._validate_layouts(stage))):
                            return save_existing_layout(pid,interpreter=Path('mock'),**params)
                    return save_existing_v2_hardware(pid,**params)
                def view():return preview(pid)[1]
                def keyboard(data,target,i,scoped=False):return rem.write(pid,dict(remap_request(data,target,scoped),physical_id=f'Custom.custom{i}'),interpreter=Path('mock'))
                def click(data,target,i,scoped=False):return rem.write_mouse(pid,mouse_request(data,target,f'custom{i}',scoped),interpreter=Path('mock'))
                def record(data,expected,aliases):
                    state=data['native_remap_state']
                    self.assertEqual(state['rows'],expected)
                    for group,ids in ((state,{'Custom.custom'+str(i) for i in aliases}),(state['mouse'],{'custom'+str(i) for i in aliases})):
                        self.assertEqual({a['physical'] for a in group['active_rows']},ids)
                        self.assertTrue(all(a['native_target']==expected[0]['target'] for a in group['active_rows']))
                before_ahk=files(root/'AHK');save(mouse);self.assertEqual(files(root/'AHK'),before_ahk)
                self.assertEqual(json.loads(mousefile.read_bytes()),mouse)
                manual=root/'AHK/Apps/ReservedMedia.AHK';manual.write_text('vkB3::return\n',encoding='utf-8')
                data=view();state=data['native_remap_state']
                self.assertEqual(state['source_reasons']['Custom.custom11'],'hotkey')
                self.assertEqual(state['mouse']['source_reasons']['custom11'],'hotkey')
                self.assertNotIn('Custom.custom11',state['eligible']);self.assertNotIn('custom11',state['mouse']['eligible'])
                manual.unlink()
                data=view();state=data['native_remap_state']
                self.assertTrue(state['eligible']['Custom.custom11']['can_set']);self.assertTrue(state['mouse']['eligible']['custom11']['can_set'])
                for i in range(7):
                    self.assertTrue(state['eligible'][f'Custom.custom{i}']['can_set'])
                    self.assertTrue(state['mouse']['eligible'][f'custom{i}']['can_set'])
                for i in range(7,11):
                    self.assertNotIn(f'Custom.custom{i}',state['eligible'])
                    self.assertNotIn(f'custom{i}',state['mouse']['eligible'])
                for control in ('rbutton','rbutton-alt'):
                    self.assertTrue(state['mouse']['eligible'][control]['can_set'])
                    # Logical layer ownership is checked in the dedicated Fix5 contract.
                # Global rule originates on keyboard; every duplicate displays it.
                keyboard(data,'Enter',2);data=view()
                expected=[dict(physical='Custom.custom2',source='F17',target='Enter')]
                record(data,expected,(2,4))
                stale=mouse_request(data,'F13','custom4',False)
                click(data,'F14',4);data=view();expected[0]['target']='F14';record(data,expected,(2,4))
                before=files(root)
                with self.assertRaises(TransactionError):rem.write_mouse(pid,stale,interpreter=Path('mock'))
                self.assertEqual(files(root),before)
                # Later source writes cannot conflict via a VK alias.
                path='AHK/Apps/SharedConflict.ahk'
                with self.assertRaisesRegex(TransactionError,'native mouse remap conflicts'):
                    commit_validated(pid,{path:b'~*vk80 Up::return\n'},{path:None},lambda stage:None)
                self.assertEqual(files(root),before)
                click(data,'',2);data=view();record(data,[],())
                # Mouse-origin scoped keyboard-class input, then edit via keyboard.
                click(data,'MButton',3,True);data=view()
                expected=[dict(device='mouse',physical='custom3',source='F18',target='MButton',mouse_id='Mouse')]
                record(data,expected,(3,))
                self.assertIn(b'GetKeyState("MButton")',(root/rem.SOURCE).read_bytes())
                self.assertIn(b'{MButton Up}',(root/rem.SOURCE).read_bytes())
                self.assertEqual(data['native_remap_state']['eligible']['Custom.custom3']['scope_kind'],'mouse')
                keyboard(data,'F13',3,True);data=view();expected[0]['target']='F13';record(data,expected,(3,))
                other=deepcopy(mouse);other.update(id='Other',name='Other')
                (mousefile.parent/'Other.json').write_text(json.dumps(other),encoding='utf-8')
                select=choose_active_device if family=='v1' else v2_hardware_manage.select_v2_hardware
                select(pid,kind='mouse',layout_id='Other',expected_id='Mouse')
                data=view();record(data,expected,())
                before=files(root)
                with self.assertRaises(TransactionError):keyboard(data,'F14',3,True)
                self.assertEqual(files(root),before)
                select(pid,kind='mouse',layout_id='Mouse',expected_id='Other')
                data=view();record(data,expected,(3,));keyboard(data,'',3,True);data=view();record(data,[],())
                # Duplicated native mouse button: one rule; removing an extra
                # control is safe, removing the last source is still forbidden.
                rem.write_mouse(pid,mouse_request(data,'F13','rbutton-alt'),interpreter=Path('mock'))
                data=view();self.assertEqual({a['physical'] for a in data['native_remap_state']['mouse']['active_rows']},{'rbutton','rbutton-alt'})
                clean=deepcopy(mouse);clean['controls']=[c for c in clean['controls'] if c['id']!='rbutton-alt'];save(clean)
                before=files(root);lost=deepcopy(clean);lost['controls']=[c for c in lost['controls'] if c['id']!='rbutton']
                with self.assertRaises(TransactionError):save(lost)
                self.assertEqual(files(root),before)
                data=view();rem.write_mouse(pid,mouse_request(data,''),interpreter=Path('mock'))
                # Known additional source names are accepted, unknown or protected
                # tokens are not admitted by a permissive text whitelist.
                for i in (5,6):
                    data=view();click(data,'F14',i);data=view();self.assertEqual(data['native_remap_state']['rows'][0]['source'],inputs[i]);keyboard(data,'',i)
                for source in ('LButton','WheelUp','Tab','UnknownKey','vk01','F25','F14\n#Include bad'):
                    with self.assertRaises(TransactionError):rem.render([dict(device='mouse',physical='bad',source=source,target='F14')],family)
                print(f'Shared inputs {family}: one logical rule, cross-tab edit/remove, origin scope, stale/overlap/ownership guards, Help/Sleep PASS',flush=True)

    def test_native_remap_shared_destinations_and_end(self):
        """One target policy in both tabs; End is not Numpad1, but bare VK23 is ambiguous."""
        from core.project_transactions import commit_validated
        from core.v1_layout_operations import save_existing_layout
        from core.v2_hardware_save import save_existing_v2_hardware
        from core import v2_hardware_create
        from legacy_hotkey import compressed
        for family in ('v1','v2'):
            with self.subTest(family=family), disposable(), simulated_ahk(), patch.object(v2_hardware_create,'validate_v2_staged_main',return_value=None):
                pid,root=project(family);add_layouts(root);extend_mouse_fixture(root)
                for name in ('Laptop','Desktop'):
                    path=root/f'Hardware/Layouts/Keyboards/{name}.json';layout=json.loads(path.read_bytes());layout['input_profile']='windows-it'
                    for i,key in enumerate(('F18','F24')):
                        layout['keys'].append(dict(id='extra-'+key,physical_id='Custom.'+key,input=key,label=key,x=i,y=8,w=1,h=1))
                    path.write_text(json.dumps(layout),encoding='utf-8')
                mousefile=root/'Hardware/Layouts/Mice/Mouse.json';mouse=json.loads(mousefile.read_bytes())
                mouse['controls'].append(dict(id='extra-f18',input='F18',label='F18',x=0,y=220,w=70,h=60))
                mousefile.write_text(json.dumps(mouse),encoding='utf-8')
                records=[row('F11','F14'),row('F24','Shift+AltGr'),row('End','F14','Desktop')]
                source=root/rem.SOURCE;source.write_bytes(rem.render(records,family));original=source.read_bytes()
                main=root/rem.MAIN;main.write_bytes(main.read_bytes()+b'\n'+rem.INCLUDE.encode()+b'\n')
                rel='AHK/Apps/Numpad.ahk';hotkey=b'Numpad1::MsgBox, Synthetic\n' if family=='v1' else b'Numpad1::MsgBox("Synthetic")\n'
                (root/rel).write_bytes(hotkey)
                main.write_bytes(main.read_bytes()+b'\n#Include %A_ScriptDir%\\Apps\\Numpad.ahk\n')
                def view():return preview(pid)[1]
                def save(model):
                    params=dict(kind='mouse',mode='save',source_id='Mouse',source_hash=digest(mousefile.read_bytes()),payload=compressed(json.dumps(model)))
                    if family=='v1':
                        with patch.object(adapter,'validate_v1_stage',side_effect=lambda stage,*a,**kw:(adapter._check_includes(stage),adapter._validate_layouts(stage))):
                            return save_existing_layout(pid,interpreter=Path('mock'),**params)
                    return save_existing_v2_hardware(pid,**params)
                data=view();state=data['native_remap_state'];keyboard=state['eligible']['Custom.F18'];pointer=state['mouse']['eligible']['extra-f18']
                self.assertEqual(keyboard['global_targets'],pointer['global_targets'])
                for info in (keyboard,pointer):
                    for target in ('F14','Shift+AltGr','LShift','AltGr','Numpad1','Enter','RButton'):
                        self.assertIn(target,info['global_targets'])
                    for target in ('F11','F18','F24','End'):
                        self.assertNotIn(target,info['global_targets'])
                    self.assertEqual(info['global_target_reasons']['End'],'already_remapped_other_layout')
                    self.assertEqual(info['global_target_reasons']['F24'],'already_remapped')
                self.assertIn('End',keyboard['scoped_targets']);self.assertNotIn('End',pointer['scoped_targets'])
                rem.write_mouse(pid,mouse_request(data,'F14','extra-f18',False),interpreter=Path('mock'))
                self.assertCountEqual(rem.parse(source.read_bytes(),family),records+[dict(device='mouse',physical='extra-f18',source='F18',target='F14')])
                data=view();self.assertEqual(data['native_remap_state']['eligible']['Custom.F18']['global_targets'],data['native_remap_state']['mouse']['eligible']['extra-f18']['global_targets'])
                rem.write(pid,dict(remap_request(data,'Shift+AltGr',False),physical_id='Custom.F18'),interpreter=Path('mock'))
                self.assertIn(b'{LShift DownR}{LCtrl DownR}{RAlt DownR}',source.read_bytes());self.assertIn(b'{RAlt Up}{LCtrl Up}{LShift Up}',source.read_bytes())
                data=view();rem.write_mouse(pid,mouse_request(data,'','extra-f18',False),interpreter=Path('mock'));self.assertEqual(source.read_bytes(),original)
                data=view();rem.write_mouse(pid,mouse_request(data,'Shift+AltGr','xbutton1',False),interpreter=Path('mock'))
                data=view();rem.write_mouse(pid,mouse_request(data,'','xbutton1',False),interpreter=Path('mock'));self.assertEqual(source.read_bytes(),original)
                # Add a graphical End alias while the scoped rule already exists.
                mouse['controls'].append(dict(id='extra-end',input='End',label='End',x=80,y=220,w=70,h=60))
                before_ahk=files(root/'AHK');save(mouse);self.assertEqual(files(root/'AHK'),before_ahk)
                data=view();self.assertNotIn('extra-end',data['native_remap_state']['mouse']['eligible'])
                select=choose_active_device if family=='v1' else v2_hardware_manage.select_v2_hardware
                select(pid,kind='keyboard',layout_id='Desktop',expected_id='Laptop');data=view()
                self.assertEqual(data['native_remap_state']['mouse']['eligible']['extra-end']['scope_kind'],'keyboard')
                self.assertEqual(data['native_remap_state']['mouse']['eligible']['extra-end']['scoped_targets'],data['native_remap_state']['eligible']['End']['scoped_targets'])
                before=files(root)
                for header in ('End','vk23','sc14F'):
                    path='AHK/Apps/Conflict.ahk'
                    with self.assertRaisesRegex(TransactionError,'native mouse remap conflicts'):
                        commit_validated(pid,{path:(header+'::return\n').encode()},{path:None},lambda stage:None)
                    self.assertEqual(files(root),before)
                # Reverse order: alias exists before the keyboard rule is written.
                rem.write_mouse(pid,mouse_request(data,'','extra-end',True),interpreter=Path('mock'))
                data=view();rem.write(pid,remap_request(data,'F14',True),interpreter=Path('mock'));self.assertEqual(source.read_bytes(),original)
                data=view();self.assertTrue(any(a['physical']=='extra-end' and a['native_target']=='F14' for a in data['native_remap_state']['mouse']['active_rows']))
                self.assertEqual((root/rel).read_bytes(),hotkey)
                # Existing source/chain and exclusive native button checks remain.
                for target in ('F11','F24','F18','End'):
                    before=files(root)
                    with self.assertRaises(TransactionError):rem.write_mouse(pid,mouse_request(data,target,'extra-f18',False),interpreter=Path('mock'))
                    self.assertEqual(files(root),before)
                print(f'Shared destination policy {family}: target parity, alternative keyboard outputs, End alias order, real header/VK guards PASS',flush=True)

    def test_visual_layer_shared_logical_inputs(self):
        """One metadata-only logical layer from either device, including aliases."""
        from core.visual_layers import read_visual_layers, write_visual_layer
        from core.v1_hotkey_operations import add_static_hotkey
        from core.v2_file_hotkeys import write_file_hotkey
        from core import v2_file_hotkeys
        from legacy_hotkey import compressed
        for family in ('v1','v2'):
            with self.subTest(family=family), disposable(), simulated_ahk():
                pid,root=project(family);add_layouts(root);extend_mouse_fixture(root)
                keyfile=root/'Hardware/Layouts/Keyboards/Laptop.json'
                keys=json.loads(keyfile.read_bytes())
                keys['keys'].append(dict(id='f18',physical_id='Custom.f18',input='F18',label='F18',x=0,y=8,w=1,h=1))
                keyfile.write_text(json.dumps(keys),encoding='utf-8')
                mousefile=root/'Hardware/Layouts/Mice/Mouse.json';mouse=json.loads(mousefile.read_bytes())
                for i,(ident,src,configurable) in enumerate((('f18','F18',True),('f18-alt','F18',True),('f17','F17',True),('end-alias','End',True),('tab-alias','Tab',True),('firmware-f19','F19',False),('f20','F20',True))):
                    mouse['controls'].append(dict(id=ident,input=src,label=src,x=0,y=300+i*30,w=90,h=25,configurable=configurable))
                right=next(c for c in mouse['controls'] if c['input']=='RButton')
                mouse['controls'].append({**right,'id':'rbutton-alt','label':'Alternate right click','x':110,'y':510})
                mousefile.write_text(json.dumps(mouse),encoding='utf-8')
                initial=files(root/'AHK');original=read_visual_layers(pid)
                def request(name,trigger,control=None,physical=None,token=None):
                    req=dict(op='create',token=token or read_visual_layers(pid)['token'],layer_id=None,name=name,physical_id=physical,trigger=trigger)
                    if control is not None:req['control_id']=control
                    return req
                state=write_visual_layer(pid,request('Navigation','F18',control='f18-alt'))
                self.assertEqual(len(state['rows']),1)
                first=state['rows'][0];self.assertEqual(first['trigger'],'F18')
                self.assertEqual(files(root/'AHK'),initial)
                for req in (request('Second','F18',control='f18'),request('Second','F18',physical='Custom.f18'),request('Stale','F17',control='f17',token=original['token']),request('Forged','F16',control='f17'),request('Primary','LButton',control='lbutton'),request('Wheel','WheelUp',control='wheel-up'),request('Reserved','Tab',control='tab-alias'),request('Firmware','F19',control='firmware-f19')):
                    before=files(root)
                    with self.assertRaises(store.ProjectError):write_visual_layer(pid,req)
                    self.assertEqual(files(root),before)
                state=write_visual_layer(pid,dict(op='edit',token=state['token'],layer_id=first['id'],name='Renamed',physical_id=None,trigger=first['trigger']))
                self.assertEqual(state['rows'][0]['id'],first['id'])
                state=write_visual_layer(pid,request('Mouse only','F17',control='f17'))
                state=write_visual_layer(pid,request('Navigation key','End',control='end-alias'))
                state=write_visual_layer(pid,request('Native duplicate','RButton',control='rbutton-alt'))
                before=files(root)
                with self.assertRaises(store.ProjectError):write_visual_layer(pid,request('Second native','RButton',control='rbutton'))
                self.assertEqual(files(root),before)
                self.assertEqual(files(root/'AHK'),initial)
                data=preview(pid)[1];rem.write_mouse(pid,mouse_request(data,'F21','f20',False),interpreter=Path('mock'))
                remapped=files(root/'AHK')
                state=write_visual_layer(pid,request('Remapped','F21',control='f20'))
                self.assertEqual(files(root/'AHK'),remapped)
                self.assertEqual({r['trigger'] for r in state['rows']},{'F18','F17','End','F21','RButton'})
                self.assertEqual(preview(pid)[1]['visual_layer_state'],state)
                # Native prefix, with the original bounded file writers.
                rel='AHK/Hotkeys/Example.ahk';source=root/rel;main=root/rem.MAIN
                source.write_text('; Example\n',encoding='utf-8')
                main.write_bytes(main.read_bytes()+b'\n#Include %A_ScriptDir%\\Hotkeys\\Example.ahk\n')
                if family=='v1':
                    add_static_hotkey(pid,source=rel,context='Global',source_file_hash=digest(source.read_bytes()),encoded_payload=compressed('F17 & p::MsgBox, Example'),action_name='',interpreter=Path('mock'))
                else:
                    with patch.object(v2_file_hotkeys,'validate_v2_staged_main',return_value=None):
                        write_file_hotkey(pid,op='add',main_sha256=digest(main.read_bytes()),source=rel,source_sha256=digest(source.read_bytes()),folder=None,filename=None,include=True,context='Global',code='F17 & p::{\n    MsgBox("Example")\n}')
                self.assertIn(b'F17 & p::',source.read_bytes())
                written=files(root/'AHK')
                for layer in list(state['rows']):
                    state=write_visual_layer(pid,dict(op='delete',token=state['token'],layer_id=layer['id']))
                self.assertEqual(state['rows'],[]);self.assertEqual(files(root/'AHK'),written)
                print(f'Logical visual layers {family}: shared and mouse-only inputs, metadata CAS, exclusions, native prefix and deletion PASS',flush=True)

    def test_runner_terminal_colors(self):
        from run import color_enabled, status_text
        self.assertEqual(status_text('PASS','PASS test',True),'\033[32mPASS test\033[0m')
        self.assertEqual(status_text('FAIL','FAIL test',True),'\033[31mFAIL test\033[0m')
        self.assertEqual(status_text('TIMEOUT','TIMEOUT test',True),'\033[31mTIMEOUT test\033[0m')
        self.assertEqual(status_text('NOT_RUN','NOT_RUN test',True),'\033[33mNOT_RUN test\033[0m')
        for status in ('PASS','FAIL','TIMEOUT','NOT_RUN','WARNING'):
            self.assertEqual(status_text(status,status,False),status)
        self.assertFalse(color_enabled(True))
        with patch.dict(os.environ,{'NO_COLOR':'1'}):self.assertFalse(color_enabled(False))
        with patch.object(sys.stdout,'isatty',return_value=False):self.assertFalse(color_enabled(False))

    def test_malformed_layout_is_readonly_failure(self):
        for family in ('v1', 'v2'):
            with self.subTest(family=family), disposable():
                pid, root = project(family)
                add_layouts(root)
                (root / 'Hardware/Layouts/Keyboards/Laptop.json').write_bytes(b'{ broken')
                before = files(root)
                with self.assertRaises(LayoutPreviewError):
                    render_project_preview(pid)
                self.assertEqual(files(root), before)

    def test_hotstring_legacy_and_ambiguous_path(self):
        for family in ('v1', 'v2'):
            with self.subTest(family=family), disposable():
                _, root = project(family)
                base = root / hotstring_base(root)
                base.rename(base.with_name('Snippets.ahk'))
                self.assertEqual(hotstring_base(root), 'AHK/Features/Snippets.ahk')
                base.write_bytes(b'; ambiguous\n')
                before = files(root)
                with self.assertRaises(TransactionError):
                    hotstring_base(root)
                self.assertEqual(files(root), before)
        for initial, required, expected in [('::', False, ':*:'), (':*:', True, '::'),
                                             (':C*?:', True, ':C?:'), (':*0C:', True, ':*0C:')]:
            self.assertEqual(hotstring_termination_options(initial, required), expected)

    def test_full_runner_gate(self):
        from run import FULL_GROUPS, incomplete_groups
        expected = {
            'legacy_transactions', 'legacy_hotkey', 'legacy_hotstring', 'legacy_keymap',
            'v2_writes', 'contracts', 'browser', 'packaging', 'build', 'portable_smoke',
            'pinned_runtime_packaging',
        }
        self.assertEqual(set(FULL_GROUPS), expected)
        self.assertEqual(len(FULL_GROUPS), len(expected))
        passed = dict.fromkeys(expected, 'PASS')
        self.assertEqual(incomplete_groups(passed), [])
        for name in sorted(expected):
            for status in ('FAIL', 'TIMEOUT', 'NOT_RUN', None):
                with self.subTest(group=name, status=status):
                    result = passed.copy()
                    if status is None:
                        del result[name]
                    else:
                        result[name] = status
                    self.assertEqual(incomplete_groups(result), [name])
        with tempfile.TemporaryDirectory() as td:
            log = Path(td) / 'must-not-exist'
            for args in ([], ['--browser'], ['--portable', str(Path(td) / 'unused.zip')]):
                with self.subTest(args=args):
                    proc = subprocess.run(
                        [sys.executable, str(ROOT / 'tests/regression/run.py'),
                         '--require-full', '--log-dir', str(log), *args],
                        capture_output=True, text=True, timeout=15,
                    )
                    self.assertEqual(proc.returncode, 2)
                    self.assertIn('--require-full requires --browser and --portable', proc.stderr)
                    self.assertFalse(log.exists())

    def test_localization_key_parity(self):
        catalogs = ROOT / 'app/localization'
        for folder in (catalogs, catalogs / 'shell'):
            reference = json.loads((folder / 'en-US.json').read_text('utf-8'))
            names = sorted(folder.glob('*.json'))
            self.assertEqual(len(names), 11)
            for name in names:
                with self.subTest(locale=name.name, folder=folder.name):
                    self.assertEqual(set(json.loads(name.read_text('utf-8'))), set(reference))

    def test_rejected_post_delivery(self):
        """A split request still receives a complete 403 before socket teardown."""
        import http.client
        import socket
        server = LocalServer('a' * 48)
        server.daemon_threads = False
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            host = f'127.0.0.1:{server.server_port}'
            prefix = '/app/' + 'a' * 48 + '/projects/'
            normal = {'Host':host, 'Origin':'http://' + host, 'X-AHKMap-Control':'close'}
            for path, headers in [
                (prefix + 'context-apps', normal | {'Origin':'https://example.invalid'}),
                (prefix + 'snapshot-list', normal | {'Host':'example.invalid'}),
                (prefix + 'snapshot-list', {k:v for k,v in normal.items() if k != 'X-AHKMap-Control'}),
                ('/app/wrong/projects/snapshot-list', normal),
            ]:
                with self.subTest(path=path, headers=headers), socket.create_connection(server.server_address, timeout=5) as conn:
                    lines = [f'POST {path} HTTP/1.1', *(f'{k}: {v}' for k,v in headers.items()),
                             'Content-Type: application/json', 'Content-Length: 4', '', '']
                    conn.sendall('\r\n'.join(lines).encode('ascii') + b'{')
                    with http.client.HTTPResponse(conn) as response:
                        response.begin()
                        self.assertEqual(response.status, 403)
                        self.assertEqual(response.read(), b'Forbidden')
                    # The denial must arrive even before the rest of the body.
                    conn.sendall(b'x!}')
                    self.assertEqual(conn.recv(1), b'')
        finally:
            server.shutdown()
            server.server_close()
            worker.join(5)

    def test_rejected_post_drain_limits(self):
        from email.message import Message
        from unittest.mock import Mock
        import shell_core
        handler = Mock()
        drain = shell_core.ShellHandler._discard_rejected_body
        for fields in [[], [('Content-Length','1')]*2, [('Content-Length','-1')],
                       [('Content-Length','65537')], [('Content-Length','8'),('Expect','100-continue')],
                       [('Content-Length','1'),('Transfer-Encoding','chunked')]]:
            handler.headers = Message()
            for k, v in fields:
                handler.headers[k] = v
            drain(handler)
        handler.rfile.read1.assert_not_called()
        handler.headers = Message()
        handler.headers['Content-Length'] = '9000'
        handler.rfile.read1.side_effect = [b'a'*8192, b'b'*808]
        drain(handler)
        self.assertEqual([c.args[0] for c in handler.rfile.read1.call_args_list], [8192,808])
        handler.rfile.read1.reset_mock()
        handler.rfile.read1.side_effect = [b'x', b'y']
        with patch('time.monotonic', side_effect=[1.0,1.1,1.6]):
            drain(handler)
        self.assertEqual(handler.rfile.read1.call_count, 1)
        handler.rfile.read1.side_effect = TimeoutError()
        drain(handler)

    def test_http_native_remap_write(self):
        """Real authenticated write endpoint and stale rejection in both families."""
        for family in ('v1', 'v2'):
            with self.subTest(family=family), live_shell(family) as fixture:
                pid, root, _, other_root, origin, url = fixture
                other_before = files(other_root)
                with urlopen(url + 'project-preview/' + pid, timeout=90) as response:
                    data = json.JSONDecoder().raw_decode(response.read().decode('utf-8').split('const DATA = ', 1)[1])[0]
                before = files(root)
                payload = dict(remap_request(data, 'F14'), id=pid)
                body = json.dumps(payload).encode()
                headers = {'Origin': origin, 'X-AHKMap-Control': 'close', 'Content-Type': 'application/json'}
                endpoint = 'projects/native-remap-write'
                for address, supplied in (
                    (origin + '/app/invalid/' + endpoint, headers),
                    (url + endpoint, headers | {'Origin': 'https://example.invalid'}),
                    (url + endpoint, headers | {'Host': 'example.invalid'}),
                    (url + endpoint, {'Origin': origin, 'Content-Type': 'application/json'}),
                ):
                    with self.assertRaises(HTTPError) as rejected:
                        urlopen(Request(address, data=body, headers=supplied), timeout=10)
                    with rejected.exception as response:
                        self.assertEqual(response.code, 403)
                self.assertEqual(files(root), before)
                self.assertEqual(files(other_root), other_before)
                with urlopen(Request(url + endpoint, data=body, headers=headers), timeout=90) as response:
                    self.assertEqual(response.status, 200)
                    self.assertTrue(json.load(response)['ok'])
                after = assert_remap_commit(self, root, family, before)
                self.assertEqual(files(other_root), other_before)
                with self.assertRaises(HTTPError) as stale:
                    urlopen(Request(url + endpoint, data=body, headers=headers), timeout=90)
                with stale.exception as response:
                    self.assertEqual(response.code, 400)
                    self.assertIn('source changed', json.load(response)['error'].lower())
                self.assertEqual(files(root), after)
                self.assertEqual(files(other_root), other_before)
                print(f'HTTP native remap {family}: four authorization rejections, commit and stale rejection PASS', flush=True)

    def test_context_icon_fallback(self):
        from core import project_context_operations as contexts
        apps = [{'exe': 'First.exe'}, {'exe': 'Second.exe'}, {'exe': 'Missing.exe'}]
        icon = contexts._icon_png(bytes(4096), bytes(4096))
        self.assertTrue(icon.startswith('data:image/png;base64,'))
        with patch.object(contexts, '_window_icon', side_effect=[OSError(), icon]) as lookup:
            contexts._attach_icons(apps, {'first.exe': 1, 'second.exe': 2})
            self.assertEqual(lookup.call_count, 2)
        self.assertEqual(apps, [{'exe': 'First.exe'}, {'exe': 'Second.exe', 'icon': icon},
                                {'exe': 'Missing.exe'}])

    def test_context_inventory_with_native_remaps(self):
        """Real context endpoints must coexist with D-owned v2 includes."""
        from core import project_context_operations as contexts, v2_include_operations as includes
        from core import visual_custom_outputs as outputs
        from core.visual_layers import read_visual_layers, write_visual_layer
        self.assertEqual(includes.V2_SINGLE_WRITER_SUFFIX_INCLUDES,{rem.INCLUDE,outputs.INCLUDE})
        apps=[{'exe':'first.exe','name':'First','titles':['First window']},
              {'exe':'second.exe','name':'Second','titles':['Second window']},
              {'exe':'third.exe','name':'Third','titles':['Third window']}]
        for remap_first in (False, True):
            with self.subTest(remap_first=remap_first), live_shell('v2') as fixture, patch.object(contexts,'_enumerate_window_apps',return_value=apps), patch.object(includes,'validate_v2_staged_main',return_value=None):
                pid,root,_,other_root,origin,url=fixture
                other_before=files(other_root)
                headers={'Origin':origin,'X-AHKMap-Control':'close','Content-Type':'application/json'}
                def submit(action, params, code=200, request_headers=None):
                    request=Request(url+'projects/'+action,data=json.dumps(dict(params,id=pid)).encode(),headers=headers if request_headers is None else request_headers)
                    before=files(root)
                    if code==200:
                        with urlopen(request,timeout=90) as response:
                            result=json.load(response);self.assertTrue(result['ok'])
                        if action=='context-apps':self.assertEqual(files(root),before)
                        return result['project']
                    with self.assertRaises(HTTPError) as err:urlopen(request,timeout=90)
                    with err.exception as response:
                        self.assertEqual(response.code,code);body=response.read().decode()
                    self.assertEqual(files(root),before)
                    return body
                def add_remap():
                    _,data,_,_=preview(pid)
                    rem.write(pid,remap_request(data,'F14'),interpreter=None)
                def add_output():
                    state=read_visual_layers(pid)
                    write_visual_layer(pid,dict(op='create',token=state['token'],layer_id=None,name='Home layer',physical_id='Home',trigger='Home'))
                    _,data,_,_=preview(pid);state=data['visual_output_state']
                    layer=data['visual_layer_state']['rows'][0]['id']
                    outputs.write(pid,dict(physical_id='KeyP',values={layer:'Synthetic output'},main_hash=state['main_hash'],source_hash=state['source_hash'],layer_token=state['layer_token'],keyboard_id=data['active_devices']['keyboard'],keyboard_layout_hash=data['keymap_editor']['keyboard_layout_hash']))
                def list_apps():
                    inventory=submit('context-apps',{})
                    self.assertEqual(inventory['family'],'v2')
                    self.assertEqual(inventory['main_hash'],digest((root/rem.MAIN).read_bytes()))
                    self.assertEqual([app['exe'] for app in inventory['apps']],['first.exe','second.exe','third.exe'])
                    return inventory
                def create(exe,name,hash_value,code=200):
                    return submit('context-create',dict(exe=exe,name=name,main_hash=hash_value,acknowledged=True),code)
                if remap_first:
                    add_remap();add_output()
                first=list_apps();create('first.exe','First',first['main_hash'])
                if not remap_first:
                    add_remap();list_apps()
                    add_output()
                main=root/rem.MAIN;raw=main.read_bytes()
                self.assertIn(includes.BEGIN.encode(),raw)
                self.assertEqual(raw.count(rem.INCLUDE.encode()),1)
                self.assertEqual(raw.count(outputs.INCLUDE.encode()),1)
                first_source=(root/'AHK/Apps/First.ahk').read_bytes()
                before_source=(root/rem.SOURCE).read_bytes()
                before_output=(root/outputs.SOURCE).read_bytes()
                second=list_apps()
                self.assertEqual(second['apps'][0]['existing_files'],['AHK/Apps/First.ahk'])
                create('second.exe','Second','0'*64,400)
                create('second.exe','Second',second['main_hash'])
                self.assertEqual((root/rem.SOURCE).read_bytes(),before_source)
                self.assertEqual((root/outputs.SOURCE).read_bytes(),before_output)
                self.assertEqual((root/'AHK/Apps/First.ahk').read_bytes(),first_source)
                self.assertEqual(main.read_bytes().count(rem.INCLUDE.encode()),1)
                self.assertEqual(main.read_bytes().count(outputs.INCLUDE.encode()),1)
                self.assertEqual(list_apps()['apps'][1]['existing_files'],['AHK/Apps/Second.ahk'])
                self.assertEqual(files(other_root),other_before)
                submit('context-apps',{},403,headers | {'Origin':'https://example.invalid'})
                valid=main.read_bytes()
                for invalid in (valid+rem.INCLUDE.encode()+b'\n',
                                valid+outputs.INCLUDE.encode()+b'\n',
                                valid.replace(includes.END.encode(),includes.END.encode()+b' edited'),
                                valid+b'UnexpectedExecutableCode()\n',
                                valid+b'#Include %A_ScriptDir%\\Features\\Unknown.ahk\n'):
                    main.write_bytes(invalid)
                    self.assertIn('V2D1_main_markers',submit('context-apps',{},400))
                    self.assertIn('V2D1_main_markers',create('third.exe','Third',digest(invalid),400))
                main.write_bytes(valid)
                print(f'Context inventory v2, remap first={remap_first}: PASS',flush=True)

    def test_tray_menu_source(self):
        import project_tray as tray
        import re
        for family in ('v1', 'v2'):
            with self.subTest(family=family), disposable():
                pid, root = project(family)
                original = (store.TEMPLATES / family / 'Main.ahk.template').read_bytes()
                generated = (root / 'AHK/Main.ahk').read_bytes()
                self.assertTrue(tray.menu_enabled(generated, family))
                self.assertEqual(tray.update_menu(generated, family, False), original)
                self.assertEqual(tray.update_menu(generated, family, True), generated)
                self.assertEqual(generated.count(b'Open AutoHotkey Map'), 1)
                self.assertIn(rb'\runtime\python\pythonw.exe', generated)
                self.assertIn(rb'\app\bootstrap\launch.pyw', generated)
                pattern = re.search(rb'RegExReplace\(A_ScriptDir, "i\)([^"]+)"',generated)[1].decode()
                portable = r'D:\Portable spazi\Màp 日'
                self.assertEqual(re.sub(pattern, '', portable+r'\data\projects\Demo 1\AHK', flags=re.I), portable)
                self.assertNotIn(b'127.0.0.1', generated)
                off = store.create_project('Opt out', family, tray_open_map=False)
                self.assertFalse(off['tray_open_map'])
                self.assertEqual((store.PROJECTS/off['folder']/'AHK/Main.ahk').read_bytes(), original)
                for bom,nl in ((b'',b'\n'), (tray.BOM,b'\r\n')):
                    raw = bom + nl.join([b'#SingleInstance Force', b'; caf\xe9', b'return'])
                    on = tray.update_menu(raw, family, True)
                    self.assertTrue(on.startswith(bom+b'#SingleInstance Force'+nl+tray.MENU_BEGIN))
                    self.assertEqual(tray.update_menu(on, family, False), raw)
                    tip = {'mode':'project','text':''}
                    both = tray.update(on,family,'A',None,'A',tip)
                    renamed = tray.update(both,family,'A',tip,'B',tip)
                    self.assertEqual(tray.update(renamed,family,'B',tip,'B',None),on)
                    self.assertEqual(tray.update_menu(renamed,family,False),tray.update(raw,family,'A',None,'B',tip))
                    for invalid in (on+on, on.replace(b'pythonw', b'python'), b'return'+nl+on):
                        with self.assertRaisesRegex(store.ProjectError, tray.MENU_EDITED):
                            tray.update_menu(invalid, family, False)
                for custom in (b'#NoTrayIcon', b'Menu, Tray, Add, Other, MyFunction',
                               b'Menu Tray, NoStandard', b'A_TrayMenu.Delete()', b'AHKMap_OpenFromTray() {'):
                    with self.assertRaisesRegex(store.ProjectError, tray.MENU_CONFLICT):
                        tray.update_menu(custom, family, True)

    def test_tray_menu_settings(self):
        import project_settings
        import project_tray as tray
        for family in ('v1','v2'):
            with self.subTest(family=family), live_shell(family) as fixture, patch.object(project_settings,'validate_stage') as validate:
                pid,root,_,other,origin,url=fixture
                other_before=files(other)
                main=root/'AHK/Main.ahk'
                enabled=main.read_bytes()
                def current():
                    return next(p for p in store.list_projects()['projects'] if p['id']==pid)
                def post(**extra):
                    p=current()
                    payload=dict(id=pid,name=p['name'],tray_tooltip=p['tray_tooltip'],expected_token=p['settings_token'],
                                 startup_enabled=None,expected_startup_id=None,expected_pid=None,restart_confirmed=False)
                    payload.update(extra)
                    req=Request(url+'projects/settings',data=json.dumps(payload).encode(),
                                headers={'Origin':origin,'X-AHKMap-Control':'close','Content-Type':'application/json'})
                    with urlopen(req, timeout=30) as reply:
                        return json.load(reply)['project']
                def rejected(**extra):
                    before=files(root)
                    with self.assertRaises(HTTPError) as err:
                        post(**extra)
                    self.assertEqual(err.exception.code,400)
                    err.exception.close()
                    self.assertEqual(before,files(root))
                token=current()['settings_token']
                self.assertTrue(post()['tray_open_map'])
                for invalid in (1, None, 'true'):
                    rejected(tray_open_map=invalid)
                validate.assert_not_called()
                self.assertFalse(post(tray_open_map=False)['tray_open_map'])
                validate.assert_called_once()
                disabled=main.read_bytes()
                self.assertEqual(disabled, (store.TEMPLATES/family/'Main.ahk.template').read_bytes())
                rejected(tray_open_map=True,expected_token=token)
                custom=root/'AHK/Lib/Personal.ahk'
                custom.write_bytes(b'#NoTrayIcon\n')
                rejected(tray_open_map=True)
                custom.unlink()
                validate.side_effect=store.ProjectError('test validation refusal')
                rejected(tray_open_map=True)
                validate.side_effect=None
                self.assertTrue(post(tray_open_map=True)['tray_open_map'])
                self.assertEqual(main.read_bytes(),enabled)
                main.write_bytes(enabled.replace(b'pythonw',b'python'))
                self.assertFalse(current()['tray_open_map'])
                rejected(tray_open_map=True)
                self.assertEqual(other_before,files(other))

    def test_launch_diagnostic_text(self):
        import shell_core as shell
        from core.ahk_validation_diagnostic import capture, for_project, for_restart_client
        raw = 'C:/stage/Main.ahk (4) : ==> Ошибка 日本語\r\n\t' + 'è' * 25000
        error = shell.LaunchError('summary')
        result = subprocess.CompletedProcess([], 2, b'', raw.encode())
        error.ahk_diagnostic = for_project(capture(result, 'C:/stage'), 'C:/real')
        wire = for_restart_client(error.ahk_diagnostic)
        self.assertTrue(wire['truncated'])
        self.assertEqual(len(wire['text']), 24000)
        for catalog in shell.LOCALES.glob('*.json'):
            with self.subTest(locale=catalog.stem), patch.object(shell, 'read_preferences', return_value={'language':catalog.stem}):
                labels = json.loads(catalog.read_text('utf-8'))
                title, message = shell._launch_message(error)
                self.assertIn(labels['launch_error_title'], title)
                self.assertIn(labels['launch_validation_intro'], message)
                self.assertTrue(message.endswith(': 2\n\n' + raw.replace('C:/stage','C:/real')))
        with patch.object(shell, 'read_preferences', return_value=None):
            error.ahk_diagnostic = {'text':'', 'exit_code':0}
            self.assertIn('no diagnostic text', shell._launch_message(error)[1])
            self.assertNotIn('exit code', shell._launch_message(shell.LaunchError('missing interpreter'))[1])

    def test_launch_http_preflight(self):
        import shell_core as shell
        import project_process_manager as processes
        from core import project_write_adapter, v2_interpreter
        for family, module, validator in [('v1', project_write_adapter, 'validate_v1_stage'),
                                           ('v2', v2_interpreter, 'validate_v2_staged_main')]:
            with self.subTest(family=family), live_shell(family) as fixture, ExitStack() as stack:
                pid, root, _, _, origin, url = fixture
                before = files(root)
                stack.enter_context(patch.object(processes.ManagedProjects, '_require_windows'))
                stack.enter_context(patch.object(processes, '_windows_script_exists', return_value=False))
                stack.enter_context(patch.object(processes, '_launch_interpreter', return_value=Path('mock')))
                stack.enter_context(patch.object(shell, '_is_windows', return_value=True))
                seen = threading.Event()
                calls = []
                def show(exc):
                    calls.append(exc)
                    seen.set()
                stack.enter_context(patch.object(shell, '_show_launch_failure', side_effect=show))
                error = store.ProjectError('validation failed')
                error.ahk_diagnostic = {'exit_code':2, 'text':'private detail\nline two', 'stage':''}
                stack.enter_context(patch.object(module, validator, side_effect=error))
                for action, extra in [('managed-start',{}), ('managed-switch',{'expected_running_id':None})]:
                    seen.clear()
                    data = json.dumps(dict(id=pid, acknowledged=True, **extra)).encode()
                    req = Request(url+'projects/'+action, data=data,
                                  headers={'Origin':origin,'X-AHKMap-Control':'close','Content-Type':'application/json'})
                    with self.assertRaises(HTTPError) as rejected:
                        urlopen(req, timeout=30)
                    self.assertEqual(rejected.exception.code, 400)
                    self.assertNotIn(b'private detail', rejected.exception.read())
                    self.assertTrue(seen.wait(3))
                    self.assertEqual(calls[-1].ahk_diagnostic['text'], error.ahk_diagnostic['text'])
                self.assertEqual(len(calls), 2)
                self.assertEqual(before, files(root))

    def test_launch_dialog_front(self):
        import shell_core as shell
        from unittest.mock import Mock
        user = Mock()
        user.GetForegroundWindow.return_value = 41
        def text(value):
            return lambda hwnd, buf, size: setattr(buf, 'value', value)
        user.GetClassNameW.side_effect = text('#32770')
        user.GetWindowTextW.side_effect = text('Main')
        user.IsWindowVisible.return_value = False
        self.assertFalse(shell._raise_launch_dialog(user, 42, 'Main'))
        user.IsWindowVisible.return_value = True
        self.assertFalse(shell._raise_launch_dialog(user, 42, 'Other'))
        user.GetClassNameW.side_effect = text('Editor')
        self.assertFalse(shell._raise_launch_dialog(user, 42, 'Main'))
        user.GetClassNameW.side_effect = text('#32770')
        self.assertTrue(shell._raise_launch_dialog(user, 41, 'Main'))
        user.SetWindowPos.assert_not_called()
        user.SetForegroundWindow.assert_not_called()
        user.SetForegroundWindow.return_value = False
        self.assertTrue(shell._raise_launch_dialog(user, 42, 'Main'))
        user.SetWindowPos.assert_called_once_with(42, -1, 0, 0, 0, 0, 0x4013)
        user.SetForegroundWindow.assert_called_once_with(42)
        # Empty enumeration and a callback stopping enumeration both return zero.
        # Only the latter should end the short search.
        user.reset_mock()
        handles = iter([None, 42])
        def enumerate_thread(tid, visit, unused):
            hwnd = next(handles)
            return visit(hwnd, 0) if hwnd else 0
        user.EnumThreadWindows.side_effect = enumerate_thread
        gate = Mock()
        gate.wait.return_value = gate.is_set.return_value = False
        with patch.object(shell.ctypes, 'WinDLL', create=True, return_value=user), \
                patch.object(shell.ctypes, 'WINFUNCTYPE', create=True, return_value=lambda fn: fn):
            shell._request_dialog_front(7, 'Main', gate)
        self.assertEqual(user.EnumThreadWindows.call_count, 2)
        user.SetForegroundWindow.assert_called_once_with(42)
        with patch.object(shell.ctypes, 'windll', create=True) as dll, \
                patch.object(shell.threading, 'Thread') as worker:
            shell._launch_dialog('Main', 'detail')
            self.assertTrue(worker.call_args.kwargs['args'][2].is_set())
            worker.return_value.start.side_effect = RuntimeError('thread unavailable')
            shell._launch_dialog('Main', 'detail')
            self.assertEqual(dll.user32.MessageBoxW.call_count, 2)
            dll.user32.MessageBoxW.assert_called_with(None, 'detail', 'Main', 0x50010)

    def test_launch_native_delivery(self):
        import shell_core as shell
        from project_process_manager import ManagedProjects
        with patch.object(subprocess, 'Popen') as spawn:
            ManagedProjects._spawn(Path('AHK.exe'), Path('Main.ahk'), Path('AHK'))
            self.assertEqual(spawn.call_args.args[0], ['AHK.exe', 'Main.ahk'])
            self.assertEqual(spawn.call_args.kwargs['cwd'], 'AHK')
            self.assertEqual(spawn.call_args.kwargs['creationflags'], getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        with patch.object(shell, '_is_windows', return_value=True), patch.object(shell, '_show_launch_failure') as show:
            self.assertFalse(shell._notify_launch_failure(store.ProjectError('stale request')))
            with tempfile.TemporaryDirectory() as td, patch.object(sys, 'argv', ['launch.pyw','--windows-startup']):
                failure = shell.LaunchError('missing interpreter')
                shell.show_fatal_error(failure, Path(td))
                show.assert_called_once_with(failure)
        failure.launch_notified = True
        with patch.object(shell, 'request_managed_restart', side_effect=failure), \
                patch.object(shell, 'show_restart_notification') as notify, patch.object(shell, 'show_restart_error') as dialog:
            for flags in ([], ['--notify-restart']):
                self.assertEqual(shell.run(['--restart-managed','--expected-pid','42',*flags]), 1)
            notify.assert_not_called()
            dialog.assert_not_called()

    def test_http_preview_isolation_and_auth(self):
        with disposable():
            pid, root = project('v2')
            before = files(root)
            token = 'e' * 48
            server = LocalServer(token)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            host = f'http://127.0.0.1:{server.server_port}'
            try:
                with urlopen(f'{host}/app/{token}/project-preview/{pid}', timeout=90) as response:
                    self.assertIn(b"const DATA = ", response.read())
                    policy = response.headers['Content-Security-Policy']
                    self.assertIn('sandbox allow-scripts;', policy)
                    self.assertNotIn('allow-same-origin', policy)
                    self.assertIn("connect-src 'none'", policy)
                    self.assertIn("form-action 'none'", policy)
                    self.assertIn("frame-ancestors 'self'", policy)
                    self.assertEqual(response.headers['Cache-Control'], 'no-store')
                action = '/projects/snapshot-list'
                normal = {'Origin': host, 'X-AHKMap-Control': 'close', 'Content-Type': 'application/json'}
                for path, headers in [(f'/app/wrong{action}', normal),
                                      (f'/app/{token}{action}', normal | {'Origin': 'https://example.invalid'}),
                                      (f'/app/{token}{action}', normal | {'Host': 'example.invalid'}),
                                      (f'/app/{token}{action}', {'Origin': host, 'Content-Type': 'application/json'})]:
                    with self.assertRaises(HTTPError) as err:
                        urlopen(Request(host + path, data=json.dumps({'id': pid}).encode(), headers=headers), timeout=10)
                    self.assertEqual(err.exception.code, 403)
                self.assertEqual(files(root), before)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(5)


if __name__ == '__main__':
    if sys.argv[1:] == ['--capture']:
        print(json.dumps(capture(), indent=2, sort_keys=True))
    else:
        unittest.main(verbosity=2)
