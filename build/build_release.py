"""Build a deterministic portable ZIP from explicit source files and pinned runtime bytes."""
from __future__ import annotations
import argparse, hashlib, json, os, stat, tempfile, zipfile, zlib
from pathlib import Path, PurePosixPath
ROOT = Path(__file__).resolve().parents[1]
PREFIX = 'AutoHotkey Map/'

def digest(data):
    return hashlib.sha256(data).hexdigest()

def checked_file(root, relative):
    rel = PurePosixPath(relative)
    if rel.is_absolute() or '..' in rel.parts or '\\' in relative or ':' in relative or rel.as_posix() != relative:
        raise ValueError(f'Unsafe path: {relative}')
    path = root
    for part in rel.parts:
        path = path / part
        if path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
            raise ValueError(f'Link or junction: {path}')
    if not path.is_file() or not stat.S_ISREG(path.stat().st_mode):
        raise ValueError(f'Missing regular file: {path}')
    return path.read_bytes()

def payload(runtime):
    allow = json.loads((ROOT/'build/portable-files.json').read_text('utf-8'))
    pins = json.loads((ROOT/'build/python-runtime.json').read_text('utf-8'))['files']
    if len(set(allow)) != len(allow):
        raise ValueError('Duplicate allowlist entry')
    actual = {p.relative_to(ROOT).as_posix() for p in (ROOT/'app').rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix not in ('.pyc','.pyo')}
    if actual != {p for p in allow if p.startswith('app/')}:
        raise ValueError(f'App inventory differs from allowlist: {actual ^ {p for p in allow if p.startswith("app/")}}')
    roots = {'AutoHotkey Map.bat','README.md','CHANGELOG.md','LICENSE','THIRD_PARTY_NOTICES.md','VERSION.ini','AutoHotkey Map.pyw'}
    user_docs = {
        'docs/getting-started.md', 'docs/user-guide.md', 'docs/ahk-compatibility.md',
        'docs/backup-and-recovery.md', 'docs/tips-and-tricks.md', 'docs/troubleshooting.md',
    }
    user_images = {
        'docs/images/01-map-overview.png',
        'docs/images/02-home.png',
        'docs/images/03-hotkey-editor.png',
        'docs/images/04-layers-outputs.png',
        'docs/images/05-hardware.png',
        'docs/images/06-snapshots.png',
        'docs/images/07-project-settings.png',
        'docs/images/08-snippets.png',
        'docs/images/09-layer-manager.png',
        'docs/images/10-source-import.png',
    }
    result = {}
    for rel in allow:
        if rel not in roots and rel not in user_docs and rel not in user_images and not rel.startswith('app/'):
            raise ValueError(f'Unapproved portable path: {rel}')
        if rel.startswith('app/') and any(x in PurePosixPath(rel).parts for x in ('data','tools','tests','legacy_reference','__pycache__','.git')):
            raise ValueError(f'Private/development path: {rel}')
        # The portable has an offline user README; the repository README is
        # GitHub-facing and may refer to screenshots or source-only documentation.
        source_rel = 'build/portable-README.md' if rel == 'README.md' else rel
        result[rel] = checked_file(ROOT, source_rel)
    for rel, expected in pins.items():
        raw = checked_file(runtime, rel)
        if digest(raw) != expected:
            raise ValueError(f'Embedded runtime hash mismatch: {rel}')
        result['runtime/python/'+rel] = raw
    manifest = {'format':1,'files':{name:{'sha256':digest(raw),'size':len(raw)} for name,raw in sorted(result.items())}}
    result['MANIFEST.json'] = (json.dumps(manifest,indent=2,sort_keys=True)+'\n').encode('utf-8')
    return result

def build(runtime, output):
    result = payload(runtime)
    output = output.resolve()
    if output.suffix.lower() != '.zip' or output.exists():
        raise ValueError('Choose a new .zip output path; existing files are not overwritten')
    output.parent.mkdir(parents=True,exist_ok=True)
    # DEFLATE level 9; deterministic within the same Python/zlib toolchain.
    # Build in an exclusive temporary directory, then publish without overwriting.
    with tempfile.TemporaryDirectory(prefix='.ahkmap-build-',dir=output.parent) as td:
        staged = Path(td)/'package.zip'
        with zipfile.ZipFile(staged,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
            for name,raw in sorted(result.items()):
                info = zipfile.ZipInfo(PREFIX+name,(1980,1,1,0,0,0))
                info.create_system=3; info.external_attr=0o100644 << 16
                z.writestr(info,raw,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
        with zipfile.ZipFile(staged) as z:
            if z.testzip() is not None or set(z.namelist()) != {PREFIX+x for x in result}:
                raise ValueError('ZIP integrity or inventory failed')
            for name,raw in result.items():
                if z.read(PREFIX+name) != raw:raise ValueError(f'ZIP content mismatch: {name}')
        # Opening with xb avoids an overwrite even if another process creates output.
        with staged.open('rb') as source, output.open('xb') as target:
            try:
                import shutil
                shutil.copyfileobj(source,target)
            except BaseException:
                target.close();output.unlink(missing_ok=True);raise
    print(f'{len(result)} files | SHA-256 {digest(output.read_bytes())} | {output}')
    print(f'Build toolchain: Python {__import__("sys").version.split()[0]}, zlib {zlib.ZLIB_RUNTIME_VERSION}')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--runtime-dir',type=Path,default=ROOT/'runtime/python',help='Directory containing the pinned Python files (default: runtime/python)')
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();build(a.runtime_dir.resolve(),a.output)
if __name__=='__main__':main()
