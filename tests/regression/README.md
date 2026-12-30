# Regression suite

The suite protects native AutoHotkey Map behavior in both interpreter families.
It uses synthetic projects and disposable source copies, never personal projects.
It does not execute AutoHotkey, start Main or register a Windows protocol.
Native Windows qualification remains a separate release gate.

## Run

The reference toolchains are Windows CPython 3.10.11 and Linux CPython 3.13.5,
with Playwright 1.57.0 and its Chromium (144.0.7559.96). The runner sets the
Python hash seed, UTF-8 and UTC for subprocesses. Run from a trusted source
checkout, not a Portable installation; the tests execute candidate Python.
Choose a fresh log path on every run.

```sh
python -B build/check_python_sources.py
python -m pip install playwright==1.57.0
python -m playwright install chromium
python tests/regression/run.py \
  --portable /path/to/trusted-pinned-runtime-portable.zip \
  --browser --require-full --log-dir /tmp/map-regression-full-1
```

On Linux, use `python -m playwright install --with-deps chromium` when system
browser dependencies are missing. On Windows, use an equivalent one-line
command with Windows paths. An installed Chromium can be selected with
`--chromium /path/to/chromium` and `--browser`.

The input portable supplies only verified pinned runtime files, not the app
under test; its Windows Python binary is never executed by the runner. The
runner builds the candidate from source, does not download dependencies and
records the builder and resulting ZIP SHA-256 in `results.json`.
`--repo /path/to/candidate` optionally selects a different trusted source tree
while retaining this copy of the test suite. Normally omit it so tests and
sources are from the same commit.

A partial run without `--browser` or `--portable` reports omitted groups as
`NOT_RUN`; a zero exit code alone is not a full qualification. `--require-full`
rejects missing prerequisites and requires every full group, including pinned
runtime packaging, to report PASS. Read `results.json` and individual logs.
Green PASS, red FAIL/TIMEOUT and yellow NOT_RUN are terminal-only; redirected
logs and JSON stay plain. `--no-color` or `NO_COLOR` disables colors, not checks.

## Continuous integration

The `Regression` GitHub Actions workflow runs the strict suite on Windows and
Ubuntu for pushes and pull requests to `main` and `refactor/rc3-consolidation`,
and on manual dispatch. It compiles Python sources, installs pinned test browser
dependencies, acquires the exact Windows runtime using the verified acquisition
script, builds an input portable and runs the full suite. It uploads synthetic
logs and `results.json` even on failure; it never publishes releases or uploads
user projects. Both jobs must pass for the candidate commit. Python syntax
checking is not a comprehensive linter. Compare payload manifests if different
Python/zlib versions produce different ZIP bytes.

## Contracts

| Group | Coverage |
| --- | --- |
| `legacy_transactions` | Expected hashes, missing validator, rejected commit, crash recovery and path isolation |
| `legacy_hotkey` | V1 writer and staging, unrelated source preservation, traversal and family rejection |
| `legacy_hotstring` | V1 Base writer, shared transformations, stale/duplicate edits, rollback and isolation |
| `legacy_keymap` | V1 output edits, BOM/CRLF, preserved Chr/comment assignments and named layers |
| `v2_writes` | Contextual native hotkey and hotstring CRUD, linked context authorization, stale hashes and rejected validation |
| `contracts` | Isolated parser, shared source transformations, frontend assembly, golden fingerprints, canonical remap transactions, logical input aliases and scope, visual layers, HTTP authentication/CSP, context inventory, localization parity and runner gates |
| `browser` | Real generated HTML and live shell/iframe, remap and layer controls, layout editor drafts, destination availability, context lifecycle, Category selection and localized disabled reasons |
| `packaging`, `build` | Archive integrity, failure paths, allowlist, pinned runtime and deterministic candidate build |
| `portable_smoke` | Clean project creation and directory parity, analysis/preview, byte-exact snapshot recovery and archive round trips for both families |

### Native input and editing

The managed remap contracts cover shared logical inputs, duplicate visual
controls with distinct IDs, recognized keyboard-class and native mouse sources,
protected inputs, cross-tab editing with the original scope, alternative
sources sharing compatible keyboard-class destinations, exclusive native mouse
outputs, genuine VK/scan conflicts, stale writes and rejected mutations. End
and Numpad1 are not assumed identical. Layout saves must not orphan the last
compatible representation of a managed mouse-origin rule. Native interpreter
checks are simulated in the writer tests.

The Stable trial also checks compound remap timing compatibility, native legend
retention in the original corners (only lower-right AltGr yields to the badge),
badge overflow, four-space hotkey editor scaffolds and exact Enter indentation,
named hotkey edits in global and application
contexts, explicit name removal, stale hashes and malformed descriptions. The
live named-hotkey test covers the actual shell forwarding and refresh. The
UI shows the action name or generic Hotkey for ordinary unnamed actions, not
a redundant technical classification.

The managed hotkey tests compare trigger-only edits byte for byte in global
and application scopes, including UTF-8 BOM, LF/CRLF, comments, blank lines,
stale edits, collisions and staged rejection. Chromium checks the two code
views, exact trigger spelling, fallbacks, focus, keyboard submission and a
negative acknowledgement. It also checks the visual keyboard and mouse chooser, bracket prefix and activation, modifier cycling, literal plus, backdrop cancellation, stable replacement geometry and incompatible key colors, cancellation, pinned source identity, hidden controls and stable dialog height across views. The original source editor tests explicitly select
that view when the editor opens in Body.

Visual layers are logical-trigger metadata across both active layouts, not
separate hooks per control. The tests exercise duplicate trigger rejection,
mouse-only and shared inputs, protected triggers, effective remapped inputs,
rename/delete, prefix writes and restored filters. The metadata operations
must preserve native sources. Both families use the same eligibility rules.

The generated-document Chromium tests cover actual rendered UI, including
keyboard/mouse configurator add, undo/redo, cancel/discard and reopening
(drafts do not submit layout writes), native remap save/remove dispatch, layer
pickers and shared badges, destination explanations, scope and modal lifecycle,
Category/Context prompts and disabled-button explanations. Localization checks
cover all 11 catalogs where specified; they do not prove translation quality.

### Live service and recovery

Real loopback HTTP contracts check authorization, stale replays, source and
project ownership, native writes, v2 context inventory with both managed
include orders, and restrictive preview CSP. Live Chromium contracts open the
real shell and sandboxed preview, observe HTTP requests, exercise remap writes,
reload, mouse hotkey deletion/tab preservation, and the v2 context picker. They
check the active frame and rejected messages, and require a new Document after
reload (a same-URL reload is valid). They do not relax browser policies. A
localhost navigation block is a failed prerequisite, not PASS or NOT_RUN.
Generated-document tests may stub dispatch or OS inventory independently; they
are not substitutes for the live bridge.

The portable smoke test uses disposable projects, changes Main, adds/removes
resources, and checks exact restored and imported payload bytes, confirmation
and stale-preview guards, recovery backup integrity, independent import identity
and preserved private state. New projects have the same five standard
directories without generated README guides; existing README files survive
backup/restore and import. These are storage-level tests, not evidence of
Windows Main stop/restart or physical input behavior.

## Golden hashes

`expected_stable_candidate.json` is the active reference for 1.0.0: six blank/configured/legacy
v1/v2 fixtures, four hashes per preview and three generated-script hashes
(27 fingerprints). It was derived by folding the original corrected RC3
reference and all seven reviewed feature/UI deltas, with exact predecessor
checks. It is not a capture of a failing candidate. The original reference,
individual delta records and their qualification history remain in Git and the
maintainer's private release evidence. The initial Stable legend and hotkey editor/detail changes replace only the twelve HTML fingerprints. The English UK profile adds catalog data; the final keycap policy adds only display metadata to that profile. The reviewed HTML changes implement these features. All six summary and three generated-script fingerprints remain identical to RC4.
No normalization rule or comparison was relaxed. The original RC4 reference
remains in Git and in the private trial evidence. Native modifier timing is
covered separately by exact old/new source contracts; actual Windows input
latency requires physical acceptance.

The RC3 origin is the final RC3 source ZIP (SHA-256
`46690f71f5169e8612450e9d6e1db114f264b1c3f5d314c0d6c3d8ba8c3e299a`).
The initial Linux reference missed staged `AutoHotkey_Main.AHK` because
`Path.rglob("*.ahk")` is case-sensitive on Linux but not Windows. The corrected
reference was obtained from original Windows evidence and independently
reproduced on Linux. The builder matches the extension case-insensitively and
sorts paths deterministically.

The strict HTML hash replaces only the timestamp and CRLF, and sorts the outer
keys of two set-derived DATA lookup maps (`keymap_editor.outputs` and
`ahkmap_context_labels`). The DATA hash uses the same lookup/timestamp rules;
all other object order, array order and values remain sensitive. The HTML
envelope is checked separately. Summary hashes use sorted JSON keys; generated
Python files use universal newlines. Tests also detect changes to the
normalization scope, script-element escaping and inclusion of staged Main.

The structured editor changes the six HTML envelopes and six strict HTML
hashes. The six DATA hashes, summaries and three generated scripts remain
unchanged for this corpus. Its v2 examples are inline, so the positive
preview hint for reversible native blocks is checked in separate fixtures.

The normal suite never rewrites the reference. `contracts.py --capture` prints
a snapshot to stdout for deliberate review only. Compare actual differences
against the approved reference; never use capture to turn a failing refactor
green. Intentional changes require separately reviewed before/after evidence
and a new qualified reference. Fingerprints are scoped equivalence checks,
not proof of all application behavior.

## Provenance and limits

The legacy hotkey, hotstring, keymap and transaction scenarios were adapted from
the project's earlier private test kit, not from third-party repositories.
Only project-owned logic and synthetic fixtures are included under GPLv3. Do
not add private tooling, personal archives, runtime binaries or evidence logs
to the public source tree. No suite group proves all possible AHK syntax,
physical input, OS process lifecycle, security or translation correctness.
Test actual native Windows behavior and upgrades separately before publishing.

The final stabilization increment checks marker-free v1 Main library insertion with exact original bytes, BOM/CRLF and negative structural cases. English input profile tests cover the complete Windows US/UK character tables, ISO/ANSI model creation, explicit right-Alt roles and UK OEM/scan identity. The browser test checks the actual picker and rendered legends.
