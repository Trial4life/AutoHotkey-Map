#!/usr/bin/env python3
"""Standalone Map build entry point: orchestrate analysis and generated output.

The managed application uses project_parser and map_rendering directly in its
staged workspace. The legacy CLI still generates a relocatable HTML document,
helpers and snapshots when invoked in the original standalone project layout.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import zipfile
from datetime import datetime
from pathlib import Path

PARSER_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PARSER_DIR.parent
OUTPUT_DIR = PARSER_DIR / "output"
FRESHNESS_STATE_FILE = OUTPUT_DIR / "map_freshness.json"
VERSION_FILE = PROJECT_ROOT / "VERSION.ini"
ARCHIVE_DIR = PROJECT_ROOT / "[Backups]"
MAP_ARCHIVE_DIR = PARSER_DIR / "[Backups]"
STATE_DIR = PARSER_DIR / "[State]"
BUILD_STATE_FILE = STATE_DIR / "last_build.json"
PROJECT_SNAPSHOT_FILE = STATE_DIR / "last_project.zip"
MAP_SNAPSHOT_FILE = STATE_DIR / "last_hotkey_map.zip"


def _backup_safe_version(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(value).strip()) or "unknown"


def _backup_path_excluded(rel: Path) -> bool:
    excluded_dirs = {
        "[archivio]", "[backups]", "[state]", "[local]", ".git", "__pycache__",
        "venv", ".venv", "node_modules",
    }
    return any(part.casefold() in excluded_dirs for part in rel.parts)


def _write_snapshot_zip(
    base_dir: Path,
    target_zip: Path,
    snapshot_type: str,
    *,
    ahk_version: str,
    map_version: str,
    schema_version: int,
    exclude_top_level_dirs: set[str] | None = None,
) -> None:
    target_zip.parent.mkdir(parents=True, exist_ok=True)
    target_zip.unlink(missing_ok=True)

    created_at = datetime.now().astimezone().isoformat(timespec="seconds")
    info = (
        f"Tipo backup: {snapshot_type}\n"
        f"AutoHotkey: {ahk_version}\n"
        f"Hotkey Map: {map_version}\n"
        f"Schema: {schema_version}\n"
        f"Creato: {created_at}\n"
        "\n"
        "Gli archivi [Backups], lo stato tecnico [State], Hardware/[Local], .git, cache e virtualenv\n"
        "sono esclusi intenzionalmente per evitare backup ricorsivi o stato macchina-specifico.\n"
    )

    excluded_roots = {
        str(name).casefold()
        for name in (exclude_top_level_dirs or set())
    }

    with zipfile.ZipFile(
        target_zip,
        "w",
        compression=zipfile.ZIP_DEFLATED,
        compresslevel=9,
    ) as zf:
        for path in sorted(base_dir.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(base_dir)
            if _backup_path_excluded(rel):
                continue
            if rel.parts and rel.parts[0].casefold() in excluded_roots:
                continue
            zf.write(path, rel.as_posix())
        zf.writestr("BACKUP_INFO.txt", info)


def _load_build_state() -> dict | None:
    if not BUILD_STATE_FILE.is_file():
        return None
    try:
        data = json.loads(BUILD_STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Stato backup non leggibile: {exc}") from exc
    if not isinstance(data, dict):
        raise RuntimeError("Stato backup non valido.")
    return data


def _promote_snapshot(
    snapshot: Path,
    archive: Path,
    *,
    exclude_zip_top_level_dirs: set[str] | None = None,
) -> None:
    if archive.is_file():
        print(f"Backup già presente: {archive}")
        return
    if not snapshot.is_file():
        raise RuntimeError(
            f"Snapshot precedente mancante: {snapshot}. "
            "Il cambio versione viene interrotto per non perdere il backup della release precedente."
        )

    archive.parent.mkdir(parents=True, exist_ok=True)
    excluded_roots = {
        str(name).casefold()
        for name in (exclude_zip_top_level_dirs or set())
    }

    if not excluded_roots:
        shutil.copy2(snapshot, archive)
    else:
        # Migration-safe promotion: older last_project.zip baselines may still
        # contain the former [Hotkey map] directory. Repack the immutable snapshot while omitting
        # that subtree, so the first archive created with this builder is
        # already a true AHK-only archive.
        temp_archive = archive.with_suffix(archive.suffix + ".new")
        temp_archive.unlink(missing_ok=True)
        try:
            with zipfile.ZipFile(snapshot, "r") as src_zip, zipfile.ZipFile(
                temp_archive,
                "w",
                compression=zipfile.ZIP_DEFLATED,
                compresslevel=9,
            ) as dst_zip:
                if any(item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                       for item in src_zip.infolist()):
                    raise RuntimeError("Unsupported archive compression; use ZIP Stored or DEFLATE")
                for item in src_zip.infolist():
                    parts = Path(item.filename).parts
                    if parts and parts[0].casefold() in excluded_roots:
                        continue
                    dst_zip.writestr(item, src_zip.read(item.filename))
            os.replace(temp_archive, archive)
        except Exception:
            temp_archive.unlink(missing_ok=True)
            raise

    print(f"Backup release : {archive}")


def prepare_version_transition(parser) -> dict:
    """Archive the immutable previous-release snapshots when versions change.

    Snapshots are intentionally NOT refreshed on ordinary builds with the same
    version. This keeps the previous release pristine even while the user edits
    files and rebuilds before deciding the next version number.
    """
    state = _load_build_state()
    if state is None:
        print("Backup state   : prima baseline (nessun archivio da promuovere)")
        return {"bootstrap": True, "changed": True}

    old_ahk = str(state.get("autohotkey_version", "")).strip()
    old_map = str(state.get("hotkey_map_version", "")).strip()
    try:
        old_schema = int(state.get("schema_version", 0))
    except (TypeError, ValueError):
        old_schema = 0

    ahk_changed = bool(parser.AUTOHOTKEY_VERSION) and old_ahk != parser.AUTOHOTKEY_VERSION
    map_changed = old_map != parser.HOTKEY_MAP_VERSION or old_schema != parser.HOTKEY_MAP_SCHEMA_VERSION

    if ahk_changed:
        archive = ARCHIVE_DIR / f"v{_backup_safe_version(old_ahk)}.zip"
        _promote_snapshot(
            PROJECT_SNAPSHOT_FILE,
            archive,
            exclude_zip_top_level_dirs={PARSER_DIR.name, "[Hotkey map]"},
        )

    if map_changed:
        archive = MAP_ARCHIVE_DIR / f"v{_backup_safe_version(old_map)}.zip"
        _promote_snapshot(MAP_SNAPSHOT_FILE, archive)

    if old_schema != parser.HOTKEY_MAP_SCHEMA_VERSION and old_map == parser.HOTKEY_MAP_VERSION:
        print("Warning: schema modificato senza bump della versione Hotkey Map.")

    changed = ahk_changed or map_changed
    if not changed:
        print("Backup state   : versioni invariate, baseline precedente preservata")

    return {"bootstrap": False, "changed": changed}


def commit_release_baseline(parser) -> None:
    """Create immutable snapshots for the newly successful versioned release."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    project_tmp = STATE_DIR / "last_project.zip.new"
    map_tmp = STATE_DIR / "last_hotkey_map.zip.new"
    state_tmp = STATE_DIR / "last_build.json.new"

    for p in (project_tmp, map_tmp, state_tmp):
        p.unlink(missing_ok=True)

    try:
        _write_snapshot_zip(
            PROJECT_ROOT,
            project_tmp,
            "AutoHotkey config",
            ahk_version=parser.AUTOHOTKEY_VERSION,
            map_version=parser.HOTKEY_MAP_VERSION,
            schema_version=parser.HOTKEY_MAP_SCHEMA_VERSION,
            exclude_top_level_dirs={PARSER_DIR.name, "[Hotkey map]"},
        )
        _write_snapshot_zip(
            PARSER_DIR,
            map_tmp,
            "Hotkey Map",
            ahk_version=parser.AUTOHOTKEY_VERSION,
            map_version=parser.HOTKEY_MAP_VERSION,
            schema_version=parser.HOTKEY_MAP_SCHEMA_VERSION,
        )

        state = {
            "autohotkey_version": parser.AUTOHOTKEY_VERSION,
            "hotkey_map_version": parser.HOTKEY_MAP_VERSION,
            "schema_version": parser.HOTKEY_MAP_SCHEMA_VERSION,
            "built_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "project_snapshot": PROJECT_SNAPSHOT_FILE.name,
            "map_snapshot": MAP_SNAPSHOT_FILE.name,
        }
        state_tmp.write_text(
            json.dumps(state, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        os.replace(project_tmp, PROJECT_SNAPSHOT_FILE)
        os.replace(map_tmp, MAP_SNAPSHOT_FILE)
        os.replace(state_tmp, BUILD_STATE_FILE)
        print(f"Backup baseline: Map {parser.HOTKEY_MAP_VERSION}")
    except Exception:
        for p in (project_tmp, map_tmp, state_tmp):
            p.unlink(missing_ok=True)
        raise


def iter_map_freshness_inputs(parser) -> list[Path]:
    """Return the minimal set of source/config files that can affect Map output.

    The launcher compares only metadata (path, mtime_ns, size): no file contents
    are read during the normal fast path.
    """
    paths: set[Path] = set(parser.iter_ahk_files())

    for path in (
        VERSION_FILE,
        Path(__file__).resolve(),
        parser.ACTIVE_DEVICES_FILE,
    ):
        if path.is_file():
            paths.add(path.resolve())

    for folder in (
        parser.KEYBOARD_LAYOUTS_DIR,
        parser.MOUSE_LAYOUTS_DIR,
        parser.INPUT_PROFILES_DIR,
        parser.KEYBOARD_TEMPLATES_DIR,
        parser.MOUSE_TEMPLATES_DIR,
    ):
        if not folder.is_dir():
            continue
        for path in folder.glob("*.json"):
            if path.is_file():
                paths.add(path.resolve())

    return sorted(paths, key=lambda p: p.as_posix().casefold())


def build_map_freshness_state(parser) -> dict:
    files: dict[str, list[int]] = {}
    for path in iter_map_freshness_inputs(parser):
        try:
            stat = path.stat()
            rel = path.relative_to(PROJECT_ROOT).as_posix()
        except (OSError, ValueError):
            continue
        files[rel] = [int(stat.st_mtime_ns), int(stat.st_size)]

    return {
        "freshness_schema": 1,
        "files": files,
    }


def write_map_freshness_state(parser) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    state = build_map_freshness_state(parser)
    tmp = FRESHNESS_STATE_FILE.with_suffix(FRESHNESS_STATE_FILE.suffix + ".tmp")
    tmp.write_text(
        json.dumps(state, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp, FRESHNESS_STATE_FILE)


def _load_source_helper_template() -> str:
    """Inline shared source transformations into the relocatable helper."""
    template = (PARSER_DIR / "helpers/open_ahk_source.py.in").read_text(encoding="utf-8")
    source = (PARSER_DIR / "hotstring_source.py").read_text(encoding="utf-8")
    marker = "# AHKMAP_INLINE_HOTSTRING_SOURCE\n"
    boundary = "# BEGIN SHARED HOTSTRING SOURCE\n"
    if template.count(marker) != 1 or source.count(boundary) != 1:
        raise RuntimeError("Invalid shared hotstring source slot")
    block = source.split(boundary, 1)[1]
    template = template.replace(marker, block.rstrip("\n") + "\n\n\n", 1)
    source = (PARSER_DIR / "keymap_source.py").read_text(encoding="utf-8")
    edits = "# BEGIN SHARED KEYMAP EDITS\n"
    reserved = "# BEGIN SHARED KEYMAP RESERVED KEYS\n"
    if source.count(edits) != 1 or source.count(reserved) != 1:
        raise RuntimeError("Invalid shared Keymaps source boundaries")
    _, shared = source.split(edits, 1)
    edit_block, reserved_block = shared.split(reserved, 1)
    for marker, block in (("# AHKMAP_INLINE_KEYMAP_EDITS\n", edit_block),
                          ("# AHKMAP_INLINE_KEYMAP_RESERVED_KEYS\n", reserved_block.rstrip("\n") + "\n\n\n")):
        if template.count(marker) != 1:
            raise RuntimeError(f"Invalid shared Keymaps source slot: {marker}")
        template = template.replace(marker, block, 1)
    return template


def write_source_launcher(parser) -> None:
    """Generate relocatable launchers and the per-user autohotkey-map:// handler.

    All project paths are derived from the generated script's own location.
    The Windows handler is installed outside the project, so its separate
    runtime locator is refreshed on each build (and protocol registration).
    """
    helper_path = OUTPUT_DIR / "open_ahk_source.py"
    map_launcher_pyw = OUTPUT_DIR / "open_hotkey_map.pyw"
    register_py = OUTPUT_DIR / "register_ahkmap_protocol.py"
    register_cmd = OUTPUT_DIR / "register_ahkmap_protocol.cmd"

    helper_template = _load_source_helper_template()
    snippets_file = parser.find_snippets_file() or PROJECT_ROOT / 'AHK' / 'Features' / parser.SNIPPETS_FILENAME
    helper_code = (
        helper_template
        .replace("__HOTKEY_MAP_VERSION__", repr(parser.HOTKEY_MAP_VERSION))
        .replace("__SCHEMA_VERSION__", repr(parser.HOTKEY_MAP_SCHEMA_VERSION))
        .replace("__HANDLER_VERSION__", repr(parser.AHKMAP_HANDLER_VERSION))
        .replace("__SNIPPETS_RELPATH__", repr(parser.relpath(snippets_file)) if snippets_file else "''")
    )
    # Validate the generated helper before installing it. The handler runs
    # through pythonw.exe, so otherwise a syntax error would fail silently.
    compile(helper_code, str(helper_path), "exec")
    helper_path.write_text(helper_code, encoding="utf-8")

    map_launcher_template = (PARSER_DIR / "helpers/open_hotkey_map.pyw.in").read_text(encoding="utf-8")
    map_launcher_code = map_launcher_template
    compile(map_launcher_code, str(map_launcher_pyw), "exec")

    # Entry point utente: doppio click / collegamento senza console.
    map_launcher_pyw.write_text(map_launcher_code, encoding="utf-8")

    # build.bat resta l'entry point tecnico/manuale visibile. Rimuoviamo i
    # launcher ridondanti generati dalle revisioni precedenti.
    for obsolete in (
        OUTPUT_DIR / "open_hotkey_map.py",
        OUTPUT_DIR / "open_hotkey_map.cmd",
        OUTPUT_DIR / "open_hotkey_map.bat",
    ):
        try:
            obsolete.unlink(missing_ok=True)
        except OSError:
            pass

    # Public Map has a dedicated scheme + LOCALAPPDATA handler directory.
    # Never modify the private ahkmap:// registration or handler files.
    # Refresh only an already registered public handler pointed here.
    installed_helper = None
    if sys.platform.startswith("win"):
        local_appdata = os.environ.get("LOCALAPPDATA")
        if local_appdata:
            install_dir = Path(local_appdata) / "AHKHotkeyMapPublic"
            locator = install_dir / "project_location.json"
            try:
                registered_builder = Path(json.loads(locator.read_text(encoding="utf-8"))["builder"]).resolve()
            except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
                registered_builder = None
            if registered_builder == (PARSER_DIR / "build_hotkey_map.py").resolve():
                try:
                    install_dir.mkdir(parents=True, exist_ok=True)
                    installed_helper = install_dir / "open_ahk_source.py"
                    shutil.copy2(helper_path, installed_helper)
                    tmp_locator = install_dir / "project_location.json.tmp"
                    tmp_locator.write_text(
                        json.dumps({"builder": str(registered_builder)}, ensure_ascii=False),
                        encoding="utf-8",
                    )
                    os.replace(tmp_locator, locator)
                except OSError as exc:
                    print(f"Warning: impossibile aggiornare handler autohotkey-map://: {exc}")

    register_template = (PARSER_DIR / "helpers/register_ahkmap_protocol.py.in").read_text(encoding="utf-8")
    register_code = register_template
    register_py.write_text(register_code, encoding="utf-8")

    cmd_text = (
        "@echo off\r\n"
        "setlocal\r\n"
        "cd /d \"%~dp0\"\r\n"
        "echo Registering the separate public autohotkey-map:// protocol.\r\n"
        "echo The private ahkmap:// handler is NOT modified.\r\n"
        "choice /C YN /N /M \"Register this project now? [Y/N] \"\r\n"
        "if errorlevel 2 exit /b 0\r\n"
        "set \"PORTABLE_PY=%~dp0..\\..\\runtime\\python\\python.exe\"\r\n"
        "if exist \"%PORTABLE_PY%\" (\r\n"
        "  \"%PORTABLE_PY%\" \"%~dp0register_ahkmap_protocol.py\"\r\n"
        ") else (\r\n"
        "  where py >nul 2>nul\r\n"
        "  if not errorlevel 1 (py -3 \"%~dp0register_ahkmap_protocol.py\") else (python \"%~dp0register_ahkmap_protocol.py\")\r\n"
        ")\r\n"
        "if errorlevel 1 (\r\n"
        "  echo Registration failed.\r\n"
        "  pause\r\n"
        "  exit /b 1\r\n"
        ")\r\n"
    )
    register_cmd.write_text(cmd_text, encoding="utf-8")

    if installed_helper is not None:
        print(f"ahkmap handler aggiornato: {installed_helper}")

    # Quick protocol test.
    test_cmd = OUTPUT_DIR / "test_ahkmap_protocol.cmd"
    test_target = PROJECT_ROOT / "Main.ahk"
    if not test_target.is_file():
        ahk_files = list(parser.iter_ahk_files())
        test_target = ahk_files[0] if ahk_files else PROJECT_ROOT / "Main.ahk"

    try:
        test_rel = parser.relpath(test_target)
    except Exception:
        test_rel = "Main.ahk"

    test_uri = f"autohotkey-map://open?file={test_rel.replace(' ', '%20')}&line=1"
    test_cmd.write_text(
        "@echo off\r\n"
        + f'start "" "{test_uri}"\r\n'
        + "timeout /t 2 /nobreak >nul\r\n",
        encoding="utf-8",
    )


def write_outputs(data: dict, parser) -> None:
    from map_rendering import load_html_template, load_ui_messages

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    json_path = OUTPUT_DIR / "hotkeys.json"
    json_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    embedded = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html_text = load_html_template(PARSER_DIR).replace("__DATA__", embedded).replace("__UI_MESSAGES__", json.dumps(load_ui_messages(PARSER_DIR), ensure_ascii=False).replace("</", "<\\/"))
    (OUTPUT_DIR / "index.html").write_text(html_text, encoding="utf-8")
    write_source_launcher(parser)
    write_map_freshness_state(parser)


def bootstrap_public_sources(parser) -> None:
    """First build of a fresh public Git checkout: create ignored, private working files.

    Main/KeymapsData are bootstrapped as a pair. A missing Snippets.ahk
    is initialized separately without ever replacing an existing user file.
    """
    pairs = (
        (PARSER_DIR / "defaults" / "bootstrap" / "AutoHotkey_Main.ahk.template",
         PROJECT_ROOT / "AutoHotkey_Main.AHK"),
        (PARSER_DIR / "defaults" / "bootstrap" / "KeymapsData.ahk.template",
         PROJECT_ROOT / "AHK" / "Features" / "KeymapsData.ahk"),
    )
    missing = [not dest.exists() for _, dest in pairs]
    if any(missing) and not all(missing):
        raise RuntimeError(
            "Main / KeymapsData incompleti: possibile configurazione utente esistente. "
            "Non rigenero automaticamente un file mancante. Ripristina manualmente il file."
        )
    if any(missing):
        # Reject a missing Main when there are other actual user scripts: otherwise
        # a regenerated blank Main might silently stop loading the user's hotkeys.
        other_sources = [p for p in parser.iter_ahk_files()
                         if p.name.casefold() not in {'autohotkey_main.ahk', 'keymapsdata.ahk'}
                         and p.resolve() != (PROJECT_ROOT / 'AHK' / 'Features' / 'Keymaps.ahk').resolve()]
        if other_sources:
            raise RuntimeError('Sorgenti AHK utente presenti ma Main mancante: ripristina Main prima di procedere.')
        created = []
        try:
            for template, target in pairs:
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open('xb') as stream:
                    created.append(target)
                    stream.write(template.read_bytes())
        except Exception:
            for path in created:
                path.unlink(missing_ok=True)
            raise
        print('Bootstrap       : creati Main e KeymapsData neutrali, ignorati da Git')

    snippets_template = PARSER_DIR / 'defaults' / 'bootstrap' / 'Snippets.ahk.template'
    snippets_target = PROJECT_ROOT / 'AHK' / 'Features' / parser.SNIPPETS_FILENAME
    if not snippets_target.exists() and not (snippets_target.parent/'Snippets.ahk').exists():
        snippets_target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with snippets_target.open('xb') as out:
                out.write(snippets_template.read_bytes())
        except FileExistsError:
            pass  # A concurrent user/process created it; never overwrite it.
        else:
            print('Bootstrap       : creato Snippets.ahk neutro (ignorato da Git)')


def _build(parser) -> None:
    bootstrap_public_sources(parser)
    transition = prepare_version_transition(parser)
    data = parser.build_data()
    write_outputs(data, parser)
    if transition.get("bootstrap") or transition.get("changed"):
        commit_release_baseline(parser)
    hotkeys = sum(1 for e in data["entries"] if e["kind"] == "hotkey")
    hotstrings = sum(1 for e in data["entries"] if e["kind"] == "hotstring")
    if parser.AUTOHOTKEY_VERSION:
        print(f"AHK config version: v{parser.AUTOHOTKEY_VERSION}")
    print(f"Map version  : v{parser.HOTKEY_MAP_VERSION} (schema {parser.HOTKEY_MAP_SCHEMA_VERSION}, handler v{parser.AHKMAP_HANDLER_VERSION})")
    print(f"Version file : {VERSION_FILE}")
    print(f"Project root : {PROJECT_ROOT}")
    print(f"AHK files    : {len(data['files'])}")
    print(f"Hotkeys      : {hotkeys}")
    print(f"Hotstrings   : {hotstrings}")
    print(f"Snippets     : {len(data.get('snippets', []))}")
    print(f"Keyboard     : {data.get('keyboard_layout', {}).get('name', '?')}")
    profile_name = (data.get('input_profile') or {}).get('name', 'Legacy / nessun profilo')
    if str((data.get('keyboard_layout') or {}).get('input_profile_mode', '')).lower() == 'custom':
        profile_name += " [personalizzato]"
    print(f"Input profile: {profile_name}")
    print(f"Mouse        : {data.get('mouse_layout', {}).get('name', '?')}")
    print(f"Duplicates   : {len(data['conflicts'])}")
    print(f"HTML         : {OUTPUT_DIR / 'index.html'}")



def main() -> None:
    from project_parser import isolated_parser

    with isolated_parser(PARSER_DIR) as parser:
        _build(parser)


if __name__ == "__main__":
    main()
