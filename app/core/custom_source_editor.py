"""Windows-only explicit source editor preference; no .ahk file association."""
from __future__ import annotations
import os
from pathlib import Path
from project_store import ProjectError
from core.native_executable_picker import choose_executable

# Never treat an AHK interpreter, shell or scripting host as a source editor.
FORBIDDEN = {'autohotkey.exe','autohotkey64.exe','autohotkey32.exe',
             'autohotkeyu64.exe','autohotkeyu32.exe','autohotkeya32.exe',
             'cmd.exe','powershell.exe','pwsh.exe','wscript.exe','cscript.exe',
             'mshta.exe','rundll32.exe','conhost.exe','regsvr32.exe'}

def checked_editor_executable(path: str) -> Path:
    if os.name!='nt':raise ProjectError('Custom source editors require Windows')
    if not isinstance(path,str) or not path or len(path)>1024:
        raise ProjectError('Invalid source editor executable')
    candidate=Path(path)
    if (not candidate.is_absolute() or path.startswith('\\\\') or
        candidate.suffix.casefold()!='.exe' or candidate.name.casefold() in FORBIDDEN or
        candidate.name.casefold().startswith('autohotkey')):
        raise ProjectError('Choose a text editor executable, not an AHK interpreter or shell')
    # Reject symlinked executables and junctions at every path component.
    for component in (candidate,*candidate.parents):
        if component.is_symlink() or getattr(component,'is_junction',lambda:False)():
            raise ProjectError('Source editor must not be a symlink or junction')
    if not candidate.is_file():raise ProjectError('Selected source editor executable is missing')
    return candidate

def choose_editor_executable() -> str | None:
    """Show a foreground-owned Windows native dialog on authenticated click.

    The browser never supplies an absolute path. No executable is run.
    """
    selected = choose_executable('Choose text editor executable')
    return str(checked_editor_executable(selected)) if selected else None
