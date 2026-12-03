# Architecture overview

[Home](../README.md) · [Building from source](build.md)

AutoHotkey Map is a Windows-focused, local application. The BAT starts the embedded Python GUI interpreter with `app/bootstrap/launch.pyw`; the bootstrap starts/reuses a local service and opens the default browser. Python and native AHK processes are distinct. The browser is the presentation layer, not the owner of the managed Main.

| Area | Location | Responsibility |
| --- | --- | --- |
| Bootstrap and local service | `app/bootstrap/` | Startup, local HTTP shell, project store, preferences, snapshots and process management |
| Analysis and editing | `app/core/` | Source indexing, family-specific operations, transactions, hardware and rendering adapters |
| Map engine | `app/map_engine/` | Shared map builder and rendering engine |
| Native helper source | `app/runtime/`, `app/templates/` | AHK templates and helper code used in projects |
| Hardware defaults | `app/defaults/` | Layout and input profile definitions |
| UI and translation | `app/ui/`, `app/localization/` | Browser shell and 11 locale catalogs |
| Release engineering | `build/` | Runtime pins, explicit portable allowlist, deterministic ZIP and smoke tests |

A project contains a native Main, sources, hardware and resources. Visual layers are project metadata; native remaps and visual-layer custom outputs are ordinary managed AHK source. RC3 extends canonical native-remap ownership records with an optional keyboard layout ID. A cached native condition reads the project-local `Hardware/[Local]/active.ini`; only matching remaps are projected as active in the Map. Conflict checks distinguish overlapping scopes from mutually exclusive layout variants, and layout removal is guarded against orphaning scoped rules. No project schema bump or driver is required. The v1 Keymaps helper (34 lines in the supplied runtime) loads and registers the four native character-output maps and sends raw text; v2 uses static native outputs. The installed v1 engine is hash-protected; no automatic runtime replacement is performed on import. New projects use the canonical `AHK/Features/Hotstrings.ahk` Base. Dedicated hotstring files live under `AHK/Features/CustomHotstrings/` and use a separate bounded writer. Older projects retain their original Base and dedicated directory names. Path selection is project-local; conflicting Base files block writes. V2 Base uses a bounded sectioned writer for eligible simple files. Legacy managed regions remain supported and can be compacted on successful writes when proven safe. Other eligible manual global definitions use a bounded in-place edit/delete path with exact span and dependency checks; unrelated content is preserved. Historical parser and guard paths are retained where needed for shared rendering and detection, not as a second supported editing model. Analysis follows supported static source paths and generates the visual inventory. Editing operations use family-specific writers, staging and validation before committing intended source changes; the managed process manager then applies restart policy. Project archive and snapshot operations verify inventory, hashes and safe paths before staging and restoring. The active service coordinates its own operations; it cannot make arbitrary external writes atomic.

`data/` is local installation state and is deliberately excluded from source control and packaging. The Windows x64 CPython binary distribution is pinned and obtained separately; AHK interpreters are installed by the user. Keep source checkout, portable installation and test data separate. The smoke test uses disposable synthetic projects; it does not run a Main or prove physical hardware behavior.

See the actual code for detailed behavior and [AHK compatibility](ahk-compatibility.md) for scope. Preserve the builder and native runtime byte identity unless a deliberate reviewed change requires otherwise; maintain transactional/source ownership checks and local service boundaries.
