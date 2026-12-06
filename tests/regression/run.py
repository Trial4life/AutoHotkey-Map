"""Run curated consolidation tests in a disposable copy of a source checkout."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]
PREFIX = 'AutoHotkey Map/'
FULL_GROUPS = (
    'legacy_transactions', 'legacy_hotkey', 'legacy_hotstring', 'legacy_keymap',
    'v2_writes', 'contracts', 'browser', 'packaging', 'build', 'portable_smoke',
    'pinned_runtime_packaging',
)


def incomplete_groups(results):
    """Return all required groups without an explicit PASS, including absent results."""
    return [name for name in FULL_GROUPS if results.get(name) != 'PASS']


def copy_tree(source, destination):
    # Reject links rather than following them into unrelated directories.
    for path in source.rglob('*'):
        if path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
            raise ValueError(f'Linked source is not allowed: {path}')
    shutil.copytree(source, destination, ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.pyo'))


def extract_runtime(archive, root):
    pins = json.loads((root / 'build/python-runtime.json').read_text('utf-8'))['files']
    dest = root / 'runtime/python'
    dest.mkdir(parents=True)
    with zipfile.ZipFile(archive) as z:
        for name, expected in pins.items():
            raw = z.read(PREFIX + 'runtime/python/' + name)
            if sha256(raw).hexdigest() != expected:
                raise ValueError(f'Runtime pin mismatch: {name}')
            path = dest / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)


def extract_built(archive, destination):
    with zipfile.ZipFile(archive) as z:
        names = z.namelist()
        if len(set(names)) != len(names):
            raise ValueError('Duplicate ZIP entry')
        for name in names:
            if not name.startswith(PREFIX):
                raise ValueError('Unexpected ZIP root')
            relative = name[len(PREFIX):]
            parts = PurePosixPath(relative)
            if not relative or parts.is_absolute() or '..' in parts.parts or '\\' in relative or ':' in relative:
                raise ValueError('Unsafe ZIP path')
            path = destination / parts
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(z.read(name))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=ROOT, help='Candidate source repository root (default: checkout containing this runner)')
    parser.add_argument('--portable', type=Path, help='Trusted portable ZIP supplying pinned Python runtime only, not candidate app sources; never executed')
    parser.add_argument('--browser', action='store_true', help='Require Chromium tests (Playwright installed)')
    parser.add_argument('--require-full', action='store_true',
                        help='Require both --browser and --portable and an explicit PASS for every full-suite group')
    parser.add_argument('--chromium', type=Path, help='Optional installed Chromium executable')
    parser.add_argument('--log-dir', type=Path, required=True, help='New directory for logs and results')
    args = parser.parse_args()
    if not __debug__:
        parser.error('Do not disable assertions')
    if args.require_full and (not args.browser or not args.portable):
        parser.error('--require-full requires --browser and --portable')
    if args.chromium and not args.browser:
        parser.error('--chromium requires --browser')
    if not (args.repo / 'app/map_engine/build_hotkey_map.py').is_file() or not (args.repo / 'build/build_release.py').is_file():
        parser.error('--repo must identify a source repository, not a Portable installation')
    log_dir = args.log_dir.resolve()
    log_dir.mkdir(parents=True, exist_ok=False)
    env = os.environ.copy()
    env.pop('PYTHONOPTIMIZE', None)
    env.pop('PYTHONPATH', None)
    env.update(PYTHONHASHSEED='0', PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1', TZ='UTC')
    if args.chromium:
        env['AHKMAP_CHROMIUM'] = str(args.chromium.resolve())
    results = {}
    with tempfile.TemporaryDirectory(prefix='ahkmap-suite-') as td:
        root = Path(td) / 'repository'
        root.mkdir()
        # Never copy installed data, private tools, .git, or interpreter binaries
        # outside the explicitly verified packaging runtime.
        for name in ('app', 'build', 'docs'):
            copy_tree(args.repo / name, root / name)
        for name in ('AutoHotkey Map.bat', 'AutoHotkey Map.pyw', 'README.md', 'CHANGELOG.md', 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'VERSION.ini'):
            source = args.repo / name
            if source.exists():
                if source.is_symlink():
                    raise ValueError(f'Linked root file: {source}')
                shutil.copyfile(source, root / name)
        copy_tree(Path(__file__).resolve().parent, root / 'tests/regression')
        results['candidate_builder_sha256'] = sha256((root / 'app/map_engine/build_hotkey_map.py').read_bytes()).hexdigest()
        print('Candidate builder SHA-256:', results['candidate_builder_sha256'], flush=True)

        def run(name, *argv, timeout=240):
            log = log_dir / (name + '.log')
            print('RUN', name, flush=True)
            with log.open('wb') as handle:
                try:
                    proc = subprocess.run([sys.executable, *map(str, argv)], cwd=root, env=env,
                                          stdout=handle, stderr=subprocess.STDOUT, timeout=timeout)
                    status = 'PASS' if proc.returncode == 0 else 'FAIL'
                except subprocess.TimeoutExpired:
                    status = 'TIMEOUT'
            results[name] = status
            print(status, name, flush=True)
            return status == 'PASS'

        for name in ('legacy_transactions', 'legacy_hotkey', 'legacy_hotstring', 'legacy_keymap', 'v2_writes'):
            run(name, f'tests/regression/{name}.py')
        run('contracts', 'tests/regression/contracts.py')
        if args.browser:
            run('browser', 'tests/regression/browser_contracts.py')
        else:
            results['browser'] = 'NOT_RUN'
        if args.portable:
            extract_runtime(args.portable.resolve(), root)
        if run('packaging', 'build/test_packaging.py') and args.portable:
            built = Path(td) / 'candidate.zip'
            if run('build', 'build/build_release.py', '--output', built):
                results['candidate_sha256'] = sha256(built.read_bytes()).hexdigest()
                portable = Path(td) / 'portable'
                extract_built(built, portable)
                run('portable_smoke', 'build/smoke_test.py', portable)
            else:
                results['portable_smoke'] = 'NOT_RUN'
        else:
            results['build'] = 'NOT_RUN'
            results['portable_smoke'] = 'NOT_RUN'
        results['pinned_runtime_packaging'] = 'PASS' if args.portable and results.get('packaging') == 'PASS' else 'NOT_RUN'
    (log_dir / 'results.json').write_text(json.dumps(results, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(results, indent=2))
    if args.require_full:
        missing = incomplete_groups(results)
        if missing:
            print('Full qualification failed: ' + ', '.join(missing), file=sys.stderr)
            return 1
    return int(any(status in ('FAIL', 'TIMEOUT') for status in results.values()))


if __name__ == '__main__':
    raise SystemExit(main())
