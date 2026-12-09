# AutoHotkey Map

**See, organize and edit your AutoHotkey shortcuts on a visual keyboard and mouse map.**

Windows x64 · AutoHotkey v1.1 and v2.0 · Portable · [GPLv3](LICENSE)

AutoHotkey Map helps you find what your shortcuts do, edit supported bindings and manage separate projects. Your scripts remain ordinary AutoHotkey source files; no proprietary execution engine or hardware driver is required.

![Keyboard Map with shortcut highlights, layers and project statistics](docs/images/01-map-overview.png)

## Download and start

**[Download the portable ZIP from Releases](https://github.com/Trial4life/AutoHotkey-Map/releases)** and check its SHA-256 against the accompanying `SHA256SUMS.txt`. Do not download the automatic source archives for normal use.

1. Extract the full ZIP into a writable Windows folder.
2. Install [AutoHotkey](https://www.autohotkey.com/) v1.1 or v2.0 separately. Python is already included.
3. Run `AutoHotkey Map.bat`, check the interpreter in Settings, create a project and open the Map.

[First-shortcut tutorial](docs/getting-started.md#a-safe-first-shortcut) · [Screenshot gallery](docs/screenshots.md)

**Release status:** This source tree describes 1.0.0 RC4 (tag `v1.0.0-rc.4` when published), a prerelease, not the stable 1.0.0 release. Check Releases for available packages and use the documentation shipped with your download. Screenshots are historical captures; labels and controls may differ.

## Features

- Browse and edit supported hotkeys, hotstrings and character outputs by key, layer or application context.
- Customize keyboard and mouse layouts and use visual layers to organize logical inputs.
- Reassign compatible keyboard and mouse inputs across devices, globally or for the selected layout. Mouse wheel events and primary click are excluded from native remapping.
- Manage separate v1.1/v2.0 projects, import/export `.ahkproj` archives, run Main and recover project states using snapshots.
- Work locally in 11 UI languages without an account or hosted service.

## Limits and safety

The Map uses static analysis and bounded source writers; not every valid AHK construct can be displayed or edited. Layouts describe logical inputs, not physical-device detection or firmware. Test real shortcut and remap behavior on Windows. AHK scripts run with your permissions: review sources before Play. The Map is not a security sandbox or a full AHK IDE. Closing the tab does not stop Main; use **Exit** for managed shutdown. Back up `data/` before updates and follow the [clean upgrade procedure](docs/backup-and-recovery.md#update-or-move-the-portable).

## Documentation

| Guide | Purpose |
| --- | --- |
| [Getting started](docs/getting-started.md) · [User guide](docs/user-guide.md) | Installation and workflows |
| [AHK compatibility](docs/ahk-compatibility.md) | Supported syntax and editing limits |
| [Backup and recovery](docs/backup-and-recovery.md) · [Troubleshooting](docs/troubleshooting.md) | Updates, recovery and problems |
| [Tips and tricks](docs/tips-and-tricks.md) · [Screenshots](docs/screenshots.md) | Examples and integration |
| [Architecture](docs/architecture.md) · [Build](docs/build.md) · [Regression tests](tests/regression/README.md) | Development and validation |

[Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Issues](https://github.com/Trial4life/AutoHotkey-Map/issues) · [Actions](https://github.com/Trial4life/AutoHotkey-Map/actions)

Licensed under GPLv3; see [third-party notices](THIRD_PARTY_NOTICES.md) for bundled components. Independent of AutoHotkey and hardware vendors.
