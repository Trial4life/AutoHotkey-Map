"""Compile Python sources without bytecode; reject invalid escape warnings."""
from pathlib import Path
import sys
import warnings

ROOT = Path(__file__).resolve().parents[1]


def check_source(path):
    with warnings.catch_warnings():
        # Invalid string escapes use DeprecationWarning on Python 3.10 and
        # SyntaxWarning on newer interpreters. Neither is acceptable here.
        warnings.simplefilter('error', DeprecationWarning)
        warnings.simplefilter('error', SyntaxWarning)
        compile(path.read_bytes(), str(path), 'exec', dont_inherit=True)


def main():
    paths = sorted(p for area in ('app', 'build', 'tests')
                   for p in (ROOT / area).rglob('*')
                   if p.is_file() and p.suffix in ('.py', '.pyw'))
    failures = 0
    for path in paths:
        try:
            check_source(path)
        except (SyntaxError, UnicodeError, OSError, Warning) as exc:
            print(f'FAIL: {path.relative_to(ROOT)}: {exc}', file=sys.stderr)
            failures += 1
    print(f'{"FAIL" if failures else "PASS"}: {len(paths) - failures}/{len(paths)} Python sources compiled')
    return int(bool(failures))


if __name__ == '__main__':
    raise SystemExit(main())
