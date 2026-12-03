"""C67 native modifier runtime identity: accept prior approved v1 engine
for existing virtual aliases, require current engine for direct F13-F24.
No automatic migration, no user source modifications.
"""
from __future__ import annotations
from hashlib import sha256
from pathlib import Path
from core.project_transactions import TransactionError
from core.project_write_adapter import ROOT
ENGINE_REL='AHK/_runtime/Keymaps.ahk'
LEGACY_APPROVED_SHA256='10d27e26d180bb00d5f025732eb9ecffefd39651d9af6dc83725b7644b32361f'

PRE_ALT_APPROVED_SHA256='5ae20cf298041cd492eb2f3e4154c351f5467e51561e6415b697723daa34cc3a'

def verify_v1_modifier_runtime(root: Path, *, direct: bool, kind: str = '') -> None:
    runtime=root/ENGINE_REL
    if (not runtime.is_file() or runtime.is_symlink() or runtime.parent.is_symlink() or
        getattr(runtime.parent,'is_junction',lambda:False)()):
        raise TransactionError('Untrusted v1 native modifier runtime')
    digest=sha256(runtime.read_bytes()).hexdigest()
    current=sha256((ROOT/'app/runtime/ahk/v1/Keymaps.ahk').read_bytes()).hexdigest()
    if kind=='Alt' and digest!=current:
        raise TransactionError('Alt requires the Step 09.3 v1 runtime; existing project engines are not upgraded automatically')
    if digest not in (current, PRE_ALT_APPROVED_SHA256) and (direct or digest!=LEGACY_APPROVED_SHA256):
        raise TransactionError('This project requires the current v1 modifier runtime for direct F13-F24')
