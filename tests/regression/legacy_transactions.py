"""Offline, no-interpreter Step 03 transaction invariants in an isolated app copy.

No test writes to an actual user project or enables the visual editor.
"""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

SOURCE = Path(__file__).resolve().parents[2]


def verify(stage: Path):
    assert (stage/'AHK/Main.ahk').is_file()


def run():
    with tempfile.TemporaryDirectory(prefix='ahkmap-step03-transaction-test-') as td:
        root=Path(td)/'AutoHotkey Map'
        shutil.copytree(SOURCE/'app',root/'app',ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copyfile(SOURCE/'VERSION.ini',root/'VERSION.ini')
        sys.path.insert(0,str(root/'app/bootstrap'))
        sys.path.insert(0,str(root/'app/core'))
        import project_store as store
        import project_transactions as writer
        a=store.create_project('First', 'v1')
        b=store.create_project('Second', 'v1')
        first=store._root_for_id(a['id']) if hasattr(store,'_root_for_id') else store.PROJECTS/a['folder']
        second=store.PROJECTS/b['folder']
        first_main=first/'AHK/Main.ahk'; second_main=second/'AHK/Main.ahk'
        original=first_main.read_bytes(); other=second_main.read_bytes()
        h=hashlib.sha256(original).hexdigest()
        new=original+b'\n; isolated integration test\n'
        # Validator must be explicit; an unvalidated commit always fails closed.
        try:writer.commit_validated(a['id'],{'AHK/Main.ahk':new},{'AHK/Main.ahk':h})
        except writer.TransactionError:pass
        else:raise AssertionError('Missing validator was accepted')
        assert first_main.read_bytes()==original
        writer.commit_validated(a['id'],{'AHK/Main.ahk':new},{'AHK/Main.ahk':h},verify)
        assert first_main.read_bytes()==new
        assert second_main.read_bytes()==other
        try:writer.commit_validated(a['id'],{'AHK/Main.ahk':original},{'AHK/Main.ahk':h},verify)
        except writer.TransactionError:pass
        else:raise AssertionError('Stale hash accepted')
        h2=hashlib.sha256(new).hexdigest()
        snippet=first/'AHK/Features/Hotstrings.ahk'; snip_old=snippet.read_bytes()
        sh=hashlib.sha256(snip_old).hexdigest()
        changes={'AHK/Main.ahk':original,'AHK/Features/Hotstrings.ahk':snip_old+b'\n; test\n'}
        expected={'AHK/Main.ahk':h2,'AHK/Features/Hotstrings.ahk':sh}
        try:writer.commit_validated(a['id'],changes,expected,verify,_test_commit_failure_after=1)
        except writer.TransactionError:pass
        else:raise AssertionError('Simulated failure was not raised')
        assert first_main.read_bytes()==new and snippet.read_bytes()==snip_old
        def reject(stage): raise ValueError('Syntax validation failed')
        try:writer.commit_validated(a['id'],changes,expected,reject)
        except ValueError:pass
        else:raise AssertionError('Rejected candidate was committed')
        assert first_main.read_bytes()==new
        try:writer.commit_validated(a['id'],{'AHK/_runtime/Keymaps.ahk':b'bad'},{'AHK/_runtime/Keymaps.ahk':None},verify)
        except writer.TransactionError:pass
        else:raise AssertionError('Engine edit was accepted')
        try:writer.commit_validated(a['id'],{'../../outside.ahk':b'bad'},{'../../outside.ahk':None},verify)
        except writer.TransactionError:pass
        else:raise AssertionError('Traversal was accepted')
        assert not (root/'outside.ahk').exists()
        # A crash between two file replacements leaves a durable project-local
        # journal. The explicitly requested recovery restores the old contents.
        changes={'AHK/Main.ahk':original,'AHK/Features/Hotstrings.ahk':snip_old+b'\n; interrupted\n'}
        try:
            writer.commit_validated(a['id'],changes,expected,verify,_test_interrupt_after=1)
        except SystemExit:pass
        else:raise AssertionError('Simulated interruption did not occur')
        assert first_main.read_bytes()==original and snippet.read_bytes()==snip_old
        try:writer.commit_validated(a['id'],changes,expected,verify)
        except writer.TransactionError:pass
        else:raise AssertionError('Accepted write while recovery was required')
        restored=writer.recover_interrupted(a['id'])
        assert 'AHK/Main.ahk' in restored
        assert first_main.read_bytes()==new and snippet.read_bytes()==snip_old
        assert not writer.recover_interrupted(a['id'])
        assert second_main.read_bytes()==other
        print('PASS: staged validation, hash conflict, rollback, simulated crash recovery, path isolation')


if __name__=='__main__':run()
