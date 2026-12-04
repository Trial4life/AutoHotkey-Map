"""Regression: edit only changed AHK v1 KeymapsData layers, preserving literal sources.

Covers existing Chr(...), explicit blank assignments, comments, BOM/CRLF,
custom named layers, stale hash, failed validator and cross-project isolation.
Uses a mocked AHK subprocess, never runs scripts or touches user data.
"""
from __future__ import annotations
import base64
import gzip
import json
import sys
import tempfile
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'app/bootstrap'), str(ROOT / 'app')]
import project_store as store
import core.project_write_adapter as adapter
from core.v1_keymap_outputs import update_keymap_outputs, update_native_output
from core.project_transactions import TransactionError


def packed(value):
    return base64.urlsafe_b64encode(gzip.compress(json.dumps(value, ensure_ascii=False).encode('utf-8'))).decode('ascii').rstrip('=')


def fails(fn):
    try:
        fn()
    except TransactionError:
        return
    raise AssertionError('Unsafe or stale source write succeeded')


def run():
    with tempfile.TemporaryDirectory(prefix='ahkmap-lossless-keymap-') as tmp:
        store.DATA = Path(tmp) / 'data'
        store.PROJECTS = store.DATA / 'projects'
        store.REGISTRY = store.DATA / 'projects.json'
        a = store.create_project('Lossless one', 'v1')
        b = store.create_project('Lossless two', 'v1')
        root = store.PROJECTS / a['folder']
        src = root / 'AHK/Features/KeymapsData.ahk'
        foreign = store.PROJECTS / b['folder'] / 'AHK/Features/KeymapsData.ahk'
        foreign_original = foreign.read_bytes()
        main = root / 'AHK/Main.ahk'
        main_original = main.read_bytes()
        layout = json.loads((ROOT / 'app/defaults/layouts/Keyboards/104-ANSI-fullsize.json').read_text())
        layout.update(id='lossless-kb', input_profile='windows-us')
        keyboard = root / 'Hardware/Layouts/Keyboards/lossless-kb.json'
        keyboard.write_text(json.dumps(layout), encoding='utf-8')
        ini = root / 'Hardware/[Local]/active.ini'
        ini.parent.mkdir(parents=True, exist_ok=True)
        ini.write_text('[Devices]\nkeyboard=lossless-kb\nmouse=\n')
        text = src.read_text(encoding='utf-8')
        text = text.replace('    ShiftAltGrMap := {}',
            '    ShiftAltGrMap := {}\n    ; @keymaps-custom-layer: Nav\n    Keymaps_Custom_Nav := {}\n'
            '    BaseMap["g"] := Chr(233) ; preserve literal and comment\n'
            '    ShiftMap["g"] := "" ; explicit blank assignment\n'
            '    Keymaps_Custom_Nav["g"] := Chr(9731) ; preserve named literal')
        text = text.replace('    Keymaps_LayerBindings := []',
            '    Keymaps_LayerBindings := []\n'
            '    Keymaps_LayerBindings.Push({name: "Keymaps_Custom_Nav", map: Keymaps_Custom_Nav, prefix: "F14 & ", layer: "F14"})')
        # Original authoring format must be preserved throughout edits.
        src.write_bytes(b'\xef\xbb\xbf' + text.replace('\n', '\r\n').encode('utf-8'))
        exe = Path(tmp) / 'AutoHotkeyU64.exe'
        exe.write_bytes(b'never execute')
        args = dict(project_id=a['id'], physical_id='KeyG', keyboard_id='lossless-kb',
                    keyboard_layout_hash=sha256(keyboard.read_bytes()).hexdigest(), interpreter=exe)
        current = lambda: sha256(src.read_bytes()).hexdigest()
        original = src.read_bytes()
        values = {'Base': 'é', 'Shift': '', 'AltGr': 'ALT', 'Shift+AltGr': '',
                  'custom': {'Keymaps_Custom_Nav': '☃'}}
        with patch.object(adapter, 'os', SimpleNamespace(name='nt')):
            with patch.object(adapter.subprocess, 'run', return_value=SimpleNamespace(returncode=0)):
                result = update_keymap_outputs(**args, source_file_hash=current(), payload=packed(values))
                assert result['updated'] == ['AHK/Features/KeymapsData.ahk']
                raw = src.read_bytes()
                assert raw.startswith(b'\xef\xbb\xbf')
                assert raw.replace(b'\r\n', b'').count(b'\n') == 0, 'CRLF changed'
                assert b'BaseMap["g"] := Chr(233) ; preserve literal and comment' in raw
                assert b'ShiftMap["g"] := "" ; explicit blank assignment' in raw
                assert b'Keymaps_Custom_Nav["g"] := Chr(9731) ; preserve named literal' in raw
                assert b'AltGrMap["g"] := "ALT"' in raw
                # No-op must not normalize or even touch any of these assignments.
                nochange = src.read_bytes()
                assert update_keymap_outputs(**args, source_file_hash=current(), payload=packed(values))['updated'] == []
                assert src.read_bytes() == nochange
                # Now change *only* the custom layer. All other assignments survive.
                named_changed = {**values, 'custom': {'Keymaps_Custom_Nav': 'New nav'}}
                update_keymap_outputs(**args, source_file_hash=current(), payload=packed(named_changed))
                raw = src.read_bytes()
                assert b'BaseMap["g"] := Chr(233) ; preserve literal and comment' in raw
                assert b'ShiftMap["g"] := "" ; explicit blank assignment' in raw
                assert b'AltGrMap["g"] := "ALT"' in raw
                assert b'Keymaps_Custom_Nav["g"] := "New nav" ; preserve named literal' in raw
                # Changing the formerly literal base layer is supported; the
                # unchanged named and other standard assignments remain exact.
                modified = {**named_changed, 'Base': 'new base'}
                update_keymap_outputs(**args, source_file_hash=current(), payload=packed(modified))
                raw = src.read_bytes()
                assert b'BaseMap["g"] := "new base" ; preserve literal and comment' in raw
                assert b'ShiftMap["g"] := "" ; explicit blank assignment' in raw
                assert b'Keymaps_Custom_Nav["g"] := "New nav" ; preserve named literal' in raw
                assert foreign.read_bytes() == foreign_original
                assert main.read_bytes() == main_original
                digest = current()
                fails(lambda: update_keymap_outputs(**args, source_file_hash=sha256(original).hexdigest(), payload=packed(values)))
                changed = {**modified, 'AltGr': 'FAIL'}
                with patch.object(adapter.subprocess, 'run', return_value=SimpleNamespace(returncode=1)):
                    fails(lambda: update_keymap_outputs(**args, source_file_hash=digest, payload=packed(changed)))
                assert current() == digest and foreign.read_bytes() == foreign_original
                # The internal native-output route must likewise leave an
                # unrelated untouched Chr value and the explicit empty line.
                native = update_native_output(a['id'], key='g', layer='Shift+AltGr',
                    value='S+', source_file_hash=digest, interpreter=exe)
                assert native['updated']
                raw = src.read_bytes()
                assert b'ShiftMap["g"] := "" ; explicit blank assignment' in raw
                assert b'BaseMap["g"] := "new base" ; preserve literal and comment' in raw
                assert foreign.read_bytes() == foreign_original
    print('PASS: CRLF/BOM, untouched Chr/empty/comment lines, changed standard/named outputs, validation rollback, multi-project')


if __name__ == '__main__':
    run()
