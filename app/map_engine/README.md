# Map engine

`build_hotkey_map.py` is the active shared analysis and rendering engine. The
application invokes it through project-scoped adapters in a temporary
legacy-shaped workspace, including the v2 projection. Do not run this module
directly against a user project.

- `frontend/map.html`, `map.css`, `map.js`: original document, style and script,
  assembled into the same inline HTML before the existing worker patches it.
- `helpers/*.in`: source templates for the legacy generated launchers and
  Windows protocol helper. They are data, not directly imported or executed.
- `hotstring_source.py`: shared v1 hotstring parsing and source transformations.
  Imported by the managed writer; the same function block is assembled into
  the standalone legacy helper at build time.
- `keymap_source.py`: shared v1 Keymaps output edits and literal reservations.
  The managed writer uses the corrected v1 encoder; the generated standalone
  helper retains its historical encoder. Both share identical edit functions.
- `app/core/map_engine_stage.py`: fixed source inventory for disposable staging.

The generated document remains self-contained; no new browser resource loads
or changes to the sandbox/CSP are needed. Managed output literal parsing selects the grammar and decoder explicitly
through `configure_output_literals`; the standalone default is unchanged.
The worker's text patches and other parser adapters remain to be refactored.
See `app/core/project_analysis.py`, `project_write_adapter.py` and
`legacy_scan_worker.py` for the adapters.
