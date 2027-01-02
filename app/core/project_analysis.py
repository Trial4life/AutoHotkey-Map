"""First Step 03 extraction: per-project, project-scoped adapter for the original v1 parser.

The real project is never made the legacy builder's root: all parser inputs go
into a disposable directory with a legacy-compatible layout. Staging itself never writes to user projects, registers protocols or runs AHK.
A narrow legacy hotkey editor bridge is supplied by the disposable preview
renderer and requires the parent shell writer to verify every requested change.
"""
from __future__ import annotations
import json
import hashlib
import configparser
import os
from pathlib import Path
from contextlib import contextmanager
import shutil
import stat
import subprocess
import sys
import tempfile
from project_store import ProjectError, _id, _read_registry, _folder, _project
from core.map_engine_stage import stage_engine

APP_ROOT = Path(__file__).resolve().parents[2]
SOURCE_BUILDER = APP_ROOT / 'app' / 'map_engine' / 'build_hotkey_map.py'
DEFAULTS = APP_ROOT / 'app' / 'defaults'
LOCALES = APP_ROOT / 'app' / 'localization'
WORKER = Path(__file__).with_name('legacy_scan_worker.py')
MAX_AHK_FILES = 2000
MAX_INPUT_BYTES = 64 * 1024 * 1024


class AnalysisError(ProjectError):
    pass


class LayoutPreviewError(AnalysisError):
    """Typed, data-only diagnostic. User text is localized at HTTP boundary."""
    def __init__(self, reason: str, *, layout_id: str = '', paths: tuple[str, ...] = ()):
        super().__init__(reason)
        self.reason = reason
        self.layout_id = layout_id
        self.paths = paths


def _allowed_file(path: Path) -> int:
    if path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
        raise AnalysisError('Symbolic links or junctions are not supported in analysis')
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise AnalysisError('Only regular project files may be analyzed')
    return info.st_size


def _copy_inputs(source: Path, target: Path, pattern: str, *, skip_main=False, remaining=None):
    """Copy allowlisted extensions from a project without following links."""
    count, total = 0, 0
    source_root = source.resolve()
    if source.is_symlink() or getattr(source, 'is_junction', lambda: False)():
        raise AnalysisError('Symbolic links are not supported in project paths')
    if source.exists():
        for directory, dirs, files in os.walk(source, followlinks=False):
            dpath = Path(directory)
            if dpath.is_symlink() or getattr(dpath, 'is_junction', lambda: False)():
                raise AnalysisError('Symlinked directories are not allowed')
            for name in dirs:
                sub = dpath/name
                if sub.is_symlink() or getattr(sub, 'is_junction', lambda: False)():
                    raise AnalysisError('Symlinked directories are not allowed')
            for name in files:
                path = dpath/name
                if path.suffix.casefold() != Path(pattern.replace("*", "file")).suffix.casefold():
                    continue
                rel = path.relative_to(source)
                if skip_main and rel.as_posix().casefold() == 'main.ahk':
                    continue
                if path.resolve().is_relative_to(source_root) is False:
                    raise AnalysisError('Project file escapes the project folder')
                size = _allowed_file(path)
                count += 1
                total += size
                if remaining is not None and (count + remaining[0] > MAX_AHK_FILES or total + remaining[1] > MAX_INPUT_BYTES):
                    raise AnalysisError('Too many or too large AHK source files')
                dest = target/rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, dest)
    return count, total


def _staged_v1(pid: str, *, mode: str, v2_projection: dict | None = None):
    """Stage one project in a disposable legacy-shaped tree; no real-project writes."""
    pid = _id(pid)
    registry = _read_registry()
    entry = next((item for item in registry['projects'] if item['id'] == pid), None)
    if entry is None:
        raise AnalysisError('Unknown project')
    info = _project(entry)
    if info['state'] != 'ready':
        raise AnalysisError('Project is missing or invalid')
    expected_family = 'v2' if v2_projection is not None else 'v1'
    if info['family'] != expected_family:
        raise AnalysisError('Project interpreter family does not match the requested renderer')
    project = _folder(entry)
    if project.is_symlink() or getattr(project, 'is_junction', lambda: False)():
        raise AnalysisError('Symlinked projects cannot be scanned')
    # tempfile is not inside the project and is removed even after parsing fails.
    with tempfile.TemporaryDirectory(prefix='ahkmap-readonly-') as tmp:
        staged = Path(tmp) / 'project'
        parser = staged / 'Hotkey map'
        parser.mkdir(parents=True)
        stage_engine(SOURCE_BUILDER, parser)
        shutil.copytree(DEFAULTS / 'layouts', parser / 'defaults' / 'layouts')
        shutil.copytree(LOCALES, parser / 'localization', ignore=shutil.ignore_patterns('shell'))
        shutil.copyfile(APP_ROOT / 'VERSION.ini', staged / 'VERSION.ini')
        if v2_projection is not None:
            # The v2 parser is the ONLY reader of v2 AHK sources. The common
            # historic UI builder receives harmless v1 templates plus a
            # separately parsed DATA projection: never parse v2 as v1 code.
            templates = APP_ROOT / 'app/templates/projects/v1'
            staging_ahk = staged / 'AHK/Features'
            staging_ahk.mkdir(parents=True)
            for source, dest in (('Main.ahk.template', staged / 'AutoHotkey_Main.AHK'),
                                 ('KeymapsData.ahk.template', staging_ahk / 'KeymapsData.ahk'),
                                 ('Hotstrings.ahk.template', staging_ahk / 'Hotstrings.ahk')):
                shutil.copyfile(templates / source, dest)
            (staged / 'v2_map_projection.json').write_text(
                json.dumps(v2_projection, ensure_ascii=False), encoding='utf-8')
        else:
            ahk = project / 'AHK'
            ahk_count, ahk_size = _copy_inputs(ahk, staged / 'AHK', '*.ahk', skip_main=True, remaining=(0, 0))
            main = ahk / 'Main.ahk'
            main_size = _allowed_file(main)
            if main_size + ahk_size > MAX_INPUT_BYTES:
                raise AnalysisError('Project AHK files exceed the analysis size limit')
            shutil.copyfile(main, staged / 'AutoHotkey_Main.AHK')
        profiles = staged / 'Hardware' / 'InputProfiles'
        shutil.copytree(DEFAULTS / 'input_profiles', profiles)
        layouts = project / 'Hardware' / 'Layouts'
        for folder in ('Keyboards','Mice'):
            dst = staged / 'Hardware' / 'Layouts' / folder
            dst.mkdir(parents=True)
            _copy_inputs(layouts / folder, dst, '*.json', remaining=(0, 0))
            # No v2-only synthetic hardware: an empty project has the SAME
            # original keyboard/mouse onboarding panels as an empty v1 project.
            # Default models remain in the shared immutable template catalog.
        # Diagnose duplicated IDs before the legacy subprocess. The original
        # parser correctly refuses ambiguous catalogs but its error was hidden
        # behind a Firefox iframe X-Frame-Options error. Display safe, useful
        # filenames without ever selecting one of two ambiguous identities.
        for category in ('Keyboards','Mice'):
            folder = staged / 'Hardware' / 'Layouts' / category
            seen = {}
            for candidate in sorted(folder.glob('*.json')):
                try:
                    data = json.loads(candidate.read_text(encoding='utf-8-sig'))
                except (ValueError, OSError, UnicodeError) as exc:
                    raise LayoutPreviewError('invalid_json', paths=(f'Hardware/Layouts/{category}/{candidate.name}',)) from exc
                identifier = data.get('id') if isinstance(data, dict) else None
                if not isinstance(identifier,str) or not identifier.strip():
                    raise LayoutPreviewError('missing_id', paths=(f'Hardware/Layouts/{category}/{candidate.name}',))
                earlier = seen.get(identifier.casefold())
                if earlier is not None:
                    raise LayoutPreviewError('duplicate_id', layout_id=identifier,
                        paths=(f'Hardware/Layouts/{category}/{earlier}',
                               f'Hardware/Layouts/{category}/{candidate.name}'))
                seen[identifier.casefold()] = candidate.name
        # Project-specific active device selection. Never read or write the
        # legacy private installation's Hardware/[Local]/active.ini.
        local_devices = project / 'Hardware' / '[Local]' / 'active.ini'
        if local_devices.exists() or local_devices.is_symlink():
            _allowed_file(local_devices)
            if local_devices.stat().st_size > 8192:
                raise AnalysisError('Project active-device settings are too large')
            staged_local = staged / 'Hardware' / '[Local]' / 'active.ini'
            staged_local.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(local_devices, staged_local)
        # The old parser may choose a fallback active device. Any such write
        # stays entirely in this temporary tree and is never sent upstream.
        result = Path(tmp) / 'analysis.json'
        flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
        try:
            config = configparser.ConfigParser()
            if not config.read(APP_ROOT / 'VERSION.ini', encoding='utf-8'):
                raise AnalysisError('Map version file unavailable')
            app_version = config.get('HotkeyMap', 'version')
            proc = subprocess.run([sys.executable, str(WORKER), str(parser / 'build_hotkey_map.py'), str(result), mode, info['name'], app_version],
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, timeout=75, creationflags=flags, check=False)
        except subprocess.TimeoutExpired as e:
            raise AnalysisError('The read-only parser exceeded its time limit') from e
        if not result.exists():
            raise AnalysisError('The read-only parser could not start')
        data = json.loads(result.read_text(encoding='utf-8'))
        if proc.returncode != 0 or not data.get('ok'):
            # No generated output or accidental private file contents leak to the browser.
            raise AnalysisError('Read-only analysis failed; check AHK sources and hardware layout JSON')
        if mode == 'preview':
            output = Path(tmp) / 'preview.html'
            if not output.exists() or output.stat().st_size > 14 * 1024 * 1024:
                raise AnalysisError('Preview output is missing or too large')
            from core.v1_keymap_preview import correct_keyboard_output_preview
            from core.visual_layers import inject_visual_layers
            return inject_visual_layers(correct_keyboard_output_preview(output.read_bytes()), pid)
        return data['summary']


def analyze_project(pid: str) -> dict:
    """AHK v1 legacy summary or strictly read-only AHK v2 source index."""
    from core.v2_source_analysis import analyze_v2_project
    pid = _id(pid)
    registry = _read_registry()
    entry = next((item for item in registry['projects'] if item['id'] == pid), None)
    if entry is None:
        raise AnalysisError('Unknown project')
    info = _project(entry)
    if info['state'] != 'ready':
        raise AnalysisError('Project is missing or invalid')
    if info['family'] == 'v2':
        report = analyze_v2_project(pid)
        from core.v2_keymap_outputs import preview_v2_keymap_outputs
        from core.project_transactions import TransactionError
        try:
            output_preview = preview_v2_keymap_outputs(pid)
            report['project']['keymap_outputs'] = output_preview['count']
            # These generated output hotkeys implement keymaps, NOT custom
            # user Hotkeys. Preserve the six-stat semantics of the v1 Map.
            if output_preview['linked']:
                report['project']['hotkeys'] = max(0,report['project']['hotkeys']-output_preview['count'])
        except TransactionError:
            # Unknown/manual source is not counted as zero: the reader cannot
            # claim that it understands arbitrary v2 KeymapsData definitions.
            report['project']['keymap_outputs'] = None
        # Use the original project's hardware/profile model for the *same*
        # native mappings tile as v1. No v2 AHK is passed to the v1 parser:
        # the common renderer reads only its own harmless staged templates.
        hardware = _staged_v1(pid, mode='summary', v2_projection=report)
        report['project']['native_mappings'] = hardware['native_mappings']
        _visual_output_summary(pid,report['project'],'v2')
        return report
    summary=_staged_v1(pid, mode='summary')
    _visual_output_summary(pid,summary,'v1')
    return summary


def _visual_output_summary(pid,summary,family):
    from core.visual_custom_outputs import inspect
    try:
        _,_,_,_,rows,_=inspect(pid,{'v2_index':family=='v2'})
    except (ProjectError,OSError,ValueError):
        return
    if rows:
        summary['hotkeys']=max(0,summary['hotkeys']-len(rows))
        if summary.get('keymap_outputs') is not None:summary['keymap_outputs']+=len(rows)


def render_project_preview(pid: str) -> bytes:
    """Return unchanged legacy Map HTML from a disposable project-only build.

    Rendered inside a sandboxed, opaque-origin iframe. All legacy protocol
    actions are intercepted; only allowlisted project operations may
    be sent by message to the project-aware parent, which checks real AHK v1.
    """
    return _project_projection(pid, 'preview')


def helper_hotkeys(pid: str, *, with_sources=False) -> list:
    """Same staged inputs as Map, without the HTML or editor payload."""
    rows = _project_projection(pid, 'helper')
    return rows if with_sources else [row[:4] for row in rows]


def _project_projection(pid, mode):
    pid = _id(pid)
    entry = next((item for item in _read_registry()['projects'] if item['id'] == pid), None)
    if entry is None:
        raise AnalysisError('Unknown project')
    info = _project(entry)
    if info['state'] != 'ready':
        raise AnalysisError('Project is missing or invalid')
    if info['family'] == 'v2':
        from core.v2_source_analysis import analyze_v2_project
        from core.v2_hotstring_writer import preview_v2_managed_hotstrings
        from core.v2_hotkey_contract import preview_v2_managed_hotkeys
        from core.v2_keymap_outputs import preview_v2_keymap_outputs
        from core.project_transactions import TransactionError
        report = analyze_v2_project(pid)
        # E3-R3: browse the REAL v2 AHK tree before building the disposable
        # legacy-compatible renderer. The staged v1 templates are never v2 files.
        from core.shared_e3r3_browser import preview_tree
        report['ahkmap_browser_tree'] = preview_tree(_folder(entry))
        from core.v2_file_hotkeys import preview_targets
        report['v2_file_targets'] = preview_targets(pid)
        from core.v2_static_source_edit import preview_static_entries
        report['v2_static_editable'] = preview_static_entries(pid,report)
        from core.v2_standard_modifiers import preview_v2_standard_modifiers
        try:
            report['managed_standard_modifiers'] = preview_v2_standard_modifiers(pid)
        except TransactionError:
            # A manual or damaged managed file is not silently adopted.
            report['managed_standard_modifiers'] = None
        # C64: backend foundation only. UI remains protected until a complete
        # custom-layer create/delete editor exists (no v1 state adoption).
        from core.v2_custom_layers import preview_v2_custom_layers
        try:
            report['managed_custom_layers'] = preview_v2_custom_layers(pid)
        except TransactionError:
            report['managed_custom_layers'] = None
        # C68: backend-only canonical output inventory; the original
        # graphical editor stays protected until a full ACK/identity bridge.
        from core.v2_custom_outputs import preview_v2_custom_outputs
        try:
            report['managed_custom_outputs'] = preview_v2_custom_outputs(pid)
        except TransactionError:
            report['managed_custom_outputs'] = None
        # Retired blocker: no repair or policy editor in the current model.
        from core.v2_virtual_inputs import preview_v2_virtual_inputs
        try:
            report['managed_virtual_inputs'] = preview_v2_virtual_inputs(pid)
        except TransactionError:
            report['managed_virtual_inputs'] = None
        try:
            report['managed_outputs'] = preview_v2_keymap_outputs(pid)
        except TransactionError:
            report['managed_outputs'] = None
        # The original Map can display every indexed v2 source, but may edit
        # ONLY canonical, writer-owned hotstrings. A broken/manual managed file
        # disables this narrow editor without disabling the read-only Map.
        try:
            report['managed_hotstrings'] = preview_v2_managed_hotstrings(pid)
        except TransactionError:
            report['managed_hotstrings'] = None
        try:
            report['managed_hotkeys'] = preview_v2_managed_hotkeys(pid)
        except TransactionError:
            report['managed_hotkeys'] = None
        from core.external_snippets import preview_sources
        root=_folder(entry)
        main_raw=(root/'AHK/Main.ahk').read_bytes()
        report['snippet_main_sha256']=hashlib.sha256(main_raw).hexdigest()
        from core.project_transactions import hotstring_base
        try:
            report['hotstrings_base']=hotstring_base(root)
        except TransactionError:
            report['hotstrings_base']=None
        report['v2_file_hotkey_state']={
            'main_sha256':report['snippet_main_sha256'],
            'writable':not (report['project']['not_indexed'] or report['truncated'] or report['diagnostics_truncated'])}

        from core.external_snippets import preview_manual_base
        report['manual_base_snippets']=(preview_manual_base(root,main_raw,report)
            if report.get('managed_hotstrings',{} ) and report['managed_hotstrings']['writable']
            and not report['managed_hotstrings']['legacy_migration_pending'] else None)
        report['external_snippets']=preview_sources(root,main_raw,
            [e['file'] for e in report['bindings'] if e['kind']=='hotstring'],'v2')
        return _staged_v1(pid, mode=mode, v2_projection=report)
    return _staged_v1(pid, mode=mode)
