"""Real parser + disposable project + mocked AHK /iLib; no personal scripts."""
from __future__ import annotations
import hashlib
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

PACKAGE=Path(__file__).resolve().parents[2]

def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def run():
    with tempfile.TemporaryDirectory(prefix='ahkmap-snippets-test-') as temp:
        root=Path(temp)/'AutoHotkey Map'
        shutil.copytree(PACKAGE/'app',root/'app',ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copyfile(PACKAGE/'VERSION.ini',root/'VERSION.ini')
        sys.path[:0]=[str(root/'app/bootstrap'),str(root/'app')]
        import project_store as store
        import core.project_write_adapter as adapter
        import core.v1_snippet_operations as snippets
        one=store.create_project('SnippetOne','v1')
        two=store.create_project('SnippetTwo','v1')
        other=store.PROJECTS/two['folder']/'AHK/Features/Hotstrings.ahk'
        source=store.PROJECTS/one['folder']/'AHK/Features/Hotstrings.ahk'
        before_other=other.read_bytes()
        main=store.PROJECTS/one['folder']/'AHK/Main.ahk'
        before_main=main.read_bytes()
        exe=Path(temp)/'AutoHotkeyU64.exe';exe.write_bytes(b'dummy')
        def fake_run(command,**kwargs):
            assert '/iLib' in command and '/ErrorStdOut=UTF-8' in command
            return SimpleNamespace(returncode=0)
        def call(op, **kwargs):
            params=dict(project_id=one['id'],op=op,source_file_hash=digest(source),
                        old_trigger='',section='General',trigger='testAhkmap',kind='text',
                        content='Ciao',options=':*:',interpreter=exe)
            params.update(kwargs)
            return snippets.update_snippet(**params)
        with patch.object(adapter,'os',SimpleNamespace(name='nt')):
            with patch.object(adapter.subprocess,'run',side_effect=fake_run):
                result=call('add')
                assert len(result['updated'])==1 and ':*:testAhkmap::Ciao' in source.read_text(encoding='utf-8-sig')
                assert result['hashes'][snippets.SNIPPETS_PATH]==digest(source)
                assert main.read_bytes()==before_main and other.read_bytes()==before_other
                before=source.read_bytes()
                # stale display must not overwrite; duplicate trigger refused
                for op,args in [('add',{'source_file_hash':'0'*64,'trigger':'next'}),
                                ('add',{'trigger':'TESTAHKMAP'}),
                                ('delete',{'old_trigger':'missing'}),
                                ('edit',{'old_trigger':'missing'}),
                                ('edit',{'old_trigger':'testAhkmap','section':'bad\n;A'}),
                                ('edit',{'old_trigger':'testAhkmap','content':''}),
                                ('edit',{'old_trigger':'testAhkmap','kind':'unknown'})]:
                    try:call(op,**args)
                    except (snippets.SnippetOperationError,ValueError):pass
                    else:raise AssertionError('Unsafe snippet write accepted')
                assert source.read_bytes()==before
                call('edit',old_trigger='testAhkmap',trigger='testAhkmap',section='General',content='Salve')
                assert ':*:testAhkmap::Salve' in source.read_text(encoding='utf-8-sig')
                before=source.read_bytes()
                with patch.object(adapter.subprocess,'run',return_value=SimpleNamespace(returncode=2)):
                    try:call('edit',old_trigger='testAhkmap',content='Blocked')
                    except adapter.ProjectValidationError:pass
                    else:raise AssertionError('AHK syntax failure allowed a write')
                assert source.read_bytes()==before
                call('delete',old_trigger='testAhkmap')
                assert ':*:testAhkmap' not in source.read_text(encoding='utf-8-sig')
                assert main.read_bytes()==before_main and other.read_bytes()==before_other
        print('PASS: add, edit, delete snippets with source hash, v1 validation, rollback and cross-project isolation')
if __name__=='__main__':run()
