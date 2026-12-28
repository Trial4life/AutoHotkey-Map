"""Step 04: project-bound guided AHK uploads, safe #Include linkage and unlink.

Main and project sources are validated and committed transactionally. Existing
manual directives are writable only if unambiguous and within the recognized
user include area. Nothing in this module executes an AutoHotkey script.
"""
from __future__ import annotations

import hashlib
import base64
import binascii
import re
import stat
from pathlib import Path

from core.project_transactions import _path, _root_for_id, TransactionError
from core.project_write_adapter import _ensure_v1, commit_v1_changes

MAX_DISCOVER = 2000
MAX_ATTACH = 19
MAX_UPLOAD = 12
MAX_UPLOAD_BYTES = 6 * 1024 * 1024
MAX_SOURCE_SIZE = 2 * 1024 * 1024
MAX_INVENTORY_BYTES = 64 * 1024 * 1024
# Deliberately bounded local-only graph; not a general AHK include interpreter.
MAX_LIB_GRAPH_DEPTH = 4
MAX_LIB_GRAPH_FILES = 12
SIMPLE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,78}\.ahk$', re.I)
RESOURCE_SIMPLE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,78}\.(?:png|jpe?g|gif|bmp|ico|txt|ini|json)$', re.I)
INCLUDE = re.compile(r'^\s*#Include(?:Again)?\b\s*,?\s*(.*?)\s*$', re.I)
# Scoped v1 directives are safe to attach only if the generated Main resets the
# context immediately after the include. Nested dependencies stay blocked until
# a graph-aware import is implemented; #HotIf belongs to AHK v2.
BLOCKED_DIRECTIVE = re.compile(r'^\s*#(Include(?:Again)?|HotIf)\b', re.I)
SCOPED_DIRECTIVE = re.compile(r'^\s*#If(?:WinActive|WinExist|WinNotActive|WinNotExist)?\b', re.I)
MANAGED_HOTKEY_INCLUDE = re.compile(r'^#Include %A_ScriptDir%\\Hotkeys\\[A-Za-z0-9][A-Za-z0-9_-]{0,78}\.ahk$', re.I)

MARKERS = {
    'Hotkeys': '; Add #Include entries for scripts placed in Hotkeys/.',
    'Apps': '; Add #Include entries for scripts placed in Apps/.',
}
LIB_MARKER = '; Add #Include entries for libraries placed in Lib/.'
LIB_HEADING = '; LIBRARIES / SHARED FUNCTIONS'
FEATURE_MARKER = '; FEATURES'
DIRECT_MAIN = re.compile(r'^#Include\s*,?\s*%A_ScriptDir%\\(Hotkeys|Apps|Lib)\\([A-Za-z0-9][A-Za-z0-9_-]{0,78}\.ahk)$', re.I)
HASH = re.compile(r'^[0-9a-f]{64}$')
LIB_FUNCTION = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')
# AHK v1 single-hop dependency in the SAME project's Lib folder. No arbitrary
# paths, relative directory ascent, environment variables or #IncludeAgain.
LOCAL_LIB_INCLUDE = re.compile(r'^%A_ScriptDir%\\Lib\\([A-Za-z0-9][A-Za-z0-9_-]{0,78}\.ahk)$', re.I)
# Only the literal, unambiguous file operand of these v1 command forms is
# audited. AHK/Main.ahk lives in AHK/ and Resources/ is its SIBLING.
# No dynamic expressions, resource-path rewriting or arbitrary parent walks.
STATIC_RESOURCE_COMMAND = re.compile(
    r'^\s*(?:FileRead|FileReadLine|IniRead|FileGetSize|FileGetTime|FileGetAttrib)\s*,\s*[^,\r\n]*,\s*(.*)$', re.I)
TRAY_ICON_COMMAND = re.compile(
    r'^\s*Menu\s*,\s*Tray\s*,\s*Icon\s*,\s*(.*)$', re.I)
RESOURCE_REFERENCE = re.compile(
    r'^%A_ScriptDir%\\\.\.\\Resources\\([A-Za-z0-9][A-Za-z0-9_-]{0,78}\.(?:png|jpe?g|gif|bmp|ico|txt|ini|json))$', re.I)


class IncludeOperationError(TransactionError):
    pass


def _file_info(path: Path) -> tuple[bytes, str]:
    if path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
        raise IncludeOperationError('Linked AHK source is not permitted')
    if not path.is_file() or not stat.S_ISREG(path.stat().st_mode):
        raise IncludeOperationError('Expected a regular AHK source file')
    if path.stat().st_size > MAX_SOURCE_SIZE:
        raise IncludeOperationError('AHK source exceeds the supported size')
    raw = path.read_bytes()
    return raw, hashlib.sha256(raw).hexdigest()


def _lines(data: bytes) -> tuple[list[str], str, str]:
    try:
        text=data.decode('utf-8-sig')
    except UnicodeDecodeError as e:
        raise IncludeOperationError('AHK source must be UTF-8') from e
    # Preserve the original line endings and BOM when editing Main.
    eol='\r\n' if b'\r\n' in data else '\n'
    if '\r\n' in text and '\n' in text.replace('\r\n',''):
        raise IncludeOperationError('Mixed Main line endings require manual review')
    return text.splitlines(keepends=True), ('utf-8-sig' if data.startswith(b'\xef\xbb\xbf') else 'utf-8'), eol


def _script_scope(text: str, *, filename: str) -> bool:
    """Return whether a source uses v1 context-sensitive hotkey directives.

    Those directives are positional. They are safe to include in the managed
    slots only when the writer appends a context reset in Main after that file.
    A dependency graph, v2 #HotIf and unsupported nested #Include are not
    inferred or executed. Report the offending file/line, not a vague error.
    """
    scoped = False
    for index, line in enumerate(text.splitlines(), 1):
        match = BLOCKED_DIRECTIVE.match(line)
        if match:
            kind = match.group(1)
            if kind.lower() == 'hotif':
                raise IncludeOperationError(f'{filename}:{index}: #HotIf requires AutoHotkey v2; this project uses v1.1')
            raise IncludeOperationError(f'{filename}:{index}: #{kind} requires dependency review; no files were copied')
        if SCOPED_DIRECTIVE.match(line):
            scoped = True
    return scoped



def _local_library_dependencies(text: str, filename: str) -> set[str]:
    """Allow only a single hop from an uploaded Hotkeys/Apps source into Lib.

    Library content is independently restricted to function-only sources.
    Parent directories, absolute paths, IncludeAgain and unbounded graphs are
    excluded. Source syntax is still checked by AHK /iLib.
    """
    targets=set()
    for lineno,line in enumerate(text.splitlines(),1):
        match=INCLUDE.match(line.strip())
        if not match:
            continue
        if re.match(r'^\s*#IncludeAgain\b',line,re.I):
            raise IncludeOperationError(f'{filename}:{lineno}: #IncludeAgain requires manual dependency review')
        raw=match.group(1).strip()
        target=LOCAL_LIB_INCLUDE.fullmatch(raw)
        if not target:
            raise IncludeOperationError(f'{filename}:{lineno}: only #Include %A_ScriptDir%\\Lib\\Name.ahk is supported')
        rel='AHK/Lib/'+target.group(1)
        if rel.casefold() in {r.casefold() for r in targets}:
            raise IncludeOperationError(f'{filename}:{lineno}: duplicate library #Include')
        targets.add(rel)
    return targets


def _static_resource_dependencies(text: str, filename: str) -> set[str]:
    """Audit only canonical literal project Resources paths in v1 commands.

    This is deliberately NOT a general AutoHotkey expression parser. An
    unrecognized dynamic reference is not claimed to have been validated.
    The accepted path points from AHK/Main.ahk to sibling Resources/.
    """
    refs = set()
    in_block = False
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith('/*'):
            in_block = True
        if in_block:
            if '*/' in stripped:
                in_block = False
            continue
        if not stripped or stripped.startswith(';'):
            continue
        matched = STATIC_RESOURCE_COMMAND.match(line)
        icon = TRAY_ICON_COMMAND.match(line) if not matched else None
        if not matched and not icon:
            continue
        # The static file operand is comma-delimited in both AHK v1 command
        # forms. For Menu, Tray, Icon it is the fourth argument; other
        # optional icon settings are not part of the filename.
        operand = (matched or icon).group(1).split(',', 1)[0].split(' ;', 1)[0].strip()
        if not re.search(r'%A_ScriptDir%.*Resources\\', operand, re.I):
            continue
        hit = RESOURCE_REFERENCE.fullmatch(operand)
        if not hit or (icon and not hit.group(1).lower().endswith('.ico')):
            raise IncludeOperationError(
                f'{filename}:{lineno}: only canonical project Resources paths are supported in static file commands')
        refs.add('Resources/' + hit.group(1))
    return refs


def _validate_library(text: str, name: str) -> set[str]:
    """Conservative autoload Lib: same-name function, function-only content.

    An autoload function may depend on a canonical local Lib through a bounded
    graph. Such includes must precede all declarations; no script directives,
    hotkeys, top-level statements or arbitrary paths are accepted. Validate
    the entire graph separately and pin existing dependency hashes.
    """
    stem = name[:-4]
    if not LIB_FUNCTION.fullmatch(stem):
        raise IncludeOperationError(f'{name}: library filename must be a function name')
    declaration = re.compile(r'^\s*' + re.escape(stem) + r'\s*\([^\r\n]*\)\s*(?:\{|$)', re.I | re.M)
    if not declaration.search(text):
        raise IncludeOperationError(f'{name}: define function {stem}(...) for automatic library loading')
    # Preserve the legacy copy-only contract; linked libraries and dependency
    # graphs are always checked by the stricter standalone-function scanner.
    if not any(INCLUDE.match(line.strip()) for line in text.splitlines()):
        for number, line in enumerate(text.splitlines(), 1):
            if re.match(r'^\s*#', line) or re.match(r'^\s*[^;\r\n]*::', line):
                raise IncludeOperationError(f'{name}:{number}: autoload libraries cannot contain directives or hotkeys')
        return set()
    return _validate_explicit_library(text, name, allow_leaf_include=True)


def _validate_explicit_library(text: str, name: str, *, allow_leaf_include: bool = False) -> set[str]:
    return _scan_explicit_library(text, name, allow_leaf_include=allow_leaf_include)[0]


def _scan_explicit_library(text: str, name: str, *, allow_leaf_include: bool = False):
    """Verify a function-only bundle, optionally with direct local Lib leaves.

    Includes must appear BEFORE the first function declaration and may name
    ONLY project-local Lib files. Every referenced leaf is independently
    checked recursively with a bounded cycle-free Lib graph. This never admits
    unbounded chains or arbitrary relative paths.
    """
    depth = 0
    functions = []
    pending = False
    refs = set()
    header = re.compile(r'^([A-Za-z_][A-Za-z0-9_]*)\s*\([^\r\n]*\)\s*(\{)?\s*(?:;.*)?$')
    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith(';'):
            continue
        include_match = INCLUDE.match(stripped)
        if include_match:
            # #IncludeAgain also matches INCLUDE; never allow it.
            target = LOCAL_LIB_INCLUDE.fullmatch(include_match.group(1).strip()) if not re.match(r'^#IncludeAgain\b',stripped,re.I) else None
            if not allow_leaf_include or depth != 0 or pending or functions or target is None:
                raise IncludeOperationError(f'{name}:{number}: nested library include requires manual review')
            reference = 'AHK/Lib/' + target.group(1)
            if reference.casefold() in {r.casefold() for r in refs}:
                raise IncludeOperationError(f'{name}:{number}: duplicate library dependency')
            if target.group(1).casefold() == name.casefold():
                raise IncludeOperationError(f'{name}:{number}: self-referencing library include')
            refs.add(reference)
            continue
        if BLOCKED_DIRECTIVE.match(line) or SCOPED_DIRECTIVE.match(line) or re.match(r'^\s*#', line):
            raise IncludeOperationError(f'{name}:{number}: directives require manual library review')
        if stripped.startswith(('/*', '*/', '(')):
            raise IncludeOperationError(f'{name}:{number}: ambiguous library lexical form requires manual review')
        if re.search(r'::', line):
            raise IncludeOperationError(f'{name}:{number}: hotkeys are not supported in explicit libraries')
        if depth == 0:
            if pending:
                if not re.fullmatch(r'\{\s*(?:;.*)?', stripped):
                    raise IncludeOperationError(f'{name}:{number}: expected function opening brace')
                pending = False
                depth = 1
                continue
            match = header.fullmatch(stripped)
            if not match or match[1].casefold() in {'if', 'while', 'for', 'loop', 'switch', 'catch', 'try', 'return', 'else', 'until'}:
                raise IncludeOperationError(f'{name}:{number}: only standalone function definitions may be linked')
            functions.append(match[1])
            pending = not match[2]
            depth = 0 if pending else 1
            continue
        # Count structural braces, excluding quoted strings and comments.
        code = re.split(r'\s;', line, maxsplit=1)[0]
        code = re.sub(r'"(?:""|[^"\r\n])*"', '""', code)
        depth += code.count('{') - code.count('}')
        if depth < 0 or (depth == 0 and code.strip() != '}'):
            raise IncludeOperationError(f'{name}:{number}: unbalanced function body')
    if not functions or depth != 0 or pending:
        raise IncludeOperationError(f'{name}: incomplete or missing function definitions')
    return refs, functions



def _verified_local_lib_graph(roots: set[str], read_library, *, resource_refs: set[str] | None = None) -> dict[str, str]:
    """Validate a bounded, cycle-free graph of same-project function libraries.

    `read_library` supplies (source bytes, SHA-256) for an exact Lib path,
    either from an immutable staged upload or from a project path checked by
    `_file_info`.  Every existing dependency's hash can be pinned at commit.
    Shared dependencies are permitted; cycles and case-ambiguous aliases are
    not.  Optionally collect static Resources references in EVERY visited Lib,
    including existing files and shared leaves, for hash-pinned validation.
    No arbitrary/dynamic include paths or code execution is involved.
    """
    finished = {}
    visiting = []

    def visit(relative: str, depth: int):
        if not re.fullmatch(r'AHK/Lib/[A-Za-z0-9][A-Za-z0-9_-]{0,78}\.ahk', relative, re.I):
            raise IncludeOperationError('Library graph contains an unsafe file path')
        key = relative.casefold()
        if key in visiting:
            raise IncludeOperationError('Circular Lib dependency: ' + ' -> '.join(visiting + [key]))
        if depth > MAX_LIB_GRAPH_DEPTH:
            raise IncludeOperationError('Library dependency depth exceeds the safe limit')
        if key in finished:
            if finished[key][0] != relative:
                raise IncludeOperationError('Library graph has conflicting file-name casing')
            # Shared dependencies are permitted, but their entire remaining
            # subtree must still fit the maximum depth of THIS new path.
            if depth + finished[key][2] - 1 > MAX_LIB_GRAPH_DEPTH:
                raise IncludeOperationError('Library dependency depth exceeds the safe limit')
            return finished[key][2]
        if len(finished) + len(visiting) >= MAX_LIB_GRAPH_FILES:
            raise IncludeOperationError('Library dependency graph exceeds the safe file limit')
        raw, digest = read_library(relative)
        if b'\x00' in raw:
            raise IncludeOperationError(relative + ': binary libraries are not supported')
        try:
            text = raw.decode('utf-8-sig')
        except UnicodeDecodeError as exc:
            raise IncludeOperationError(relative + ': Lib dependency must be UTF-8') from exc
        refs = _validate_explicit_library(text, Path(relative).name, allow_leaf_include=True)
        if resource_refs is not None:
            resource_refs.update(_static_resource_dependencies(text, relative))
        visiting.append(key)
        try:
            child_heights = [visit(ref, depth + 1) for ref in sorted(refs, key=str.casefold)]
        finally:
            visiting.pop()
        height = 1 + max(child_heights, default=0)
        finished[key] = (relative, digest, height)
        return height

    for entry in sorted(roots, key=str.casefold):
        visit(entry, 1)
    return {relative: digest for relative, digest, _ in finished.values()}


def _include_block(relpaths: list[str], eol: str, scoped_paths: set[str]) -> str:
    output = []
    for name in relpaths:
        output.append('#Include %A_ScriptDir%\\' + name[4:].replace('/', '\\') + eol)
        if name in scoped_paths:
            # AHK's #If and #IfWin... are positional and can leak to the next
            # source. Reset immediately after the include, without changing the
            # original uploaded file or the following project definitions.
            output.append('#If' + eol)
    return ''.join(output)


def _direct_main_target(line: str) -> str | None:
    """Recognize a single exact, project-relative Main #Include directive.

    Do not resolve arbitrary paths, quote modes, expressions, #IncludeAgain,
    comments or parent paths. This same contract protects manual unlinks.
    """
    match = DIRECT_MAIN.fullmatch(line.strip())
    if not match:
        return None
    return 'AHK/' + match.group(1) + '/' + match.group(2)


def _simple_include_targets(main_lines: list[str]) -> set[str]:
    """Read existing includes without falsely granting unlink permissions."""
    included = set()
    for line in main_lines:
        match = INCLUDE.match(line.strip())
        if not match:
            continue
        if re.match(r'^\s*#IncludeAgain\b', line, re.I):
            raise IncludeOperationError('Unrecognized existing #Include; review Main manually')
        value = match.group(1).split(';',1)[0].strip().strip('"')
        value = re.sub(r'^%A_ScriptDir%[\\/]', '', value, flags=re.I)
        value = value.replace('\\','/')
        if (not value or value.startswith('/') or '..' in value.split('/')
            or '%' in value or ':' in value or '*' in value or '?' in value
            or value.startswith('<') or value.count('/') > 4):
            raise IncludeOperationError('Unrecognized existing #Include; review Main manually')
        included.add(('AHK/' + value).casefold())
    return included


def _anchor_indices(lines: list[str]) -> dict[str,int]:
    result={}
    for folder, marker in MARKERS.items():
        positions=[i for i, ln in enumerate(lines) if ln.strip()==marker]
        if len(positions)!=1:
            raise IncludeOperationError('Main has no unique safe include insertion marker')
        result[folder]=positions[0]
        if not any(re.match(r'^\s*Keymaps_Init\(\)\s*(?:;.*)?$', l, re.I) for l in lines[:positions[0]]):
            raise IncludeOperationError('Main insertion order is no longer recognized')
        for i, line in enumerate(lines[:positions[0]]):
            if not SCOPED_DIRECTIVE.match(line):
                continue
            # A scoped include added by this writer has one explicit neutralizer
            # immediately after it. Any other Main-scoped directive is unsafe.
            if (line.strip().casefold() != '#if' or i == 0
                or not MANAGED_HOTKEY_INCLUDE.fullmatch(lines[i - 1].strip())):
                raise IncludeOperationError('Main has an unrecognized scoped context before an include marker')
    if result['Hotkeys']>=result['Apps']:
        raise IncludeOperationError('Unexpected include marker order')
    libs = [i for i, ln in enumerate(lines) if ln.strip() == LIB_MARKER]
    if len(libs) > 1 or (libs and libs[0] >= result['Hotkeys']):
        raise IncludeOperationError('Unexpected library include marker order')
    if libs:
        if not any(re.match(r'^\s*Keymaps_Init\(\)', line, re.I) for line in lines[:libs[0]]):
            raise IncludeOperationError('Library include marker precedes Keymaps initialization')
        result['Lib'] = libs[0]
    return result



def _legacy_library_slot(lines: list[str]) -> int:
    """Recognize marker-free Main files retaining the four standard headings.

    This is deliberately not a generic AHK parser. Only a bounded, literal
    startup and direct local includes are accepted; no scope guessing, code
    movement, marker repair, or unlink authority. Insert before existing Libs.
    """
    from project_tray import mask_v1_startup
    lines = mask_v1_startup(lines)
    headings = (LIB_HEADING, '; GLOBAL / CONTEXTUAL HOTKEYS',
                '; APPLICATION-SPECIFIC HOTKEYS', FEATURE_MARKER)
    def fail():
        raise IncludeOperationError('Main has no unique safe include insertion marker')
    positions = [[i for i, line in enumerate(lines) if line.strip() == h] for h in headings]
    if any(len(p) != 1 for p in positions): fail()
    lib, hotkeys, apps, features = [p[0] for p in positions]
    if not lib < hotkeys < apps < features: fail()
    # Reject block comments, continuation sections, arbitrary startup code and
    # any conditional/directive whose impact on the insertion cannot be proven.
    startup = re.compile(r'(?:#Requires AutoHotkey v1\.1|#NoEnv|#SingleInstance Force|#Persistent|#NoTrayIcon|SendMode Input|SetWorkingDir %A_ScriptDir%|CoordMode, Mouse, Screen|Gui, \+ToolWindow|[A-Za-z_][A-Za-z0-9_]*_Init\(\))', re.I)
    def comment_or_blank(line):
        return not line or line.startswith(';')
    calls = []
    for i, raw in enumerate(lines[:lib]):
        line = raw.strip()
        if comment_or_blank(line): continue
        if not startup.fullmatch(line): fail()
        calls.append((i, line.casefold()))
    if not calls or calls[-1][1] != 'keymaps_init()' or sum(v == 'keymaps_init()' for _, v in calls) != 1: fail()
    seen = set()
    first_lib = None
    for start, stop, folder in ((lib, hotkeys, 'Lib'), (hotkeys, apps, 'Hotkeys'), (apps, features, 'Apps')):
        for i in range(start + 1, stop):
            line = lines[i].strip()
            if comment_or_blank(line): continue
            target = _direct_main_target(line)
            if not target or not target.casefold().startswith(('AHK/'+folder+'/').casefold()) or target.casefold() in seen: fail()
            seen.add(target.casefold())
            if folder == 'Lib' and first_lib is None: first_lib = i
    if first_lib is not None: return first_lib
    # Empty Lib section: after its decorative separator, before other headings.
    at = lib + 1
    while at < hotkeys and re.fullmatch(r';\s*=+', lines[at].strip()): at += 1
    return at


def _lib_insert_position(lines: list[str], hotkeys_marker: int) -> int:
    """Place the new library section BEFORE the whole Hotkeys heading."""
    for index in range(hotkeys_marker - 1, max(-1, hotkeys_marker - 5), -1):
        if lines[index].strip() == '; GLOBAL / CONTEXTUAL HOTKEYS':
            return index
    return hotkeys_marker


def _managed_removals(lines: list[str], files: list[dict]) -> dict[str, tuple[int,int]]:
    """Return uniquely identifiable Main directives safe to remove.

    Includes added in separate upload batches can be separated by blank lines,
    comments, and other sections. The old contiguous-only scan mistakenly
    disabled their checkboxes. Manual includes are supported in the controlled
    part of Main, but arbitrary include forms or duplicate targets remain
    read-only. There is never a write without AHK validation and an ACK.
    """
    try:
        anchors = _anchor_indices(lines)
    except IncludeOperationError:
        return {}
    keymaps = [i for i, ln in enumerate(lines) if re.match(r'^\s*Keymaps_Init\(\)', ln, re.I)]
    features = [i for i, ln in enumerate(lines) if ln.strip() == FEATURE_MARKER]
    if len(keymaps) != 1 or len(features) != 1:
        return {}
    start, stop = keymaps[0] + 1, features[0]
    if stop <= max(anchors['Hotkeys'], anchors['Apps']):
        return {}
    indexed = {f['path'].casefold(): f for f in files if f['status'] == 'included'}
    counts = {}
    # Count all matching target directives, including ones OUTSIDE the safe
    # area. Never remove one if an extra alias or duplicate could remain.
    for line in lines:
        match = INCLUDE.match(line.strip())
        if not match:
            continue
        # Recognize other valid spelling of the same target for duplicate
        # detection ONLY, never for unlink authority. This covers quoted
        # includes, trailing comments and #IncludeAgain aliases.
        value = match.group(1).split(';', 1)[0].strip().strip('"')
        value = re.sub(r'^%A_ScriptDir%[\\/]', '', value, flags=re.I).replace('\\', '/')
        name = re.fullmatch(r'(Hotkeys|Apps|Lib)/([A-Za-z0-9][A-Za-z0-9_-]{0,78}\.ahk)', value, re.I)
        if name:
            key = ('AHK/' + name.group(1) + '/' + name.group(2)).casefold()
            counts[key] = counts.get(key, 0) + 1
    permitted = {}
    for index in range(start, stop):
        target = _direct_main_target(lines[index])
        if not target:
            continue
        record = indexed.get(target.casefold())
        if not record or record['path'].casefold() != target.casefold() or counts[target.casefold()] != 1:
            continue
        next_line = index + 1
        has_reset = next_line < stop and lines[next_line].strip().casefold() == '#if'
        # Never delete a reset unless the linked source has a recognized
        # context directive; nor leave a conditional source without its reset.
        if bool(record['scoped']) != has_reset:
            continue
        end = index + 1 + int(has_reset)
        permitted[record['path']] = (index, end)
    return permitted


def _sources(pid: str):
    _ensure_v1(pid)
    root=_root_for_id(pid)
    main=_path(root, 'AHK/Main.ahk')
    main_data, main_hash=_file_info(main)
    lines, encoding, eol=_lines(main_data)
    included=_simple_include_targets(lines)
    # This is a read-only inventory; invalid Main markers keep files visible,
    # but nothing can be attached until the strict writer validates its slot.
    try:
        _anchor_indices(lines)
        marker_ok=True
    except IncludeOperationError:
        marker_ok=False
    result=[]
    inspected_bytes=0
    for folder in (*MARKERS, 'Lib'):
        base=root/'AHK'/folder
        if base.is_symlink() or getattr(base, 'is_junction', lambda: False)():
            raise IncludeOperationError('Linked AHK source folder is not permitted')
        if not base.is_dir():
            continue
        for path in sorted(base.iterdir(),key=lambda p:p.name.casefold()):
            if path.suffix.casefold()!='.ahk':
                continue
            if len(result)>=MAX_DISCOVER:
                raise IncludeOperationError('Too many AHK scripts to review safely')
            raw,digest=_file_info(path)
            inspected_bytes+=len(raw)
            if inspected_bytes>MAX_INVENTORY_BYTES:
                raise IncludeOperationError('Project AHK inventory exceeds the supported size')
            name='AHK/'+folder+'/'+path.name
            linked=name.casefold() in included
            try:
                content=raw.decode('utf-8-sig')
                try:
                    # Manually copied Hotkeys/Apps may reference a single
                    # project-local function-only Lib. Apply exactly the same
                    # narrow contract used by the upload writer, rather than
                    # marking every #Include as requiring manual review.
                    if folder == 'Lib':
                        references = {name}
                        scoped = False
                    else:
                        references = _local_library_dependencies(content, path.name)
                        without_lib = '\n'.join(line for line in content.splitlines()
                                                if not INCLUDE.match(line.strip()))
                        scoped = _script_scope(without_lib, filename=path.name)
                    linked_resources = _static_resource_dependencies(content, path.name)
                    _verified_local_lib_graph(
                        references, lambda ref: _file_info(_path(root, ref)), resource_refs=linked_resources)
                    for resource in linked_resources:
                        if not _path(root, resource).is_file():
                            raise IncludeOperationError(f'{resource}: required project resource is missing from the batch and project')
                        _file_info(_path(root, resource))
                    complex_source = False
                except (IncludeOperationError, TransactionError, UnicodeError, OSError):
                    scoped = False
                    complex_source = True
            except UnicodeDecodeError:
                complex_source = True
                scoped = False
            safe=(SIMPLE.fullmatch(path.name) is not None and not complex_source and marker_ok)
            # A standalone Lib that defines the function named by its file
            # can be auto-loaded by AHK without an explicit Main #Include.
            # Keep it in the backend inventory for collision/hash checks, but
            # omit it from the checkbox list unless explicitly included.
            autoload=False
            if folder == 'Lib' and not linked and not complex_source:
                try:
                    _validate_library(content, path.name)
                    autoload=True
                except IncludeOperationError:
                    pass
            result.append({'path':name,'hash':digest,'scoped':scoped,'autoload':autoload,
                           'status':'included' if linked else ('ready' if safe else 'review')})
    removable = _managed_removals(lines, result)
    for item in result:
        item['removable'] = item['path'] in removable
    # Flag case-insensitive collisions across differently cased names to prevent
    # Windows filesystem aliases from becoming inconsistent include entries.
    keys={}
    for item in result:
        key=item['path'].casefold()
        if key in keys:
            item['status']='review'
            keys[key]['status']='review'
        keys[key]=item
    return root, main_data, main_hash, lines, encoding, eol, included, result


def include_inventory(pid: str) -> dict:
    root, _, digest, _, _, _, _, items=_sources(pid)
    from core.project_transactions import hotstring_custom_dir
    return {'main_hash':digest, 'files':items, 'hotstring_custom_dir':hotstring_custom_dir(root)}


def include_add(pid: str, *, main_hash: str, selected: list[dict], interpreter: Path, acknowledged: bool = False, removed: list[dict] | None = None) -> dict:
    if acknowledged is not True:
        raise IncludeOperationError('Explicit confirmation is required before adding executable scripts')
    if not isinstance(main_hash,str) or HASH.fullmatch(main_hash) is None:
        raise IncludeOperationError('Invalid Main source hash')
    removed = [] if removed is None else removed
    if (not isinstance(selected, list) or not isinstance(removed, list)
        or not 1 <= len(selected) + len(removed) <= MAX_ATTACH):
        raise IncludeOperationError('Select between 1 and 19 AHK sources')
    if any(not isinstance(f,dict) or set(f)!={'path','hash'} or
           not isinstance(f['path'],str) or not isinstance(f['hash'],str) or
           HASH.fullmatch(f['hash']) is None for f in selected + removed):
        raise IncludeOperationError('Invalid selected source')
    names=[f['path'] for f in selected + removed]
    if len(set(n.casefold() for n in names))!=len(names):
        raise IncludeOperationError('Duplicate selected source')
    _, main_raw, digest, lines, encoding, eol, _, inventory=_sources(pid)
    if digest!=main_hash:
        raise IncludeOperationError('Main changed externally; refresh the include list')
    by_name={item['path']:item for item in inventory}
    choices=[]
    dependencies={}
    scoped_paths=set()
    root=_root_for_id(pid)
    for item in selected:
        listed=by_name.get(item['path'])
        if not listed or listed['status']!='ready' or listed['hash']!=item['hash']:
            raise IncludeOperationError('Selected source changed or is not eligible')
        choices.append(item['path'])
        if listed['scoped']:
            scoped_paths.add(item['path'])
        dependencies[item['path']]=item['hash']
        # Re-read and pin every local Lib dependency. The UI inventory is
        # informational, not authority to omit dependency revalidation.
        source_raw, current_hash = _file_info(_path(root, item['path']))
        if current_hash != item['hash']:
            raise IncludeOperationError('Selected source changed or is not eligible')
        try:
            references = ({item['path']} if item['path'].startswith('AHK/Lib/') else
                          _local_library_dependencies(source_raw.decode('utf-8-sig'), item['path']))
        except UnicodeError as exc:
            raise IncludeOperationError('AHK source must be UTF-8') from exc
        linked_resources = _static_resource_dependencies(source_raw.decode('utf-8-sig'), item['path'])
        dependencies.update(_verified_local_lib_graph(
            references, lambda ref: _file_info(_path(root, ref)), resource_refs=linked_resources))
        # Pin resources referenced directly AND through any local Lib in the
        # verified graph; a late external edit must abort the Main commit.
        for resource in linked_resources:
            target = _path(root, resource)
            if not target.is_file():
                raise IncludeOperationError(f'{resource}: required project resource is missing from the batch and project')
            dependencies[resource] = _file_info(target)[1]
    # Unlink only paths with a unique, byte-exact managed directive in Main.
    # Pin their current source hash as well; late edits abort the transaction.
    removable = _managed_removals(lines, inventory)
    for item in removed:
        listed = by_name.get(item['path'])
        if (not listed or listed['status'] != 'included' or not listed['removable']
            or listed['hash'] != item['hash'] or item['path'] not in removable):
            raise IncludeOperationError('The selected Main include cannot be safely disconnected')
        source_raw, current_hash = _file_info(_path(root, item['path']))
        if current_hash != item['hash']:
            raise IncludeOperationError('Selected source changed or is not eligible')
        dependencies[item['path']] = current_hash
    for start, end in sorted((removable[i['path']] for i in removed), reverse=True):
        del lines[start:end]
    anchors=_anchor_indices(lines)
    # A dedicated Lib section precedes user hotkeys. Older Main templates
    # receive it only on the first explicit Lib link, preserving other lines.
    lib_choices = sorted((n for n in choices if n.startswith('AHK/Lib/')), key=str.casefold)
    if lib_choices and 'Lib' not in anchors:
        at = _lib_insert_position(lines, anchors['Hotkeys'])
        lines[at:at] = [LIB_HEADING + eol, LIB_MARKER + eol, eol]
        anchors = _anchor_indices(lines)
    # Group by fixed marker, insert bottom-up. Retain every original line byte
    # for byte-equivalent BOM/CRLF/comment preservation.
    for folder in ('Apps','Hotkeys','Lib'):
        paths=sorted((name for name in choices if name.startswith('AHK/'+folder+'/')),key=str.casefold)
        if not paths:continue
        at=anchors[folder]+1
        block=_include_block(paths, eol, scoped_paths)
        # Template markers must occupy their own full lines. Prevent appending
        # to a preceding line if it was missing a final newline.
        if not lines[anchors[folder]].endswith(('\r\n','\n')):
            raise IncludeOperationError('Main insertion marker must end with a newline')
        lines[at:at]=[block]
    result=''.join(lines).encode(encoding)
    if result==main_raw:
        raise IncludeOperationError('There are no new includes to add')
    return commit_v1_changes(pid, {'AHK/Main.ahk':result}, {'AHK/Main.ahk':digest},
                             interpreter=interpreter, dependencies=dependencies)


def include_upload(pid: str, *, main_hash: str, uploads: list[dict],
                   interpreter: Path, acknowledged: bool = False) -> dict:
    """Step 04: copy browser-picked sources + attach to Main as ONE validated transaction.

    No paths from the user's computer are accepted. Each upload has a safe
    basename and a fixed, selected destination; existing project files are
    never replaced. The browser is not allowed to nominate an arbitrary path.
    """
    if acknowledged is not True:
        raise IncludeOperationError('Review and confirmation are required')
    if not isinstance(main_hash, str) or not HASH.fullmatch(main_hash):
        raise IncludeOperationError('Invalid Main source hash')
    if not isinstance(uploads, list) or not 1 <= len(uploads) <= MAX_UPLOAD:
        raise IncludeOperationError('Choose between 1 and 12 AHK files')
    _ensure_v1(pid)
    root, main_raw, digest, lines, encoding, eol, included, inventory = _sources(pid)
    if digest != main_hash:
        raise IncludeOperationError('Main changed externally; reload the dialog')
    # Preserve the managed-template path, including refusal of partial or
    # damaged markers. Hand-authored Main files use the bounded user include
    # planner for Hotkeys/Apps, or the original ordered headings for Libs.
    # Copy-only uploads need no slot.
    anchors = (_anchor_indices(lines)
               if any(line.strip() in (*MARKERS.values(), LIB_MARKER) for line in lines)
               else None)
    names = []
    scoped_paths=set()
    explicit_libraries=[]
    snippet_sources=[]
    new_content = {}
    total = 0
    seen = {i['path'].casefold() for i in inventory}
    batch_library_functions = set()
    # A hash-pinned dependency already on disk is never staged as an upload.
    existing_dependencies = {}
    local_lib_refs = set()
    resource_refs = set()
    for f in uploads:
        if not isinstance(f, dict) or set(f) != {'name', 'folder', 'content'}:
            raise IncludeOperationError('Invalid uploaded file')
        name, folder, encoded = f['name'], f['folder'], f['content']
        if (not isinstance(name, str)
            or not (RESOURCE_SIMPLE.fullmatch(name) if folder=='Resources' else SIMPLE.fullmatch(name))
            or folder not in (*MARKERS, 'Lib', 'LibExplicit', 'AppsStandalone', 'Snippets', 'Resources') or not isinstance(encoded, str)):
            raise IncludeOperationError('Only simple named .ahk files are supported')
        if len(encoded) > (MAX_SOURCE_SIZE * 4 // 3 + 8):
            raise IncludeOperationError('Uploaded AHK source exceeds size limit')
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise IncludeOperationError('Uploaded file has invalid encoding') from exc
        total += len(raw)
        if not raw or len(raw)>MAX_SOURCE_SIZE or total>MAX_UPLOAD_BYTES:
            raise IncludeOperationError('Empty or oversized file')
        if folder=='Resources':
            # Not executable, not linked and never parsed as AHK. Restrict
            # extensions and check magic bytes of permitted image assets.
            suffix=Path(name).suffix.lower()
            magic={'.png':raw.startswith(b'\x89PNG\r\n\x1a\n'),
                   '.jpg':raw.startswith(b'\xff\xd8\xff'),'.jpeg':raw.startswith(b'\xff\xd8\xff'),
                   '.gif':raw.startswith((b'GIF87a',b'GIF89a')),'.bmp':raw.startswith(b'BM'),
                   '.ico':raw.startswith(b'\x00\x00\x01\x00')}
            if suffix in magic and not magic[suffix]:
                raise IncludeOperationError(f'{name}: invalid resource file signature')
            if suffix not in magic:
                if b'\x00' in raw:
                    raise IncludeOperationError(f'{name}: resource text must not be binary')
                try:raw.decode('utf-8-sig')
                except UnicodeDecodeError as exc:raise IncludeOperationError(f'{name}: resource text must be UTF-8') from exc
            rel='Resources/'+name
            if rel.casefold() in seen or _path(root,rel).exists():
                raise IncludeOperationError('Resource already exists; no overwrite is permitted')
            seen.add(rel.casefold());new_content[rel]=raw
            continue
        if b'\x00' in raw:
            raise IncludeOperationError('Empty, binary or oversized AHK file')
        try:source_text = raw.decode('utf-8-sig')
        except UnicodeDecodeError as exc:raise IncludeOperationError('AHK file must be UTF-8') from exc
        resource_refs.update(_static_resource_dependencies(source_text, name))
        if folder=='Snippets':
            from core.external_snippets import uploaded_snippet_path
            rel=uploaded_snippet_path(root,name,raw,'v1')
            if rel.casefold() in seen or rel.casefold() in included:
                raise IncludeOperationError('An AHK file with that name already exists in the destination')
            seen.add(rel.casefold());new_content[rel]=raw;snippet_sources.append(rel)
            continue
        # Only canonical local Lib #Include is allowed from Hotkeys/Apps.
        # The bounded graph is checked against the full batch afterwards.
        if folder in ('Hotkeys','Apps'):
            refs = _local_library_dependencies(source_text, name)
            local_lib_refs.update(refs)
            # _script_scope intentionally rejects unreviewed includes.
            without_lib = '\n'.join(line for line in source_text.splitlines()
                                    if not INCLUDE.match(line.strip()))
            scoped=_script_scope(without_lib, filename=name)
        elif folder in ('Lib', 'LibExplicit'):
            # Function-only validator handles allowed local Lib includes and
            # rejects scoped directives or top-level hotkeys itself.
            scoped=False
        else:
            scoped=_script_scope(source_text, filename=name)
        if folder in ('Lib', 'LibExplicit'):
            if folder == 'Lib':
                local_lib_refs.update(_validate_library(source_text, name))
            else:
                local_lib_refs.update(_validate_explicit_library(source_text, name, allow_leaf_include=True))
            if scoped:
                raise IncludeOperationError(f'{name}: scoped directives are not supported in function libraries')
            # Detect a safe subset of duplicate function declarations inside
            # the selected batch. Do not infer arbitrary nested dependencies.
            if folder == 'LibExplicit' or any(INCLUDE.match(line.strip()) for line in source_text.splitlines()):
                _, names_in_library = _scan_explicit_library(source_text, name, allow_leaf_include=True)
            else:
                # Copy-only autoload retains its legacy bounded recognition,
                # including source forms outside the explicit-link subset.
                try:
                    _, names_in_library = _scan_explicit_library(source_text, name)
                except IncludeOperationError:
                    names_in_library = re.findall(
                        r'^\s*([A-Za-z_][A-Za-z0-9_]*)\s*\([^\r\n]*\)\s*(?:\{[^\r\n]*|\r?\n\s*\{)',
                        source_text, flags=re.M)
                    names_in_library = [symbol for symbol in names_in_library if symbol.casefold() not in
                                        {'if', 'while', 'for', 'loop', 'switch', 'catch', 'try', 'return', 'else', 'until'}]
            for function in names_in_library:
                folded = function.casefold()
                if folded in batch_library_functions:
                    raise IncludeOperationError(f'{name}: function {function} is defined in multiple uploaded libraries')
                batch_library_functions.add(folded)
        rel = 'AHK/' + ('Lib' if folder == 'LibExplicit' else 'Apps' if folder == 'AppsStandalone' else folder) + '/' + name
        if scoped:
            scoped_paths.add(rel)
        if rel.casefold() in seen or rel.casefold() in included:
            raise IncludeOperationError('An AHK file with that name already exists in the destination')
        seen.add(rel.casefold())
        dest = _path(root, rel)
        if dest.exists():
            raise IncludeOperationError('Cannot overwrite an existing AHK file')
        if folder == 'LibExplicit':
            explicit_libraries.append(rel)
        elif folder not in ('Lib', 'AppsStandalone'):
            names.append(rel)
        new_content[rel] = raw
    # Validate the complete bounded Lib graph, including uploaded explicit
    # bundles and existing dependencies.  Existing nodes are hash-pinned and
    # checked again during the transaction; staged nodes are committed as a
    # single all-or-nothing batch. Do not expand arbitrary include paths.
    new_casefold = {n.casefold(): n for n in new_content}
    def read_library(ref):
        staged = new_casefold.get(ref.casefold())
        if staged is not None:
            if staged != ref:
                raise IncludeOperationError('Library graph has conflicting file-name casing')
            raw = new_content[staged]
            return raw, hashlib.sha256(raw).hexdigest()
        path = _path(root, ref)
        if not path.is_file():
            raise IncludeOperationError(f'{ref}: required Lib dependency is missing from the batch and project')
        raw, digest_ref = _file_info(path)
        existing_dependencies[ref] = digest_ref
        return raw, digest_ref
    # Include dependency-bearing autoload roots as well as explicit bundles.
    # Otherwise starting a graph from each root's CHILD would incorrectly let
    # an extra level evade the depth limit for an unlinked autoload function.
    nested_autoload_roots = {
        rel for rel, raw in new_content.items()
        if rel.startswith('AHK/Lib/')
        and any(INCLUDE.match(line.strip()) for line in raw.decode('utf-8-sig').splitlines())
    }
    _verified_local_lib_graph(local_lib_refs | set(explicit_libraries) | nested_autoload_roots,
                              read_library, resource_refs=resource_refs)
    # Resource names collected from all stages of the dependency graph are
    # resolved only against this transaction's uploads or the project root.
    for resource in sorted(resource_refs, key=str.casefold):
        staged = new_casefold.get(resource.casefold())
        if staged is not None:
            if staged != resource:
                raise IncludeOperationError('Project resource has conflicting file-name casing')
            continue
        target = _path(root, resource)
        if not target.is_file():
            raise IncludeOperationError(f'{resource}: required project resource is missing from the batch and project')
        existing_dependencies[resource] = _file_info(target)[1]
    if anchors is None:
        by_slot = {}
        if explicit_libraries:
            by_slot[_legacy_library_slot(lines)] = sorted(explicit_libraries, key=str.casefold)
        if names:
            from core.v1_hotkey_operations import HotkeyOperationError, _builder_contract, _existing_main_include_slot
            # Compute every slot against the same ORIGINAL Main. A batch's
            # uploaded sources are not on disk yet and must never be treated
            # as trusted existing boundaries. Insert bottom-up and retain
            # original relative order, including all comments and resets.
            source_lines = [line.rstrip('\r\n') for line in lines]
            with _builder_contract() as parser:
                for name in sorted(names, key=lambda n: (not n.startswith('AHK/Hotkeys/'), n.casefold())):
                    folder, filename = name.rsplit('/', 1)
                    try:
                        at, pins = _existing_main_include_slot(parser, root, source_lines, folder, filename)
                    except HotkeyOperationError as exc:
                        # Reuse the Home upload's established localized error.
                        raise IncludeOperationError('Main has no unique safe include insertion marker') from exc
                    for rel, expected_hash in pins.items():
                        if rel in existing_dependencies and existing_dependencies[rel] != expected_hash:
                            raise IncludeOperationError('Selected source changed or is not eligible')
                        existing_dependencies[rel] = expected_hash
                    by_slot.setdefault(at, []).append(name)
        for at, paths in sorted(by_slot.items(), reverse=True):
            if at and not lines[at - 1].endswith(('\r\n', '\n')):
                raise IncludeOperationError('Main insertion marker must end with a newline')
            lines[at:at] = [_include_block(paths, eol, scoped_paths)]
    else:
        if explicit_libraries and 'Lib' not in anchors:
            at = _lib_insert_position(lines, anchors['Hotkeys'])
            lines[at:at] = [LIB_HEADING + eol, LIB_MARKER + eol, eol]
            anchors = _anchor_indices(lines)
        for folder in ('Apps', 'Hotkeys', 'Lib'):
            paths = sorted((n for n in (explicit_libraries if folder == 'Lib' else names)
                            if n.startswith('AHK/' + folder + '/')), key=str.casefold)
            if not paths:
                continue
            at = anchors[folder] + 1
            if not lines[anchors[folder]].endswith(('\r\n', '\n')):
                raise IncludeOperationError('Main insertion marker must end with a newline')
            block = _include_block(paths, eol, scoped_paths)
            lines[at:at] = [block]
    # A function library is discoverable by AHK's Lib autoload naming rule.
    # Its upload does NOT insert an executable #Include into Main. Keep Main
    # byte-for-byte unchanged when the batch contains only Lib files.
    if names or explicit_libraries or snippet_sources:
        result = ''.join(lines).encode(encoding)
        if snippet_sources:
            from core.external_snippets import plan_uploaded_snippets
            result,pins=plan_uploaded_snippets(root,result,snippet_sources,'v1',new_content)
            for rel,digest_ref in pins.items():
                if rel in existing_dependencies and existing_dependencies[rel]!=digest_ref:
                    raise IncludeOperationError('Main changed externally; reload the dialog')
                existing_dependencies[rel]=digest_ref
        changes = {'AHK/Main.ahk': result, **new_content}
        expected = {'AHK/Main.ahk': digest, **{n: None for n in new_content}}
        return commit_v1_changes(pid, changes, expected, interpreter=interpreter,
                                 dependencies=existing_dependencies)
    return commit_v1_changes(pid, new_content, {n: None for n in new_content},
                             interpreter=interpreter, dependencies={'AHK/Main.ahk': digest})
