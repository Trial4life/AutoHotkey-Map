"""Bounded, read-only AHK v2 source index for Step 05.

Recognises only literal local #Include, static :: definitions and #HotIf context.
Not a compiler, execution check, generic parser, or editable source of truth.
All source reads stay inside the requested project's AHK directory.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import stat

from project_store import ProjectError, _id, _read_registry, _folder, _project
from core.v2_layer_inventory import inventory
from core.v2_output_identity import HOTKEY_LITERAL_EXPR

MAX_FILES = 128
MAX_TOTAL = 12 * 1024 * 1024
MAX_EACH = 2 * 1024 * 1024
MAX_DEPTH = 16
MAX_BINDINGS = 4096
HOTKEY = re.compile(r'^\s*(?P<key>[~*$<>^!+#]*(?:[\w\d]+|'+HOTKEY_LITERAL_EXPR+r')(?:\s*&\s*(?:[\w\d]+|'+HOTKEY_LITERAL_EXPR+r'))?(?:\s+Up)?)::(?:\s|$|\{|[^:])', re.UNICODE | re.IGNORECASE)
HOTSTRING = re.compile(r'^\s*:(?P<options>[A-Za-z0-9?*]*):(?P<trigger>[^:\r\n]{1,120})::(?P<rhs>.*)$')
INCLUDE = re.compile(r'^\s*#Include\s+(?P<path>[^;\r\n]+)', re.IGNORECASE)
INCLUDE_AGAIN = re.compile(r'^\s*#IncludeAgain\b', re.IGNORECASE)
LEGACY_IF = re.compile(r'^\s*#If(?:WinActive|WinExist|WinNotActive|WinNotExist)?\b', re.IGNORECASE)
HOTIF = re.compile(r'^\s*#HotIf(?:\s+(?P<context>.+?))?\s*$', re.IGNORECASE)
DYNAMIC = re.compile(r'^\s*(?:Hotkey|Hotstring|HotIf)\s*\(', re.IGNORECASE)


def _regular(path: Path, root: Path) -> bytes:
    if not path.is_relative_to(root):
        raise ProjectError('v2 analysis cannot read outside project AHK')
    for parent in (path, *list(path.parents)[:len(path.relative_to(root).parts)]):
        if parent == root.parent:
            break
        if parent.is_symlink() or getattr(parent, 'is_junction', lambda: False)():
            raise ProjectError('v2 analysis rejects symbolic links')
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_EACH:
            raise ProjectError('Unsupported v2 source file or size')
        with path.open('rb') as reader:
            data = reader.read(MAX_EACH + 1)
        if len(data) > MAX_EACH:
            raise ProjectError('v2 source exceeds size limit')
        return data
    except FileNotFoundError as exc:
        raise ProjectError('A required local v2 source does not exist') from exc


def _local_include(value: str, root: Path, current: Path | None=None) -> Path | None:
    # Do not guess environment expansion, variable expressions, wildcards,
    # optional includes, absolute paths or anything outside project AHK.
    value = value.strip().strip('\"\'')
    root_base=root
    prefix = '%A_ScriptDir%\\'
    if value.lower().startswith(prefix.lower()):
        value = value[len(prefix):]
    else:
        if current is None:return None
        root_base=current.parent
    if value.lower().startswith(prefix.lower()):return None
    parts = value.replace('/', '\\').split('\\')
    if not parts or any(part in ('', '.', '..') or ':' in part or '%' in part or '*' in part
                        for part in parts):
        return None
    if parts[-1].lower().endswith('.ahk') is False:
        return None
    path = root_base.joinpath(*parts)
    if not path.is_relative_to(root):
        return None
    return path


def analyze_v2_project(project_id: str) -> dict:
    pid = _id(project_id)
    registry = _read_registry()
    entry = next((p for p in registry['projects'] if p['id'] == pid), None)
    if entry is None:
        raise ProjectError('Unknown project')
    meta = _project(entry)
    if meta['state'] != 'ready' or meta['family'] != 'v2':
        raise ProjectError('Only ready AHK v2 projects can use the v2 index')
    folder = _folder(entry)
    if folder.is_symlink() or getattr(folder, 'is_junction', lambda: False)():
        raise ProjectError('Symbolic links are not supported')
    root = folder / 'AHK'
    if root.is_symlink() or getattr(root, 'is_junction', lambda: False)():
        raise ProjectError('Symbolic links are not supported')
    visited: set[Path] = set()
    stack: set[Path] = set()
    entries: list[dict] = []
    unsupported: list[dict] = []
    total = 0
    source_initial_contexts={}; source_contexts={}

    # The source index deliberately does not attempt to evaluate #HotIf.
    # Source lines are read in include order, but this first increment is a
    # conservative inventory, not a full AHK preprocessor.
    def read(path: Path, depth: int, scope: str) -> str:
        nonlocal total
        if depth > MAX_DEPTH:
            raise ProjectError('v2 local include depth exceeded')
        if path in stack:
            raise ProjectError('Cyclic local v2 #Include')
        if path in visited:
            return scope  # normal #Include is idempotent for this index
        if len(visited) >= MAX_FILES:
            raise ProjectError('Too many linked v2 sources')
        source = _regular(path, root)
        total += len(source)
        if total > MAX_TOTAL:
            raise ProjectError('v2 source inventory too large')
        try:
            text = source.decode('utf-8-sig')
        except UnicodeDecodeError as exc:
            raise ProjectError('v2 source is not UTF-8') from exc
        visited.add(path)
        stack.add(path)
        relative = path.relative_to(folder).as_posix()
        source_initial_contexts[relative]=scope
        source_contexts[relative]=[]
        # C56: a verified writer-owned virtual source emits paired wildcard
        # Down/Up labels. The static index cannot model those labels as user
        # hotkeys; validate its exact bytes instead of claiming an incomplete
        # source inventory or hiding a hand-edited source.
        if relative == 'AHK/Features/MapPhysicalAliases.ahk':
            from core.physical_layer_bridge import parse
            parse(source,'v2')
            stack.remove(path)
            return scope
        if relative == 'AHK/Features/MapNativeRemaps.ahk':
            from core.native_remaps import parse
            try:parse(source,'v2')
            except ProjectError:pass  # retain manually modified source in ordinary inventory
            else:
                stack.remove(path)
                return scope
        if relative == 'AHK/Features/MapV2VirtualInputs.ahk':
            from core.v2_virtual_inputs import parse_v2_virtual_source
            parse_v2_virtual_source(source)
            stack.remove(path)
            return scope
        # C58: the managed Shift/Ctrl engine is runtime infrastructure,
        # not a set of user hotkeys. Verify byte-for-byte ownership before
        # omitting its synthetic Down/Up handlers from counts and collisions.
        if relative == 'AHK/Features/MapV2Modifiers.ahk':
            from core.v2_standard_modifiers import parse_v2_modifiers
            parse_v2_modifiers(source)
            stack.remove(path)
            return scope
        # C64: only byte-exact canonical custom-layer runtime is excluded.
        # A hand-edited or unknown source must never be silently counted as
        # managed, and cannot become eligible for a writer transaction.
        if relative == 'AHK/Features/MapV2CustomLayers.ahk':
            from core.v2_custom_layers import parse_v2_custom_layers
            parse_v2_custom_layers(source)
            stack.remove(path)
            return scope
        # C70: the bounded generated blocker is runtime infrastructure,
        # never a list of manually editable user hotkeys. Canonical ownership
        # must be byte-exact before excluding its wildcard hook variants.
        if relative == 'AHK/Features/MapV2CustomBlock.ahk':
            from core.v2_custom_block import parse_v2_custom_block_source
            parse_v2_custom_block_source(source)
            stack.remove(path)
            return scope
        # C68: custom output hotkeys retain their contextual index entries,
        # but only after canonical byte-exact ownership has been verified.
        if relative == 'AHK/Features/MapV2CustomOutputs.ahk':
            from core.v2_custom_outputs import parse_v2_custom_outputs
            parse_v2_custom_outputs(source)
        multiline_comment = False
        continuation=False
        include_dir_changed=False
        try:
            for line_number, line in enumerate(text.splitlines(), 1):
                stripped = line.strip()
                if multiline_comment:
                    if stripped.startswith('*/'):
                        multiline_comment = False
                    continue
                if continuation:
                    if stripped.startswith(')'):continuation=False
                    continue
                if re.match(r'^\(\s*(?:$|(?:LTrim|RTrim|Join|Comments)\b)',stripped,re.I):
                    continuation=True;continue
                if stripped.startswith('/*'):
                    multiline_comment = not stripped.endswith('*/')
                    continue
                if not stripped or stripped.startswith(';'):
                    continue
                conditional = HOTIF.match(line)
                if conditional:
                    from core.v2_include_operations import _ahk_executable_line
                    value=HOTIF.match(_ahk_executable_line(line)[0].rstrip())
                    scope = ((value.group('context') if value else conditional.group('context')) or '').strip()
                    if scope:source_contexts[relative].append(scope)
                    continue
                # These directives change what code is reachable, but are not
                # supported by this intentionally bounded v2 index. Never
                # silently report a complete inventory in their presence.
                if INCLUDE_AGAIN.match(line):
                    unsupported.append({'file':relative,'line':line_number,'kind':'repeat_include'})
                    continue
                if LEGACY_IF.match(line):
                    unsupported.append({'file':relative,'line':line_number,'kind':'legacy'})
                    continue
                include = INCLUDE.match(line)
                if include:
                    operand=include.group('path')
                    target = _local_include(operand, root, None if include_dir_changed else path)
                    if target is None and not operand.strip().strip('\"\'').lower().endswith('.ahk'):
                        include_dir_changed=True
                    if target is None:
                        unsupported.append({'file': relative, 'line': line_number, 'kind': 'include'})
                    elif not target.exists():
                        unsupported.append({'file': relative, 'line': line_number, 'kind': 'missing_include'})
                    else:
                        scope = read(target, depth + 1, scope)
                    continue
                hk = HOTKEY.match(line)
                if hk:
                    entries.append({'kind':'hotkey', 'trigger':hk.group('key'),
                                    'context':scope, 'file':relative, 'line':line_number})
                    continue
                hs = HOTSTRING.match(line)
                if hs:
                    entries.append({'kind':'hotstring', 'trigger':hs.group('trigger'),
                                    'options':hs.group('options'), 'rhs':hs.group('rhs')[:300],
                                    'context':scope, 'file':relative, 'line':line_number})
                    continue
                if re.match(r'^\s*#Include\b', line, re.IGNORECASE):
                    unsupported.append({'file':relative,'line':line_number,'kind':'include'})
                elif DYNAMIC.match(line):
                    unsupported.append({'file':relative,'line':line_number,'kind':'dynamic'})
                elif '::' in stripped and not stripped.startswith(('"', "'")) and not stripped.startswith('('):
                    # We deliberately do not invent trigger syntax for forms
                    # beyond the conservative static subset.
                    unsupported.append({'file':relative,'line':line_number,'kind':'unrecognized'})
        finally:
            stack.remove(path)
        return scope

    read(root / 'Main.ahk', 0, '')
    # The public "AHK files" tile counts every script in the project, not
    # merely linked sources. Reject junctions/symlinks rather than traversing
    # untrusted directory structures. The linked source list remains separate.
    all_scripts = 0
    for directory, dirs, files in os.walk(root, followlinks=False):
        current = Path(directory)
        for name in dirs:
            child = current / name
            if child.is_symlink() or getattr(child, 'is_junction', lambda: False)():
                raise ProjectError('Unsafe v2 directory in source inventory')
        for name in files:
            if not name.lower().endswith('.ahk'):
                continue
            child = current / name
            if child.is_symlink() or getattr(child, 'is_junction', lambda: False)() or not stat.S_ISREG(child.lstat().st_mode):
                raise ProjectError('Unsafe v2 script in source inventory')
            all_scripts += 1
            if all_scripts > 2000:
                raise ProjectError('Too many AHK files for the v2 inventory')
    # Exact static duplicates only: never guess dynamic #HotIf equivalence.
    seen: set[tuple[str, str, str]] = set()
    duplicates = 0
    for entry in entries:
        if entry['kind'] != 'hotkey':
            continue
        signature = (entry['kind'], entry['trigger'].casefold(), entry['context'].strip())
        if signature in seen:
            duplicates += 1
        else:
            seen.add(signature)
    return {'project': {'family': 'v2', 'hotkeys':sum(e['kind']=='hotkey' for e in entries),
                        'hotstrings':sum(e['kind']=='hotstring' for e in entries),
                        'files':all_scripts, 'linked_files':len(visited),
                        'snippets':sum(e['kind']=='hotstring' for e in entries),
                        'keymap_outputs':None, 'exact_duplicates':duplicates,
                        'not_indexed':len(unsupported)},
            'sources': sorted(path.relative_to(folder).as_posix() for path in visited),
            'source_contexts':source_contexts,'source_initial_contexts':source_initial_contexts,
            'bindings':entries[:MAX_BINDINGS], 'truncated':len(entries)>MAX_BINDINGS,
            'layer_inventory':inventory(entries),
            'diagnostics':unsupported[:50], 'diagnostics_truncated':len(unsupported)>50}
