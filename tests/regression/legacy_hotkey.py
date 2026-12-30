"""Isolated static-hotkey edit/delete integration tests; AHK subprocess mocked.

An actual Windows interpreter run is still necessary before browser write access.
"""
from pathlib import Path
import base64
import gzip
import hashlib
import shutil
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

PACKAGE = Path(__file__).resolve().parents[2]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def compressed(value):
    return base64.urlsafe_b64encode(gzip.compress(value.encode('utf-8'))).decode('ascii').rstrip('=')


def main():
    with tempfile.TemporaryDirectory(prefix='ahkmap-hotkey-edit-') as temporary:
        root=Path(temporary)/'AutoHotkey Map'
        shutil.copytree(PACKAGE/'app', root/'app', ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copyfile(PACKAGE/'VERSION.ini',root/'VERSION.ini')
        sys.path[:0]=[str(root/'app/bootstrap'),str(root/'app')]
        from map_engine import project_parser as parser
        # Exercise the map projection, not just the raw trigger saved to disk.
        with patch.object(parser, 'PROJECT_ROOT', root, create=True):
            for lhs, key, mods in (
                ('+', '+', []), ('+ Up', '+', []), ('^+', '+', ['Ctrl']),
                ('++', '+', ['Shift']), ('+j', 'j', ['Shift']),
                ('<+j', 'j', ['L-Shift']), ('<++', '+', ['L-Shift']),
                ('+ & j', 'j', ['+']), ('j & +', '+', ['j']),
                ('~$*^+', '+', ['Ctrl']), ('<^>!+', '+', ['AltGr']),
                ('!', '!', []), ('#', '#', []), ('^', '^', []),
                ('*', '*', []), ('~', '~', []), ('$', '$', []),
            ):
                entry, = parser.parse_static_hotkeys(root/'Symbols.ahk', [lhs + '::MsgBox, OK'])
                assert (entry.key, entry.modifiers, entry.layer) == (
                    key, mods, '+'.join(mods) or 'Base'), (lhs, entry)
        print('PASS literal key projection, modifiers, key-up and custom combinations')
        import project_store as store
        import core.project_write_adapter as validator
        import core.v1_hotkey_operations as ops
        v1=store.create_project('Test Cases','v1')
        v2=store.create_project('Other','v2')
        proj=store.PROJECTS / v1['folder']
        original=(b'; Keep this comment\r\n\r\n'
                  b'F14 & t::\r\n    MsgBox, Original\r\nreturn\r\n'
                  b'\n; Next binding with separate newline\n'
                  b'^!j::MsgBox, Keep this\n')
        source=proj/'AHK/Apps/Test.ahk'
        source.write_bytes(original)
        fake=root/'AutoHotkeyU64.exe'
        fake.write_bytes(b'FAKE EXE - DO NOT RUN')
        calls=[]
        def fake_run(command,**kwargs):
            wrapper=Path(command[-1]).read_text('utf-8')
            calls.append(wrapper)
            assert '/iLib' in command and '/ErrorStdOut=UTF-8' in command
            assert wrapper.startswith('#Requires AutoHotkey v1.1')
            return SimpleNamespace(returncode=0)
        common=dict(project_id=v1['id'],op='edit',source='AHK/Apps/Test.ahk',
                    start_line=3,end_line=5,source_hash=digest('F14 & t::\n    MsgBox, Original\nreturn'.encode()),
                    source_file_hash=digest(original), interpreter=fake)
        with patch.object(validator,'os',SimpleNamespace(name='nt')):
            with patch.object(validator.subprocess,'run',side_effect=fake_run):
                result=ops.update_static_hotkey(**common,encoded_payload=compressed('F14 & t::\n    MsgBox, Updated\nreturn'))
        assert result['updated']==['AHK/Apps/Test.ahk']
        assert len(calls)==2 and 'Apps\\Test.ahk' in calls[1], calls
        changed=source.read_bytes()
        assert b'MsgBox, Updated' in changed
        assert changed.endswith(b'; Next binding with separate newline\n^!j::MsgBox, Keep this\n')
        assert not list((proj/'.map/rollback').glob('pending-*'))
        # Freshness lock: original hash cannot be used twice.
        with patch.object(validator,'os',SimpleNamespace(name='nt')):
            with patch.object(validator.subprocess,'run',side_effect=fake_run):
                try:
                    ops.update_static_hotkey(**common,encoded_payload=compressed('F14 & t::MsgBox, Stale'))
                except ops.HotkeyOperationError:
                    pass
                else:
                    raise AssertionError('Stale Map source was accepted')
        assert source.read_bytes()==changed
        # Delete the verified one and preserve the next hotkey and comments.
        delete=dict(common, op='delete',source_file_hash=digest(changed),
                    source_hash=digest('F14 & t::\n    MsgBox, Updated\nreturn'.encode()))
        with patch.object(validator,'os',SimpleNamespace(name='nt')):
            with patch.object(validator.subprocess,'run',side_effect=fake_run):
                ops.update_static_hotkey(**delete)
        assert b'F14 & t::' not in source.read_bytes() and b'^!j::' in source.read_bytes()
        # V2 cannot touch v1 files; traversal is rejected.
        try:
            ops.update_static_hotkey(**{**common,'project_id':v2['id']},encoded_payload=compressed('F14 & t::MsgBox, nope'))
        except (ops.HotkeyOperationError,validator.ProjectValidationError):
            pass
        else: raise AssertionError('AHK v2 project accepted')
        try:
            ops.update_static_hotkey(**{**common,'source':'AHK/../Secret.ahk'},encoded_payload=compressed('F14 & t::MsgBox, nope'))
        except (ops.HotkeyOperationError,validator.TransactionError):
            pass
        else: raise AssertionError('Traversal accepted')
        # Re-create one editable hotkey for a negative payload test; no commit.
        invalid_src=b'F14 & t::MsgBox, Original\n'
        source.write_bytes(invalid_src)
        try:
            ops.update_static_hotkey(**{**common,
                                      'start_line':1,'end_line':1,
                                      'source_hash':digest('F14 & t::MsgBox, Original'.encode()),
                                      'source_file_hash':digest(invalid_src)},
                                     encoded_payload=compressed('F14 & t::\nif x\nMsgBox, risky'))
        except ops.HotkeyOperationError:
            pass
        else: raise AssertionError('Complex hotkey code accepted')
        assert source.read_bytes()==invalid_src
        # The Main may not include Apps/Test.ahk: reject a syntax failure in
        # that modified file even if the Main itself passes validation.
        def second_only_fails(argv,**kwargs):
            wrapper=Path(argv[-1]).read_text('utf-8')
            return SimpleNamespace(returncode=2 if 'Apps\\Test.ahk' in wrapper else 0)
        separate=dict(common,start_line=1,end_line=1,
                      source_hash=digest('F14 & t::MsgBox, Original'.encode()),
                      source_file_hash=digest(invalid_src))
        with patch.object(validator,'os',SimpleNamespace(name='nt')):
            with patch.object(validator.subprocess,'run',side_effect=second_only_fails):
                try:
                    ops.update_static_hotkey(**separate,
                        encoded_payload=compressed('F14 & t::MsgBox, Candidate'))
                except validator.ProjectValidationError:
                    pass
                else: raise AssertionError('Unincluded source syntax error permitted a commit')
        assert source.read_bytes()==invalid_src
    print('PASS: legacy ownership, staged v1 validation, CRLF preservation, stale hashes, delete, v2/traversal rejection')


if __name__ == '__main__':
    main()
