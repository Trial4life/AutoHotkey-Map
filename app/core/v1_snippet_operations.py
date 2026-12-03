"""Project-bound snippet CRUD using unmodified legacy snippet parsing/building rules.

Step 03 limits this path to an existing AHK/Features/Snippets.ahk from a
registered v1 project. Browser owns neither the project identity nor the file
path. A stale rendered Map cannot overwrite a newer file. All writes use the
AHK v1 staging validator and crash-recoverable transactions; no process reload.
"""
from __future__ import annotations

from hashlib import sha256
import ast
from functools import lru_cache
from types import SimpleNamespace
from pathlib import Path
import re

from core.project_transactions import TransactionError, _path
from core.project_write_adapter import commit_v1_changes
from core.v1_hotkey_operations import _project_root, _read_source
from core.project_write_adapter import LEGACY_BUILDER

from core.project_transactions import hotstring_base, HOTSTRING_BASE
SNIPPETS_PATH = HOTSTRING_BASE
HASH_RE = re.compile(r'[a-fA-F0-9]{64}\Z')
MAX_CONTENT = 10_000

class SnippetOperationError(TransactionError):
    pass


@lru_cache(maxsize=1)
def _legacy_snippet_contract():
    """Compile only snippet helpers from the ORIGINAL embedded legacy handler.

    The original builder embeds the Windows handler in helper_template. Rather
    than copying its editing algorithm, extract exactly the required functions
    and regexes from its parsed AST. No helper top-level code is executed.
    A missing/changed contract blocks all writes instead of guessing.
    """
    original = ast.parse(LEGACY_BUILDER.read_text(encoding='utf-8-sig'))
    sources=[n.value.value for n in ast.walk(original)
             if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='helper_template' for t in n.targets)
             and isinstance(n.value,ast.Constant) and isinstance(n.value.value,str)]
    if len(sources)!=1:
        raise SnippetOperationError('Original snippet helper template is unavailable')
    tree=ast.parse(sources[0])
    names={'_section_title_at','_parse_snippet_blocks','_build_snippet_block',
           '_section_ranges','_snippet_sort_key','_insert_snippet',
           '_sort_snippet_section','_remove_snippet_block'}
    constants={'HOTSTRING_RE','SECTION_SEP_RE'}
    nodes=[n for n in tree.body if (
        isinstance(n,ast.FunctionDef) and n.name in names or
        isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in constants for t in n.targets))]
    functions=[n.name for n in nodes if isinstance(n,ast.FunctionDef)]
    if set(functions)!=names or len(nodes)!=len(names)+len(constants):
        raise SnippetOperationError('Legacy snippet editor contract has changed')
    namespace={'re':re,'__name__':'_ahkmap_snippets_contract'}
    exec(compile(ast.fix_missing_locations(ast.Module(body=nodes,type_ignores=[])),
                 str(LEGACY_BUILDER),'exec'), namespace)
    return SimpleNamespace(**{n:namespace[n] for n in names})


def _short(value, label: str, *, size: int, required=False) -> str:
    if not isinstance(value, str) or len(value) > size or '\x00' in value or '\r' in value or '\n' in value:
        raise SnippetOperationError('Invalid ' + label)
    if required and not value.strip():
        raise SnippetOperationError('Missing ' + label)
    return value


def update_snippet(project_id: str, *, op: str, source_file_hash: str,
                   old_trigger: str | None, section: str | None,
                   trigger: str | None, kind: str | None, content: str | None,
                   options: str | None, interpreter: Path) -> dict:
    """Add/edit/delete one snippet in the original sectioned Snippets.ahk.

    The source hash is captured when the read-only Map is rendered and is
    updated after every successful save; a stale view is rejected. The legacy
    parser controls section placement and formatting. AHK /iLib validation on
    Main and the changed snippet is required before any source file is written.
    """
    if op not in ('add','edit','delete'):
        raise SnippetOperationError('Unsupported snippet operation')
    if not isinstance(source_file_hash,str) or not HASH_RE.fullmatch(source_file_hash):
        raise SnippetOperationError('Missing source checksum; reopen the Map')
    old_trigger = _short(old_trigger or '', 'original trigger', size=120,required=op!='add').strip()
    section = _short(section or '', 'section',size=120,required=op!='delete').strip()
    trigger = _short(trigger or '', 'trigger',size=120,required=op!='delete').strip()
    kind = _short(kind or '', 'snippet kind',size=16)
    options = _short(options or '', 'hotstring options',size=40)
    if op!='delete':
        if kind not in ('text','script') or not re.fullmatch(r':[^:]*:',options):
            raise SnippetOperationError('Invalid hotstring kind or options')
        if any(c in section for c in '\t;') or not re.fullmatch(r'[^\x00-\x1f:]{1,120}',section):
            raise SnippetOperationError('Invalid section name')
        if not trigger or '::' in trigger or any(ord(c)<32 for c in trigger):
            raise SnippetOperationError('Invalid trigger')
        if not isinstance(content,str) or len(content)>MAX_CONTENT or not content.strip() or '\x00' in content:
            raise SnippetOperationError('Invalid or empty snippet content')
        content=content.replace('\r\n','\n').replace('\r','\n')
    root = _project_root(project_id)  # Requires a registered and ready v1 project.
    source_path = hotstring_base(root)
    source = _path(root, source_path)
    if not source.is_file():
        raise SnippetOperationError('The project hotstring Base is missing; import or create it first')
    raw, lines, _, bom, newline, has_final_newline = _read_source(source)
    decoded = raw.decode('utf-8-sig')
    if '\n' in decoded.replace('\r\n','') and '\r\n' in decoded or '\r' in decoded.replace('\r\n',''):
        raise SnippetOperationError('Mixed or unsupported line endings require manual editing')
    actual_hash=sha256(raw).hexdigest()
    if actual_hash!=source_file_hash.casefold():
        raise SnippetOperationError('Hotstring Base changed since the Map was opened; reopen the Map')
    builder=_legacy_snippet_contract()
    blocks=builder._parse_snippet_blocks(lines)
    # A malformed/duplicated trigger must never cause an ambiguous delete.
    names=[str(b['trigger']).casefold() for b in blocks]
    if len(names)!=len(set(names)):
        raise SnippetOperationError('Duplicate triggers in hotstring Base require manual editing')
    matches=[b for b in blocks if b['trigger'].casefold()==old_trigger.casefold()] if op!='add' else []
    if op!='add' and len(matches)!=1:
        raise SnippetOperationError('Original snippet not found; reopen the Map')
    if op=='add':
        if trigger.casefold() in names:
            raise SnippetOperationError('Snippet trigger already exists')
        new_block=builder._build_snippet_block(options,trigger,kind,content)
        lines=builder._insert_snippet(lines,section,new_block,trigger)
        lines=builder._sort_snippet_section(lines,section)
    elif op=='edit':
        if trigger.casefold()!=old_trigger.casefold() and trigger.casefold() in names:
            raise SnippetOperationError('Snippet trigger already exists')
        new_block=builder._build_snippet_block(options,trigger,kind,content)
        old_section=matches[0]['section']
        lines=builder._remove_snippet_block(lines,matches[0])
        lines=builder._insert_snippet(lines,section,new_block,trigger)
        lines=builder._sort_snippet_section(lines,section)
        if old_section.casefold()!=section.casefold():
            lines=builder._sort_snippet_section(lines,old_section)
    else:
        lines=builder._remove_snippet_block(lines,matches[0])
    # Verify the exact requested state in the new candidate, and reject
    # any transformation that unexpectedly drops other snippet triggers.
    after=builder._parse_snippet_blocks(lines)
    if op=='delete':
        expected_names=set(names)-{old_trigger.casefold()}
    else:
        expected_names=(set(names)-({old_trigger.casefold()} if op=='edit' else set()))|{trigger.casefold()}
    if {b['trigger'].casefold() for b in after}!=expected_names or len(after)!=len(expected_names):
        raise SnippetOperationError('Candidate snippet ownership could not be verified')
    if op!='delete' and not any(b['trigger'].casefold()==trigger.casefold() and b['section'].casefold()==section.casefold() for b in after):
        raise SnippetOperationError('Requested snippet section was not preserved')
    if op!='delete' and not any(b['trigger'].casefold()==trigger.casefold() and b['options']==options for b in after):
        raise SnippetOperationError('Requested hotstring options were not preserved')
    text=newline.join(lines)+(newline if has_final_newline else '')
    new_bytes=text.encode('utf-8-sig' if bom else 'utf-8')
    if new_bytes==raw:
        return {'project_id':project_id,'updated':[],'hashes':{source_path:actual_hash}}
    return commit_v1_changes(project_id,{source_path:new_bytes},
                             {source_path:actual_hash},interpreter=interpreter)
