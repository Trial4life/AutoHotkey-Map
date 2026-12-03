"""Smoke-test a clean portable extraction without tools or user data; no AHK execution."""
from pathlib import Path
import argparse, hashlib, json, sys, tempfile, threading, urllib.request, urllib.error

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
                assert analyze_project(pid)
                html=render_project_preview(pid).decode('utf-8');assert '<svg' in html and 'const DATA = ' in html
                assert mainfile.read_bytes()==original
                snap=ss.create_snapshot(pid,'Smoke');assert ss.verify_snapshot(pid,snap['id'])['verified']
                assert ss.preview_snapshot(pid,snap['id'])
                blob,_=store.export_project(pid);q=store.import_archive(blob,'Imported '+family);assert q['family']==family and q['id']!=pid
                print(f'PASS {family}: creation, analysis, preview, snapshot, export/import')
        finally:server.shutdown();server.server_close();thread.join(5)
    assert not (root/'data').exists()
    print('Portable smoke PASS; no Main or AHK interpreter executed.')
if __name__=='__main__':main()
