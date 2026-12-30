"""V2 writer contracts with mocked interpreter validation only."""
import unittest
from unittest.mock import patch
from contracts import disposable, project, digest, files, TransactionError
from core import v2_hotstring_writer as strings, v2_file_hotkeys as keys


class V2Writes(unittest.TestCase):
    def test_native_hotkey_wrapper_survives_projected_edit(self):
        from core.v2_user_hotkeys import candidate, replace_row
        for opening in ('::{ ; keep ::', '::\n{'):
            with self.subTest(opening=opening):
                original = '; Note\n^j'+opening+'\n\tMsgBox("Old")\n}\n; Next'
                span = candidate(original.encode(), 2, '^j')
                edit = dict(span, context='Global', trigger='^k', body='MsgBox("New")')
                updated = replace_row(original, span, edit)
                self.assertEqual(updated, original.replace('^j', '^k').replace('Old', 'New'))
                self.assertEqual(candidate(updated.encode(), 2, '^k')['body'], edit['body'])

    def test_hotstrings_add_edit_delete_and_stale_hash(self):
        with disposable(), patch.object(strings, 'validate_v2_staged_main', return_value=None):
            pid, root = project('v2')
            main = root / 'AHK/Main.ahk'
            base = root / 'AHK/Features/Hotstrings.ahk'
            original_main = main.read_bytes()
            def call(op, **kwargs):
                return strings.change_v2_plain_hotstring(pid, op=op, main_sha256=digest(main.read_bytes()),
                    **({'source_sha256': digest(base.read_bytes()), 'abbreviation': 'example'} | kwargs))
            call('add', replacement='Hello', require_ending=False)
            self.assertIn(b':*:example::Hello', base.read_bytes())
            before = files(root / 'AHK')
            with self.assertRaises(TransactionError):
                call('edit', source_sha256='0'*64, new_abbreviation='example', replacement='Changed')
            self.assertEqual(files(root / 'AHK'), before)
            call('edit', new_abbreviation='example', replacement='Changed', require_ending=True)
            self.assertIn(b'::example::Changed', base.read_bytes())
            self.assertNotIn(b':*:example', base.read_bytes())
            before = files(root / 'AHK')
            with patch.object(strings, 'validate_v2_staged_main', side_effect=TransactionError('synthetic validation rejection')):
                with self.assertRaises(TransactionError):
                    call('edit', new_abbreviation='example', replacement='Rejected')
            self.assertEqual(files(root / 'AHK'), before)
            call('delete')
            self.assertNotIn(b'example::', base.read_bytes())
            self.assertEqual(main.read_bytes(), original_main)

    def test_contextual_hotkey_add_edit_delete(self):
        with disposable(), patch.object(keys, 'validate_v2_staged_main', return_value=None):
            pid, root = project('v2')
            main = root / 'AHK/Main.ahk'
            target = root / 'AHK/Apps/Example.ahk'
            context = 'WinActive("ahk_exe notepad.exe")'
            code = '^!j::{\n    MsgBox("Example")\n}'
            def call(op, **kwargs):
                return keys.write_file_hotkey(pid, op=op, main_sha256=digest(main.read_bytes()),
                    **({'source': 'AHK/Apps/Example.ahk', 'source_sha256': digest(target.read_bytes()) if target.exists() else None,
                        'folder': None, 'filename': None, 'include': True, 'context': context,
                        'code': code} | kwargs))
            # An application context must already be linked to authorize a write.
            with self.assertRaises(TransactionError):
                call('add-new', source=None, source_sha256=None, folder='AHK/Apps', filename='Example.ahk')
            self.assertFalse(target.exists())
            target.write_bytes(f'#HotIf {context}\n^!p::MsgBox("Keep")\n#HotIf\n'.encode())
            main.write_bytes(main.read_bytes() + b'\n#Include %A_ScriptDir%\\Apps\\Example.ahk\n')
            call('add')
            self.assertIn(b'^!j::', target.read_bytes())
            self.assertIn(b'Apps\\Example.ahk', main.read_bytes())
            before = files(root / 'AHK')
            with self.assertRaises(TransactionError):
                call('edit', source_sha256='0'*64, old_trigger='^!j', code=code.replace('Example', 'Changed'))
            self.assertEqual(files(root / 'AHK'), before)
            call('edit', old_trigger='^!j', code=code.replace('Example', 'Changed'))
            self.assertIn(b'MsgBox("Changed")', target.read_bytes())
            call('delete', old_trigger='^!j', code=None)
            self.assertNotIn(b'^!j::', target.read_bytes())


if __name__ == '__main__':
    unittest.main(verbosity=2)
