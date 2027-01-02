# User guide


[Home](../README.md) · [Getting started](getting-started.md) · [Compatibility](ahk-compatibility.md) · [Backup and recovery](backup-and-recovery.md)

## How to use this guide

New to the Map? Follow [Getting started](getting-started.md) first. Then jump to the task you need:

- [Projects and settings](#1-home-and-project-settings) · [Read the Map](#2-read-the-map) · [Hardware](#3-devices-profiles-and-layouts)
- [Layers and reassignments](#4-visual-layers-and-native-reassignments) · [Hotkeys](#5-hotkeys-and-application-contexts) · [Outputs and hotstrings](#6-character-outputs-and-hotstrings)
- [Import AHK](#7-source-files-and-importing-existing-scripts) · [Run and stop scripts](#8-managed-execution) · [Snapshots](#9-snapshots-and-portability) · [Preferences](#10-global-preferences)

### Four core concepts

- **Hotkey:** runs an AutoHotkey action when a key or key combination is pressed.
- **Character output:** sends a character for a particular input.
- **Hotstring:** expands a typed abbreviation into text or runs an action.
- **Visual layer:** groups shortcuts and character outputs under a logical trigger, without changing AutoHotkey behavior by itself.

This guide includes screenshots in both the repository and the offline portable package.

## 1. Home and project settings

![Home with separate v1.1 and v2.0 projects](images/02-home.png)

- Select a project to see its details and statistics. Selecting, running and enabling Windows startup are separate actions.
- Use **Open map** to inspect and edit bindings; **Open project folder** opens the actual directory. Home displays its relative path under `data/projects/`.
- Import/export projects, load AHK files, create snapshots or delete projects from Home. Stop a running project and back it up before deletion.
- Importing an `.ahkproj` creates a separate project. Its internal name appears as the optional name field's placeholder; choose another name if it is already taken. Import does not run the script or enable Startup.

### Project settings

Open the gear in the project details to change the display name, tray tooltip or Windows startup. These options are also available when creating a project.

<details>
<summary>Show project settings</summary>

![Project settings with custom tray tooltip and Windows startup off](images/07-project-settings.png)

</details>

- **Tray icon tooltip:** Default (ordinary AHK behavior, usually `Main.ahk`), Project name (tracks renames) or Custom (one nonblank line, up to 127 UTF-16 units). Changes take effect on launch/restart. Default removes only the Map-generated tooltip; review any conflicting manual customization.
- **Start project with Windows:** only one project per installation; enabling another replaces the previous choice after a warning.
- **Apply** saves; **Cancel** discards. Renaming preserves the directory and project ID. Renaming a running managed project asks to save and restart; tooltip-only changes follow automatic restart, while Startup-only changes need no restart.

## 2. Read the Map

![Keyboard Map with highlighted bindings, filters and statistics](images/01-map-overview.png)

### Reading the filters and key details

- Switch between **Keyboard**, **Mouse** and **Hotstrings**. Choose the active device and search by combination, output or file.
- Use **All layers** and **All contexts** for an overview. Turn off All layers and choose a layer and Global or an application context for targeted editing.
- Click a key to inspect its details: direct bindings, combinations for the selected trigger, descriptions and source files. Unnamed generic actions are shown as **Hotkey**.
- The five statistics count hotkeys, character outputs, hotstrings, AHK files and duplicates. Alternative physical sources can display the same logical binding. Native profile characters are not custom outputs.
- Use **Refresh** after manual source edits. It rereads and redraws, but does not restart Main.

The Map is a static inventory, not a runtime debugger or exhaustive conflict detector. A visible binding may be read-only; a stale-state warning protects newer source content.

## 3. Devices, profiles and layouts

1. Choose a keyboard/mouse template that resembles your device.
2. Open the gear next to the active device to customize its layout.
3. Select a key to inspect its label, AHK input, geometry and supported properties. Save intentional changes only.

![Hardware configurator showing a key and its AHK input](images/05-hardware.png)

- Geometry, label, emitted AHK input and modifier role are distinct. Adding a key to the drawing does not make the hardware emit it or program firmware.
- Each layout control has its own ID. Keyboard physical IDs identify profile positions and character overrides; mouse controls do not need that keyboard-profile property. Multiple controls may declare the same logical AHK input. That does not create independent remaps or layers for each control.
- Choose an input profile matching the physical keyboard and OS configuration, independently of the UI language.
- Custom character keys may have native Base, Shift, AltGr and Shift+AltGr values. These profile values are separate from AHK overrides. Some keys can be marked non-configurable for AHK editing.
- Windows, Apple and Linux modifier legend styles are visual choices, not OS support claims.

### English keyboard profiles

ISO and ANSI describe physical geometry, not language. Select **English (en-US)** for the Windows US layout or **English (en-GB)** for the standard United Kingdom layout (not UK Extended). US on ISO legitimately repeats backslash/vertical bar; UK uses #/~ beside Enter and backslash/vertical bar beside left Shift. UK also provides AltGr characters. Native accented vowels are omitted from the visual keycaps to match common UK keyboard printing; their values remain available in the output editor, and explicit custom outputs remain visible. Select the corresponding Windows input layout separately; the Map does not change Windows settings. New US templates use Right Alt; new UK templates use AltGr. Existing layouts retain their saved modifier roles.

## 4. Visual layers and native reassignments

### Create and inspect layers

- Standard layers include Shift, AltGr, Shift+AltGr, Ctrl, Alt and Win. The four native character-output maps are Base, Shift, AltGr and Shift+AltGr.
- Select an eligible keyboard key or mouse button and choose **Create layer** to name its logical input. The New layer dialog has separate keyboard and mouse trigger pickers; the latter uses the active mouse layout. Open **Layers…** from either the Keyboard or Mouse tab to review the same layers, triggers, source keys and counts.
- Layer trigger eligibility is independent of the originating layout: F18 emitted by a mouse and F18 on a keyboard can represent the same layer, as can duplicate controls. Primary click, wheel events, standard modifiers and other reserved triggers remain protected. A visual layer is metadata, not a new execution engine. Removing it does not itself delete all native hotkeys; review separate destructive actions and confirmations.

![Layer manager showing F14 with alternative F9 and F14 sources](images/09-layer-manager.png)

**Example:** a layer named `Demo layer` uses the logical trigger F14. `F14 & x` is an ordinary native hotkey. F9 can be reassigned to F14 if the picker permits it, so both F9 and F14 become alternative sources.

- Output and explicit-hotkey counts are separate; zero categories are hidden. **Explicit hotkeys only** lists ungrouped custom prefixes.
- A layer without a physical source is shown with a dash. Restoring a source reconnects it without changing its identity.
- Clicking another source of the same trigger keeps the layer selected; clicking the same source again deselects it. Standard modifiers cycle generic → specific side → off; AltGr is independent.
- The editor does not create mixed custom/standard-modifier or multi-custom-trigger combinations. See [Compatibility](ahk-compatibility.md#custom-combinations).

### Reassign a key

1. Select the physical source and choose **Reassign key**.
2. Pick one allowed logical destination using the keyboard or mouse controls. The keyboard picker shows a full keyboard and the mouse destination picker uses a standard template. Eligible keyboard inputs and RButton, MButton, XButton1 and XButton2 can be used as sources or compatible destinations; LButton and wheel events are excluded from native remapping. The actual picker applies additional ownership and compatibility checks. Optionally limit the remap to the selected keyboard or mouse layout. Read the warning before saving.
3. Test the input and release behavior on Windows. Use any matching control to restore the original input.

Reassignment replaces the source's ordinary behavior, including other modifier combinations. Different sources may share a compatible keyboard-class destination, including a modifier combination, regardless of the originating tab. They are alternative inputs, not a simultaneous-hold mechanism: the first release may release the shared output. Native mouse-button destinations retain exclusive ownership in overlapping scopes. The picker protects actual remap sources, reserved or incompatible inputs, chains and cycles. Combination mode selects only supported modifiers, not arbitrary shortcuts. A visual layer alone does not block a remap; existing hotkeys or outputs on the source can.

A mouse that emits F13–F24 sends keyboard-class inputs, not distinct native mouse buttons. The managed remap editor accepts supported logical sources from either layout, including Help and Sleep. Multiple controls in one or both layouts can represent the same input: saving, editing or restoring a remap affects all matching controls in its active scope and the same native AHK rule. This does not distinguish physical devices or override another non-overlapping layout rule. Sleep is hardware-dependent and may not emit an interceptable press/release; check AutoHotkey KeyHistory and test on Windows. The source must have a supported AHK identity and normal release semantics. Unknown names, unqualified raw VK/SC codes, protected sources and occupied inputs are not accepted. The layer-creation editor applies the same visual-layer trigger rules across both devices; native hotkey editing and remap eligibility are separate. Disabled details actions explain their current restriction in a tooltip.

On remapped character keys, the native legends retain their usual positions. The remap badge occupies the bottom-right corner instead of the native AltGr legend; the full assignment remains available in the key details. This display does not change the stored input profile.

### Layout-specific remapping

Choose **Limit to the selected keyboard layout** or the corresponding mouse option to bind a remap to the active layout ID of its source device rather than the entire project. The device name and stable ID are shown under the checkbox. Explicitly select the appropriate layout first if the option is unavailable. Keyboard and mouse layouts may be active at the same time, so conflicts across devices are also checked. The same source can have different destinations in different layouts. For example:

| Source | Destination | Layout |
| --- | --- | --- |
| End | F14 | Lenovo ThinkPad L15 (`Lenovo-ThinkPad-L15`) |
| End | F15 | Another keyboard layout |

A global `End` remap would overlap these variants and is refused. The existing source eligibility and no-chain/no-cycle rules still apply. To edit or restore a scoped remap, select its original layout and open any matching key or mouse control. Editing from the other tab preserves the rule’s original scope kind. Remove the scoped remaps before deleting their layout. The Map shows the remaps applicable to the selected layout, not all other layouts at once. Existing global remaps retain their behavior. The scope belongs to native remaps only, not hotkeys, hotstrings, outputs or visual layers.

The runtime reads the relevant keyboard and mouse IDs from `Hardware/[Local]/active.ini` for the remap session. Restart Main after changing the selected layout; the Map-managed automatic restart preference can apply successful changes. If you launch Main independently, stop and restart it yourself. Do not change layouts or restart while holding remapped keys. Missing local selection leaves layout-specific rules inactive; explicitly select a layout in the Map. The selection refers to a Map layout, not the physical device that emitted a keystroke. Multiple attached keyboards or mice can be affected by the active rule. A mouse can activate a logical keyboard prefix (for example RButton remapped to F13 for `F13 & p`); test actual hold/release and shortcut behavior. No extra driver is used.

To maintain a shared project on multiple PCs, use your own synchronization tool for the project files. Exclude `Hardware/[Local]/active.ini` and generated `.map/` state from live synchronization. Keep the same layout IDs across PCs; select each machine's own layout locally. Avoid simultaneous edits and restart Main after incoming source changes. The Map does not synchronize files itself. Older releases cannot be assumed to edit newer managed remap records; retain a backup made with the version you are upgrading from.

## 5. Hotkeys and application contexts

1. Choose a key, layer and context, or leave the key unselected and click **Add hotkey** in Key details. With no key selected, the editor keeps the suggested context and starts with an empty trigger. Layer filters do not become part of the shortcut. You can write the body first. Click **Choose key…**, pick the final key or mouse button, then add any prefix and confirm. You can also open **Source** immediately and type the complete definition. If you have already written a body without a trigger, choosing **Source** opens the key picker first. Cancel to keep the draft. Copy and save require a trigger. If you prefer Source, it opens after you confirm the combination.
2. With a key or mouse button selected, **Add hotkey** appears beside the keycaps when the combination is free. Active prefixes appear before the final key. Clear the prefixes to access the compact reassignment, layer creation and character output (Aα) buttons for a single key. Hover over each button for its label or disabled reason. Use the pencil or delete control on an existing editable binding.
3. For a new hotkey, choose the context, category and existing or new file. For `+ New…`, the upper filters are disabled; explicitly select context and category in the lower section, then enter a new filename without `.ahk` (the suffix is fixed).
4. In **Body**, edit the action lines and click the combination beside **Code**. To change Ctrl+A to Ctrl+B, click A, select B on the keyboard and confirm. Click Ctrl to edit held keys. With a single key, open it and click the dashed **+** on its left. Removing the last prefix returns focus to the trigger. Custom prefixes follow layer key exclusions, including left click and wheel events. Standard modifiers remain available. Existing protected combinations can be edited in **Source**. Hover over or focus a prefix to reveal its ×. The **AHK** field is always visible. Click outside the chooser or press Escape to discard the choice. **Source** lets you edit the trigger inside the complete definition. A name entered separately becomes the displayed description. See [Editing a hotkey](ahk-compatibility.md#editing-a-hotkey) for supported forms and formatting limits.
5. Save, check validation and test the shortcut. See the [first-shortcut tutorial](getting-started.md#a-safe-first-shortcut).

**Using a preset**

Choose **Preset** and open the action list. Actions are grouped by category. The list shows up to nine rows and scrolls sooner in a smaller editor. Use the funnel to select one or more categories, then confirm. **Clear filters** immediately restores all categories and closes the filter dialog. Filters apply to this editor session only and never replace the current action. Type part of a name, category or command such as `Sleep` to filter the list. Use the arrow keys and Enter to choose, or Escape to keep the current action. You can show a message, wait 1–3,600,000 milliseconds, type literal text, send a sequence such as `^c{Tab}`, launch an application, or open a file, folder or HTTP(S) website. **Type text** types the characters literally. **Send keystrokes** passes the sequence to AutoHotkey's Send command. Open the keyboard or mouse picker to compose a sequence. Each click inserts a token at the caret or replaces the selection. Switch devices without closing the picker. For example, choose Ctrl, C and Tab, switch to Mouse and choose LButton to build `^c{Tab}{LButton}`. Both pickers use the configured modifier roles and active remap destinations. Hover over a Send key to check its token. A right Alt marked as AltGr inserts `^!` (Ctrl+Alt) in Send and `<^>!` as a hotkey prefix. The Send shorthand does not force the physical right Alt key. Edit the sequence directly if needed. **Confirm** transfers it to the preset. **Cancel**, Escape or a click outside the picker discards the changes.

The last category, **AutoHotkey Map**, contains three actions for both AutoHotkey versions.

- **Open AutoHotkey Map** uses the installation containing the managed project, independently of the tray entry. Leave the folder blank to keep it portable. For a separate script, browse to a specific installation folder containing `app` and `runtime`. The usual session restore settings apply. Moving a selected installation requires updating the explicit path.
- **Restart managed Main** waits for the trigger key and any custom prefix to be released. It requests a restart from the existing Map session with the running script’s PID and asks the launcher to report the result. A manually started script cannot restart a different Main. The hotkey must run inside Main. Save your changes first. Restarting resets in-memory script state.
- **Show hotkey list** opens a read-only reference for the project that called it. Use a global shortcut so you can open it in different applications. The hotkey needs a running Main inside this portable installation. The guide runs independently of the Map interface and never starts Main. Moving the project outside its installation breaks the link.

**Using the hotkey list**

Automatic starts on **Application** if a supported shortcut matches the foreground executable or window class at invocation, otherwise **Global**. You can force either tab and choose one of nine positions on the active monitor or place the window near the pointer. Open **Position**, then click a cell or use the arrow keys and Enter. Search by action or shortcut. Drag any blank area to move the window or its edges to resize it. The list opens at its minimum width. Choose 3 to 20 visible hotkeys (default 7). Wrapped key combinations get extra space, up to the monitor work area. Previously saved shortcuts use 7 until you recreate them with another value. All three checkboxes can be edited independently. The pushpin turns blue when **Always on top** is active, which overrides closing on focus loss. While pinned, following the active application updates its shortcuts and keeps the selected tab. Press **Esc** in the window to close it. Repeating the same preset toggles it. Different options replace the window for that project.

The guide lists configured hotkeys from linked files. It recognizes simple positive literal `ahk_exe` and `ahk_class` conditions (for example `CabinetWClass` in File Explorer), skips unsupported expressions and marks identical triggers also found in the application. This is a reference, not a runtime check. It excludes hotstrings and generated aliases. Click a shortcut or press Enter on the selected row to open its AHK source in the configured editor. Sublime Text, VS Code and Notepad++ also receive the line number. The guide never executes the shortcut. Each opening reads the project again. Press **F5** inside the guide to refresh after editing sources or changing layouts.

**Browse** shows programs for **Launch application**, all files for **Open file**, or directories for **Open folder**. Cancel keeps the current value. Use a full Windows drive path for local targets, without surrounding quotes or arguments. Launch application expects an `.exe`. Use trusted targets and review the code before saving.

While choosing an action, **Copy code** copies the preview once you have chosen a trigger. Return to **Code** to keep your draft, or choose **Use in editor** to replace the action body, including comments inside it. The editor asks before replacing non-empty content. Review the result and save as usual. Previewing and adopting a preset never run it or write the project. Reopening shows the saved code. Definitions that require **Source** also require manual editing.

![Version 1.0.0 editor showing a complete v2 definition and its destination](images/03-hotkey-editor.png)

- **Global** applies without an application filter. Application contexts use native AHK window conditions; choose an existing context or an open application. Test the match in the intended window.
- New contexts and files are provisional until save; the writer inserts context sections where safe. When adding, choose an eligible existing file in Hotkeys or Apps, or explicitly select the Category and Context in **+ New…** mode. The upper browse category remains unchanged until that choice is made. Existing destinations remain fixed when editing where necessary. Supported global fallbacks and more-specific conditions can coexist.
- The editor starts in **Body** when available. Selecting **Source** or **Body** sets the preferred view for both new and existing hotkeys across projects and restarts of this portable installation. Closing without saving still remembers the view. Automatic fallback to **Source** leaves the preference unchanged.
- Body starts at the left margin. For new multiline definitions the editor supplies four spaces of relative indentation in Source. Tab inserts four spaces. Enter copies the exact leading indentation of the current line, including existing tabs, without automatic syntax indentation. The writer validates and preserves unrelated source where supported.
- For unsupported or protected source, use a trusted external editor and Refresh. See [Compatibility](ahk-compatibility.md).

<a name="6-character-outputs-and-snippets"></a>

## 6. Character outputs and hotstrings

### Character outputs

- Select a compatible key and choose **Edit output** to inspect native profile values and AHK overrides.
- Use the four native output maps or supported visual-layer output fields. Save native overrides and visual-layer output changes in separate operations. The corner legends show variations; NumPad can retain numeric/operator legends.
- **Layer trigger** protects a layer's own trigger; **Explicit hotkey** protects an occupied combination. Resolve the existing binding before assigning an output to that combination.

<details>
<summary>Show character output editor</summary>

![Character output editor with native and custom-layer output fields](images/04-layers-outputs.png)

</details>

### Hotstrings

The UI uses AutoHotkey’s native term **Hotstrings**. New projects use `AHK/Features/Hotstrings.ahk` and `AHK/Features/CustomHotstrings/`. Projects created before RC2 retain `Snippets.ahk` and `CustomSnippets/` without automatic renaming; their existing native includes and backups remain valid. Do not mix the two Base filenames in one project.

1. Open **Hotstrings** and choose **Add hotstring**.
2. Select a Base section or create a dedicated file (fixed `.ahk` suffix; `Hotstrings.ahk` and the legacy `Snippets.ahk` are reserved for Base).
3. Enter the abbreviation and text or supported code action. **Require ending character** is unchecked by default for new hotstrings (immediate expansion, `:*:trigger::text`). Check it to require an ending character such as Space (`::trigger::text`, under the standard AHK defaults). When editing, the checkbox reflects the existing definition’s `*`/`*0` options and changing it preserves the other supported options. Save the hotstring.
4. Test in a harmless text editor. Edit or delete eligible recognized items in their original file.

![Base and dedicated hotstring files, including read-only manual Base entries](images/08-snippets.png)

- In new projects, dedicated files live in `AHK/Features/CustomHotstrings/` and are included in Main. **Load AHK → Hotstrings** uses the same location.
- In v2 Base, eligible simple files use ordinary section comments and native hotstrings. Existing supported options are preserved. Legacy marker files remain supported and may be compacted on a successful edit when safe. Ambiguous definitions remain protected. **(No section) is not the reason** for disabled buttons.
- Dedicated files have a separate bounded writer and must be directly included and structurally recognized. Ambiguous or dynamic definitions remain read-only.

Use a trusted external editor for unsupported definitions or create a managed hotstring with an unused trigger. For v2 Base, printable Unicode abbreviations such as `demogreet!` or `s#×÷ΠΛ→×{` are supported within the static editor grammar; type an ending character such as Space if required by the AHK hotstring options. Do not remove ownership markers or duplicate triggers. See [Compatibility](ahk-compatibility.md#hotstrings).

## 7. Source files and importing existing scripts

**New AHK filenames:** for hotkeys and dedicated hotstrings, use an ASCII letter or digit first, followed by ASCII letters, digits, hyphens or underscores (1–79 characters before the fixed `.ahk` suffix). For example, `My-shortcuts_2`. This is a Map naming rule, not a Windows or AutoHotkey restriction.

1. From Home choose **Load AHK…**, browse for files and select the destination for each.
2. Hotkeys, linked Apps and Lib can be linked into Main when supported. In v1.1, choose **Lib (include in Main)** for function bundles whose filename differs from their functions; the copy-only autoload option requires a matching function name. Both families accept function opening braces on the next line. Use a library written for the project’s AHK family; native validation remains required. Standalone Apps and Resources are copy-only; choose **Hotstrings** for supported dedicated hotstring files.
3. Inspect the file and `#Include` preview, acknowledge that you reviewed the code, then choose **Load and link**.
4. Inspect dependencies and Refresh after manual edits. Review code before Play.

![Load AHK with the Hotstrings destination and include preview](images/10-source-import.png)

The native entry point is `AHK/Main.ahk`. The Map follows supported static includes and preserves existing includes when safe; it does not promise to reorder a custom Main. Resources are not included as AHK code.

**Importing old projects:** an `.ahkproj` is a project archive. The advanced legacy-folder import copies files into `LegacySource`; it does not convert syntax or integrate the old Main. Keep original files and dependencies, use the correct family and integrate reviewed sources only.

Marker-free v1 Main files retaining all four original section headings and a recognized literal startup/include structure support explicit Lib uploads without rewriting existing lines. Ambiguous or custom startup structures still require manual review; no automatic unlink permission is granted.

## 8. Managed execution

| Action | Result |
| --- | --- |
| **Play** | Validates and starts Main with the configured interpreter. Starting another project asks for confirmation. |
| **Stop** | Stops the Map-owned Main. |
| **Restart** | Validates sources before stopping and relaunching the owned Main. |
| **Close browser tab** | Service and managed Main continue in the background. Launch the BAT again to reopen the interface. |
| **Exit** | Asks to confirm stopping a running managed Main, then stops the Main and service on success. |
| **Run `AHK/Main.ahk` manually** | Runs independently with the appropriate AHK interpreter, without Python or the Map. Stop it separately. |

- One Map-owned Main is managed per session. The Map does not adopt arbitrary external scripts; avoid running the same Main both ways.
- **Automatically restart Main after successful saves** is on by default. When off, changes can be pending until Restart. Refresh and restart explicitly after manual changes.
- If validation fails before Stop, the old Main remains running. If relaunch fails after Stop, recovery is not guaranteed. If stopping Main during Exit fails, the application stays open.
- A successful Exit shows a confirmation page with disabled header controls. See [Getting started](getting-started.md#exit-and-update-safely).

## 9. Snapshots and portability

1. Open **Snapshot…** from Home. Create a snapshot with an optional label before broad changes.
2. Select it to preview differences. Rename a normal snapshot if needed; an empty label restores its default name.
3. Restore only after reviewing the differences. The application creates a recovery snapshot (`_BAK`) before restoring; these automatic snapshots cannot be renamed.
4. If the target's managed Main is active, confirm stop/restore. **Restart Main after restore** is unchecked by default. Cancel leaves everything unchanged.

![Snapshot preview showing added and modified files](images/06-snapshots.png)

After a successful restore, Main stays stopped unless restart was selected; a launch failure is reported separately. Restoring an inactive project does not stop another managed project. Export a project to move/share it; back up all of `data/` while stopped for full recovery. See [Backup and recovery](backup-and-recovery.md).

## 10. Global preferences

Use Settings to configure:

- UI language (11 locales: English, Italian, German, Spanish, French, Brazilian Portuguese, Polish, Russian, Japanese, Korean and Simplified Chinese) and code font.
- Default text editor and the interpreter for each AHK family.
- Last-session restoration and automatic Main restart.
- Character-output highlighting (see below).

Reset returns preferences to defaults; review the affected settings first. Keep independent backups.

### Changing keyboards and F-key triggers

Describe the new device's actual input in its layout to reuse existing logical layers and hotkeys. If it lacks an input, try an allowed native remap from an unused source. Test on the new hardware; see [Compatibility](ahk-compatibility.md#native-reassignments-and-hardware).

### Unavailable project entries

A missing or invalid project has a remove-entry control. Confirm its name to forget only its registry entry and clear stale session/startup references. Other projects, existing files and preferences remain intact. This is not a data reset or repair; restore a malformed registry from backup.

## Character output highlighting

**Highlight keys with character outputs** is on by default. Turning it off:

- Keeps the characters and corner legends, but uses neutral text and removes the blue key fill and blue legend entry.
- Leaves explicit hotkey highlighting and layer selection unchanged.
- Keeps standard overrides visible independently of the selected modifier; named-layer glyphs appear for their selected layer.

This preference changes presentation only, not AHK source or output behavior.
