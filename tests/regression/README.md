# Regression suite — RC3 consolidation baseline

This suite protects existing behavior while the Map engine is reorganized. It
uses synthetic projects and disposable copies of the source tree. It does not
run AutoHotkey, start Main, register a Windows protocol or use personal projects.
Native Windows qualification is a separate release gate.

## Run

Verified reference environment: Linux, CPython 3.13.5, `PYTHONHASHSEED=0`, UTC;
optional browser: Playwright 1.57.0 with Chromium 144.0.7559.96. The runner sets
hash seed, UTF-8 and UTC for subprocesses. The corrected golden reference is derived from unmodified RC3 on Windows,
CPython 3.10.11, and independently matched on Linux, CPython 3.13.5, after
fixing legacy AHK discovery. Native Windows qualification remains a separate release gate; other Python
versions are not assumed to be qualified.
Run from a source checkout, not a Portable installation. Use a fresh log path.

```sh
python tests/regression/run.py --log-dir /tmp/map-regression-1
```

Full reference run, including a candidate build and smoke test (the supplied
trusted portable supplies only the pinned runtime files; it is not executed):

```sh
python -m pip install playwright==1.57.0
python -m playwright install chromium
python tests/regression/run.py \
  --portable /path/to/AutoHotkey_Map_1.0.0-RC3_Portable.zip \
  --browser --require-full --log-dir /tmp/map-regression-full-1
```

For an already installed Chromium, use `--chromium /path/to/chromium` with
`--browser`. Without `--browser`, browser tests are NOT_RUN; without `--portable`,
the pinned-runtime build and portable smoke are NOT_RUN. The synthetic packaging
check still runs, but the runtime-dependent packaging test is skipped. Read
`results.json` and the individual logs; an exit code of zero is not a full release
qualification when groups were omitted. Use `--require-full` for CI and full
qualification: it rejects missing `--browser` / `--portable` arguments before
creating logs and requires every full-suite group (including pinned runtime
packaging) to report PASS. The default partial-run behavior is unchanged.
Native AHK execution and manual Windows testing are never implied.
`--repo /path/to/candidate` optionally tests a different trusted source checkout
with this copy of the test suite. If omitted, the checkout containing `run.py`
is tested. Changing only `--portable` does not change the app under test. The
runner records `candidate_builder_sha256` so the tested builder can be identified.
No network downloads are made by the runner.
Do not use the runner against untrusted code: it executes the candidate Python.

Terminal status lines and the final verdict use green (PASS), red (FAIL or
TIMEOUT) and yellow (NOT_RUN) where supported. Redirected output, individual
logs and `results.json` stay plain. Use `--no-color` or `NO_COLOR` to disable
colors. This does not change exit codes or full-suite qualification rules.

## Continuous integration

The `Regression` GitHub Actions workflow runs the strict suite on Windows and
Ubuntu for pushes to `main` and `refactor/rc3-consolidation`, pull requests to
those branches, and manual dispatch. The workflow installs the pinned Playwright
version and its Chromium, acquires the exact Windows runtime using the existing
verified acquisition script, builds a disposable input portable and executes the
runner with `--require-full`. The downloaded runtime is never executed.

Python compilation is a lightweight syntax check, not a comprehensive linter.
The workflow uploads only the synthetic test logs and `results.json` (including
on test failure); it does not publish releases or upload user projects. A failed
runtime download, browser installation or missing required result is not a PASS.
Compare payload manifests rather than assuming byte-identical ZIPs across
unqualified Python/zlib versions. Native AHK and functional acceptance remain
separate Windows gates. Both hosted jobs must pass for the candidate commit.

## Contracts

| Test | Contract |
| --- | --- |
| `contracts.py` | Explicit v1 output grammar (managed and standalone isolation); shared v1 hotstring and Keymaps source transformations; six v1/v2 blank/configured/legacy fixtures; normalized HTML, parsed DATA and summary hashes; generated helper/launcher/registration-script content; no-write analysis; scoped remap write/rejection; path ambiguity; HTTP auth and CSP; real loopback native remap write and stale rejection; malformed layout; localization key parity |
| `v2_writes.py` | Contextual native hotkey CRUD, authorization by existing linked context, v2 hotstring CRUD, stale hashes, mocked validation rejection |
| `browser_contracts.py` | Actual rendered HTML on Chromium, keyboard/mouse Layer manager, remap scope and tooltip behavior for both families and 11 locales; native save/remove capture dispatch and modal reset on a synthetic legacy selection (dispatch stubbed, separate from the live transport); context dialog scroll lock, repeated open/close, close/cancel/Escape and restoration of previous overflow in both families (process-list request stubbed); live local shell/iframe native remap write, reload and refused messages in both families |
| `legacy_hotkey.py` | Real v1 writer and staging, source preservation, traversal and family rejection |
| `legacy_hotstring.py` | v1 Base writer, shared hotstring source transformations, stale/duplicate edits, rollback and isolation |
| `legacy_keymap.py` | v1 output writer, shared output edit contract, BOM/CRLF and unchanged Chr/comment assignments, named layers |
| `legacy_transactions.py` | Hash guards, missing validator, rejected commit, crash recovery, path isolation |
| `build/test_packaging.py`, `build/smoke_test.py` | Packaging tests and clean candidate portable smoke, including byte-exact snapshot restore, automatic recovery backup, stale/confirmation rejection and export/import isolation |

Interpreter checks in writer tests are simulated explicitly. They do not prove
AHK syntax validity or runtime behavior. Generated-document browser contracts
exercise rendered HTML, including remap, layer, hardware and editor behavior.
Live contracts open the real local shell and sandboxed preview, exercise keyboard
and mouse remap writes and the v2 context picker, and observe actual HTTP
requests. They require Chromium navigation to loopback; a browser policy
blocking localhost is a failed prerequisite, not a passing or skipped test. HTTP
auth and write checks also run independently using real local Python HTTP
requests. Native Windows AHK execution and untested writer bridges remain
separate gates. Localization parity checks keys, not
translation quality. These are targeted regressions, not a full security audit.

## Golden hashes

`expected_rc3.json` refers to the final RC3 source ZIP (SHA-256
`46690f71f5169e8612450e9d6e1db114f264b1c3f5d314c0d6c3d8ba8c3e299a`).
The initial Linux-only reference omitted the staged `AutoHotkey_Main.AHK`:
`Path.rglob("*.ahk")` is case-sensitive on Linux but not on Windows. The
Windows RC3 diagnostic captured the correct Main entries and file ordering.
The corrected builder explicitly matches the extension and sorts paths
case-insensitively, with a deterministic spelling tie-breaker. The new
reference is derived from the original Windows evidence, not from S03 or
from an altered candidate. The same 27 normalized fingerprints were then
independently reproduced on Linux. AHK/Windows runtime execution is not implied.

The normal run never rewrites the reference. The strict HTML hash replaces
only the timestamp and CRLF, and sorts the outer keys of two set-derived
lookup maps inside DATA: `keymap_editor.outputs` and `ahkmap_context_labels`.
Their consumers use key lookups, not outer insertion order. The DATA hash
uses the same two maps and timestamp normalization. All other object order,
all array order, every value, and the HTML/CSS/JS envelope remain sensitive.
The summary hash uses sorted JSON object keys. Generated Python files use
universal newlines. Tests verify that a literal `</script>` cannot terminate
the embedded DATA script element, the staged Main is included, the two Main
hotkeys in configured v1 fixtures are present, and normalization detects
changes to values, other object order, arrays and HTML. Individual golden
failures identify scenario and field instead of truncating a large dict diff.
These are scoped equivalence checks, not a proof of all behavior. If a candidate
changes a hash, inspect the actual diff; never blindly update the baseline.

`contracts.py --capture` prints a new snapshot to stdout, only for deliberate
maintainer review. Run it from a disposable checkout with fixed seed and compare
with the existing file. Never use capture to turn a failing refactor green.

## Provenance

Four targeted scenarios were adapted from the project's earlier private test
kit, not copied from third-party repositories. `legacy_hotkey.py` comes from
`test_v1_hotkey_operations.py`; `legacy_hotstring.py` from
`test_v1_snippet_operations.py`; `legacy_keymap.py` from
`test_v1_keymap_lossless_editor.py`; `legacy_transactions.py` from
`test_project_transactions.py`. Only synthetic fixtures and project-owned test
logic are included. Current Base paths were corrected to `Hotstrings.ahk`;
the named-layer fixture inserts its binding at `Keymaps_LayerBindings := []`
(the obsolete BlockPolicies anchor no longer exists in the starter).
These tests follow the project's GPL-3.0 license. No private kit, evidence,
personal project content or binaries belong in the repository additions.

S04-C2 adds a parser-only isolation contract: no renderer or helper assets are
needed by the v1 ownership writer, and independent parser instances do not share
mutable grammar or adapter state. The original golden reference is unchanged.

S04-D1: `test_explicit_frontend_variants` covers source-level managed and
standalone alternatives, settings and base-key guard selection, and malformed
variant rejection. The corrected RC3 golden preview fingerprints remain unchanged.

S04-D3 adds `test_http_native_remap_write` and `test_live_native_remap_bridge`.
The shared fixture uses two synthetic projects, temporary preferences and the
real LocalServer. It simulates interpreter validation and OS process discovery,
forbids native launch and closes request handlers before restoring test state.
The HTTP test checks four authorization failures on a valid write payload, then
a successful write and stale replay with no subsequent changes. The browser test
uses the actual editor save button, observes the write and reload, checks opaque
origin and blocked direct access, rejects wrong-source/app/request-ID and inert
frame messages, and verifies a stale failure reply and parent-selected project
identity. The inert guard is tested directly, not the entire quiet-reload race.
No requests are intercepted or fulfilled by the browser test. The tests do not
cover every writer, process restart, or the full security boundary.

S04-E adds a source assembly contract for the mouse configurator fragment (fixed staging, script order, missing/duplicate/nested slots) and a Chromium draft lifecycle test in both AHK families (add, undo/redo, cancel/discard, reopen, unchanged project). It bypasses the hardware-freshness transport and does not submit layout writes; the existing live native-remap bridge contract remains in place.

S04-E test-harness correction: the live bridge waits for the actual preview
iframe DOM load event from the stable parent before reacquiring the frame
and inspecting its DATA. Asynchronous message
observations use bounded Python-side polling with direct function evaluation
in the stable document instead of Playwright `wait_for_function` string eval.
Evaluation failures are not swallowed; the reload is still required to contain
the saved remap. Sandbox and CSP are checked on both preview responses,
including the absence of `unsafe-eval`. The save must yield a navigation
response, a new iframe load and a replaced Document (a test-only marker on
the old Document must disappear). The saved F14 remap must be absent before
saving and present afterward. A native remap uses `location.reload()`, so
neither a different iframe `src` nor a different URL is required. No
application policy is relaxed.

S04-E2 adds the keyboard configurator source assembly and draft lifecycle contracts. The keyboard editor rendering, draft mutations and input profile editor are assembled at an explicit slot; shared helpers and the existing keyboard lifecycle remain in the main source. The draft test covers add, undo/redo, cancel/discard and reopening in both AHK families without submitting layout writes. Existing live bridge coverage is unchanged.

S05-B adds a strict Python source compilation check (including `.pyw`, no bytecode) and a synthetic private F24 projection contract. The latter preserves recognition and native-remap collision protection without declaring the old private editing workflow supported. Normal F-key remapping remains covered by the existing contracts.

## S05-M1 native mouse remap foundation

The internal writer and canonical source records now distinguish mouse layout
scope from keyboard layout scope. Synthetic contracts cover RButton, MButton,
XButton1 and XButton2 grammar with F13–F24 destinations, independent selection,
shared-destination and chain rejection, global/scoped ownership, stale hashes,
manual source reservations (including VK aliases), scoped mouse deletion,
legacy keyboard source preservation, first-file creation and rejected staged
validation. Existing private F24 projections still reserve destinations.
The contract timeout is 420 seconds to accommodate the additional real staged
transactions. Native AHK validation is simulated here. This is a preparatory
backend increment: the mouse writer is not exposed through shell HTTP or the
Map UI. LButton and wheel events are rejected. Destination expansion, reverse
conflict guards, UI, localizations, real live bridge tests and physical
Windows acceptance remain feature-completion gates. Do not run these synthetic
projects or copy their sources into a personal project.

### S05-M2 mouse feature delta

The original RC3 reference is unchanged. `expected_s05m2_delta.json` explicitly
records the proposed feature-specific before/after hashes for the DATA payload,
HTML envelope and strict HTML in each of the six preview fixtures. New mouse
eligibility, device-scoped editor controls, badge rendering and localized
strings intentionally change these fields. The six summary hashes and all three
generated script hashes must still match RC3. Review the delta separately at
qualification; never regenerate it in the test runner.

The authenticated native remap endpoint accepts a mouse-specific request with
`control_id`, `mouse_id`, `mouse_layout_hash`, the existing source/Main hashes,
`layout_only` and `target`. RButton, MButton, XButton1 and XButton2 are eligible
only when the selected layout and source ownership permit them. Primary click
and wheel events are excluded as new remap sources and destinations. Wheel
events remain ordinary hotkeys. The shared editor offers profile-derived
keyboard targets (including literals and keypad modes), named mouse buttons,
and supported modifier compounds. Keyboard destination policy is shared across
source devices: Space, Enter, Tab and lock keys remain valid when compatible.
Pause is not a supported destination. Primary click and wheel events remain
excluded from new native remaps; existing records remain readable and removable.
Keyboard-to-mouse remaps use explicit native down/up events with a repeat guard.
A logical destination may be used as a hotkey prefix; actual source ownership,
legacy projections, overlapping scopes and shared-destination guards remain.
The visual layer editor accepts eligible mouse controls, following their active
logical remap when present. Destination picking uses the shipped standard mouse
layout; layer-source picking uses the actual active mouse layout through a
separate graphical button. Both use the keyboard picker status palette, the
existing mouse icon and SVG geometry. Mouse destination selection is single-button
only; the existing compound modifier contract does not include mouse chords.
Mouse layers use the keyboard Map layer palette and legend. Successful remap
writes preserve the tab.

New HTTP and generated-document browser contracts exercise both AHK families,
including primary click protection, all wheel directions, stale writes, reverse
source conflicts, global/scoped records, localized guards and persisted badges.
The live bridge checks mouse save, same-URL reload, tab preservation and removal.
For successful writes followed by removal, compare all project files except the
intentional activity timestamp update; validate the activity metadata separately.
Rejected requests still require exact whole-project equality. The expanded
contracts cover keyboard-to-mouse writes, real hotkey writers with logical
prefixes, mouse visual-layer creation, restored keyboard destinations (including
MButton to Space), picker colors, route preview and layer legend. Native AHK
validation is simulated;
qualify actual press, hold, click, drag, modifier state, prefix hotkeys and
release on a disposable Windows project before use in personal projects.

The native remap browser contract also checks Escape on the shared editor and
both nested destination pickers, preserving the previous draft on picker
cancellation and refusing to dismiss an in-flight write. The visual-layer
contract checks both localized empty-selection prompts, mutually exclusive
keyboard/mouse labels, cancellation and detail-origin preselection.

### S05-UI presentation contracts

`test_ui_new_file_category` exercises both AHK families with real linked
Hotkeys and Apps files, the disabled upper Category and Context in new-file
mode, preservation of the upper browse category on entry (including from Apps),
initially unselected lower Category and Context prompts, explicit lower Category
selection, busy/unbusy and localization transitions, save eligibility and return
to existing files (final behavior qualified in S05-UI Fix2).
`test_ui_scoped_details_and_hardware_drafts` uses actual parsed global and
layout-scoped keyboard and mouse remaps; checks the compact scope descriptions
and checkbox wording in all 11 languages, action/description separation at
1360 and 480 px, bottom alignment of scoped/global actions, identical disabled
destination styles and warning color for a real other-layout mouse conflict,
long layout names in the modal, and configurator drafts
without remap-derived badges. The project is byte-identical after the read-only
UI tests. Native execution and actual Windows UI acceptance remain separate.

The original `expected_rc3.json` and approved `expected_s05m2_delta.json`
remain immutable. `expected_s05ui_delta.json` records only the 12 intentionally
changed HTML hashes (two per original fixture) relative to S05-M2 Fix3.
All six parsed DATA objects, summary hashes and three generated-script hashes
remain equal to the previous baseline.

### S05-UI Fix2 — Category and v2 context inventory

- Require an explicit lower Category selection for a new AHK file, just like
  the Context selection. Preserve the upper browse category until that choice
  is made, even when an empty category enters + New automatically. Test the
  muted enabled placeholders, save guard, synchronization and return to existing
  files in both families.
- The v2 context inventory must accept the exact native-remap and custom-output
  includes appended after the canonical user-include block. The authenticated context-apps and
  context-create endpoints are tested with both writer orders; stale hashes,
  unauthorized requests, duplicate includes, damaged markers and unknown suffix
  code remain rejected. Only OS window enumeration and native AHK validation
  are simulated.
- The context picker is exercised from the main Map and from the hotkey editor
  using the actual HTTP inventory with a test relay, plus a separate live
  shell/iframe Chromium contract. The original scroll-lifecycle test still
  covers modal lifecycle independently. Hosted CI and Windows acceptance are
  required for the live path; native Windows window enumeration is not tested
  by synthetic fixtures.

## S07 release qualification

The existing portable smoke group additionally checks a real stopped-project
snapshot restore and project archive round trip for each AHK family. It uses
disposable projects, a changed Main, an added resource and a removed binary
resource. The test compares complete archive-scope bytes, checks that a stale
preview or missing confirmation cannot change project or registry files, and
verifies the pre-restore recovery snapshot and preserved private `.map` state.
Import must assign an independent ID and name while preserving all other
project files and metadata except the creation timestamp; private state and
snapshot history must not be copied. These are storage-layer contracts, not
proof of Windows process stop/restart, live snapshot UI behavior or native AHK
execution. The ten strict runner groups, Golden Master, approved feature/UI
deltas and terminal status behavior are unchanged.

### S07 Fix — shared device input diagnostics and clean templates

`test_shared_mouse_layout_inputs` originally covered the conservative shared-source policy; S07 Fix2 deliberately supersedes those assertions with one logical rule across duplicate keyboard and mouse controls. Actual layout Save accepts shared logical mouse inputs with distinct IDs. Loss of the last managed mouse source is still refused without project mutation. S07 Fix5 supersedes the former exclusion of duplicate mouse inputs from visual-layer creation; one logical trigger can have multiple representations. Native interpreter calls are simulated; layout parsing and transaction guards are real. The configurator draft lifecycle now verifies duplicate creation and retained unique ID validation. `test_layer_disabled_reasons` checks generated disabled-button tooltips and focusable wrappers in all 11 languages, including read-only input, primary click, wheel, reserved modifier, incompatible/occupied input, unavailable/pending state, the layer count limit and absent selection.

The original RC3 reference and both qualified S05 delta files remain immutable. `expected_s07fix_delta.json` records only the 12 intentionally changed HTML hashes in the original fixtures, with exact predecessor hashes. DATA, summaries and generated scripts remain unchanged for those fixtures. The new clean portable smoke requires both project families to create the same five directories without generated README guides and exercises preservation of an existing project README through the snapshot/archive round trip.

### S07 Fix2 — logical native remap identity and tab restoration

The shared-input contract covers both families, cross-tab create/edit/restore, one rule for duplicated F17, mouse-origin F18 with preserved scope, inactive overlapping scopes, stale hashes, reverse VK conflicts, Help/Sleep and protected/unknown inputs. It also checks native mouse-button duplicates and safe layout edits. `test_shared_logical_remap_projection` exercises the generated UI and original scope controls in Chromium. The live native-remap bridge deletes a real included mouse hotkey after a keyboard remap and asserts that Mouse stays selected. Native interpreter calls remain simulated; actual Windows input and release behavior require acceptance. The RC3 and earlier approved references remain immutable; `expected_s07fix2_delta.json` records the separately reviewed logical eligibility and HTML changes.


### S07 Fix3 — destination explanations

`test_native_remap_destination_reasons` checks both AutoHotkey families with a shared logical F18 source, an inactive keyboard-layout rule targeting a visual layer (F14), and an existing global F24 remap. In Italian and English, the F-key dropdown distinguishes the actual source, a scope conflict, an existing remap and an available target, for both global and layout-specific mode. The graphical keyboard and mouse pickers identify the actual logical source regardless of origin tab; conservative VK conflict aliases are not presented as the same source. Existing eligibility, writer guards, scope semantics and layer metadata are unchanged. `expected_s07fix3_delta.json` records only the reviewed diagnostic DATA and picker HTML changes; prior references remain immutable.

## S07 Fix4 — shared destination policy

The previous mouse-origin shared-destination guard is superseded for keyboard-class outputs. Both origin tabs use the same target policy and retain scope-aware source, chain, cycle, legacy and exclusive native mouse-button output checks. The expanded destination-reason browser contract covers both families and both origin tabs, alternative F14 and Shift+AltGr destinations, the actual source, inactive layout ownership, modifier-only combination mode and the graphical pickers. `test_native_remap_shared_destinations_and_end` exercises actual staged writes and layout alias saves in both orders, with a distinct Numpad1 hotkey and genuine End/VK/scan conflict checks. Native AHK validation is simulated; physical Windows input and release behavior require acceptance. `expected_s07fix4_delta.json` records the separately reviewed eligibility and diagnostic changes without modifying earlier references.

### S07 Fix5 — logical visual layers

Visual layer creation, source inventory and restored filters use both active layouts without a mouse-button whitelist. Repeated inputs are alternative visual representations of one metadata record, not independent hooks. Primary click, wheel events, non-configurable controls, reserved triggers and existing layer ownership remain protected. The new both-family backend contract exercises metadata creation, duplicate and stale rejection, rename, native prefix writes and deletion without mutating AHK during layer operations. The generated-document Browser contract exercises actual mouse details, duplicated F18 picker controls, a mouse-only F17 layer and filter restoration. Native interpreter validation is simulated in the writer tests; Windows press/release acceptance remains separate. `expected_s07fix5_delta.json` records only the reviewed HTML changes; prior references are immutable.
