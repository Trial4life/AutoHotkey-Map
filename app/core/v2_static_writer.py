"""Backward-compatible v2 SendText writer entry points and canonical constants.

Step 05.C17 retains the original C11–C16 text-only API; a dedicated, strict
managed-block parser/writer now shares this single file with bounded v2 code
blocks. All commits still use staged, REAL v2 /Validate on Windows and never
execute Main. Manual or ambiguous source files remain read-only.
"""
from __future__ import annotations
import re
from pathlib import Path
from project_store import _id,_read_registry,_project,_folder
from core.project_transactions import commit_validated,sha256,TransactionError,MAX_CHANGES,_path
from core.v2_source_analysis import analyze_v2_project
from core.v2_interpreter import validate_v2_staged_main
from core.v2_output_identity import HOTKEY_SCAN_EXPR, HOTKEY_LITERAL_EXPR

# Preserve the physical side of Ctrl/Shift/Alt/Win.  The original Map
# generates <^F8 for left Ctrl, rather than silently broadening it to ^F8.
# One bounded and explicitly enumerated family of physical keyboard/mouse
# triggers.  The same suffix vocabulary is reflected in the shared Map bridge;
# unsupported dynamic/composite/AltGr hotkeys stay read-only.  The interpreter
# independently verifies every staged write before commit.
KEY_EXPR=(r'(?:[A-Z0-9]|F(?:[1-9]|1[0-9]|2[0-4])|'
          r'Numpad(?:[0-9]|Add|Sub|Mult|Div|Dot|Enter)|'
          r'(?:Enter|Escape|Esc|Tab|Backspace|Delete|Insert|Home|End|'
          r'PgUp|PgDn|Up|Down|Left|Right|Space|CapsLock|NumLock|'
          r'ScrollLock|PrintScreen|Pause|AppsKey|'
          r'LButton|RButton|MButton|XButton[12]|Wheel(?:Up|Down|Left|Right))|'
          r'vk(?:BA|BB|BC|BD|BE|BF|C0|DB|DC|DD|DE|DF|E2)|'+HOTKEY_SCAN_EXPR+'|'+HOTKEY_LITERAL_EXPR+r')')
TRIGGER_EXPR=rf'(?![^:\n]*<\^>!)(?:[<>]?[\^!+#]){{0,4}}{KEY_EXPR}'
TRIGGER=re.compile(r'^'+TRIGGER_EXPR+r'$',re.IGNORECASE)
MODIFIER=re.compile(r'([<>]?)([\^!+#])')

def allowed_trigger(value: str) -> bool:
    """A static single-suffix trigger with at most one of each physical modifier.

    In particular reject AltGr, synthetic/custom prefix layers, duplicate
    modifiers, and unmodified text-producing A-Z/0-9 keys.
    """
    if not isinstance(value,str) or not TRIGGER.fullmatch(value):return False
    suffix_match=re.search(KEY_EXPR+r'$',value,re.IGNORECASE)
    if not suffix_match:return False
    prefix=value[:suffix_match.start()]
    pairs=MODIFIER.findall(prefix)
    if ''.join(a+b for a,b in pairs)!=prefix or len(pairs)>4:return False
    if len({b for _,b in pairs})!=len(pairs):return False
    if suffix_match.group()==':' and prefix:return False
    if suffix_match.group()==';' and not prefix:return False
    if not pairs and re.fullmatch('[A-Z0-9]',suffix_match.group(),re.IGNORECASE):return False
    return True
SCRIPT='AHK/Hotkeys/MapV2Static.ahk'
MAIN='AHK/Main.ahk'
HEADER='; AutoHotkey Map v2: managed static SendText bindings.\n'
INCLUDE='#Include %A_ScriptDir%\\Hotkeys\\MapV2Static.ahk'


def append_v2_sendtext(pid: str, trigger: str, text: str, main_sha256: str) -> dict:
    """Backward-compatible C11–C16 API; same canonical managed source.

    The unified C17 writer preserves existing SendText bytes and also permits
    adding a text binding after a bounded, explicitly owned code binding.
    """
    from core.v2_hotkey_managed import preview_hotkeys, write_hotkey
    preview=preview_hotkeys(pid)
    return write_hotkey(pid,op='add',main_sha256=main_sha256,
        source_sha256=preview['source_sha256'],trigger=trigger,kind='text',text=text)


def modify_v2_sendtext(pid: str, *, op: str, old_trigger: str,
                       main_sha256: str, source_sha256: str,
                       new_trigger: str | None = None, text: str | None = None) -> dict:
    """Backward-compatible edit/delete of writer-owned v2 text bindings."""
    from core.v2_hotkey_managed import preview_hotkeys, write_hotkey
    preview=preview_hotkeys(pid)
    target=next((e for e in preview['entries'] if e['trigger'].casefold()==old_trigger.casefold()),None)
    if not target or 'text' not in target:
        raise TransactionError('Only managed v2 SendText entries can use this legacy text writer')
    return write_hotkey(pid,op=op,old_trigger=old_trigger,
        main_sha256=main_sha256,source_sha256=source_sha256,
        trigger=new_trigger,text=text)
