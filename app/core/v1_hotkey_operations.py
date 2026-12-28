"""Step 03: project-bound static-hotkey edit/delete/add-existing operations.

Reuses the legacy builder's *ownership parser* and delegates every file commit
through the staged AHK v1 validator and crash-recoverable transaction layer.
This module is called only from the project-aware server endpoint. The
legacy editor's ACK bridge must still pass full Windows end-to-end testing.
No AHK execution or protocol registration takes place in this module.
"""
from __future__ import annotations

import base64
import hashlib
import re
import shutil
import tempfile
from pathlib import Path
from contextlib import contextmanager

from core.project_transactions import TransactionError, _path
from core.project_write_adapter import commit_v1_changes, LEGACY_BUILDER, ROOT, _ensure_v1
from core.map_engine_stage import stage_parser
from map_engine.project_parser import isolated_parser
from project_store import _id, _read_registry, _folder

MAX_PAYLOAD = 20_000
_SHA256_RE = re.compile(r'[0-9a-fA-F]{64}\Z')


class HotkeyOperationError(TransactionError):
    pass


@contextmanager
def _builder_contract():
    """Load only the ownership parser into a disposable import root."""
    with tempfile.TemporaryDirectory(prefix='ahkmap-hotkey-parser-') as directory:
        root = Path(directory)
        location = root / 'Hotkey map'
        location.mkdir()
        stage_parser(LEGACY_BUILDER, location)
        shutil.copyfile(ROOT / 'VERSION.ini', root / 'VERSION.ini')
        with isolated_parser(location) as module:
            from core.v1_output_literals import configure_managed_output_literals
            configure_managed_output_literals(module)
            from core.character_output_keys import extend_character_parser
            extend_character_parser(module)
            from core.v1_structured_hotkeys import extend_structured_hotkeys
            extend_structured_hotkeys(module)
            from core.v1_conditional_hotkeys import extend_conditional_hotkeys
            extend_conditional_hotkeys(module)
            from core.v1_virtual_source_c53 import extend_shared_alias_parser
            extend_shared_alias_parser(module)
            yield module


def _decode_code(encoded: str) -> list[str]:
    if not isinstance(encoded, str) or not 1 <= len(encoded) <= 100_000:
        raise HotkeyOperationError('Invalid hotkey payload')
    try:
        raw = base64.urlsafe_b64decode(encoded + '=' * (-len(encoded) % 4))
        if len(raw) > 30_000:
            raise ValueError('Compressed payload too large')
        # Avoid unbounded decompression on an untrusted payload.
        import zlib
        inflater = zlib.decompressobj(16 + zlib.MAX_WBITS)
        data = inflater.decompress(raw, MAX_PAYLOAD * 4 + 1)
        if len(data) > MAX_PAYLOAD * 4 or inflater.unconsumed_tail or not inflater.eof:
            raise ValueError('Compressed payload exceeds permitted size')
        text = data.decode('utf-8').replace('\r\n', '\n').replace('\r', '\n')
    except (ValueError, UnicodeError, OSError, EOFError, base64.binascii.Error, zlib.error) as exc:
        raise HotkeyOperationError('Invalid compressed hotkey text') from exc
    if not 1 <= len(text) <= MAX_PAYLOAD or '\x00' in text:
        raise HotkeyOperationError('Invalid hotkey text')
    return text.splitlines()


def _win_hotkey_label(parser, code):
    """A Win-prefixed supported native label, not a #directive with :: in it."""
    from core.v2_conditional_hotkeys import supported_trigger
    match = parser._match_static_hotkey_label(code)
    if not match or not code.startswith('#'):
        return False
    lhs = match[3]
    # The v1 editor also supports literal scan/virtual-key identifiers.
    legacy = re.fullmatch(r'(?:[<>]?[+^!#]){1,4}(?:vk[0-9a-f]{2}(?:sc[0-9a-f]{3})?|sc[0-9a-f]{3})', lhs, re.I)
    if legacy:
        modifiers = re.findall(r'[+^!#]', lhs)
        if len(set(modifiers)) != len(modifiers):
            legacy = None
    return bool(supported_trigger(lhs) or legacy)


def _validate_candidate(parser, lines: list[str]):
    """Permit one independently owned hotkey, no surrounding directives/code."""
    if not lines or len(lines) > 500:
        raise HotkeyOperationError('Expected one static hotkey block')
    codes = parser._hotkey_code_lines(lines)
    blocks = parser._static_hotkey_edit_blocks(lines)
    if len(blocks) != 1:
        raise HotkeyOperationError('Hotkey block is not uniquely editable')
    block = next(iter(blocks.values()))
    if block['edit_mode'] != 'static_block':
        raise HotkeyOperationError('Complex hotkey requires manual source editing')
    start, end = block['start_line'], block['end_line']
    for index, code in enumerate(codes, 1):
        if code and not start <= index <= end:
            raise HotkeyOperationError('Code outside the owned hotkey block is forbidden')
    label_line = next(iter(blocks))
    if any(line.strip().startswith('#') and not (i == label_line and _win_hotkey_label(parser, codes[i-1]))
           for i, line in enumerate(lines, 1)):
        raise HotkeyOperationError('Preprocessor directives are not accepted in hotkey edits')
    if any(line.lstrip().startswith(('/*', '*/')) for line in lines):
        raise HotkeyOperationError('Block comments require manual editing')
    if any(line.lstrip().startswith('(') for line in lines):
        raise HotkeyOperationError('Continuation sections require manual editing')


def _project_root(project_id: str) -> Path:
    pid = _id(project_id)
    registry = _read_registry()
    item = next((r for r in registry['projects'] if r['id'] == pid), None)
    if item is None:
        raise HotkeyOperationError('Unknown project')
    _ensure_v1(pid)
    return _folder(item)


def _keymap_collision_pin(root: Path) -> dict[str,str | None]:
    # Source-derived collision decisions must remain valid through staged AHK
    # validation. Pin both existence and bytes of the associated KeymapsData.
    relative='AHK/Features/KeymapsData.ahk'
    path=_path(root,relative)
    from core.output_hotkey_collision import v2_collision_pins
    return {relative:hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None,
            **v2_collision_pins(root)}


def _source_name(source: str) -> str:
    if source == 'AutoHotkey_Main.AHK':
        return 'AHK/Main.ahk'
    if not isinstance(source, str) or not source.startswith('AHK/') or not source.lower().endswith('.ahk'):
        raise HotkeyOperationError('Source is outside the project AHK tree')
    return source


def _read_source(path: Path):
    raw = path.read_bytes()
    if len(raw) > 2 * 1024 * 1024:
        raise HotkeyOperationError('Source file is too large')
    bom = raw.startswith(b'\xef\xbb\xbf')
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeError as exc:
        raise HotkeyOperationError('Source encoding must be UTF-8') from exc
    newline = '\r\n' if '\r\n' in text else '\n'
    final_newline = text.endswith(('\r\n', '\n'))
    keepends = text.splitlines(keepends=True)
    return raw, [line.rstrip('\r\n') for line in keepends], keepends, bom, newline, final_newline


def update_static_hotkey(project_id: str, *, op: str, source: str, start_line: int,
                         end_line: int, source_hash: str, source_file_hash: str,
                         encoded_payload: str | None = None, action_name: str | None = None,
                         interpreter: Path) -> dict:
    """Stage and commit an edit/delete of a verified legacy static hotkey.

    Caller MUST hold the app's per-project lock. All displayed source hashes
    are checked against the real file and the legacy ownership parser. Only
    then is a full-file replacement constructed. AHK v1 /iLib is mandatory;
    an absent interpreter or failed validation makes the operation fail closed.
    """
    if op not in ('edit', 'delete'):
        raise HotkeyOperationError('This Step 03 writer supports edit/delete only')
    if type(start_line) is not int or type(end_line) is not int or not 1 <= start_line <= end_line <= 100_000:
        raise HotkeyOperationError('Invalid source range')
    if any(not isinstance(h, str) or not _SHA256_RE.fullmatch(h) for h in (source_hash, source_file_hash)):
        raise HotkeyOperationError('Missing or invalid source checksums')
    # None preserves the raw-code contract of older clients. An explicit empty
    # string removes the separately edited annotation; it is not a missing field.
    if action_name is not None and (op != 'edit' or not isinstance(action_name, str) or
            len(action_name) > 200 or any(ord(ch) < 32 or ord(ch) == 127 for ch in action_name)):
        raise HotkeyOperationError('Invalid single-line hotkey description')
    root = _project_root(project_id)
    collision_pins=_keymap_collision_pin(root)
    name = _source_name(source)
    target = _path(root, name)
    if not target.is_file():
        raise HotkeyOperationError('Hotkey source file is missing')
    raw, lines, original_lines, bom, newline, final_newline = _read_source(target)
    if hashlib.sha256(raw).hexdigest() != source_file_hash.casefold():
        raise HotkeyOperationError('Source changed since Map was generated')
    with _builder_contract() as parser:
        blocks = parser._static_hotkey_edit_blocks(lines)
        matches = [b for b in blocks.values() if b['edit_mode'] == 'static_block'
                   and b['start_line'] == start_line and b['end_line'] == end_line
                   and b['source_hash'] == source_hash.casefold()]
        if len(matches) != 1:
            raise HotkeyOperationError('Source ownership could not be verified')
        from core.hotkey_source_format import indent_block, deletion_start
        codes=parser._hotkey_code_lines(lines)
        section_start=0; directive=''
        for i,c in enumerate(codes[:start_line-1]):
            if re.match(r'(?i)^#If(?:Win\w*|\b)',c):section_start=i+1;directive=c
        scoped=bool(directive and not re.fullmatch(r'(?i)#If(?:Win\w*)?\s*',directive))
        replacement = [] if op == 'delete' else indent_block(_decode_code(encoded_payload),scoped)
        if op == 'edit':
            _validate_candidate(parser, replacement)
            if action_name is not None:
                # The modal detaches the directly owned annotation from its
                # code field. Restore it through the same bounded source span,
                # without claiming comments/directives outside that span.
                label_index = next(i for i, code in enumerate(parser._hotkey_code_lines(replacement))
                                   if parser._match_static_hotkey_label(code))
                original = lines[start_line-1:end_line]
                old_index = next(i for i, code in enumerate(parser._hotkey_code_lines(original))
                                 if parser._match_static_hotkey_label(code))
                old_comment = original[old_index-1].lstrip() if old_index else ''
                old_description = parser.find_action_annotation(original, old_index)
                description = action_name.strip()
                if description:
                    indent = re.match(r'[ \t]*', replacement[label_index])[0]
                    if old_comment.startswith(';') and old_description == description:
                        annotation = old_comment  # Preserve explicit @map and existing spelling.
                    else:
                        ambiguous = (re.fullmatch(r'(?i)return', description) or
                                     parser._match_static_hotkey_label(description) or
                                     description.startswith(('#','@')))
                        annotation = ('; @map: ' if ambiguous else '; ') + description
                    replacement.insert(label_index, indent + annotation)
                elif old_description and label_index and replacement[label_index-1].lstrip().startswith(';'):
                    # Clearing the name must not silently promote a remaining
                    # ordinary note to the new action name. Keep the note.
                    replacement.insert(label_index, '')
                _validate_candidate(parser, replacement)
            from core.output_hotkey_collision import output_for_hotkey
            old_label=next((parser._match_static_hotkey_label(x)
                            for x in parser._hotkey_code_lines(lines[start_line-1:end_line])
                            if parser._match_static_hotkey_label(x)),None)
            next_label=next((parser._match_static_hotkey_label(x)
                             for x in parser._hotkey_code_lines(replacement)
                             if parser._match_static_hotkey_label(x)),None)
            # Reuse the original file's verified #If scope. A contextual
            # hotkey must not be rejected as if it were a Global binding.
            scope='Global'
            for code in parser._hotkey_code_lines(lines[:start_line-1]):
                if re.match(r'(?i)^#If(?:Win\w*|\b)',code):
                    scope=parser.simple_hotkey_destination_context(code)
            if next_label and (not old_label or old_label[0].casefold()!=next_label[0].casefold()):
                if output_for_hotkey(parser,root,next_label[0],scope):
                    raise HotkeyOperationError('This combination already has a custom output; remove it before changing the hotkey')
    # Preserve untouched lines byte-for-byte, even in mixed-CRLF sources.
    if op=='delete':
        # Remove the separator introduced immediately before the owned block.
        # Preserve the directive and other manual content in the section.
        # An otherwise empty bounded held-key section can be removed along
        # with its redundant restore. Do not consume unrelated comments.
        from core.v1_conditional_hotkeys import term_key
        conditional=re.match(r'(?i)^#If\s+(.+)',directive)
        with _builder_contract() as parser:
            parts=parser.split_top_level_and(conditional[1]) if conditional else []
        held=any(term_key(p) for p in parts) and all(term_key(p) or re.fullmatch(r'(?i)WinActive\s*\(\s*"[\w .()\-]+"\s*\)',p) for p in parts)
        if (section_start and held and start_line-1==section_start
            and (end_line==len(lines) or re.match(r'(?i)^#If(?:Win\w*|\b)',codes[end_line]))):
            start_line=section_start
            previous=next((c for c in reversed(codes[:section_start-1]) if re.match(r'(?i)^#If(?:Win\w*|\b)',c)),'#If')
            if end_line<len(lines) and codes[end_line].casefold()==previous.casefold():end_line+=1
        else:
            start_line=deletion_start(lines,start_line-1,section_start)+1
    suffix = original_lines[end_line:]
    suffix_needs_newline = bool(suffix) or (final_newline and end_line == len(original_lines))
    new_block = ''.join(line + (newline if index + 1 < len(replacement) or suffix_needs_newline else '')
                        for index, line in enumerate(replacement))
    text = ''.join(original_lines[:start_line - 1]) + new_block + ''.join(suffix)
    if op=='delete' and not suffix and not final_newline: text=text.rstrip('\r\n')
    new_bytes = text.encode('utf-8-sig' if bom else 'utf-8')
    if new_bytes == raw:
        return {'project_id':project_id, 'updated':[], 'hashes':{name:source_file_hash.casefold()}}
    return commit_v1_changes(project_id, {name:new_bytes}, {name:source_file_hash.casefold()}, interpreter=interpreter, dependencies=collision_pins)


def _linked_context_inventory(parser, root):
    """Bounded literal include traversal for additive context writes only.

    Keep exact scope and source bytes. Unknown include forms fail closed;
    neither unlinked files nor a browser-provided directive grant authority.
    """
    paths = {p.relative_to(root).as_posix().casefold(): p.relative_to(root).as_posix()
             for p in (root/'AHK').rglob('*.ahk') if p.is_file()}
    pins, initial, definitions, labels = {}, {}, {}, []
    visited, stack = set(), set()
    directive_re = re.compile(r'(?i)^#If(?:Win\w*|\b)')
    include_re = re.compile(r'(?i)^#Include\s*,?\s*%A_ScriptDir%[\\/]([^%<>;]+\.ahk)$')
    def visit(name, scope='', depth=0):
        if depth>16 or name in stack or len(visited)>128:
            raise HotkeyOperationError('Cannot verify linked application contexts')
        if name in visited:return scope
        visited.add(name);stack.add(name)
        # Runtime is immutable and is not an allowed write dependency.
        if name.casefold().startswith('ahk/_runtime/'):
            if name.casefold()!='ahk/_runtime/keymaps.ahk':
                raise HotkeyOperationError('Cannot verify linked application contexts')
            path=root/name
            if path.is_symlink() or path.parent.is_symlink() or not path.is_file() or path.stat().st_size>2*1024*1024:
                raise HotkeyOperationError('Cannot verify linked application contexts')
            if any(directive_re.match(c) or re.match(r'(?i)^#Include(?:Again)?\b',c) for c in parser._hotkey_code_lines(path.read_text(encoding='utf-8-sig').splitlines())):
                raise HotkeyOperationError('Cannot verify linked application contexts')
            stack.remove(name)
            return scope
        path=_path(root,name)
        raw,lines,*_= _read_source(path)
        pins[name]=hashlib.sha256(raw).hexdigest();initial[name]=scope
        for code in parser._hotkey_code_lines(lines):
            if directive_re.match(code):
                scope=code
                ctx=parser.simple_hotkey_destination_context(code)
                if ctx and ctx!='Global':
                    definitions.setdefault(ctx.casefold(),set()).add(code)
            elif re.match(r'(?i)^#Include(?:Again)?\b',code):
                m=include_re.fullmatch(code)
                if not m:raise HotkeyOperationError('Cannot verify linked application contexts')
                rel='AHK/'+m[1].strip().strip('"').replace('\\','/')
                child=paths.get(rel.casefold())
                if not child:raise HotkeyOperationError('Cannot verify linked application contexts')
                scope=visit(child,scope,depth+1)
            else:
                label=parser._match_static_hotkey_label(code)
                if label:labels.append((name,scope,label[0]))
        stack.remove(name)
        return scope
    visit('AHK/Main.ahk')
    return pins,initial,definitions,labels


def _resolve_context_request(parser, root, context):
    if not isinstance(context,str) or not context or len(context)>300:
        raise HotkeyOperationError('A known destination context must be selected')
    pins,initial,defs,labels=_linked_context_inventory(parser,root)
    if context.startswith('@app:'):
        from core.project_context_operations import verified_hotkey_application
        exe=verified_hotkey_application(context)
        directive='#IfWinActive ahk_exe '+exe
        context=parser.simple_hotkey_destination_context(directive)
        if not context or context.casefold() in ('global','*') or context.startswith('Condizione interna:'):
            raise HotkeyOperationError('Destination context is ambiguous')
        # Reuse an existing exact executable scope; refuse name collisions.
        existing=defs.get(context.casefold(),set())
        if existing:
            from core.v1_conditional_hotkeys import base_expression
            try:
                canonical=base_expression(parser,directive).casefold()
                if len(existing)!=1 or base_expression(parser,next(iter(existing))).casefold()!=canonical:
                    raise HotkeyOperationError('Destination context is ambiguous')
            except HotkeyOperationError:raise
            directive=next(iter(existing))
    elif context=='Global':directive='#If'
    else:
        existing=defs.get(context.casefold(),set())
        if len(existing)!=1:raise HotkeyOperationError('Destination context is ambiguous')
        directive=next(iter(existing))
        context=parser.simple_hotkey_destination_context(directive)
    return context,directive,pins,initial,labels


def add_static_hotkey(project_id: str, *, source: str, context: str,
                      source_file_hash: str, encoded_payload: str,
                      action_name: str, interpreter: Path) -> dict:
    """Append one parser-owned hotkey in a verified existing or new app scope.

    The legacy builder supplies scope and insertion ownership rules. R16
    can derive a bounded held-key #If variant from a verified simple scope.
    A complete staged AHK syntax check and crash-recoverable commit remain
    mandatory; runtime restarting is outside this writer.
    """
    if not isinstance(source_file_hash, str) or not _SHA256_RE.fullmatch(source_file_hash):
        raise HotkeyOperationError('Missing or invalid source checksum')
    if not isinstance(context, str) or not context or len(context) > 300:
        raise HotkeyOperationError('A known destination context must be selected')
    if not isinstance(action_name, str) or len(action_name) > 200 or any(
            ord(ch) < 32 or ord(ch) == 127 for ch in action_name):
        raise HotkeyOperationError('Invalid single-line hotkey description')
    root = _project_root(project_id)
    collision_pins=_keymap_collision_pin(root)
    name = _source_name(source)
    target = _path(root, name)
    if not target.is_file():
        raise HotkeyOperationError('Choose an existing project AHK file')
    raw, lines, original_lines, bom, newline, final_newline = _read_source(target)
    current_hash = hashlib.sha256(raw).hexdigest()
    if current_hash != source_file_hash.casefold():
        raise HotkeyOperationError('Source changed since Map was generated')
    block = _decode_code(encoded_payload)
    with _builder_contract() as parser:
        # The builder owns static-hotkey recognition. Never infer whether a
        # compound expression is an ordinary app context.
        available=parser.hotkey_editable_contexts(lines)
        added_scope=None
        # A missing context is an additive operation, not a bypass of the
        # existing ownership rules. Derive it from linked source or process.
        if context not in available or context.startswith('@app:'):
            context,desired,pins,initial,linked_labels=_resolve_context_request(parser,root,context)
            if name not in initial or (initial[name] and parser.simple_hotkey_destination_context(initial[name])!='Global'):
                raise HotkeyOperationError('Context is not writable in this source; refresh the Map')
            if any(re.match(r'(?i)^#Include(?:Again)?\b',c) for c in parser._hotkey_code_lines(lines)) or not _closed_source_regions(lines):
                raise HotkeyOperationError('Context is not writable in this source; refresh the Map')
            collision_pins.update({rel:h for rel,h in pins.items() if rel!=name})
            if context not in available:
                added_scope=desired
        placement_context=context if added_scope is None else ('Global' if 'Global' in available else next(iter(available),None))
        if placement_context is None:
            raise HotkeyOperationError('Context is not writable in this source; refresh the Map')
        from core.v1_conditional_hotkeys import split_candidate, conditional_directive, base_expression, scope_terms
        block, terms = split_candidate(parser, block)
        if action_name.strip():
            # Match the legacy editor's explicit annotation without adopting
            # the old protocol handler (which is not importable as a module).
            code = parser._hotkey_code_lines(block)
            label_index = next((i for i, item in enumerate(code)
                                if parser._match_static_hotkey_label(item)), None)
            if label_index is None:
                raise HotkeyOperationError('Hotkey label not found')
            description = action_name.strip()
            ambiguous = (re.fullmatch(r'(?i)return', description)
                         or parser._match_static_hotkey_label(description))
            comment = '; @map: ' if ambiguous else '; '
            block.insert(label_index, comment + description)
        _validate_candidate(parser, block)
        from core.output_hotkey_collision import output_for_hotkey
        new_label=next((parser._match_static_hotkey_label(x)
                        for x in parser._hotkey_code_lines(block)
                        if parser._match_static_hotkey_label(x)),None)
        if new_label and output_for_hotkey(parser,root,new_label[0],context):
            raise HotkeyOperationError('This combination already has a custom output; remove it before adding the hotkey')
        # Derive insertion sections from the original verified directives.
        # Only the bounded R16 variant may synthesize a new #If scope.
        codes = parser._hotkey_code_lines(lines)
        segments = []
        active, begin, directive = 'Global', 0, ''
        for i, code in enumerate(codes):
            if re.match(r'(?i)^#If(?:Win\w*|\b)', code):
                segments.append((begin, i, active, directive))
                active = parser.simple_hotkey_destination_context(code)
                begin, directive = i + 1, code
        segments.append((begin, len(lines), active, directive))
        targets = [seg for seg in segments if seg[2] == placement_context]
        directives = {seg[3] for seg in targets if seg[3]}
        if not targets or (placement_context != 'Global' and len(directives) != 1):
            raise HotkeyOperationError('Destination context is ambiguous')
        if terms and added_scope is None:
            # A new conditional variant must precede the general fallback.
            chosen = next((seg for seg in targets if any(parser._match_static_hotkey_label(c) for c in codes[seg[0]:seg[1]])), targets[-1])
        else:
            chosen = targets[-1]
        begin, end, _, directive = chosen
        new_labels = [parser._match_static_hotkey_label(code)
                      for code in parser._hotkey_code_lines(block)]
        new_labels = [info for info in new_labels if info]
        if len(new_labels) != 1:
            raise HotkeyOperationError('Expected exactly one new hotkey')
        # A logical context can span several disjoint #If sections. A
        # duplicate in any of them must not be bypassed by selecting another.
        if added_scope is not None and not terms:
            for rel,scope,lhs in linked_labels:
                if (parser.simple_hotkey_destination_context(scope) if scope else 'Global')==context and lhs.strip().casefold()==new_labels[0][0].strip().casefold():
                    raise HotkeyOperationError('That hotkey already exists in this context')
        if not terms and added_scope is None:
            for a, b, _, _ in targets:
                for other in codes[a:b]:
                    existing = parser._match_static_hotkey_label(other)
                    if existing and existing[0].strip().casefold() == new_labels[0][0].strip().casefold():
                        raise HotkeyOperationError('That hotkey already exists in this context')
        existing_blocks = parser._static_hotkey_edit_blocks(lines)
        # The destination must contain no executable code outside recognized
        # independently owned static blocks. This conservative contract avoids
        # changing behavior when adding into functions or auto-execute regions.
        owned = set()
        for block_info in existing_blocks.values():
            if block_info['edit_mode'] != 'static_block':
                continue
            for idx in range(block_info['start_line']-1, block_info['end_line']):
                owned.add(idx)
        def clean_section(a, b):
            return all(not codes[i] or i in owned for i in range(a, b))

        def has_owned_block(a, b):
            return any(v['edit_mode'] == 'static_block' and a <= v['start_line']-1 and v['end_line'] <= b
                       for v in existing_blocks.values())

        # A newly inserted context may leave an empty trailing #If reset.
        # Do not let that reset mask a verified earlier insertion boundary.
        empty_after_context = (added_scope is not None and not has_owned_block(begin, end)
                               and any(has_owned_block(a, b) for a,b,_,_ in targets))
        if not clean_section(begin, end) or empty_after_context:
            # A global fallback has lower priority than contextual variants.
            # Prefer the last earlier fully owned Global section rather than
            # rejecting a simple addition because a later section has a
            # timer label/function/unsupported hotkey. Never insert into the
            # opaque code itself, cross other directives (e.g. #InputLevel),
            # or change placement rules for synthesized conditional variants.
            fallback = None
            if placement_context == 'Global' and (not terms or added_scope is not None):
                for a, b, ctx, d in reversed(targets):
                    # No crossing non-context directives, including input
                    # levels. The new block uses the selected Global scope.
                    if any(c.startswith('#') and not re.match(r'(?i)^#If(?:Win\w*|\b)', c) and not _win_hotkey_label(parser, c)
                           for c in codes[a:end]):
                        continue
                    # First preserve the previously qualified whole-section
                    # fallback. Otherwise use a verified prefix whose next
                    # statement is an actual static hotkey label. This lets
                    # a read-only neighbor remain untouched.
                    if clean_section(a, b) and any(
                        v['edit_mode'] == 'static_block' and a <= v['start_line']-1 and v['end_line'] <= b
                        for v in existing_blocks.values()
                    ):
                        fallback = (a, b, ctx, d)
                        break
                    for v in sorted(existing_blocks.values(), key=lambda v: v['end_line'], reverse=True):
                        stop = v['end_line']
                        if (v['edit_mode'] != 'static_block' or not a <= v['start_line']-1 < stop <= b
                                or not clean_section(a, stop)):
                            continue
                        following = next((i for i in range(stop, b) if codes[i]), None)
                        if following is None or not parser._match_static_hotkey_label(codes[following]):
                            continue
                        # Do not mistake hidden continuation/block-comment
                        # text for harmless space between two hotkeys.
                        if any(line.strip() and not line.lstrip().startswith(';')
                               for line in lines[stop:following]):
                            continue
                        fallback = (a, stop, ctx, d)
                        break
                    if fallback is not None:
                        break
            if fallback is None:
                raise HotkeyOperationError('This source scope contains code that requires manual editing')
            begin, end, _, directive = fallback
        # Add after the last fully owned block, before unrelated footer
        # comments. Avoid a blind append that could absorb a user comment.
        last = max((b['end_line'] for b in existing_blocks.values()
                    if b['edit_mode'] == 'static_block' and
                       begin <= b['start_line']-1 and b['end_line'] <= end),
                   default=begin)
        at = last
        if added_scope is not None and last==begin and any(c and not re.match(r'(?i)^#If(?:Win\w*|\b)',c) for c in codes):
            raise HotkeyOperationError('This source scope contains code that requires manual editing')
        # A comment-only file can accept a global hotkey after the preamble.
        if not existing_blocks and all(not code for code in codes[begin:end]):
            at = end
            while at>begin and not lines[at-1].strip():at-=1
        from core.hotkey_source_format import indent_block
        block=indent_block(block,bool(terms or (directive and not re.fullmatch(r'(?i)#If(?:Win\w*)?\s*',directive))))
        if added_scope is not None:
            # Insert after a proven independent block, restore the exact
            # previous directive (including a neutral reset). Never append
            # a context to an unverified footer or alter a neighboring scope.
            condition=conditional_directive(parser,added_scope,terms) if terms else added_scope
            block=indent_block(block,bool(terms or context!='Global'))
            incoming=([''] if at>0 and lines[at-1].strip() else [])+[condition]+block+[directive or '#If']
        elif terms:
            base = base_expression(parser, directive)
            condition = conditional_directive(parser, directive, terms)
            # Compare same-context variants using exact supported predicates.
            # Prefer reusing an identical scope; place more-specific variants
            # before existing less-specific ones, not after a wildcard fallback.
            from core.v1_conditional_hotkeys import term_key, strictly_more_specific
            required = {term_key(t) for t in terms}
            same = []
            before = []
            lhs = new_labels[0][0].casefold()
            for a, b, ctx, d in segments:
                other_terms = scope_terms(parser, d, base)
                if not other_terms:continue
                other = {term_key(t) for t in other_terms}
                labels = [parser._match_static_hotkey_label(c) for c in codes[a:b]]
                has_label = any(x and x[0].casefold() == lhs for x in labels)
                if other == required:
                    if has_label:
                        raise HotkeyOperationError('That hotkey already exists in this context')
                    if set(other_terms)==set(terms) and all(not codes[i] or i in owned for i in range(a,b)):
                        same.append((a,b))
                if has_label and strictly_more_specific(terms,other_terms):
                    before.append(a-1)
            # Start before the first hotkey, leaving preambles untouched.
            first = min((b['start_line']-1 for b in existing_blocks.values()
                         if b['edit_mode']=='static_block' and begin<=b['start_line']-1<end),default=at)
            # For an app directive insert before it, so the original scope
            # automatically resumes. For Global restore the verified reset.
            at = begin-1 if directive else first
            if directive and context=='Global':at=first
            if before:at=min(at,*before)
            if same:
                a,b=same[0]
                # Reuse only if this scope is already ahead of the fallback.
                if a-1<=at:
                    at=max((v['end_line'] for v in existing_blocks.values()
                            if a<=v['start_line']-1 and v['end_line']<=b),default=a)
                    incoming=([''] if at>a and lines[at-1].strip() else [])+block
                else:same=[]
            else:same=[]
            if not same:
                restore = ''
                # Insertion immediately before a directive needs no reset.
                if at>=len(codes) or not re.match(r'(?i)^#If(?:Win\w*|\b)',codes[at]):
                    active_directive = next((d for a,b,ctx,d in segments if a<=at<=b),'')
                    restore=active_directive or '#If'
                incoming=[condition]+block+([restore] if restore else [])
        else:
            incoming = ([''] if at > 0 and lines[at-1].strip() and (at>begin or not directive) else []) + block
        updated_lines = lines[:at] + incoming + lines[at:]
        from collections import Counter
        updated_blocks = parser._static_hotkey_edit_blocks(updated_lines)
        if len(updated_blocks) != len(existing_blocks) + 1:
            raise HotkeyOperationError('Insertion changed neighboring hotkey ownership')
        old_hashes = Counter(b['source_hash'] for b in existing_blocks.values() if b['source_hash'])
        new_hashes = Counter(b['source_hash'] for b in updated_blocks.values() if b['source_hash'])
        if not all(new_hashes[h] >= count for h, count in old_hashes.items()):
            raise HotkeyOperationError('Insertion altered an existing hotkey block')
        from core.v1_conditional_hotkeys import scope_fingerprints
        original_scopes=scope_fingerprints(parser,lines,existing_blocks)
        resulting_scopes=scope_fingerprints(parser,updated_lines,updated_blocks)
        if original_scopes-resulting_scopes:
            raise HotkeyOperationError('Insertion altered an existing hotkey block')
    head = ''.join(original_lines[:at])
    tail = ''.join(original_lines[at:])
    if head and not head.endswith(('\r', '\n')):
        head += newline
    added = ''.join(line + newline for line in incoming)
    if not tail and raw and not final_newline: added=added[:-len(newline)]
    updated = (head + added + tail).encode('utf-8-sig' if bom else 'utf-8')
    return commit_v1_changes(project_id, {name:updated}, {name:current_hash}, interpreter=interpreter, dependencies=collision_pins)



def _closed_source_regions(lines):
    """Reject unterminated lexical regions before relying on an include slot.

    This mirrors the ownership parser's conservative comment/continuation
    recognition. It does not interpret AHK or expand arbitrary includes.
    """
    comment = continuation = False
    for raw in lines:
        text = raw.lstrip()
        if comment:
            if text.startswith('*/'):
                comment = False
        elif continuation:
            if text.startswith(')'):
                continuation = False
        elif text.startswith('/*'):
            comment = '*/' not in text[2:]
        elif text.startswith('('):
            continuation = True
    return not (comment or continuation)


def _existing_main_include_slot(parser, root, lines, folder, filename, *, marker_at=None):
    """Find a bounded, already linked Hotkeys/Apps slot without template prose.

    Follow only explicit direct local includes after Keymaps_Init. A verified
    completed hotkey at the end of one included source, with neutral context,
    proves that inserting another hotkey there won't terminate auto-execute
    early or interrupt a subroutine. Unknown directives/graphs fail closed.
    Pin every source read to justify the insertion until transaction commit.
    """
    error = 'Safe Main insertion marker unavailable; create without #Include and edit Main manually'
    from project_tray import mask_v1_startup
    lines = mask_v1_startup(lines)
    if not _closed_source_regions(lines):
        raise HotkeyOperationError(error)
    codes = parser._hotkey_code_lines(lines)
    init = [i for i,c in enumerate(codes) if re.fullmatch(r'(?i)Keymaps_Init\(\)', c)]
    if len(init) != 1:
        raise HotkeyOperationError(error)
    # No scoped/dynamic includes, labels or ambiguous preprocessor state
    # before the initialization call. Ordinary Main startup directives retain
    # their existing meaning. Only explicitly qualified directives allowed.
    startup_directives = re.compile(r'(?i)^#(?:Requires|NoEnv|SingleInstance|Persistent|NoTrayIcon|Warn|InstallKeybdHook|InstallMouseHook)\b')
    if any((c.startswith('#') and not startup_directives.match(c)) or
           parser._match_static_hotkey_label(c) or c.startswith((':','{','}')) or c.endswith('{') or
           re.match(r'(?i)^(?:if\w*|else|loop|while|for|try|catch|finally|return|exit|exitapp|goto|gosub)\b', c) or
           re.fullmatch(r'[\w#@$?]+:', c) for c in codes[:init[0]]):
        raise HotkeyOperationError(error)
    direct = re.compile(r'(?i)^#Include\s+%A_ScriptDir%\\(Lib|Hotkeys|Apps|Features)\\([A-Za-z0-9][A-Za-z0-9_-]{0,78}\.ahk)$')
    context_directive = re.compile(r'(?i)^#If(?:WinActive|WinExist|WinNotActive|WinNotExist)?\b')
    neutral = re.compile(r'(?i)^#If(?:WinActive|WinExist|WinNotActive|WinNotExist)?$')
    seen = set()
    pins = {}
    scoped = False
    candidates = []
    qualified_terminal = False
    target_part = folder.rsplit('/',1)[1].casefold()
    seen_target = False
    previous_safe = False
    only_libraries = True
    reset_after = None
    for index in range(init[0]+1, len(lines)):
        code = codes[index]
        if reset_after is not None and index == reset_after[0] and code.casefold() == '#if' and lines[index].strip() == code:
            # The upload writer emits a literal neutralizer immediately
            # after scoped user includes. Continue only across that exact
            # boundary; a reset alone proves neither ownership nor safety.
            _, target, completed, empty = reset_after
            scoped = False
            previous_safe = completed or (empty and previous_safe)
            if target and previous_safe:
                candidates.append((index+1, dict(pins)))
                qualified_terminal = qualified_terminal or completed
            reset_after = None
            continue
        reset_after = None
        if not code:
            # Plain comments and blank lines are fine. Never skip a hidden
            # continuation or block-comment body to discover a later include.
            if lines[index].strip() and not lines[index].lstrip().startswith(';'):
                break
            continue
        match = direct.fullmatch(code)
        if not match or lines[index].strip() != code or len(pins) >= 100:
            break
        part, included_name = match.groups()
        # Do not step into generated feature/runtime sections; insertion must
        # remain within an existing user Hotkeys or Apps group.
        if part.casefold() == 'features':
            break
        rel = 'AHK/' + {'lib':'Lib','hotkeys':'Hotkeys','apps':'Apps'}[part.casefold()] + '/' + included_name
        if rel.casefold() in seen:
            break
        seen.add(rel.casefold())
        try:
            raw, source_lines, _, _, _, _ = _read_source(_path(root, rel))
        except (OSError, TransactionError):
            break
        if not _closed_source_regions(source_lines):
            break
        source_codes = parser._hotkey_code_lines(source_lines)
        if any(c.startswith('#') and not context_directive.match(c) and not _win_hotkey_label(parser, c) for c in source_codes):
            break
        pins[rel] = hashlib.sha256(raw).hexdigest()
        target = part.casefold() == target_part
        if marker_at is not None and index == marker_at and target and not scoped:
            # The stock marker itself is already a qualified boundary; an
            # immediately following empty source can extend that boundary.
            previous_safe = True
        blocks = parser._static_hotkey_edit_blocks(source_lines)
        # Inserting before an independently owned first hotkey does not
        # move auto-execute past any startup instructions. Require neutral
        # incoming scope, and do not cross an opaque preceding user source.
        first = next((i+1 for i,c in enumerate(source_codes)
                      if c and not context_directive.match(c)), None)
        if (target and not seen_target and not scoped
                and (only_libraries or previous_safe)
                and first in blocks and blocks[first]['edit_mode'] == 'static_block'
                and all(not line.strip() or line.lstrip().startswith(';') or context_directive.match(code)
                        for line,code in zip(source_lines[:first-1],source_codes[:first-1]))):
            candidates.append((index, dict(pins)))
        if target:
            seen_target = True
        for c in source_codes:
            if context_directive.match(c):
                scoped = not bool(neutral.fullmatch(c))
        # Preserve HotkeyFix2's completed-terminal-hotkey proof.
        last = next((i+1 for i in range(len(source_codes)-1,-1,-1)
                     if source_codes[i] and not neutral.fullmatch(source_codes[i])), None)
        completed = any(v['edit_mode'] == 'static_block' and v['end_line'] == last
                        for v in blocks.values())
        empty = all(not line.strip() or line.lstrip().startswith(';') for line in source_lines)
        previous_safe = not scoped and (completed or (empty and previous_safe))
        if target and previous_safe:
            candidates.append((index+1, dict(pins)))
            qualified_terminal = qualified_terminal or completed
        if part.casefold() in ('hotkeys', 'apps') and any(context_directive.match(c) for c in source_codes):
            reset_after = (index+1, target, completed, empty)
        only_libraries = only_libraries and part.casefold() == 'lib'
    if marker_at is None and not qualified_terminal:
        # Sorting must not expand markerless admission: keep the original
        # completed, neutral terminal-hotkey proof as a prerequisite.
        raise HotkeyOperationError(error)
    if marker_at is not None:
        # Retain the already qualified template slot; other positions must
        # be in its contiguous category run, never beyond another heading.
        stop = marker_at
        while stop < len(lines):
            match = direct.fullmatch(lines[stop].strip())
            if not match or match[1].casefold() != target_part:
                break
            stop += 1
        candidates = [(at,p) for at,p in candidates if marker_at <= at <= stop]
        candidates.append((marker_at, {}))
    if not candidates:
        raise HotkeyOperationError(error)
    # Never reorder existing includes. Minimize new alphabetical inversions
    # among safe slots; if the ideal boundary is opaque, prefer safety.
    siblings = [(i,m[2].casefold()) for i,line in enumerate(lines)
                if (m := direct.fullmatch(line.strip())) and m[1].casefold() == target_part]
    key = filename.casefold()
    def rank(candidate):
        at = candidate[0]
        inversions = sum((i < at and name > key) or (i >= at and name < key)
                         for i,name in siblings)
        return inversions, -at
    return min(candidates, key=rank)


def _plan_new_file_include(root, raw, lines, original_lines, bom, newline, folder, filename):
    """Shared v1 include planner for the hotkey modal and standalone file creation."""
    pins = {}
    marker = ('; Add #Include entries for scripts placed in Hotkeys/.'
              if folder == 'AHK/Hotkeys'
              else '; Add #Include entries for scripts placed in Apps/.')
    positions = [i for i, line in enumerate(lines) if line.strip() == marker]
    if not positions:
        with _builder_contract() as parser:
            at, include_pins = _existing_main_include_slot(parser, root, lines, folder, filename)
        pins.update(include_pins)
    else:
        if len(positions) != 1:
            raise HotkeyOperationError('Safe Main insertion marker unavailable; create without #Include and edit Main manually')
        at = positions[0] + 1
        # Preserve the stock template's established insertion path.
        if not any(re.match(r'^\s*Keymaps_Init\(\)\s*(?:;.*)?$', line, re.I)
                   for line in lines[:at]):
            raise HotkeyOperationError('Main no longer has its expected safe insertion order')
        if any(re.match(r'^\s*#If(?:Win\w*|\b)', line, re.I)
               for line in lines[:at]):
            raise HotkeyOperationError('Main has an active context before the insertion marker')
        try:
            with _builder_contract() as parser:
                at, include_pins = _existing_main_include_slot(parser, root, lines, folder, filename, marker_at=at)
            pins.update(include_pins)
        except HotkeyOperationError:
            # Preserve the previously qualified template insertion path.
            pass
    relative = folder.removeprefix('AHK/') + '/' + filename
    directive = '#Include %A_ScriptDir%\\' + relative.replace('/', '\\')
    if any(line.strip().casefold() == directive.casefold() for line in lines):
        raise HotkeyOperationError('Main already contains that #Include')
    # A complete original line, including its newline, is kept unchanged;
    # only the new include line is inserted after the recognised marker.
    head = ''.join(original_lines[:at])
    tail = ''.join(original_lines[at:])
    if head and not head.endswith(('\r', '\n')):
        head += newline
    updated = (head + directive + (newline if tail or raw.endswith(b'\n') else '')
               + tail).encode('utf-8-sig' if bom else 'utf-8')
    return updated, pins


def add_new_static_hotkey(project_id: str, *, folder: str, filename: str,
                          context: str, include: str, main_source_hash: str,
                          encoded_payload: str, action_name: str,
                          interpreter: Path) -> dict:
    """Create a single hotkey source, optionally #Include in the project Main.

    Accept Global or a verified linked/application context, filenames
    without AHK metacharacters, and a verified Main slot
    for optional #Include. The new file and Main are ONE validated transaction.
    Nothing starts or restarts the AutoHotkey runtime.
    """
    if folder not in ('AHK/Hotkeys', 'AHK/Apps', 'AHK/Features', 'AHK/Lib'):
        raise HotkeyOperationError('Unsupported destination folder for a new AHK file')
    if include == '1' and folder not in ('AHK/Hotkeys', 'AHK/Apps'):
        raise HotkeyOperationError('Automatic #Include is available only for Hotkeys and Apps; uncheck #Include for this folder')
    if not isinstance(filename, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,78}\.ahk', filename, re.I):
        raise HotkeyOperationError('Choose a simple .ahk filename using letters, numbers, _ or -')
    context_prefix = ''
    context_dependency = {}
    context_labels=[]
    if context != 'Global':
        with _builder_contract() as parser:
            context,directive,context_dependency,_,context_labels=_resolve_context_request(parser,_project_root(project_id),context)
        context_prefix=directive+'\r\n'
    if include not in ('0', '1'):
        raise HotkeyOperationError('Invalid include selection')
    if not isinstance(action_name, str) or len(action_name) > 200 or any(
            ord(ch) < 32 or ord(ch) == 127 for ch in action_name):
        raise HotkeyOperationError('Invalid single-line hotkey description')
    root = _project_root(project_id)
    collision_pins=_keymap_collision_pin(root)
    name = f'{folder}/{filename}'
    target = _path(root, name)
    if target.exists() or any(p.name.casefold() == filename.casefold() for p in target.parent.iterdir()):
        raise HotkeyOperationError('That AHK filename is already occupied')
    block = _decode_code(encoded_payload)
    with _builder_contract() as parser:
        from core.v1_conditional_hotkeys import split_candidate, conditional_directive, base_expression, scope_terms
        block, terms = split_candidate(parser, block)
        if action_name.strip():
            code = parser._hotkey_code_lines(block)
            label_index = next((i for i, item in enumerate(code)
                                if parser._match_static_hotkey_label(item)), None)
            if label_index is None:
                raise HotkeyOperationError('Hotkey label not found')
            description = action_name.strip()
            ambiguous = (re.fullmatch(r'(?i)return', description)
                         or parser._match_static_hotkey_label(description))
            block.insert(label_index, ('; @map: ' if ambiguous else '; ') + description)
        _validate_candidate(parser, block)
        if include=='1':
            from core.output_hotkey_collision import output_for_hotkey
            candidate=next((parser._match_static_hotkey_label(x)
                            for x in parser._hotkey_code_lines(block)
                            if parser._match_static_hotkey_label(x)),None)
            if candidate and not terms and any((parser.simple_hotkey_destination_context(scope) if scope else 'Global')==context and lhs.strip().casefold()==candidate[0].strip().casefold() for rel,scope,lhs in context_labels):
                raise HotkeyOperationError('That hotkey already exists in this context')
            if candidate and output_for_hotkey(parser,root,candidate[0],context):
                raise HotkeyOperationError('This combination already has a custom output; remove it before adding the hotkey')
        from core.hotkey_source_format import indent_block
        block=indent_block(block,bool(terms or context_prefix))
        if terms:
            condition=conditional_directive(parser,context_prefix.strip(),terms)
            block=[condition]+block+['#If']
    new_file = (context_prefix + '\r\n'.join(block).rstrip('\r\n') + '\r\n'
                + (('#IfWinActive' if context_prefix.startswith('#IfWinActive') else '#If')+'\r\n' if context_prefix else '')).encode('utf-8')
    changes = {name: new_file}
    expected = {name: None}
    if include == '1':
        if not isinstance(main_source_hash, str) or not _SHA256_RE.fullmatch(main_source_hash):
            raise HotkeyOperationError('Missing or invalid Main source checksum')
        main = _path(root, 'AHK/Main.ahk')
        if not main.is_file():
            raise HotkeyOperationError('Project Main is missing')
        raw, lines, original_lines, bom, newline, _ = _read_source(main)
        real_hash = hashlib.sha256(raw).hexdigest()
        if real_hash != main_source_hash.casefold():
            raise HotkeyOperationError('Main changed since Map was generated; refresh the Map')
        updated, include_pins = _plan_new_file_include(root, raw, lines, original_lines, bom, newline, folder, filename)
        collision_pins.update(include_pins)
        changes['AHK/Main.ahk'] = updated
        expected['AHK/Main.ahk'] = real_hash
    collision_pins.update({rel:h for rel,h in context_dependency.items() if rel not in changes})
    return commit_v1_changes(project_id, changes, expected, interpreter=interpreter, dependencies=collision_pins)
