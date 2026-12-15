"""Step 05.D1-D8: bounded AHK v2 *user* #Include upload/link/unlink.

Reuses the existing Step 04 wizard, never the v1.1 include writer.
D6 extends the bounded static graph to Hotkeys/Apps -> Lib -> Lib; D7
adds hash-pinned static Resources references without rewriting source files; D8
audit hardens comment/string scanning and exact-case local dependency lookup,
rejecting cycles, third-hop edges, dynamic/remote includes and unsafe sources.
AppsStandalone and historical Lib-copy backend mode never insert #Include. Manual sources stay manual: the
writer owns only its canonical self-delimited lines in Main, never .ahk files.
The caller is serialized by the authenticated shell project lock.
"""
from __future__ import annotations

import base64
import binascii
import re
import os
import subprocess
from pathlib import Path

from core.project_transactions import (TransactionError, _path, commit_validated, sha256)
from core.v2_interpreter import validate_v2_staged_main, resolve_v2_executable
from core.v2_source_analysis import analyze_v2_project
from project_store import _id, _read_registry, _project, _folder
from core.v1_include_operations import (SIMPLE, RESOURCE_SIMPLE, _file_info, _lines,
                                       MAX_UPLOAD, MAX_UPLOAD_BYTES, MAX_SOURCE_SIZE)

MAIN = 'AHK/Main.ahk'
BEGIN = '; BEGIN AUTOHOTKEY MAP V2 USER INCLUDES'
END = '; END AUTOHOTKEY MAP V2 USER INCLUDES'
HASH = re.compile(r'[0-9a-f]{64}\Z')
DIRECT = re.compile(r'#Include %A_ScriptDir%\\(Hotkeys|Apps|Lib)\\([A-Za-z0-9][A-Za-z0-9_-]{0,78}\.ahk)\Z', re.I)
DIRECTIVE = re.compile(r'^\s*#([a-z][a-z0-9]*)\b', re.I)
MANAGED_NAME = re.compile(r'(?:MapV2[A-Za-z0-9_-]*|Snippets|Hotstrings)\.ahk\Z', re.I)
MAX_FILES = 2000
MAX_SCAN_BYTES = 64 * 1024 * 1024
MAX_SELECTED = 19
# A canonical, non-optional, absolute-to-project static edge. Relative paths,
# library lookup names, variables other than A_ScriptDir and traversal fail closed.
LIB_EDGE = re.compile(r'^\s*#Include\s+%A_ScriptDir%\\Lib\\([A-Za-z0-9][A-Za-z0-9_-]{0,78}\.ahk)\s*(?:;[^\r\n]*)?$', re.I)
MAX_LIB_EDGES = 12
MAX_GRAPH_NODES = 40
MAX_GRAPH_EDGES = 64
MAX_GRAPH_BYTES = 8 * 1024 * 1024
MAX_GRAPH_LIB_DEPTH = 2
# D7: only literal project-local Resources arguments to these v2 functions.
# A_ScriptDir points to AHK/, hence the single \..\Resources directory ascent.
RESOURCE_CALL = re.compile(r'\b(?:FileRead|IniRead|FileExist|FileGetSize|FileGetTime|FileGetAttrib)\s*\(', re.I)
RESOURCE_ARG = re.compile(r'^A_ScriptDir\s*"\\\.\.\\Resources\\([A-Za-z0-9][A-Za-z0-9_-]{0,78}\.(?:png|jpe?g|gif|bmp|ico|txt|ini|json))"$', re.I)
MAX_RESOURCE_REFS = 40


def _ahk_executable_line(line: str) -> tuple[str, str]:
    """Return code before an AHK line comment, and a mask of executable tokens.

    AHK v2 accepts single/double-quoted strings, doubled quote escapes and
    backtick escapes. A textual `FileRead(` *inside* one of those strings or a
    trailing comment is not a source dependency. Keep the full code for the
    narrow literal-argument parser, but mask strings for call-site detection.
    This is NOT a general AutoHotkey tokenizer or expression evaluator.
    """
    visible = []
    i = 0
    quoted = None
    while i < len(line):
        ch = line[i]
        if quoted:
            if ch == '`' and i + 1 < len(line):
                visible.extend((' ', ' ')); i += 2; continue
            if ch == quoted:
                if i + 1 < len(line) and line[i + 1] == quoted:
                    visible.extend((' ', ' ')); i += 2; continue
                quoted = None
            visible.append(' ')
        elif ch in ('"', "'"):
            quoted = ch
            visible.append(' ')
        elif ch == ';' and (i == 0 or line[i - 1].isspace()):
            return line[:i], ''.join(visible)
        else:
            visible.append(ch)
        i += 1
    return line, ''.join(visible)


def _exact_existing_file(root: Path, relative: str, *, missing: str) -> tuple[bytes, str]:
    """Resolve local dependencies by exact spelling on case-insensitive Windows.

    pathlib's target.name merely reflects the requested spelling, not the
    directory entry's actual spelling. Wrong-case Resources/Lib references
    must not silently resolve to a different source on Windows. Reject
    ambiguous case-folded names on case-sensitive developer machines too.
    Symlink/junction checks still come from the shared _path guard.
    """
    target = _path(root, relative)
    folder = root
    for component in Path(relative).parts:
        if not folder.is_dir():
            _fail(missing)
        try:
            matches = [item.name for item in folder.iterdir()
                       if item.name.casefold() == component.casefold()]
        except OSError:
            _fail(missing)
        if len(matches) != 1 or matches[0] != component:
            _fail(missing if not matches else 'unsafe_path')
        folder = folder / component
    if not target.is_file():
        _fail(missing)
    return _file_info(target)


def _static_resource_refs(raw: bytes, relative: str) -> set[str]:
    """Recognize only supported *executable* literal Resources arguments.

    Do not infer dependencies from comments, strings, or dynamic expressions.
    Unsupported expressions mentioning Resources in a supported function
    still fail closed. AHK /Validate remains the final syntax authority.
    """
    result = set()
    try:
        source = raw.decode('utf-8-sig')
    except UnicodeError:
        _fail('source')
    in_block = False
    for line in source.splitlines():
        cleaned = line.strip()
        if cleaned.startswith('/*'):
            in_block = '*/' not in cleaned
            continue
        if in_block:
            if '*/' in cleaned:
                in_block = False
            continue
        if not cleaned or cleaned.startswith(';'):
            continue
        code, executable = _ahk_executable_line(line)
        for call in RESOURCE_CALL.finditer(executable):
            tail = code[call.end():]
            argument = re.split(r'[,)]', tail, maxsplit=1)[0].strip()
            if not re.search(r'\bResources\b', argument, re.I):
                continue
            m = RESOURCE_ARG.fullmatch(argument)
            if not m:
                _fail('resource_path')
            result.add('Resources/' + m.group(1))
            if len(result) > MAX_RESOURCE_REFS:
                _fail('dependency')
    return result


def _verify_resource_refs(root: Path, names: set[str], staged: dict[str, bytes] | None = None) -> dict[str, str]:
    """Require same-case, regular, non-symlinked resources; pin existing SHA."""
    staged = {} if staged is None else staged
    pins = {}
    if len(names) > MAX_RESOURCE_REFS:
        _fail('dependency')
    for rel in sorted(names, key=str.casefold):
        if rel in staged:
            raw = staged[rel]
        else:
            raw, digest = _exact_existing_file(root, rel, missing='missing_resource')
            pins[rel] = digest
        if not RESOURCE_SIMPLE.fullmatch(Path(rel).name) or not _resource_safe(Path(rel).name, raw):
            _fail('resource_path')
    return pins



class V2IncludeError(TransactionError):
    pass


def _fail(reason: str):
    # Stable error codes are translated by the shared wizard (all 11 locales).
    raise V2IncludeError('V2D1_' + reason)


def _root(pid: str) -> Path:
    # Family and registered-project authorization are never inferred from the
    # selected UI card. Do not expose the v1 writer through these routes.
    pid = _id(pid)
    entry = next((x for x in _read_registry()['projects'] if x['id'] == pid), None)
    if entry is None or _project(entry).get('state') != 'ready' or _project(entry).get('family') != 'v2':
        _fail('family')
    path = _folder(entry)
    if path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
        _fail('unsafe_path')
    return path


def _source_safe(raw: bytes, name: str, *, allow_lib_edges: bool = False) -> bool:
    """Preflight only, NOT a v2 parser; /Validate remains authoritative.

    Only exact one-hop local Lib includes are allowed for linked Hotkeys/Apps
    from D4; #HotIf is permitted and neutralized after a linked source. Reject other
    compiler directives conservatively rather than assuming v1 equivalence.
    """
    if not raw or len(raw) > MAX_SOURCE_SIZE or b'\x00' in raw:
        return False
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeError:
        return False
    if MANAGED_NAME.fullmatch(name):
        return False
    block_comment = False
    edges = 0
    for line in text.splitlines():
        s = line.strip()
        if block_comment:
            if '*/' in s:
                block_comment = False
            continue
        if s.startswith('/*'):
            block_comment = '*/' not in s
            continue
        if not s or s.startswith(';'):
            continue
        match = DIRECTIVE.match(line)
        if match:
            d = match.group(1).lower()
            # #Requires only for the actual v2 family; rejects v1 sources.
            if d == 'requires':
                if not re.fullmatch(r'\s*#Requires\s+AutoHotkey\s+v2(?:\.\d+)*\+?(?:\s*;.*)?\s*', line, re.I):
                    return False
            elif d == 'hotif':
                if '\x00' in line or len(line) > 2048:
                    return False
            elif d == 'include' and allow_lib_edges and LIB_EDGE.fullmatch(line):
                edges += 1
                if edges > MAX_LIB_EDGES:
                    return False
            else:
                return False
        # Explicitly catch the legacy directive family even when it starts
        # with a different token than a well-formed AHK directive.
        if re.match(r'^\s*#If(?:Win\w*)?\b', line, re.I):
            return False
    return True



def _local_lib_edges(raw: bytes) -> tuple[str, ...]:
    """Parse already-prefiltered canonical one-hop Lib includes, preserving spelling.

    Each referenced file must be a *simple function-only* Lib source. A missing
    file, symlink, nested directive or stale dependency is never tolerated.
    """
    text = raw.decode('utf-8-sig')
    edges = []
    for line in text.splitlines():
        if re.match(r'^\s*#Include\b', line, re.I):
            m = LIB_EDGE.fullmatch(line)
            if not m:
                _fail('dependency')
            relative = 'AHK/Lib/' + m.group(1)
            if relative.casefold() in {p.casefold() for p in edges}:
                _fail('dependency')
            edges.append(relative)
    if len(edges) > MAX_LIB_EDGES:
        _fail('dependency')
    return tuple(edges)


def _lib_function_safe(raw: bytes, name: str, *, require_same_name: bool = False) -> bool:
    """Bounded AHK v2 explicit function-library preflight.

    Intentionally rejects nested directives, hotkeys, unverified global
    executable statements and complex lexical forms. /Validate on a staged
    Main is still authoritative; this is NOT a complete AHK v2 parser.
    """
    if not _source_safe(raw, name) or not SIMPLE.fullmatch(name):
        return False
    try:
        source = raw.decode('utf-8-sig')
    except UnicodeError:
        return False
    declarations = _library_declarations(source)
    stem = name[:-4]
    if require_same_name and not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', stem):
        return False
    return bool(declarations and (not require_same_name or stem.casefold() in {x.casefold() for x in declarations}))


def _library_declarations(source: str, *, leading_includes: bool = False) -> list[str] | None:
    """One bounded scan for structure and outer function names (not if/while)."""
    depth = 0
    header_pending = False
    names = []
    header = re.compile(r'([A-Za-z_][A-Za-z0-9_]*)\s*\([^()\r\n]*\)\s*(\{)?\s*(?:;.*)?')
    for line in source.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(';'):
            continue
        if leading_includes and not names and LIB_EDGE.fullmatch(line):
            continue
        if stripped.startswith(('#', '/*', '*/', '(')) or '::' in stripped:
            return None
        if depth == 0:
            if header_pending:
                if not re.fullmatch(r'\{\s*(?:;.*)?', stripped):
                    return None
                header_pending = False
                depth = 1
                continue
            match = header.fullmatch(stripped)
            if not match or match[1].casefold() in {'if', 'while', 'for', 'loop', 'switch', 'catch', 'try', 'return', 'else', 'until'}:
                return None
            if match[2] and re.search(r'["`]', stripped):
                return None
            names.append(match[1])
            header_pending = not match[2]
            depth = 0 if header_pending else 1
            continue
        # Keep the existing conservative restriction on ambiguous string braces.
        if re.search(r'["`\']', stripped) and ('{' in stripped or '}' in stripped):
            return None
        code = stripped.split(';', 1)[0]
        depth += code.count('{') - code.count('}')
        if depth < 0 or (depth == 0 and code.strip() != '}'):
            return None
    return names if names and depth == 0 and not header_pending else None


def _lib_auto_safe(raw: bytes, name: str) -> bool:
    """D2 historical name-convention subset; NOT auto-loaded in AHK v2."""
    return _lib_function_safe(raw, name, require_same_name=True)


def _lib_explicit_safe(raw: bytes, name: str) -> bool:
    return _lib_function_safe(raw, name)



def _lib_graph_safe(raw: bytes, name: str) -> bool:
    """D6: function-only Lib with optional *leading* canonical local Lib includes.

    Do not change D3/D4's strict _lib_explicit_safe contract; nested Lib
    sources are accepted only through this graph-aware entry point. Includes
    must appear before the first declaration and may not inject hotkeys,
    global executable code, directives or non-local paths.
    """
    if _lib_explicit_safe(raw, name):
        return True
    if not _source_safe(raw, name, allow_lib_edges=True):
        return False
    text = raw.decode('utf-8-sig')
    remainder = []
    code_seen = False
    edges = 0
    for line in text.splitlines(keepends=True):
        clean = line.rstrip('\r\n')
        if re.match(r'^\s*#Include\b', clean, re.I):
            if code_seen or not LIB_EDGE.fullmatch(clean):
                return False
            edges += 1
            # Preserve line structure to avoid fabricating a new declaration.
            remainder.append('\n')
        else:
            if clean.strip() and not clean.lstrip().startswith(';'):
                code_seen = True
            remainder.append(line)
    if not 1 <= edges <= MAX_LIB_EDGES:
        return False
    try:
        _local_lib_edges(raw)  # duplicate include names are not permitted
    except V2IncludeError:
        return False
    return _lib_explicit_safe(''.join(remainder).encode('utf-8'), name)


def _managed_graph(root: Path, links: set[str], staged: dict[str, bytes] | None = None,
                   *, resource_refs: set[str] | None = None):
    """Resolve all writer-managed roots plus <=2 static Lib edges.

    Returns (pinned_existing, reachable_library_paths, indirectly_referenced).
    Every existing graph file is SHA-pinned until the transaction commits.
    Traversal never follows a symlink/junction, absolute path, traversal or
    non-canonical edge. DAG sharing is accepted; cycles fail before /Validate.
    """
    staged = {} if staged is None else staged
    pinned: dict[str, str] = {}
    libraries: set[str] = set()
    indirect: set[str] = set()
    loaded: dict[str, bytes] = {}
    edge_counter = 0
    size = 0

    def content(relative: str) -> bytes:
        nonlocal size
        if relative in loaded:
            return loaded[relative]
        if len(loaded) >= MAX_GRAPH_NODES:
            _fail('dependency')
        if relative in staged:
            blob = staged[relative]
        else:
            blob, digest = _exact_existing_file(root, relative, missing='dependency')
            pinned[relative] = digest
        size += len(blob)
        if size > MAX_GRAPH_BYTES:
            _fail('dependency')
        loaded[relative] = blob
        if resource_refs is not None:
            resource_refs.update(_static_resource_refs(blob, relative))
            if len(resource_refs) > MAX_RESOURCE_REFS:
                _fail('dependency')
        return blob

    def lib_visit(relative: str, depth: int, ancestors: frozenset[str]):
        nonlocal edge_counter
        if relative in ancestors:
            _fail('graph_cycle')
        if depth > MAX_GRAPH_LIB_DEPTH:
            _fail('graph_depth')
        blob = content(relative)
        if not _lib_graph_safe(blob, Path(relative).name):
            _fail('dependency')
        libraries.add(relative)
        for edge in _local_lib_edges(blob):
            edge_counter += 1
            if edge_counter > MAX_GRAPH_EDGES:
                _fail('dependency')
            indirect.add(edge)
            lib_visit(edge, depth + 1, ancestors | {relative})

    for parent in sorted(links, key=str.casefold):
        if parent.startswith('AHK/Lib/'):
            lib_visit(parent, 1, frozenset())
        elif parent.startswith(('AHK/Hotkeys/', 'AHK/Apps/')):
            blob = content(parent)
            if not _source_safe(blob, Path(parent).name, allow_lib_edges=True):
                _fail('source')
            for dep in _local_lib_edges(blob):
                edge_counter += 1
                if edge_counter > MAX_GRAPH_EDGES:
                    _fail('dependency')
                indirect.add(dep)
                lib_visit(dep, 1, frozenset())
        else:
            _fail('unsafe_path')
    return pinned, libraries, indirect


# The D4 renderer sorted paths alphabetically (Apps, Hotkeys, Lib). Old
# source-owned regions retain that *execution order* on migration. Fresh D5
# regions follow the user's requested Lib -> Hotkeys -> Apps sections.
CATEGORY_ORDER = ('Lib', 'Hotkeys', 'Apps')
LEGACY_CATEGORY_ORDER = ('Apps', 'Hotkeys', 'Lib')
SEPARATOR = '; ' + '=' * 76
CATEGORY_TITLES = {
    'Lib': '; LIBRARIES / SHARED FUNCTIONS',
    'Hotkeys': '; GLOBAL / CONTEXTUAL HOTKEYS',
    'Apps': '; APPLICATION-SPECIFIC HOTKEYS',
}


def _managed_lines_legacy(paths: list[str], eol: str) -> str:
    """Byte-identical D4 region, used ONLY for recognizing older ownership."""
    lines = [BEGIN, '#HotIf']
    for relative in sorted(paths, key=str.casefold):
        parts = relative.split('/')
        if len(parts) != 3 or parts[0] != 'AHK' or parts[1] not in CATEGORY_ORDER or not SIMPLE.fullmatch(parts[2]):
            _fail('unsafe_path')
        lines.extend(['#Include %A_ScriptDir%\\' + parts[1] + '\\' + parts[2], '#HotIf'])
    lines.append(END)
    return eol.join(lines) + eol


def _managed_lines(paths: list[str], eol: str, *, order: tuple[str, ...] = CATEGORY_ORDER) -> str:
    """Canonical D5 grouped writer-owned region; no external source edits."""
    if order not in (CATEGORY_ORDER, LEGACY_CATEGORY_ORDER):
        _fail('main_markers')
    grouped = {group: [] for group in CATEGORY_ORDER}
    for relative in paths:
        parts = relative.split('/')
        if len(parts) != 3 or parts[0] != 'AHK' or parts[1] not in grouped or not SIMPLE.fullmatch(parts[2]):
            _fail('unsafe_path')
        grouped[parts[1]].append(parts[2])
    lines = [BEGIN, '#HotIf']
    for group in order:
        if not grouped[group]:
            continue
        lines.extend((SEPARATOR, CATEGORY_TITLES[group], SEPARATOR))
        for name in sorted(grouped[group], key=str.casefold):
            lines.extend(('#Include %A_ScriptDir%\\' + group + '\\' + name, '#HotIf'))
    lines.append(END)
    return eol.join(lines) + eol


def _managed_region_kind(actual: str, paths: set[str], eol: str) -> str:
    """Only exact D4 or D5 canonical blocks confer ownership."""
    if actual == _managed_lines_legacy(list(paths), eol):
        return 'd4'
    if actual == _managed_lines(list(paths), eol, order=CATEGORY_ORDER):
        return 'grouped'
    if actual == _managed_lines(list(paths), eol, order=LEGACY_CATEGORY_ORDER):
        return 'grouped_legacy_order'
    _fail('main_markers')


# The other v2 writers append these includes AFTER the D-managed block.
# D8 required END at EOF; that incorrectly made a legitimate combined project
# unreadable as soon as a Map writer appended its own feature. Accept only
# exact, paired, known Map writer include lines in that trailing region.
V2_WRITER_SUFFIX_INCLUDES = frozenset({
    '#Include %A_ScriptDir%\\Features\\KeymapsData.ahk',
    '#Include %A_ScriptDir%\\Features\\MapV2VirtualInputs.ahk',
    '#Include %A_ScriptDir%\\Features\\MapV2Modifiers.ahk',
    '#Include %A_ScriptDir%\\Features\\MapV2CustomLayers.ahk',
    '#Include %A_ScriptDir%\\Features\\MapV2CustomOutputs.ahk',
    '#Include %A_ScriptDir%\\Features\\MapV2CustomBlock.ahk',
    '#Include %A_ScriptDir%\\Features\\Snippets.ahk',
    '#Include %A_ScriptDir%\\Features\\Hotstrings.ahk',
    '#Include %A_ScriptDir%\\Features\\MapV2Snippets.ahk',
    '#Include %A_ScriptDir%\\Hotkeys\\MapV2Static.ahk',
})


# These two active writers append a single literal include. Their generated
# sources begin with their own #HotIf reset, rather than adding one to Main.
# Keep this exact allowlist separate from the historical reset/include pairs.
V2_SINGLE_WRITER_SUFFIX_INCLUDES = frozenset({
    r'#Include %A_ScriptDir%\Features\MapNativeRemaps.ahk',
    r'#Include %A_ScriptDir%\Features\CustomOutputs.ahk',
})


def _canonical_writer_suffix(lines: list[str]) -> bool:
    """Known writer pairs plus explicit local user includes after the region.

    Manual includes are external inventory, never owned or unlinkable. Only
    literal flat paths in the existing supported categories are accepted;
    arbitrary executable code, edited ownership markers and dynamic includes
    remain fail-closed. The region itself is still checked byte for byte.
    """
    seen=set();i=0
    while i<len(lines):
        line=lines[i].rstrip('\r\n')
        if line=='#HotIf' and i+1<len(lines):
            name=lines[i+1].rstrip('\r\n')
            if name in V2_WRITER_SUFFIX_INCLUDES:
                if name in seen:return False
                seen.add(name);i+=2;continue
            # Manual reset and local literal include pair.
            i+=1;line=name
        # Dedicated feature includes are not D-managed user files.
        if line in V2_SINGLE_WRITER_SUFFIX_INCLUDES:
            if line.casefold() in seen:return False
            seen.add(line.casefold());i+=1;continue
        if re.fullmatch(r'#Include %A_ScriptDir%\\Features\\Custom(?:Snippets|Hotstrings)\\[A-Za-z0-9][A-Za-z0-9_-]{0,78}\.ahk',line):
            if line.casefold() in seen:return False
            seen.add(line.casefold());i+=1;continue
        match=re.fullmatch(r'(?i)#Include[ \t]+(?:%A_ScriptDir%[\\/])?(?:Hotkeys|Apps|Lib)[\\/](?P<name>[A-Za-z0-9][A-Za-z0-9_-]{0,78}\.ahk)',line)
        if not match or (match['name'].casefold().startswith(('mapv2','snippets')) or match['name'].casefold()=='hotstrings.ahk'):return False
        if line.casefold() in seen:return False
        seen.add(line.casefold());i+=1
    return True


def _main_state(raw: bytes) -> tuple[list[str], str, str, set[str], set[str]]:
    """Read one canonical region or none; reject damaged ownership markers.

    External/manual includes can be detected for inventory, but only our
    exact canonical block grants unlink authority. Pre-existing manual Main
    bytes are never adopted and must not be reordered or removed.
    """
    lines, encoding, eol = _lines(raw)
    text = ''.join(lines)
    if not re.search(r'(?mi)^#Requires\s+AutoHotkey\s+v2(?:\.\d+)*\+?\s*$', text):
        _fail('main_family')
    # Reject duplicate dedicated writer includes even when one copy is
    # before and one after the user-include region.
    single_writer_lines = {line.casefold() for line in V2_SINGLE_WRITER_SUFFIX_INCLUDES}
    seen_single_writer_lines = set()
    for ln in lines:
        normalized = ln.strip().casefold()
        if normalized in single_writer_lines:
            if normalized in seen_single_writer_lines:
                _fail('main_markers')
            seen_single_writer_lines.add(normalized)
    starts = [i for i, ln in enumerate(lines) if ln.strip() == BEGIN]
    ends = [i for i, ln in enumerate(lines) if ln.strip() == END]
    if len(starts) != len(ends) or len(starts) > 1:
        _fail('main_markers')
    managed = set()
    if starts:
        a, b = starts[0], ends[0]
        if b <= a or not _canonical_writer_suffix(lines[b+1:]):
            _fail('main_markers')
        segment = lines[a:b+1]
        if not segment or segment[1].strip() != '#HotIf':
            _fail('main_markers')
        content = segment[2:-1]
        bare = []
        j = 0
        while j < len(content):
            if content[j].strip() == SEPARATOR:
                if (j + 2 >= len(content) or content[j+2].strip() != SEPARATOR
                    or content[j+1].strip() not in CATEGORY_TITLES.values()):
                    _fail('main_markers')
                j += 3
                continue
            bare.append(content[j]); j += 1
        content = bare
        if len(content) % 2:
            _fail('main_markers')
        for i in range(0, len(content), 2):
            match = DIRECT.fullmatch(content[i].strip())
            if match is None or content[i+1].strip() != '#HotIf':
                _fail('main_markers')
            rel = 'AHK/' + match.group(1) + '/' + match.group(2)
            if rel.casefold() in {p.casefold() for p in managed}:
                _fail('main_markers')
            managed.add(rel)
        # Canonical full-region equality protects formatting/casing and rules
        # out invisible edits being mistaken for a writer-owned region.
        actual = ''.join(segment)
        _managed_region_kind(actual, managed, eol)
    else:
        a = b = -1
        # Edited/partial marker strings must never be treated as absent.
        if 'AUTOHOTKEY MAP V2 USER INCLUDES' in text:
            _fail('main_markers')
    included = set()
    for i, line in enumerate(lines):
        if starts and a <= i <= b:
            continue
        # Recognise manual spelling for duplicate avoidance, not for writes.
        m = re.match(r'^\s*#Include(?:Again)?\b\s*,?\s*(.+?)\s*$', line, re.I)
        if not m:
            continue
        operand = m.group(1).split(';', 1)[0].strip().strip('"')
        operand = re.sub(r'^%A_ScriptDir%[\\/]', '', operand, flags=re.I).replace('\\', '/')
        if re.fullmatch(r'(?:Hotkeys|Apps|Lib)/[A-Za-z0-9][A-Za-z0-9_-]{0,78}\.ahk', operand, re.I):
            included.add(('AHK/' + operand).casefold())
    return lines, encoding, eol, managed, included


def _main_edit(raw: bytes, desired: set[str]) -> bytes:
    lines, encoding, eol, owned, _ = _main_state(raw)
    if not desired and not owned:
        return raw
    starts = [i for i, ln in enumerate(lines) if ln.strip() == BEGIN]
    suffix = ''
    if starts:
        ends = [i for i, ln in enumerate(lines) if ln.strip() == END]
        end_index = ends[0]
        prefix = ''.join(lines[:starts[0]])
        original = ''.join(lines[starts[0]:end_index+1])
        suffix = ''.join(lines[end_index+1:])
        kind = _managed_region_kind(original, owned, eol)
        # Do not reorder existing D4 Apps/Hotkeys. An AHK include is textual
        # and its order can matter to user code. All further edits keep it.
        order = LEGACY_CATEGORY_ORDER if kind in ('d4', 'grouped_legacy_order') else CATEGORY_ORDER
    else:
        prefix = ''.join(lines)
        order = CATEGORY_ORDER
        if prefix and not prefix.endswith(('\r\n', '\n')):
            prefix += eol
    if not desired:
        # A manually appended local include can rely on the reset formerly
        # present at the start/end of the managed region. Keep that scope.
        reset = '#HotIf' + eol if suffix and not suffix.startswith('#HotIf' + eol) else ''
        rendered = prefix + reset + suffix
    else:
        rendered = prefix + _managed_lines(list(desired), eol, order=order) + suffix
    return rendered.encode(encoding)


def _project_inventory(pid: str):
    root = _root(pid)
    raw, digest = _file_info(_path(root, MAIN))
    _, _, _, owned, external = _main_state(raw)
    linked = {p.casefold() for p in owned} | external
    # D6: one additional local Lib hop, with bounded cycles, bytes and depth.
    resource_refs = set()
    _, _, indirect_paths = _managed_graph(root, owned, resource_refs=resource_refs)
    _verify_resource_refs(root, resource_refs)
    indirect = {p.casefold() for p in indirect_paths}
    items = []
    total = 0
    for folder in ('Hotkeys', 'Apps', 'Lib'):
        directory = root / 'AHK' / folder
        if directory.is_symlink() or getattr(directory, 'is_junction', lambda: False)():
            _fail('unsafe_path')
        if not directory.exists():
            continue
        if not directory.is_dir():
            _fail('unsafe_path')
        for file in sorted(directory.iterdir(), key=lambda p: p.name.casefold()):
            if file.suffix.casefold() != '.ahk':
                continue
            if len(items) >= MAX_FILES:
                _fail('too_many')
            rel = 'AHK/' + folder + '/' + file.name
            blob, h = _file_info(_path(root, rel))
            total += len(blob)
            if total > MAX_SCAN_BYTES:
                _fail('too_many')
            included = rel.casefold() in linked or rel.casefold() in indirect
            safe = (_lib_graph_safe(blob, file.name) if folder == 'Lib' else bool(SIMPLE.fullmatch(file.name)) and _source_safe(blob, file.name, allow_lib_edges=folder in ('Hotkeys', 'Apps')))
            is_owned = rel in owned and rel.casefold() not in external and rel.casefold() not in indirect
            items.append({'path': rel, 'hash': h, 'scoped': False, 'autoload': False,
                          'status': 'included' if included else 'ready' if safe else 'review',
                          'removable': bool(is_owned and safe)})
    names = {}
    for item in items:
        k = item['path'].casefold()
        if k in names:
            item['status'] = 'review'
            item['removable'] = False
            names[k]['status'] = 'review'
            names[k]['removable'] = False
        names[k] = item
    return root, raw, digest, owned, external, items


def include_inventory_v2(pid: str) -> dict:
    root, _, digest, _, _, files = _project_inventory(pid)
    directory = root / 'Resources'
    if directory.is_symlink() or getattr(directory, 'is_junction', lambda: False)():
        _fail('unsafe_path')
    resources = []
    if directory.exists():
        if not directory.is_dir():
            _fail('unsafe_path')
        for f in sorted(directory.iterdir(), key=lambda x: x.name.casefold()):
            if RESOURCE_SIMPLE.fullmatch(f.name):
                raw, digest_resource = _file_info(_path(root, 'Resources/' + f.name))
                if not _resource_safe(f.name, raw):
                    # Unreferenced manual files are never adopted. Do not block
                    # the whole wizard because an unrelated resource is invalid.
                    # A LINKED reference is still rejected by _verify_resource_refs.
                    continue
                resources.append({'path': 'Resources/' + f.name, 'hash': digest_resource})
                if len(resources) > MAX_FILES:
                    _fail('too_many')
    from core.project_transactions import hotstring_custom_dir
    return {'main_hash': digest, 'files': files, 'resources': resources,
            'hotstring_custom_dir': hotstring_custom_dir(root),
            'family': 'v2', 'scope': 'flat'}


def _hash(value):
    if not isinstance(value, str) or HASH.fullmatch(value) is None:
        _fail('stale')


def _authorize(pid: str, main_hash: str, acknowledged: bool):
    if acknowledged is not True:
        _fail('ack')
    _hash(main_hash)
    state = _project_inventory(pid)
    if {p.casefold() for p in state[3]} & state[4]:
        _fail('main_duplicates')
    if state[2] != main_hash:
        _fail('stale')
    # Reject unsafe/external include graphs BEFORE invoking AHK /Validate:
    # the real interpreter must never be prompted to load outside sources.
    # The established read-only v2 scanner has bounded local traversal.
    indexed = analyze_v2_project(pid)
    if indexed.get('diagnostics_truncated') or any(
        x.get('kind') in ('include', 'missing_include', 'repeat_include', 'legacy')
        for x in indexed.get('diagnostics', ())
    ):
        _fail('dependency')
    return state


def _pin_linked_dependencies(root: Path, owned: set[str]) -> dict[str, str]:
    """SHA-pin active sources, transitive Libs and referenced Resources."""
    refs = set()
    pins = _managed_graph(root, owned, resource_refs=refs)[0]
    pins.update(_verify_resource_refs(root, refs))
    return pins




def _check_linked_lib_collisions(root: Path, links: set[str], staged: dict[str, bytes]) -> dict[str, str]:
    """D5: preflight duplicate declarations across active simple v2 Libs.

    Source-owner paths alone determine the scope. This is intentionally NOT
    a complete cross-project/AHK parser: /Validate remains authoritative for
    manual includes, Features, global functions and dynamic script semantics.
    Returns hashes to pin any existing linked/dependent library until commit.
    """
    resource_refs = set()
    pins, libraries, _ = _managed_graph(root, links, staged, resource_refs=resource_refs)
    pins.update(_verify_resource_refs(root, resource_refs, staged))

    declared = {}
    pin = dict(pins)
    for relative in sorted(libraries, key=str.casefold):
        if relative in staged:
            raw = staged[relative]
        else:
            raw, digest = _exact_existing_file(root, relative, missing='dependency')
            pin[relative] = digest
        if not _lib_graph_safe(raw, Path(relative).name):
            _fail('dependency')
        symbols = _library_declarations(raw.decode('utf-8-sig'), leading_includes=True)
        if not symbols:
            _fail('dependency')
        for symbol in symbols:
            key = symbol.casefold()
            if key in declared:
                # Add only a parser-verified identifier: the UI localizes
                # the error code and shows the conflicting symbol.
                raise V2IncludeError('V2D1_function_collision:' + symbol)
            declared[key] = relative
    return pin


def include_sync_v2(pid: str, *, main_hash: str, selected: list[dict],
                    removed: list[dict] | None = None, acknowledged: bool = False) -> dict:
    root, main, digest, owned, external, items = _authorize(pid, main_hash, acknowledged)
    removed = [] if removed is None else removed
    if (not isinstance(selected, list) or not isinstance(removed, list) or
        not 1 <= len(selected) + len(removed) <= MAX_SELECTED):
        _fail('selection')
    records = {p['path']: p for p in items}
    all_choices = selected + removed
    if any(not isinstance(x, dict) or set(x) != {'path', 'hash'} for x in all_choices):
        _fail('selection')
    names = [x['path'] for x in all_choices]
    if len({name.casefold() for name in names if isinstance(name, str)}) != len(names):
        _fail('selection')
    keep = set(owned)
    deps = _pin_linked_dependencies(root, owned)
    for x in selected:
        path = x['path']
        r = records.get(path)
        if r is None or r['status'] != 'ready' or r['hash'] != x['hash']:
            _fail('stale')
        _hash(x['hash'])
        if path.casefold() in external:
            _fail('already_included')
        blob, _ = _file_info(_path(root, path))
        if not (_lib_graph_safe(blob, Path(path).name) if path.startswith('AHK/Lib/') else _source_safe(blob, Path(path).name, allow_lib_edges=True)):
            _fail('source')
        deps[path] = x['hash']; keep.add(path)
    for x in removed:
        path = x['path']
        r = records.get(path)
        if r is None or not r['removable'] or r['hash'] != x['hash']:
            _fail('stale')
        _hash(x['hash'])
        deps[path] = x['hash']; keep.remove(path)
    deps.update(_check_linked_lib_collisions(root, keep, {}))
    new_main = _main_edit(main, keep)
    if new_main == main:
        _fail('selection')
    return commit_validated(pid, {MAIN: new_main}, {MAIN: digest},
                            validate_v2_staged_main, dependencies=deps)


def _resource_safe(name: str, raw: bytes) -> bool:
    ext = Path(name).suffix.casefold()
    magics = {'.png': raw.startswith(b'\x89PNG\r\n\x1a\n'),
              '.jpg': raw.startswith(b'\xff\xd8\xff'), '.jpeg': raw.startswith(b'\xff\xd8\xff'),
              '.gif': raw.startswith((b'GIF87a', b'GIF89a')), '.bmp': raw.startswith(b'BM'),
              '.ico': raw.startswith(b'\x00\x00\x01\x00')}
    if ext in magics:
        return magics[ext]
    if b'\x00' in raw:
        return False
    try:
        raw.decode('utf-8-sig')
        return True
    except UnicodeError:
        return False


def _validate_detached(stage: Path, standalone: tuple[str, ...]) -> None:
    """Syntax-check copy-only Apps and Lib in an isolated wrapper; NEVER run Main.

    Unlike linked files, standalone Apps/Lib are not parsed by Main /Validate.
    Explicitly check each with /Validate using a disposable wrapper in the
    staged tree, never by executing the standalone file.
    """
    if not standalone:
        return
    interpreter = resolve_v2_executable()
    wrapper = stage / 'AHK' / '__ahkmap_d1_validate__.ahk'
    if wrapper.exists():
        _fail('unsafe_path')
    try:
        for relative in standalone:
            if not re.fullmatch(r'AHK/(?:Apps|Lib)/[A-Za-z0-9][A-Za-z0-9_-]{0,78}\.ahk', relative, re.I):
                _fail('unsafe_path')
            operand = relative.removeprefix('AHK/').replace('/', '\\')
            wrapper.write_text('#Requires AutoHotkey v2.0\n#Include %A_ScriptDir%\\' + operand + '\n', encoding='utf-8')
            from core.v2_interpreter import _validate_file
            _validate_file(stage, wrapper)
    finally:
        wrapper.unlink(missing_ok=True)


def _validate_upload(stage: Path, standalone: tuple[str, ...]) -> None:
    validate_v2_staged_main(stage)
    _validate_detached(stage, standalone)


def include_upload_v2(pid: str, *, main_hash: str, uploads: list[dict],
                      acknowledged: bool = False) -> dict:
    root, main, digest, owned, external, current = _authorize(pid, main_hash, acknowledged)
    if not isinstance(uploads, list) or not 1 <= len(uploads) <= MAX_UPLOAD:
        _fail('selection')
    seen = {x['path'].casefold() for x in current}
    pinned_existing = _pin_linked_dependencies(root, owned)
    staged = {}
    standalone = []
    links = set(owned)
    total = 0
    linked_sources = []
    snippet_sources=[]
    for entry in uploads:
        if not isinstance(entry, dict) or set(entry) != {'name', 'folder', 'content'}:
            _fail('selection')
        name, folder, content = entry['name'], entry['folder'], entry['content']
        if (not isinstance(name, str) or folder not in ('Hotkeys', 'Apps', 'AppsStandalone', 'Snippets', 'Lib', 'LibExplicit', 'Resources')
            or not isinstance(content, str) or len(content) > (MAX_SOURCE_SIZE * 4 // 3 + 8)
            or not (RESOURCE_SIMPLE.fullmatch(name) if folder == 'Resources' else SIMPLE.fullmatch(name))):
            _fail('unsupported_destination')
        try:
            raw = base64.b64decode(content, validate=True)
        except (binascii.Error, ValueError):
            _fail('source')
        total += len(raw)
        if not raw or len(raw) > MAX_SOURCE_SIZE or total > MAX_UPLOAD_BYTES:
            _fail('source')
        if folder == 'Resources':
            if not _resource_safe(name, raw):
                _fail('source')
            rel = 'Resources/' + name
        elif folder=='Snippets':
            from core.external_snippets import uploaded_snippet_path
            rel=uploaded_snippet_path(root,name,raw,'v2')
            snippet_sources.append(rel)
        else:
            if not (_lib_graph_safe(raw, name) if folder == 'LibExplicit' else _source_safe(raw, name, allow_lib_edges=folder in ('Hotkeys', 'Apps'))):
                _fail('source')
            rel = 'AHK/' + ('Apps' if folder == 'AppsStandalone' else 'Lib' if folder == 'LibExplicit' else folder) + '/' + name
        if rel.casefold() in seen or rel.casefold() in {p.casefold() for p in staged}:
            _fail('already_exists')
        seen.add(rel.casefold())
        if _path(root, rel).exists():
            _fail('already_exists')
        staged[rel] = raw
        if folder in ('Hotkeys', 'Apps', 'LibExplicit'):
            links.add(rel)
            if folder in ('Hotkeys', 'Apps'):
                linked_sources.append((rel, raw))
        elif folder in ('AppsStandalone', 'Lib'):
            standalone.append(rel)
    # D6: resolve the entire staged/existing graph, not only direct D4 edges.
    # SHA-pin pre-existing dependencies and inspect all reachable functions.
    resource_refs = set()
    pinned_libs, _, _ = _managed_graph(root, links, staged, resource_refs=resource_refs)
    for rel in snippet_sources:
        resource_refs.update(_static_resource_refs(staged[rel],rel))
    if len(resource_refs)>MAX_RESOURCE_REFS:_fail('dependency')
    pinned_libs.update(_verify_resource_refs(root, resource_refs, staged))
    pinned_libs.update(_check_linked_lib_collisions(root, links, staged))
    changes = dict(staged)
    expected = {p: None for p in staged}
    if links != owned or snippet_sources:
        result=_main_edit(main,links) if links!=owned else main
        deps = {**pinned_existing, **pinned_libs}
        if snippet_sources:
            from core.external_snippets import plan_uploaded_snippets
            result,pins=plan_uploaded_snippets(root,result,snippet_sources,'v2',staged)
            for rel,digest_ref in pins.items():
                if rel in deps and deps[rel]!=digest_ref:_fail('stale')
                deps[rel]=digest_ref
        changes[MAIN] = result
        expected[MAIN] = digest
    else:
        deps = {MAIN: digest, **pinned_existing, **pinned_libs}
    return commit_validated(pid, changes, expected,
                            lambda stage: _validate_upload(stage, tuple(standalone)),
                            dependencies=deps)
