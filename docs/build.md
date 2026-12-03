# Building the portable package

The repository is the source of truth. The Windows x64 portable ZIP contains the
application plus the pinned CPython embeddable runtime, not the build tools or
user data. Building requires Python 3.13 or 3.14 on the build machine, not on the user's PC.
No pip packages are needed.

## 1. Acquire the runtime

From the repository root, using PowerShell (or another shell):

```powershell
python -B build/acquire_runtime.py
```

This downloads the pinned official Windows x64 archive from python.org, verifies
its SHA-256 against `build/python-runtime.json`, checks the exact archive
inventory and every file hash, then creates `runtime/python/`. The original
license is preserved and the project's pinned `ORIGIN.txt` is added. It never
executes the archive or overwrites a runtime directory. For an offline build,
download the [official archive](https://www.python.org/downloads/release/python-31410/)
on a connected machine, then run:

```powershell
python -B build/acquire_runtime.py --archive "C:\Downloads\python-3.14.10-embed-amd64.zip"
```

If `runtime/python/` already exists, choose a new directory with `--destination`
and use `--runtime-dir` below. No automatic upgrade or fallback to a different
Python version is performed. The official CPython 3.14.10 archive was verified against its published SHA-256,
and every original member is preserved unchanged. The only added file is the
project provenance record `ORIGIN.txt`.

## 2. Build and verify

```powershell
python -B build/build_release.py --output "dist\AutoHotkey_Map_1.0.0-RC2_Portable.zip"
```

To use another verified runtime, add `--runtime-dir "C:\path\to\python"`.
Every runtime file is rechecked before packaging. The build uses a file-level
allowlist, refuses unknown application files, and excludes local data, Git,
private test tooling and build files. The six allowlisted user guides and ten explicitly allowlisted PNG screenshots are included for offline reading. `build/portable-README.md` supplies the portable root `README.md`; the repository README, separate screenshot gallery page, contributor and architecture documentation stay in the source checkout. It will not overwrite an existing ZIP.
The example targets the second public prerelease. Build from the matching release tag for reproducible source and payload hashes; use a separate output filename when preparing changes.

ZIP entries use DEFLATE level 9, fixed timestamps, sorted paths and fixed file
permissions. Byte-identical output is expected with identical inputs and the
same Python/zlib toolchain; different compressor versions may produce different
ZIP bytes while preserving the same payload hashes. The build prints the ZIP
SHA-256 and toolchain. `MANIFEST.json` records SHA-256 and size of every payload
file. For publication, record the hash of the actual distributed ZIP:

```powershell
$zip = Get-Item -LiteralPath 'dist\AutoHotkey_Map_1.0.0-RC2_Portable.zip'
$line = (Get-FileHash -LiteralPath $zip.FullName -Algorithm SHA256).Hash.ToLowerInvariant() + '  ' + $zip.Name
$line | Set-Content -LiteralPath 'dist\SHA256SUMS.txt' -Encoding ascii
```

## 3. Smoke test

Extract the ZIP to a fresh writable folder, then run from the source checkout:

```powershell
python -B build/smoke_test.py "C:\Test\AutoHotkey Map"
python -B build/test_packaging.py
```

The smoke test checks the clean portable with disposable v1/v2 projects, including
rendering, export/import and snapshots; it never executes AHK. The packaging
regression checks the archive verifier and failure paths without network access.
Real Windows interpreter, launch and hardware testing is separate. Never use a
personal installation for validation.
