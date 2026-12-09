# Architecture overview

[Home](../README.md) · [Building from source](build.md) · [Regression tests](../tests/regression/README.md)

AutoHotkey Map is a local Windows application. The browser presents the interface; Python manages project analysis and writes; the separately installed AutoHotkey interpreter executes native Main. Projects can run independently of the Map.

```mermaid
flowchart TD
  A[AutoHotkey Map.bat] --> B[Bootstrap and loopback HTTP service]
  B --> C[Browser shell]
  C --> D[Sandboxed Map preview]
  D -->|Allowlisted messages| C
  C -->|Authenticated requests| B
  B --> E[Analysis and transaction adapters]
  E --> F[Parser and renderer]
  E --> G[Family-specific staged writers]
  G --> H[Native AHK project files]
  B --> I[Managed process lifecycle]
  I --> J[AHK interpreter and Main]
  H --> J
```

| Area | Location | Responsibility |
| --- | --- | --- |
| Bootstrap | `app/bootstrap/` | Instance/session management, HTTP, project store, snapshots, preferences and native processes |
| Shell | `app/ui/` | Browser navigation, active-frame bridge, management dialogs |
| Analysis and writes | `app/core/` | Source indexing, source ownership, transactions, family-specific writers and rendering adapters |
| Map engine | `app/map_engine/` | `project_parser.py`, `map_rendering.py`, standalone `build_hotkey_map.py`, frontend fragments and helper templates |
| Native source | `app/runtime/`, `app/templates/` | Project-owned AHK helpers and templates |
| Hardware and locale | `app/defaults/`, `app/localization/` | Layouts, input profiles and 11 locale catalogs |
| Release and checks | `build/`, `tests/regression/`, `.github/workflows/` | Pinned runtime, allowlist, deterministic archive, synthetic tests and CI |

## Analysis and rendering

The managed worker stages an explicit engine inventory and invokes the parser and renderer through adapters. The standalone CLI shares the parser but is not the managed service. The renderer assembles `map.html`, `map.css`, `map.js` and the keyboard/mouse configurator fragments in historical execution order, choosing managed or standalone variants before project DATA insertion. Remaining historical adapters apply bounded HTML transformations. This is source modularization, not full JavaScript module isolation. See [Map engine notes](../app/map_engine/README.md).

## Editing and ownership

The shell checks the active preview window and permitted actions before forwarding authenticated requests. Writers resolve project-local paths and recognized source spans, validate expected hashes, stage edits and validate them before committing intended changes. The process manager applies the restart preference. External writers are not made atomic by the service; refresh after manual changes. Native AHK syntax validation does not establish script safety.

Visual layers are logical-input metadata. Native remaps use `AHK/Features/MapNativeRemaps.ahk`, with an optional keyboard or mouse layout scope in the managed rule. The current selections are read from `Hardware/[Local]/active.ini`; both device selections can be active together. The writer checks overlapping scopes, ownership and incompatible remaps; scoped layout deletion is guarded. Layouts are not physical-device detection. V1 character output uses the project-owned Keymaps helper; v2 uses static native outputs. Existing project runtime files are not automatically replaced. New hotstring projects use `Hotstrings.ahk` and `CustomHotstrings/`; older projects retain their paths. Unrecognized or ambiguous sources remain read-only or are rejected.

## Trust and validation

The local service uses loopback, an instance token, request checks and restrictive preview CSP. Project and snapshot archives verify paths and inventory before staging. See [Security](../SECURITY.md) for limits. `data/` and user archives are excluded from the build. Pinned Windows CPython is distributed separately from the source checkout; AHK is installed by the user.

The active RC4 golden reference is the exact consolidation of the corrected RC3 reference and reviewed feature/UI deltas. Historical references remain in Git and release evidence; the active test does not regenerate them from the candidate. The regression runner exercises synthetic v1/v2 transactions, HTTP, browser and packaging contracts; hosted CI runs on Windows/Linux. Physical input, Main execution and native Windows acceptance are separate gates. The remaining large worker and shared script scope are known maintenance debt, not a reason to perform unbounded refactoring.
