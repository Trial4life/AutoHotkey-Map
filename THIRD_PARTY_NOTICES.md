# Third-party software and notices

## CPython

The Windows x64 portable package includes the official CPython 3.14.10 embeddable runtime, separately licensed by the Python Software Foundation and contributors. All 37 upstream files are preserved unmodified. The official archive SHA-256 and provenance are recorded in `runtime/python/ORIGIN.txt` and `build/python-runtime.json`. The upstream [release page](https://www.python.org/downloads/release/python-31410/) and [SPDX software bill of materials](https://www.python.org/ftp/python/3.14.10/python-3.14.10-embed-amd64.zip.spdx.json) identify the official binary and its dependencies. The original `runtime/python/LICENSE.txt` contains the PSF license and bundled third-party notices, including the Additional Conditions for this Windows binary build. Python and the Microsoft Distributable Code are not relicensed under the project GPL.

The Windows binary license contains conditions for further distribution of Microsoft Distributable Code, including preservation of notices, no misleading Microsoft endorsement, Windows-only distribution and no malicious, deceptive or unlawful programs. By using or further distributing the bundled Windows runtime, distributors and external end users agree to the conditions applicable to Microsoft Distributable Code in the original runtime license. They apply to the Microsoft Distributable Code, not to the independent application or scripts running on Python. See the complete original license; this summary does not replace it.

## AutoHotkey

AutoHotkey v1.1 and v2.0 interpreters are installed and configured independently by the user; no interpreter binary is distributed here. The project includes its own AHK source templates and helper runtimes under `app/`. Review upstream licensing terms if bundling any interpreter in the future.

## Hardware and assets

The maintainer confirms that the project-specific builder, helper runtimes, layout definitions, language profiles and UI assets were created from scratch with AI assistance, with no knowingly copied third-party code or assets. Hardware model names (including Logitech G502/G305 and other supported devices) identify compatibility or example templates only. All third-party names and marks belong to their respective owners; the project is independent and is not affiliated with or endorsed by any hardware vendor or AutoHotkey. This statement is based on maintainer provenance, not an independent legal certification of originality.
