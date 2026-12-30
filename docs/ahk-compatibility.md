# AutoHotkey compatibility

[Home](../README.md) · [User guide](user-guide.md)

AutoHotkey Map supports separately installed AutoHotkey v1.1 and v2.0 interpreters on Windows x64. Each project selects one family permanently. The visual interface is shared, but source grammar and writer ownership differ. The tables describe the supported **graphical editor**, not all possible AHK programs.

## Hotkeys and character outputs

| Operation | v1.1 | v2.0 |
| --- | --- | --- |
| Ordinary key and supported standard modifiers (`^F8`) | Supported | Supported |
| Multiple standard modifiers (`^!k`) | Supported | Supported |
| Single custom trigger + second key (`F14 & x`, `F2 & k`, `j & k`) | Supported | Supported |
| Same custom trigger supplied by a native remap | Supported; test hardware | Supported; test hardware |
| Layout-specific native remap | Supported; select layout and restart Main | Supported; select layout and restart Main |
| Static application contexts (`#If` / `#HotIf`) | Supported subset | Supported subset |
| Recognized static one-line definitions | Supported subset | Supported subset |
| Custom trigger + standard modifier + second key | Not created by editor | Not created by editor |
| Two or more custom triggers + second key | Not created by editor | Not created by editor |
| Native Base, Shift, AltGr, Shift+AltGr overrides | Supported | Supported |
| Custom visual-layer outputs | Supported | Supported |
| Arbitrary dynamic definitions, non-static includes or ambiguous sources | Limited/read-only/not indexed | Limited/read-only/not indexed |

The v2 editor supports the following within its recognized grammar:

- Native two-key combinations using ordinary keys and function keys, not just F13–F24.
- Static one-line definitions and known Set-1 scan-code aliases (including equivalent collisions).
- UTF-8 BOM before `#Requires`, and supported combinations of AltGr with Win or directional Shift.
- Native hotkey editing independently of writability of an unrelated legacy managed-hotkey file.

Recognition still depends on supported context/action grammar, complete indexing, source identity and safe insertion points.

### Custom combinations

- **Native AHK:** `&` describes two-key custom combinations with implicit wildcard behavior. A prefix key's ordinary action can be suppressed; normal typing or tap/hold behavior is not guaranteed.
- **Map editor:** does not create separate three-key custom chords or mixed custom/standard-modifier combinations. Standard multi-modifier hotkeys remain supported.
- **Manual AHK:** conditional hotkeys (`#If` / `#HotIf`) and `GetKeyState` can express other semantics. This is an editor limitation, not a universal AHK limitation.

Consult the native [v1 hotkey reference](https://www.autohotkey.com/docs/v1/Hotkeys.htm) or [v2 hotkey reference](https://www.autohotkey.com/docs/v2/Hotkeys.htm) for actual syntax and prefix-key behavior.

<a name="snippets-and-hotstrings"></a>

## Hotstrings

| Operation | v1.1 | v2.0 |
| --- | --- | --- |
| Create/edit/delete recognized Base hotstrings | Supported native subset | Sectioned Base; legacy managed and eligible manual definitions |
| Manual simple hotstring in Base outside the v2 managed region | Subject to recognized v1 grammar | Edit/delete eligible direct global static definitions |
| Directly included dedicated hotstring files | Supported recognized structures | Supported recognized structures |
| Arbitrary options, dynamic definitions, complex manual actions | Limited by writer | Limited by writer |

- **Base paths:** new projects use `AHK/Features/Hotstrings.ahk` and `AHK/Features/CustomHotstrings/`; older projects retain their original `Snippets.ahk` and `CustomSnippets/` paths. If both Base files exist, writes are refused rather than guessing ownership.
- **Ending character:** the editor offers the same checkbox in v1.1 and v2.0, for Base and supported dedicated definitions (text and actions). New definitions default to immediate activation (`:*:`); selecting the checkbox requests the standard ending-character syntax (`::`). Editing reflects the existing local `*` or `*0` option and preserves other supported options. Custom script-wide `#Hotstring` settings can override the standard defaults; the checkbox is not a full editor of global hotstring settings.
- **V2 Base:** eligible simple Base files use ordinary section comments and consecutive native hotstrings. Legacy managed regions remain supported and may be compacted on successful writes only, not on opening or refreshing. Existing options and definition order are preserved during compaction. Editing requires recognized structures, consistent line endings, a direct include, a complete static index and uniquely identified global definitions. `#Hotstring` directives and ambiguous or mixed sources limit editing. `(No section)` is not an ownership marker. Do not remove legacy markers manually.
- **V2 Base text grammar:** abbreviations accept printable Unicode, punctuation and internal ordinary spaces, up to 40 UTF-16 code units. For safe static parsing, the editor excludes colons, backticks, control/nonprinting characters, leading/trailing whitespace and space followed by a semicolon. Some excluded forms are possible in native AHK using escaping. The replacement-text grammar remains limited to 1–120 permitted literal ASCII characters; action-body limits still apply. Existing supported options are preserved. Normal AHK ending-character rules still apply.
- **Dedicated files:** the project’s dedicated hotstring directory uses a separate bounded writer. The v2 Base limits do not define its grammar or the v1 grammar.
- **Unsupported definitions:** use a trusted external editor, then Refresh.

## Native reassignments and hardware

The managed editor supports keyboard and mouse native remaps through native `#If` (v1.1) / `#HotIf` (v2.0) conditions in the managed remap file. The optional scope uses the relevant selected keyboard or mouse layout ID stored in `Hardware/[Local]/active.ini`, not the originating physical HID device. The native session caches the selection (v1 at initialization, v2 at first condition evaluation); restart Main after a layout change. Keep keys released when restarting. Global and scoped rules with overlapping source identities or chains/cycles are not accepted by the managed remap writer. Existing unscoped files retain their original canonical grammar. Older releases cannot be assumed to edit newer scoped or mouse records; retain a compatible backup before upgrading or downgrading. Static checks do not replace testing actual key-down/key-up behavior on Windows.

The layout describes the inputs emitted by your hardware; it does not program firmware or Windows scan codes. A visual layer belongs to a logical AHK input, not a physical position. It can have multiple alternative sources or none. Native remaps use `AHK/Features/MapNativeRemaps.ahk`; supported F1–F24 destinations and compound modifiers use explicit down/up `SendEvent` declarations. Older shorthand can depend on Main's SendMode. Reassigning an input replaces its normal behavior, including combinations with other modifiers. The picker excludes incompatible or already-owned inputs; chains, cycles and simultaneous equivalent presses from multiple sources are not supported.

The unified editor accepts compatible logical sources from either keyboard or mouse layouts, including RButton, MButton, XButton1, XButton2, F1–F24, Help, Sleep and other recognized compatible keyboard inputs. LButton and WheelUp/Down/Left/Right remain excluded from managed remapping, as do the established modifier, lock and other protected sources. Both tabs apply the same destination policy: supported character, numpad and modifier selections and single native mouse buttons. Multiple alternative sources may emit the same keyboard-class destination (including a modifier combination). Native mouse-button destinations remain exclusive in overlapping scopes, with their existing down/up and repeat guards. Active remap sources are not destinations, and inactive sources are protected only when scopes overlap. Named navigation keys and numpad keys remain distinct; an ambiguous bare VK header can still conflict with either. Unknown names and unqualified raw VK/SC codes are not admitted automatically. Sleep may be consumed by hardware or the OS; the editor does not certify physical detectability. Global and scoped rules on different layout kinds can overlap; the writer checks them together.

Mouse firmware can emit keyboard-class inputs such as F13–F24. Multiple visual controls can represent the same AHK input, with unique control IDs; all matching controls display and edit the same effective native remap. This includes shared keyboard/mouse inputs. A scoped rule retains the layout kind and ID of its owner when edited through another representation. AutoHotkey does not identify the originating physical device through the Map’s logical input identity. Visual-layer creation follows the same logical trigger rules in both layouts, including repeated representations of one input; primary click, wheel events, reserved inputs and conflicting layer identities remain excluded. The transaction guard rejects conflicting source writes and layout changes that would leave a managed mouse-origin remap without a compatible source.

Software events are not transparent hardware emulation. Test key-down/up, modifier release, AltGr, Num Lock and actual shortcuts on the intended device and interpreter. Use hardware templates as starting points, not guarantees of driver support.

## Source ownership and native runtime

- **Language limitations:** native syntax, prefix-key behavior and event semantics are defined by AutoHotkey.
- **Editor limitations:** the Map indexes supported static includes and contexts, and writes recognized source spans. Dynamic or unrecognized constructs may be absent or read-only.
- **New filenames:** the graphical creation tools for hotkey and dedicated hotstring files accept 1–79 ASCII letters/digits, hyphens or underscores, starting with a letter or digit, before the fixed `.ahk` suffix. Other Windows-valid names, such as names containing `+`, are not supported by this creation workflow.
- **Intentional protections:** the editor refuses stale hashes, ambiguous ownership, incompatible remaps, incomplete indexes, collisions and unsafe writes. A visible definition need not be editable. Validation is staged before committing; it is not a security sandbox or a physical-runtime test.

The native entry point is `AHK/Main.ahk`. V1 uses its small project-owned Keymaps helper for the four native output maps; v2 uses static native output definitions. Visual layers are metadata (`visual_layers` in `project.json`), independent of native remaps and hotkeys. Visual-layer custom outputs use owned native source. Existing runtime files are not automatically replaced or migrated. Older projects using unsupported generated structures require manual review on a compatible version; never change ownership markers or runtime hashes to bypass protections.

### Editing a hotkey

In the managed Map, **Body** separates the native trigger from the editable code. Select the combination beside **AHK code**. Choose on the active keyboard or mouse, or type `^b` in the **AHK** field. Confirm to update the draft. Escape cancels the choice. Save updates the existing definition when editing. **Copy code** includes the trigger and wrapper. The action name and destination stay separate. **Source** makes the complete editor text authoritative. Change the trigger there directly. Switching views does not save, run code or change the selection. Close without saving to discard a draft.

Body uses the same editable definition as Source. It does not filter commands or require four spaces. It hides the declaration, common indentation and final v1 `return` or v2 closing brace. Assignments, nested statements and comments remain editable within the range approved by the source parser. Switching back restores the original wrapper. Keep inline actions on one line or expand them in Source. A trigger that the picker cannot represent stays visible and locked in Body. File and context stay fixed when editing. Use compatible modifiers or one custom prefix. For example, the keycaps [ + J represent `[ & j` in Source. Switching between prefix types requires explicit replacement. Repeated clicks cycle a standard modifier through generic, sided and off where supported. A final literal `+` is a key. In `+j`, the leading plus means Shift. Device tabs retain the draft. The picker uses project layouts and effective mappings. A key shown on a device can still be rejected by the writer or interpreter. Use Source for a draft that cannot be split and reassembled exactly. Existing read-only sources still require an external editor.

Source shows the editor's definition, which can differ from on-disk bytes. In particular, the v2 file editor presents inline actions and some nonstandard blocks as formatted blocks. Saving can reformat those definitions. Other v2 source routes can require an unchanged trigger. All edits retain their original writer limits, collision checks and staged validation.

[Getting started](getting-started.md#a-safe-first-shortcut) shows both families. Keep original sources and dependencies, use the correct interpreter and Refresh after manual edits. No automatic v1-to-v2 conversion is performed.

Win-modified static hotkeys use the native `#` prefix. Windows reserves some shortcuts that cannot be intercepted reliably; test the intended combination in its actual application context.
