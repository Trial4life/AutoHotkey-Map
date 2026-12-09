"""Smoke-test a clean portable extraction without tools or user data; no AHK execution."""
from pathlib import Path
import argparse, hashlib, io, json, sys, tempfile, threading, urllib.request, urllib.error, zipfile

def project_files(root, *, include_private=False):
    """Independent byte inventory of the disposable project, not the export writer."""
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in root.rglob('*') if p.is_file()
            and (include_private or '.map' not in p.relative_to(root).parts)}


def archive_files(payload):
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        assert archive.testzip() is None
        names = archive.namelist()
        assert len(names) == len(set(names))
        return {name: archive.read(name) for name in names if name != 'manifest.json'}


def check_recovery(store, ss, project, root):
    """Exercise the real stopped-project restore and import, never execute Main."""
    pid, family = project['id'], project['family']
    main = root/'AHK/Main.ahk'
    resource = root/'Resources/smoke.bin'
    resource.write_bytes(b'\x00\xfforiginal\r\n')
    # Existing user/project documentation must still survive restore and import.
    (root/'AHK/Apps/README.md').write_bytes(b'# Existing project guide\r\n')
    private = root/'.map/state/smoke-private.txt'
    private.parent.mkdir(parents=True, exist_ok=True)
    private.write_bytes(b'local-only state')
    captured = project_files(root)
    snap = ss.create_snapshot(pid, 'Smoke')
    sid = snap['id']
    assert ss.verify_snapshot(pid, sid)['verified']
    snapshot_path = root/'.map/snapshots'/f'{sid}.ahkproj'
    snapshot_bytes = snapshot_path.read_bytes()
    assert archive_files(snapshot_bytes) == captured
    clean = ss.preview_snapshot(pid, sid)
    assert not clean['changes']

    main.write_bytes(captured['AHK/Main.ahk'] + b'\r\n; smoke edit\r\n')
    resource.unlink()
    added = root/'Resources/smoke-added.txt'
    added.write_bytes(b'new resource')
    modified = project_files(root)
    changed = ss.preview_snapshot(pid, sid)
    assert {item['path']: item['change'] for item in changed['changes']} == {
        'AHK/Main.ahk': 'modified', 'Resources/smoke.bin': 'removed',
        'Resources/smoke-added.txt': 'added'}
    assert changed['counts']['unchanged'] == len(captured) - 2
    before_refusal = project_files(root, include_private=True)
    registry = store.REGISTRY.read_bytes()
    for token, acknowledged, reason in (
        (clean['restore_token'], True, 'stale preview'),
        (changed['restore_token'], False, 'missing confirmation'),
    ):
        try:
            ss.restore_snapshot(pid, sid, token, acknowledged=acknowledged)
        except store.ProjectError as error:
            expected = ('changed since preview' if acknowledged else 'confirmation')
            assert expected in str(error), (reason, error)
        else:
            raise AssertionError(f'Restore accepted {reason}')
        assert project_files(root, include_private=True) == before_refusal, reason
        assert store.REGISTRY.read_bytes() == registry, reason

    restored = ss.restore_snapshot(pid, sid, changed['restore_token'], acknowledged=True)
    assert restored['restored'] and not restored['cleanup_pending']
    assert restored['id'] == sid and restored['files'] == len(captured)
    assert project_files(root) == captured
    assert store.REGISTRY.read_bytes() == registry
    assert private.read_bytes() == b'local-only state'
    assert snapshot_path.read_bytes() == snapshot_bytes
    backup_id = restored['backup_snapshot_id']
    assert backup_id != sid and ss.verify_snapshot(pid, backup_id)['verified']
    backup_path = root/'.map/snapshots'/f'{backup_id}.ahkproj'
    assert archive_files(backup_path.read_bytes()) == modified
    assert not ss.preview_snapshot(pid, sid)['changes']
    assert not any(p.name.startswith(('.restore-stage-', '.restore-original-'))
                   for p in store.PROJECTS.iterdir())
    print(f'PASS {family}: snapshot restore exact bytes, stale/confirmation guards, recovery backup, private state')

    blob, _ = store.export_project(pid)
    assert archive_files(blob) == captured
    source_before_import = project_files(root, include_private=True)
    name = 'Imported ' + family
    imported = store.import_archive(blob, name)
    assert imported['family'] == family and imported['id'] != pid
    imported_root = store.PROJECTS/imported['folder']
    imported_files = project_files(imported_root)
    original_meta = json.loads(captured['project.json'])
    imported_meta = json.loads(imported_files.pop('project.json'))
    assert imported_meta['id'] == imported['id'] and imported_meta['name'] == name
    # Import deliberately assigns a new ID, display name and creation timestamp.
    for key in ('id', 'name', 'created_at'):
        imported_meta.pop(key)
        original_meta.pop(key)
    assert imported_meta == original_meta
    assert imported_files == {k: v for k, v in captured.items() if k != 'project.json'}
    assert not project_files(imported_root/'.map', include_private=True)
    assert project_files(root, include_private=True) == source_before_import
    print(f'PASS {family}: export/import exact payload, new identity, source and private state isolation')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('portable',type=Path);args=parser.parse_args()
    root=args.portable.resolve()
    for forbidden in ('tools','tests','.git','data','build'):
        if (root/forbidden).exists():raise ValueError(f'Not a clean portable extraction: {forbidden}')
    manifest=json.loads((root/'MANIFEST.json').read_text('utf-8'))['files']
    actual={p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()}
    assert actual==set(manifest)|{'MANIFEST.json'}
    for name,meta in manifest.items():
        raw=(root/name).read_bytes();assert len(raw)==meta['size'] and hashlib.sha256(raw).hexdigest()==meta['sha256'],name
    sys.path[:0]=[str(root/'app/bootstrap'),str(root/'app')]
    import project_store as store
    import snapshot_store as ss
    from core.project_analysis import analyze_project,render_project_preview,SOURCE_BUILDER
    from core.project_write_adapter import LEGACY_BUILDER
    from shell_core import LocalServer
    assert SOURCE_BUILDER==LEGACY_BUILDER==root/'app/map_engine/build_hotkey_map.py'
    with tempfile.TemporaryDirectory(prefix='map-smoke-') as td:
        store.DATA=Path(td)/'data';store.PROJECTS=store.DATA/'projects';store.REGISTRY=store.DATA/'projects.json'
        server=LocalServer('e'*48);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            host=f'http://127.0.0.1:{server.server_port}'
            bad=urllib.request.Request(host+'/app/wrong/projects/snapshot-list',data=None,method='POST',headers={'Origin':host,'X-AHKMap-Control':'close'})
            try:urllib.request.urlopen(bad,timeout=10)
            except urllib.error.HTTPError as err:assert err.code in (403,404)
            else:raise AssertionError('Authentication gate failed')
            for family in ('v1','v2'):
                p=store.create_project('Smoke '+family,family);pid=p['id'];pr=store.PROJECTS/p['folder'];mainfile=pr/'AHK/Main.ahk';original=mainfile.read_bytes()
                for relative in ('AHK/Apps', 'AHK/Features', 'AHK/Hotkeys', 'AHK/Lib', 'Resources'):
                    directory = pr/relative
                    assert directory.is_dir(), relative
                    assert not (directory/'README.md').exists(), relative
                assert analyze_project(pid)
                html=render_project_preview(pid).decode('utf-8');assert '<svg' in html and 'const DATA = ' in html
                assert mainfile.read_bytes()==original
                print(f'PASS {family}: creation, analysis, preview')
                check_recovery(store, ss, p, pr)
        finally:server.shutdown();server.server_close();thread.join(5)
    assert not (root/'data').exists()
    print('Portable smoke PASS; no Main or AHK interpreter executed.')
if __name__=='__main__':main()
