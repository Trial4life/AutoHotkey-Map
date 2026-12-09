# Contributing

Thanks for your interest in AutoHotkey Map. The project is intended to keep native AHK projects understandable and portable while providing a consistent visual editor.

## Issues

Use [GitHub Issues](https://github.com/Trial4life/AutoHotkey-Map/issues) for non-security reports. Provide a minimal, reproducible example with the version of AutoHotkey Map and release tag or ZIP checksum (or source commit for a development build), Windows architecture, interpreter family/version, steps, expected result and actual result. Remove personal names, script paths, private code and hotstrings, secrets and session URLs from attachments. For security-sensitive issues, use [SECURITY.md](SECURITY.md).

## Development

Clone the source into a separate checkout; do not develop inside your daily-use portable. Use the pinned runtime and the documented [build and smoke checks](docs/build.md). Work with disposable v1.1 and v2.0 projects. Do not commit `data/`, Python binaries, personal exports, private test tooling or generated ZIPs. Preserve the byte-level source and runtime contracts; do not normalize AHK source encoding or line endings indiscriminately.

Keep changes focused. Explain why, document user-visible behavior, and identify tests performed and remaining platform limits. Run the public packaging tests and smoke test; test the relevant real Windows interpreter and manual behavior when changing AHK or process logic. Never claim a simulated process check is a real Windows runtime test. For changes affecting shared UI, consider both interpreter families, long translated labels, keyboard navigation and cancellation/error cases.

Use concise English Conventional Commit subjects: `fix(writer): preserve hotkey indentation`, `docs: clarify portable updates`, `build(runtime): update pinned Python`. Keep unrelated changes in separate commits. Contributions are subject to the project license; only submit code/assets you have the right to contribute and identify third-party material and its license.

Run the [regression suite](tests/regression/README.md) with `--require-full` for full qualification. The repository provides a Windows/Linux GitHub Actions workflow; check both jobs and their regression logs before integration. CI does not replace the maintainer's native AHK and manual Windows validation process, and no support SLA is promised.

Run `python -B build/check_python_sources.py` before committing Python changes. CI rejects syntax errors and compile-time SyntaxWarning/DeprecationWarning in Python source files, including `.pyw`. Generated templates are checked by regression tests, not compiled as raw Python files.
