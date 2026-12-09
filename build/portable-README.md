# AutoHotkey Map — portable edition

> Screenshots were captured before the RC2 terminology update and may show the former **Snippets** label. It now appears as **Hotstrings**. New projects also use the new source filenames; existing projects keep their original paths. The captures also predate layout-specific remapping, the Layers button on the Mouse tab and the unified keyboard/mouse remap editor in the RC4 candidate.

Visual hotkey and project management for AutoHotkey v1.1 and v2.0 on Windows x64.

**Build status:** This package is AutoHotkey Map 1.0.0 RC4, a prerelease candidate. The intended public tag is `v1.0.0-rc.4`; verify the actual published archive before distribution. The internal application version is 1.0.0; this alone does not establish stable release status. Check the release-specific checksum before extracting a download.

## Start

1. Extract the entire ZIP into a writable directory and run `AutoHotkey Map.bat`. The local UI opens in your default browser. CPython 3.14.11 x64 is included; no system Python or pip is required.
2. Install the appropriate [AutoHotkey](https://www.autohotkey.com/) v1.1 and/or v2.0 interpreter separately and verify its executable in Settings.
3. Create a project, select hardware, open the Map and follow [Getting started](docs/getting-started.md#a-safe-first-shortcut). A displayed definition is not necessarily writable.

- **Close tab:** the service and managed Main continue running.
- **Exit:** stops the managed Main and service on successful shutdown, after confirmation when needed.
- **Run Main manually:** `AHK/Main.ahk` can run with the appropriate AHK interpreter without the Map or Python. Stop independent instances separately.

## Shared projects across computers

Native keyboard and mouse reassignments can optionally be limited to the selected layout of their source device. Primary click and wheel events are excluded from native remapping. The unified picker supports compatible cross-device destinations; test actual input behavior on Windows. Keep hotkeys and layers shared, but configure different physical source keys on each computer. Select a layout explicitly and restart Main after changing it. Exclude `Hardware/[Local]/active.ini` and generated `.map/` state from live external project synchronization, and keep the layout IDs stable. See [Layout-specific remapping](docs/user-guide.md#layout-specific-remapping).

## Documentation (available offline in this package)

The User guide includes the same screenshots as the repository.

- [Getting started](docs/getting-started.md)
- [User guide](docs/user-guide.md)
- [AutoHotkey compatibility](docs/ahk-compatibility.md)
- [Backup and recovery](docs/backup-and-recovery.md)
- [Tips and tricks: silent launch and AutoHotkey hotkeys](docs/tips-and-tricks.md)
- [Troubleshooting](docs/troubleshooting.md)

## Data and updates

Your projects and preferences are created in `data/`. Stop the Main and Exit before copying or replacing the installation. Back up all of `data/`, retain the prior portable, and extract a new version into a clean directory before restoring the data. Do not overlay old Python DLLs. If the default browser holds the directory after Exit, close it before moving the folder.

An imported AHK script can execute arbitrary actions under your Windows account. Review sources and dependencies before Play. Archive integrity and syntax checks do not establish trust. Dynamic or ambiguous sources may be read-only or not indexed.

The [GitHub source repository](https://github.com/Trial4life/AutoHotkey-Map) contains the build system, source documentation and screenshot gallery. This portable contains neither build tools nor private development tests. Check [Releases](https://github.com/Trial4life/AutoHotkey-Map/releases) for updates and [Issues](https://github.com/Trial4life/AutoHotkey-Map/issues) for non-security feedback.

## License

GPLv3 for the application. See [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Bundled Python and its third-party components retain their original licenses, including `runtime/python/LICENSE.txt`. AutoHotkey interpreters are not included.
