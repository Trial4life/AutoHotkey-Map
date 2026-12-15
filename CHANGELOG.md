# Changelog

## 1.0.0

- Fix Win-modified hotkey editing without allowing arbitrary preprocessor directives.
- Preserve native key legends and action names; remove redundant Macro labels.
- Reduce compound-remap event delay locally, preserving existing saved remaps.
- Use four spaces for editor indentation and retain indentation on Enter.
- Add a separate Windows English (en-GB) input profile for existing keyboard geometries; retain the genuine US profile. Hide unprinted native AltGr vowel accents on UK keycaps without removing their logical values or user-defined outputs.
- Recognize marker-free v1 Main files with the original ordered section headings and bounded startup/include structure for explicit library uploads.
- Refresh the ten Windows demo screenshots and gallery captions.
- Accept bounded explicit function libraries with next-line braces and commented hotkey examples; keep autoload name rules and native validation.

## 1.0.0-RC4 — consolidation and release qualification

### Added and improved

- Unified managed remap sources across keyboard and mouse layouts, including shared logical input representations and Help/Sleep. Preserve the originating layout scope when editing aliases.
- Apply the same destination and scope policy to remaps from either tab. Allow alternative sources to share compatible keyboard-class outputs, including modifiers, and distinguish occupied sources from exclusive native mouse-button outputs. Avoid false navigation/numpad conflicts when adding a shared layout representation.
- Global or selected-device-layout scopes, graphical destination pickers and logical visual-layer triggers are available from either device tab. Primary click and wheel events are excluded from native remapping and layer triggers. Existing wheel hotkeys remain supported.
- Consistent remap details, scope descriptions, Escape dismissal, device-tab restoration and localized picker controls. Remap indicators stay in the main Map rather than hardware configurators.
- New-file Category controls preserve the initial filter and require explicit destination selection.
- Restored v2 context inventory compatibility with managed native-remap and custom-output includes.
- Unified visual-layer trigger eligibility across keyboard and mouse layouts; one logical trigger can have multiple visual representations, including mouse-only inputs.
- New projects in both interpreter families use the same standard directory structure without redundant README guides; existing project files are preserved.

### Maintenance and validation

- Separated embedded frontend and helper sources, parser, renderer and standalone builder; extracted keyboard and mouse editor fragments. Reduced selected late HTML rewrites without replacing the native AHK execution model.
- Added synthetic regression coverage, explicit reviewed output deltas, strict Python source compilation and Windows/Linux CI. Live browser contracts cover authenticated remap and context flows. Native Windows acceptance remains a separate gate.
- Consolidated the corrected RC3 golden reference and seven approved deltas into one active RC4 reference; historical references remain in Git and release evidence. Strengthened byte-exact portable snapshot recovery and archive round-trip coverage. Updated public and test documentation. Updated the pinned Windows x64 CPython embeddable runtime to 3.14.11, preserving the original upstream files and license.

Back up projects before upgrading. Earlier versions cannot be assumed to edit new mouse remap records. The project schema and internal application version are unchanged; RC4 is a prerelease, not the stable 1.0.0 release.

## 1.0.0-RC3 — layout-specific remapping

- Native key reassignments can be global (unchanged default) or limited to the selected keyboard layout in both AHK families. Different layouts can use the same source with different destinations; overlapping remaps, chains and cycles remain blocked by the managed editor.
- The active selection is local project state. Restart Main after changing the selected layout to apply the remaps. This is not physical-device detection or automatic synchronization.
- The Map projects the selected layout’s active remaps; their scope is visible in the editor and details. Existing global remaps remain compatible. Remove a layout’s scoped remaps before deleting the layout.
- The Layers button is accessible from both Keyboard and Mouse tabs.

## 1.0.0-RC2 — hotstrings terminology and activation

- Renamed the former Snippets feature to **Hotstrings** across the interface and documentation, including the Load AHK destination and all 11 UI languages.
- New projects use `Hotstrings.ahk` and `CustomHotstrings/`; older projects retain their original paths. Writers resolve the Base per project. No automatic migration; runtime and project schema are unchanged.
- Added the **Require ending character** checkbox to the v1.1/v2.0 hotstring editor. New hotstrings default to immediate activation; edits retain existing options unless explicitly changed.
- Unified the localized **(No section)** group label for v1.1 and v2.0 without rewriting existing headings.
- Screenshots remain real captures from the preceding version and may show the former label.

## 1.0.0-RC1 — first public prerelease

Initial release candidate for AutoHotkey Map 1.0.0.

- Visual keyboard and mouse Map with hardware layouts, input profiles, layers, application contexts and shortcut statistics.
- Independent AutoHotkey v1.1 and v2.0 projects, supported source editing, character outputs and hotstrings, including eligible manual v2 Base edits, readable sectioned files and printable Unicode abbreviations.
- Managed Play, Stop and Restart, per-project tray tooltip, exclusive Windows startup and optional automatic restart after saves.
- Project import/export, verified snapshots, difference previews, recovery backups and optional restart after restore. Project and snapshot archives accept ZIP Stored and DEFLATE compression only.
- Portable Windows x64 distribution with pinned embedded Python, 11 UI languages and local preferences.

Known scope: static source analysis, bounded family-specific writers, two-key custom combinations, separately installed AHK interpreters and hardware-dependent native remaps. See [AHK compatibility](docs/ahk-compatibility.md).
