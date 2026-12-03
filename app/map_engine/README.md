# Map engine

`build_hotkey_map.py` is the active, shared analysis and rendering engine. The application invokes it through project-scoped adapters and a temporary legacy-shaped workspace, including the v2 projection. Do not run this module directly against a user project. The engine retains the historical builder structure, with reviewed changes and adapters for modern project isolation, rendering and writer integration. See `app/core/project_analysis.py`, `project_write_adapter.py` and `legacy_scan_worker.py`.
