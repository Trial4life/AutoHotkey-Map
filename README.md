# AutoHotkey Map

**See, organize and edit your AutoHotkey shortcuts on a visual keyboard and mouse map.**

Windows x64 · AutoHotkey v1.1 and v2.0 · Portable · [GPLv3](LICENSE)

AutoHotkey Map is for people who want to see what their shortcuts do without searching through multiple script files. Browse bindings by key, modifier, layer or application, edit supported shortcuts and text expansions, and keep separate projects for different setups. Your scripts remain ordinary AutoHotkey source files.

![Keyboard Map with shortcut highlights, character outputs, layer filters and project statistics](docs/images/01-map-overview.png)

> Screenshots were captured before the RC2 terminology update and may show the former **Snippets** label. It now appears as **Hotstrings**. New projects also use the new source filenames; existing projects keep their original paths. The captures also predate RC3’s layout-specific remapping and the Layers button on the Mouse tab.

## Get started

**Release status:** 1.0.0-RC3 is the third public release candidate, not a stable release. Choose the **Portable ZIP** and its `SHA256SUMS.txt` from [Releases](https://github.com/Trial4life/AutoHotkey-Map/releases), not GitHub's automatic Source code archives.

1. Extract the complete Portable ZIP into a writable Windows folder.
2. Install [AutoHotkey](https://www.autohotkey.com/) v1.1 or v2.0 separately. System Python and pip are not required; the portable includes its own Python runtime.
3. Run `AutoHotkey Map.bat`. The local interface opens in your default desktop browser.
4. Check the interpreter in Settings, create a project for its AHK family, then select **Open map**.
5. Follow the [first-shortcut tutorial](docs/getting-started.md#a-safe-first-shortcut). Start with an unused shortcut in a disposable project.

[Installation and first project](docs/getting-started.md) · [User guide](docs/user-guide.md) · [All screenshots](docs/screenshots.md)

## What you can do

### Organize your projects

- Create and switch between separate v1.1 and v2.0 projects.
- Import reviewed AHK files and export projects as `.ahkproj` archives.
- Work locally, without an account or hosted service.

![Home with separate v1.1 and v2.0 demo projects](docs/images/02-home.png)

### Work with native hotkeys

- Inspect keyboard and mouse bindings and create supported shortcuts.
- Choose an application context and assign an optional descriptive name.
- Edit native AHK code in the Map or in your preferred text editor.

![Native v2 hotkey editor showing a custom combination and source destination](docs/images/03-hotkey-editor.png)

### Adapt the Map to your hardware

- Customize keyboard/mouse layouts, input profiles and key legends.
- Group shortcuts and character outputs with visual layers.
- Use supported native key reassignments to provide alternative sources for a logical input.
- Keep a shared project across computers: optionally limit each native remap to a selected keyboard layout, while keeping the same hotkeys and layers. Select the local layout and restart Main after a change. See [layout-specific remapping](docs/user-guide.md#layout-specific-remapping).

Visual layers do not remap keys by themselves; layout editing does not program firmware.

### Manage text and keep your work safe

- Create supported character overrides and hotstrings, including dedicated hotstring files and eligible simple manual Base definitions. V2 Base supports readable sectioned files and printable Unicode abbreviations within the static editor grammar.
- Manage Main with Play, Stop and Restart; compare or recover project states with snapshots.
- Choose from 11 UI languages and configure interpreter/editor paths, code font and session restoration.

Explore [layer management, character outputs, hardware configuration, hotstrings, source import, project settings and snapshots](docs/screenshots.md) in the gallery.

## What you need to know

- Windows x64, a modern desktop browser and a writable installation folder. AutoHotkey interpreters are **not included**. Each project uses one fixed interpreter family; there is no automatic v1-to-v2 conversion.
- Both families support ordinary hotkeys, supported standard modifier combinations and native two-key custom combinations such as `F14 & x`, `F2 & k` and `j & k`. The graphical editor does not create mixed custom/standard-modifier combinations or multi-custom-trigger combinations.
- The Map uses static source analysis and bounded, family-specific writers. Not every valid AHK construct can be displayed or edited safely. Hardware events, window contexts and actual runtime behavior must be tested on your system. See [AHK compatibility](docs/ahk-compatibility.md).
- AHK scripts run with your Windows permissions. Review sources and dependencies before Play; syntax validation and archive checks do not make code safe. The Map is not a sandbox or a full AHK IDE.
- Closing the tab keeps the service and managed Main running; **Exit** stops both after confirmation when needed. You can also run `AHK/Main.ahk` directly, without the Map. See [running and stopping scripts](docs/getting-started.md#exit-and-update-safely).
- Back up `data/` while the application and external writers are stopped; [update into a clean folder](docs/backup-and-recovery.md#update-or-move-the-portable).

## Documentation

| Guide | Start here if you want to… |
| --- | --- |
| [Getting started](docs/getting-started.md) | Install, verify your interpreter and create a first shortcut |
| [User guide](docs/user-guide.md) | Learn the interface and all main workflows |
| [Screenshot gallery](docs/screenshots.md) | See real examples of the interface |
| [AHK compatibility](docs/ahk-compatibility.md) | Understand supported syntax and editing boundaries |
| [Backup and recovery](docs/backup-and-recovery.md) | Export, restore or move an installation |
| [Tips and tricks](docs/tips-and-tricks.md) | Launch silently and integrate with an AHK shortcut |
| [Troubleshooting](docs/troubleshooting.md) | Resolve launch, interpreter, editing and input issues |
| [Architecture](docs/architecture.md) · [Building from source](docs/build.md) | Understand the code or build the portable |

## Contributing and license

See [GitHub Issues](https://github.com/Trial4life/AutoHotkey-Map/issues) for general feedback, [Contributing](CONTRIBUTING.md), [Security](SECURITY.md) and the [Changelog](CHANGELOG.md). AutoHotkey Map is licensed under the GNU General Public License v3; see [LICENSE](LICENSE). Bundled CPython and its components retain their own licenses ([third-party notices](THIRD_PARTY_NOTICES.md)). This independent project is not affiliated with AutoHotkey or hardware vendors.
