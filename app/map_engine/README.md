# Map engine

`project_parser.py` owns source analysis, layout validation and the data model.
Its loader creates an isolated module instance bound explicitly to a staged
project, including the v2 projection. It imports without project I/O and does
not load frontend assets. `map_rendering.py` assembles the existing inline
frontend and localization from an explicit engine directory.
`build_hotkey_map.py` now orchestrates only the standalone CLI, generated helper
scripts, output and historical snapshot operations. The managed worker uses the
parser and renderer directly. Do not run the standalone CLI against a managed
user project.

- `frontend/map.html`, `map.css`, `map.js`: original document, style and script,
  assembled into the same inline HTML before the remaining worker patches.
  `frontend/command_presets.js` builds controls and renders the managed editor's
  built-in actions locally. It has no project or bridge access. The editor owns
  the trigger, wrapper and save transaction. To add an action, declare its ID,
  group and ordered parameters in `app/templates/presets/catalog.json`. Provide
  a body in each family's `<id>.ahk.template` and list both files in the portable
  manifest. Localize the action, group, labels and enum choices under `ui.preset`.
  Each parameter has an ID, type, label and string default. Use min/max for
  integers and options for enums. The renderer replaces `{{id}}` once with
  a validated integer or quoted literal. Never wrap slots in extra quotes.
  Templates are trusted bundled resources. User projects supply no templates.
  `frontend/keyboard_configurator.js` contains keyboard draft rendering,
  pointer and inspector handlers, draft edits and input profile editing.
  Shared geometry, identity and dialog helpers, draft state, and keyboard
  open/save/delete/initialization remain in `map.js`. The keyboard fragment
  is inserted at `MAP_INLINE_KEYBOARD_CONFIGURATOR` in its original position.
  `frontend/mouse_configurator.js` owns the mouse layout editor's draft state,
  history, geometry, controls, validation and existing layout actions. The
  renderer inserts it at the explicit `MAP_INLINE_MOUSE_CONFIGURATOR` slot
  before resolving frontend variants. All fragments still share classic-script
  scope: the editor uses shared device, identity, translation, rendering and
  action helpers; Map startup and keyboard shortcuts retain their existing
  ordering. This is source modularization, not an ES-module or bridge redesign.
  The staging inventory and portable allowlist include both fragments explicitly.
  `MAP_VARIANT_MANAGED` / `MAP_VARIANT_STANDALONE` / `MAP_VARIANT_END`
  delimit explicit source alternatives, selected before DATA insertion.
  The managed code remains normal HTML/JS; the standalone alternative is
  held inside a comment (no nested variants or comment terminators).
  Settings markup, language bootstrap, base-key editor guards and the
  context dialog scroll-lock lifecycle use these alternatives instead of
  post-render text substitutions. The scroll-lock script retains its original
  position after the main script; standalone behavior remains unchanged.
  The managed virtual-input modal resets native controls at its source-level
  entry point. The shared C42 adapter owns the native/legacy open and write
  dispatch; the final native-remap projection no longer rewrites those three
  entry points. Native remap helpers are still installed by the managed
  projection before the page is served; the standalone variant never calls them.
- `helpers/*.in`: source templates for the legacy generated launchers and
  Windows protocol helper. They are data, not directly imported or executed.
- `hotstring_source.py`: shared v1 hotstring parsing and source transformations.
  Imported by the managed writer; the same function block is assembled into
  the standalone legacy helper at build time.
- `keymap_source.py`: shared v1 Keymaps output edits and literal reservations.
  The managed writer uses the corrected v1 encoder; the generated standalone
  helper retains its historical encoder. Both share identical edit functions.
- `app/core/map_engine_stage.py`: fixed full-engine and parser-only staging inventories.

The generated document remains self-contained; no new browser resource loads
or changes to the sandbox/CSP are needed. Managed output literal parsing selects the grammar and decoder explicitly
through `configure_output_literals`; the standalone default is unchanged.
The worker retains text patches and parser adapters as documented maintenance debt; change them only for a concrete benefit with regression coverage.
The historical launcher freshness contract is unchanged; tracking all extracted
engine assets remains a separate follow-up.
See `app/core/project_analysis.py`, `project_write_adapter.py` and
`legacy_scan_worker.py` for the adapters.
