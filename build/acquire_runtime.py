"""Acquire the exact pinned CPython embeddable ZIP; never execute downloaded code."""
from __future__ import annotations
import argparse, hashlib, io, json, shutil, tempfile, urllib.request, zipfile
from pathlib import Path
from build_release import ROOT, digest, checked_file


def verify_archive(raw, pins, origin):
    if len(raw) > pins['upstream_archive_size_limit'] or digest(raw) != pins['expected_upstream_sha256']:
        raise ValueError('Official Python archive SHA-256 or size mismatch')
    expected = pins['files']
    names = set(expected) - {'ORIGIN.txt'}
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        members = archive.infolist()
        if len(members) != len(names) or {i.filename for i in members} != names or any(i.is_dir() for i in members):
            raise ValueError('Unexpected official Python archive inventory')
        result = {i.filename: archive.read(i) for i in members}
    result['ORIGIN.txt'] = origin
    for name, content in result.items():
        if digest(content) != expected[name]:
            raise ValueError(f'Official runtime file SHA-256 mismatch: {name}')
    return result


def acquire(destination, archive=None, root=ROOT):
    pins = json.loads((root/'build/python-runtime.json').read_text('utf-8'))
    origin = checked_file(root, 'build/runtime-origin.txt')
    destination = destination.absolute()
    if destination.exists() or destination.is_symlink():
        raise ValueError('Runtime destination already exists; choose a fresh directory')
    limit = pins['upstream_archive_size_limit']
    if archive is None:
        with urllib.request.urlopen(pins['upstream_url'], timeout=60) as response:
            if not response.geturl().startswith('https://www.python.org/'):
                raise ValueError('Unexpected download redirect')
            raw = response.read(limit+1)
    else:
        with archive.open('rb') as stream:
            raw = stream.read(limit+1)
    result = verify_archive(raw, pins, origin)
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive destination creation; never delete or replace pre-existing directories.
    destination.mkdir()
    try:
        for name, content in sorted(result.items()):
            with (destination/name).open('xb') as stream:
                stream.write(content)
    except BaseException:
        shutil.rmtree(destination)
        raise
    print(f'Official Python archive SHA-256 verified: {digest(raw)}')
    print(f'All {len(result)} runtime file hashes verified: {destination}')
    return destination


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--destination',type=Path,default=ROOT/'runtime/python')
    parser.add_argument('--archive',type=Path,help='Already downloaded official ZIP; omit to download from python.org')
    a=parser.parse_args();acquire(a.destination,a.archive)

if __name__=='__main__':main()
