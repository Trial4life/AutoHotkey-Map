"""Shared, exact native-glyph comparison for standard output layers.

No guessed keyboard translation, no case folding. An output identical to the
configured input profile is not an override. The original renderer and both
versioned writers use the same four public layer names.
"""
from __future__ import annotations
import unicodedata
from core.project_transactions import TransactionError

NATIVE_FIELDS = {'Base':'base','Shift':'shift','AltGr':'altgr','Shift+AltGr':'shift_altgr'}

class NativeOutputDuplicate(TransactionError):
    """User entered the already-native output for a particular standard layer."""

def repeated_native_layer(values: dict, native: dict | None) -> str | None:
    if not isinstance(native,dict):
        return None  # Unknown inputs are NOT guessed from labels or other layers.
    for layer, field in NATIVE_FIELDS.items():
        value = values.get(layer)
        known = native.get(field)
        if (isinstance(value,str) and bool(value) and
            isinstance(known,str) and bool(known) and
            unicodedata.normalize('NFC',value)==unicodedata.normalize('NFC',known)):
            return layer
    return None

def refuse_repeated_native(values: dict, native: dict | None):
    layer = repeated_native_layer(values,native)
    if layer is not None:
        raise NativeOutputDuplicate(f'{layer}: output duplicates the native input profile; clear the override')
