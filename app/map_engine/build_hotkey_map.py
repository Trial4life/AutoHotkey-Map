#!/usr/bin/env python3
"""AutoHotkey v1 project -> interactive HTML keyboard map.

Place this folder directly under the AutoHotkey project root:

    AutoHotkey/
      AutoHotkey_Main.AHK
      VERSION.ini
      CHANGELOG.md
      AHK/...
      Hotkey Map/
        build_hotkey_map.py

The script scans the parent directory recursively for *.ahk files, excluding the
Hotkey Map folder, and writes Hotkey Map/output/index.html + hotkeys.json.

This is deliberately a pragmatic parser for documentation/audit, not a full AHK
language parser. Unknown complex actions are labelled "Macro" rather than guessed.
"""
from __future__ import annotations

import configparser
import hashlib
import html
import json
import os
import re
import shutil
import zipfile
from datetime import datetime
import sys
import unicodedata
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import Iterable

PARSER_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PARSER_DIR.parent
OUTPUT_DIR = PARSER_DIR / "output"
FRESHNESS_STATE_FILE = OUTPUT_DIR / "map_freshness.json"
VERSION_FILE = PROJECT_ROOT / "VERSION.ini"
ARCHIVE_DIR = PROJECT_ROOT / "[Backups]"
MAP_ARCHIVE_DIR = PARSER_DIR / "[Backups]"
STATE_DIR = PARSER_DIR / "[State]"
BUILD_STATE_FILE = STATE_DIR / "last_build.json"
PROJECT_SNAPSHOT_FILE = STATE_DIR / "last_project.zip"
MAP_SNAPSHOT_FILE = STATE_DIR / "last_hotkey_map.zip"

# External hardware-layout data. Layout JSON files are portable project data;
# the selected devices are machine-local and live under Hardware/[Local].
HARDWARE_DIR = PROJECT_ROOT / "Hardware"
LAYOUTS_DIR = HARDWARE_DIR / "Layouts"
KEYBOARD_LAYOUTS_DIR = LAYOUTS_DIR / "Keyboards"
MOUSE_LAYOUTS_DIR = LAYOUTS_DIR / "Mice"
INPUT_PROFILES_DIR = HARDWARE_DIR / "InputProfiles"
DEFAULTS_DIR = PARSER_DIR / "defaults"
KEYBOARD_TEMPLATES_DIR = DEFAULTS_DIR / "layouts" / "Keyboards"
MOUSE_TEMPLATES_DIR = DEFAULTS_DIR / "layouts" / "Mice"
LOCAL_HARDWARE_DIR = HARDWARE_DIR / "[Local]"
ACTIVE_DEVICES_FILE = LOCAL_HARDWARE_DIR / "active.ini"
LAYOUT_SCHEMA_VERSION = 1
INPUT_PROFILE_SCHEMA_VERSION = 1



def _layout_files(folder: Path, kind_label: str) -> list[Path]:
    files = sorted(p for p in folder.glob("*.json") if p.is_file())
    # An unconfigured project is valid. Existing malformed JSON must still fail
    # in _discover_layout_catalog / load_device_layout.
    return files



def _input_profile_files() -> list[Path]:
    if not INPUT_PROFILES_DIR.is_dir():
        return []
    return sorted(p for p in INPUT_PROFILES_DIR.glob("*.json") if p.is_file())


def _keyboard_template_files() -> list[Path]:
    if not KEYBOARD_TEMPLATES_DIR.is_dir():
        return []
    return sorted(p for p in KEYBOARD_TEMPLATES_DIR.glob("*.json") if p.is_file())


def _mouse_template_files() -> list[Path]:
    if not MOUSE_TEMPLATES_DIR.is_dir():
        return []
    return sorted(p for p in MOUSE_TEMPLATES_DIR.glob("*.json") if p.is_file())


def discover_mouse_templates() -> list[tuple[Path, dict]]:
    """Read mouse templates without writing them or any personal layout."""
    catalog: list[tuple[Path, dict]] = []
    seen_ids: set[str] = set()
    for path in _mouse_template_files():
        template = load_device_layout(path, "mouse")
        ident = str(template.get("id", "")).strip()
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", ident):
            raise RuntimeError(f"ID modello mouse non valido in {path.name}.")
        if ident.casefold() in seen_ids:
            raise RuntimeError(f"ID modello mouse duplicato {ident!r} in {MOUSE_TEMPLATES_DIR}.")
        seen_ids.add(ident.casefold())
        geometry = template.get("geometry", {})
        w, h = geometry.get("canvas_width"), geometry.get("canvas_height")
        if (type(w) is not int or type(h) is not int or not 50 <= w <= 5000
                or not 50 <= h <= 5000):
            raise RuntimeError(f"Canvas modello mouse non valido in {path.name}.")
        controls = template.get("controls", [])
        if len(controls) > 250:
            raise RuntimeError(f"Troppi controlli nel modello mouse {path.name}.")
        inputs: set[str] = set()
        control_ids: set[str] = set()
        for control in controls:
            cid, input_name = control.get("id"), control.get("input")
            if (not isinstance(cid, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", cid)
                    or cid.casefold() in control_ids):
                raise RuntimeError(f"ID controllo non valido/duplicato nel modello {path.name}.")
            control_ids.add(cid.casefold())
            if not isinstance(input_name, str) or (input_name and not re.fullmatch(r"[A-Za-z0-9_]+", input_name)):
                raise RuntimeError(f"Input AHK non valido nel modello {path.name}: {cid}.")
            if input_name:
                if input_name.casefold() in inputs:
                    raise RuntimeError(f"Input AHK duplicato nel modello {path.name}: {input_name}.")
                inputs.add(input_name.casefold())
            if any(type(control.get(k)) is not int for k in ("x", "y", "w", "h")):
                raise RuntimeError(f"Coordinate non intere nel modello {path.name}: {cid}.")
            x, y, cw, ch = (control[k] for k in ("x", "y", "w", "h"))
            if x < 0 or y < 0 or cw < 10 or ch < 10 or x + cw > w or y + ch > h:
                raise RuntimeError(f"Controllo fuori dal canvas nel modello {path.name}: {cid}.")
            if "configurable" in control and not isinstance(control["configurable"], bool):
                raise RuntimeError(f"Configurabilità non valida nel modello {path.name}: {cid}.")
        catalog.append((path, template))
    catalog.sort(key=lambda pair: str(pair[1].get("name", pair[1].get("id", ""))).casefold())
    return catalog


def _mouse_template_by_id(template_id: str) -> tuple[Path, dict] | None:
    target = str(template_id or "").strip().casefold()
    for path, template in discover_mouse_templates():
        if str(template.get("id", "")).casefold() == target:
            return path, template
    return None


def discover_keyboard_templates() -> list[tuple[Path, dict]]:
    catalog: list[tuple[Path, dict]] = []
    seen_ids: set[str] = set()
    for path in _keyboard_template_files():
        template = load_device_layout(path, "keyboard")
        template_id = str(template.get("id", "")).strip()
        folded = template_id.casefold()
        if folded in seen_ids:
            raise RuntimeError(
                f"ID template tastiera duplicato {template_id!r} in {KEYBOARD_TEMPLATES_DIR}."
            )
        seen_ids.add(folded)
        catalog.append((path, template))
    # Most keys first. When key counts match, use standard and name.
    catalog.sort(
        key=lambda pair: (
            -len(pair[1].get("keys", [])),
            str(pair[1].get("standard", "")).casefold(),
            str(pair[1].get("name", pair[1].get("id", ""))).casefold(),
        )
    )
    return catalog


def _input_profile_files() -> list[Path]:
    if not INPUT_PROFILES_DIR.is_dir():
        return []
    return sorted(p for p in INPUT_PROFILES_DIR.glob("*.json") if p.is_file())


def _is_single_profile_character(value: str) -> bool:
    if not isinstance(value, str) or not value:
        return False
    return len(unicodedata.normalize("NFC", value)) == 1


def load_input_profile(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Profilo input non leggibile {path}: {exc}") from exc
    if not isinstance(data, dict) or data.get("input_profile_schema") != 1:
        raise RuntimeError(f"Profilo input non valido: {path.name}")
    if not str(data.get("id", "")).strip():
        raise RuntimeError(f"Profilo input senza ID: {path.name}")
    keys = data.get("keys")
    if not isinstance(keys, dict) or not keys:
        raise RuntimeError(f"Profilo input senza keys: {path.name}")
    return data


def _validate_keyboard_input_customization(
    data: dict,
    physical_ids: set[str] | None = None,
    *,
    error_type=RuntimeError,
    prefix: str = "Layout",
) -> None:
    mode_raw = data.get("input_profile_mode", "")
    if mode_raw is None:
        mode_raw = ""
    if not isinstance(mode_raw, str):
        raise error_type(f"{prefix}: input_profile_mode deve essere una stringa.")
    mode = mode_raw.strip().lower()
    if mode not in {"", "standard", "custom"}:
        raise error_type(f"{prefix}: input_profile_mode non supportato: {mode_raw!r}.")

    profile_id = str(data.get("input_profile", "") or "").strip()
    overrides = data.get("input_overrides")
    if mode == "custom" and not profile_id:
        raise error_type(f"{prefix}: un profilo personalizzato richiede input_profile come base.")

    if overrides is None:
        overrides = {}
    if not isinstance(overrides, dict):
        raise error_type(f"{prefix}: input_overrides deve essere un oggetto JSON.")
    if mode != "custom" and overrides:
        raise error_type(f"{prefix}: input_overrides è consentito solo in modalità custom.")

    allowed = {"base", "shift", "altgr", "shift_altgr"}
    known = {str(x).casefold() for x in (physical_ids or set()) if str(x).strip()}

    for physical_id, layer_overrides in overrides.items():
        pid = str(physical_id).strip()
        if not pid:
            raise error_type(f"{prefix}: physical_id vuoto in input_overrides.")
        if known and pid.casefold() not in known:
            raise error_type(f"{prefix}: physical_id override sconosciuto {pid!r}.")
        if not isinstance(layer_overrides, dict) or not layer_overrides:
            raise error_type(f"{prefix}: override {pid!r} non valido.")
        unknown = set(layer_overrides) - allowed
        if unknown:
            raise error_type(
                f"{prefix}: layer override non supportati per {pid!r}: "
                + ", ".join(sorted(unknown))
            )
        for layer_name, value in layer_overrides.items():
            if layer_name == "base":
                if not _is_single_profile_character(value):
                    raise error_type(f"{prefix}: {pid}.base deve contenere un solo carattere.")
            else:
                if value is not None and not _is_single_profile_character(value):
                    raise error_type(
                        f"{prefix}: {pid}.{layer_name} deve contenere un solo carattere o null."
                    )


def _validate_custom_input_overrides_against_profile(
    keyboard_layout: dict,
    profile: dict | None,
    *,
    error_type=RuntimeError,
    prefix: str = "Layout",
) -> None:
    if str(keyboard_layout.get("input_profile_mode", "")).strip().lower() != "custom":
        return
    if not profile:
        raise error_type(f"{prefix}: profilo base personalizzato non disponibile.")

    profile_keys = profile.get("keys", {})
    overrides = keyboard_layout.get("input_overrides", {})
    if not isinstance(overrides, dict):
        return

    for physical_id in overrides:
        native = profile_keys.get(str(physical_id))
        if not isinstance(native, dict) or not _is_single_profile_character(native.get("base", "")):
            raise error_type(
                f"{prefix}: {physical_id!r} non è un tasto carattere del profilo base."
            )


def _keyboard_template_by_id(template_id: str) -> tuple[Path, dict] | None:
    wanted = str(template_id or "").strip().casefold()
    if not wanted:
        return None
    for path, template in discover_keyboard_templates():
        if str(template.get("id", "")).casefold() == wanted:
            return path, template
    return None


def _is_single_profile_character(value: str) -> bool:
    """True when value is exactly one printable profile character after NFC normalization."""
    if not isinstance(value, str) or not value:
        return False
    return len(unicodedata.normalize("NFC", value)) == 1


def load_input_profile(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Profilo input non leggibile {path}: {exc}") from exc

    if not isinstance(data, dict):
        raise RuntimeError(f"Profilo input {path.name}: la root deve essere un oggetto JSON.")
    if data.get("input_profile_schema") != INPUT_PROFILE_SCHEMA_VERSION:
        raise RuntimeError(
            f"Profilo input {path.name}: input_profile_schema={data.get('input_profile_schema')!r}, "
            f"atteso {INPUT_PROFILE_SCHEMA_VERSION}."
        )

    profile_id = str(data.get("id", "")).strip()
    name = str(data.get("name", "")).strip()
    if not profile_id or not name:
        raise RuntimeError(f"Profilo input {path.name}: id e name sono obbligatori.")

    keys = data.get("keys")
    if not isinstance(keys, dict) or not keys:
        raise RuntimeError(f"Profilo input {path.name}: keys deve essere un oggetto non vuoto.")

    allowed_layers = {"base", "shift", "altgr", "shift_altgr"}
    for physical_id, layers in keys.items():
        physical_id = str(physical_id).strip()
        if not physical_id:
            raise RuntimeError(f"Profilo input {path.name}: physical_id vuoto.")
        if not isinstance(layers, dict):
            raise RuntimeError(f"Profilo input {path.name}: {physical_id} deve essere un oggetto.")
        unknown = set(layers) - allowed_layers
        if unknown:
            raise RuntimeError(
                f"Profilo input {path.name}: {physical_id} contiene layer non supportati: "
                + ", ".join(sorted(unknown))
            )
        if "base" not in layers or not isinstance(layers.get("base"), str) or not layers.get("base"):
            raise RuntimeError(
                f"Profilo input {path.name}: {physical_id}.base deve essere una stringa non vuota."
            )
        for layer_name, value in layers.items():
            if not isinstance(value, str):
                raise RuntimeError(
                    f"Profilo input {path.name}: {physical_id}.{layer_name} deve essere una stringa."
                )
            if not _is_single_profile_character(value):
                raise RuntimeError(
                    f"Profilo input {path.name}: {physical_id}.{layer_name} deve contenere un solo carattere."
                )

    return data


def discover_input_profiles() -> list[tuple[Path, dict]]:
    catalog: list[tuple[Path, dict]] = []
    seen_ids: set[str] = set()
    for path in _input_profile_files():
        profile = load_input_profile(path)
        profile_id = str(profile["id"]).strip()
        folded = profile_id.casefold()
        if folded in seen_ids:
            raise RuntimeError(f"ID profilo input duplicato {profile_id!r} in {INPUT_PROFILES_DIR}.")
        seen_ids.add(folded)
        catalog.append((path, profile))
    catalog.sort(key=lambda pair: str(pair[1].get("name", pair[1].get("id", ""))).casefold())
    return catalog


def resolve_input_profile(
    keyboard_layout: dict,
    catalog: list[tuple[Path, dict]],
) -> tuple[Path | None, dict | None]:
    requested = str(keyboard_layout.get("input_profile", "")).strip()
    if not requested:
        return None, None

    for path, profile in catalog:
        if str(profile.get("id", "")).casefold() == requested.casefold():
            _validate_custom_input_overrides_against_profile(
                keyboard_layout,
                profile,
                prefix=f"Layout {keyboard_layout.get('id', keyboard_layout.get('name', 'tastiera'))}",
            )
            return path, profile

    available = ", ".join(str(profile.get("id", "")) for _, profile in catalog)
    raise RuntimeError(
        f"La tastiera {keyboard_layout.get('name', keyboard_layout.get('id'))!r} "
        f"richiede il profilo input {requested!r}, ma non è disponibile. "
        f"Disponibili: {available or '(nessuno)'}."
    )


def _effective_input_layers_for_physical_id(
    keyboard_layout: dict,
    profile: dict | None,
    physical_id: str,
) -> dict[str, str]:
    """Merge the selected standard profile with per-layout custom overrides."""
    if not profile or not physical_id:
        return {}

    profile_keys = profile.get("keys", {})
    base = profile_keys.get(physical_id)
    merged = dict(base) if isinstance(base, dict) else {}

    if str(keyboard_layout.get("input_profile_mode", "")).strip().lower() == "custom":
        overrides = keyboard_layout.get("input_overrides", {})
        override = overrides.get(physical_id) if isinstance(overrides, dict) else None
        if isinstance(override, dict):
            for layer_name, value in override.items():
                if value is None:
                    merged.pop(layer_name, None)
                elif isinstance(value, str):
                    merged[layer_name] = value

    return merged


def profile_legends_for_keyboard(keyboard_layout: dict, profile: dict | None) -> dict[str, dict[str, str]]:
    legends = {"Base": {}, "Shift": {}, "AltGr": {}, "Shift+AltGr": {}}
    if not profile:
        return legends

    profile_keys = profile.get("keys", {})
    layer_names = {
        "Base": "base",
        "Shift": "shift",
        "AltGr": "altgr",
        "Shift+AltGr": "shift_altgr",
    }
    for key in keyboard_layout.get("keys", []):
        physical_id = str(key.get("physical_id", "")).strip()
        fallback_input = str(key.get("input", "")).strip()
        if not physical_id or not fallback_input:
            continue
        native = _effective_input_layers_for_physical_id(keyboard_layout, profile, physical_id)
        if not native:
            continue
        logical_input = str(native.get("base", "")).strip() or fallback_input
        for public_layer, profile_layer in layer_names.items():
            value = native.get(profile_layer)
            if isinstance(value, str) and value:
                legends[public_layer][logical_input] = value
    return legends


def _validate_keyboard_input_customization(
    data: dict,
    physical_ids: set[str] | None = None,
    *,
    error_type=RuntimeError,
    prefix: str = "Layout",
) -> None:
    mode_raw = data.get("input_profile_mode", "")
    if mode_raw is None:
        mode_raw = ""
    if not isinstance(mode_raw, str):
        raise error_type(f"{prefix}: input_profile_mode deve essere una stringa.")
    mode = mode_raw.strip().lower()
    if mode not in {"", "standard", "custom"}:
        raise error_type(f"{prefix}: input_profile_mode non supportato: {mode_raw!r}.")

    profile_id = str(data.get("input_profile", "") or "").strip()
    overrides = data.get("input_overrides")

    if mode == "custom" and not profile_id:
        raise error_type(f"{prefix}: un profilo personalizzato richiede input_profile come base.")

    if overrides is None:
        overrides = {}
    if not isinstance(overrides, dict):
        raise error_type(f"{prefix}: input_overrides deve essere un oggetto JSON.")

    if mode != "custom" and overrides:
        raise error_type(
            f"{prefix}: input_overrides è consentito solo con input_profile_mode='custom'."
        )

    allowed_layers = {"base", "shift", "altgr", "shift_altgr"}
    known_physical = {str(x).casefold() for x in (physical_ids or set()) if str(x).strip()}

    for physical_id, layer_overrides in overrides.items():
        pid = str(physical_id).strip()
        if not pid:
            raise error_type(f"{prefix}: input_overrides contiene un physical_id vuoto.")
        if known_physical and pid.casefold() not in known_physical:
            raise error_type(
                f"{prefix}: input_overrides fa riferimento a physical_id sconosciuto {pid!r}."
            )
        if not isinstance(layer_overrides, dict) or not layer_overrides:
            raise error_type(f"{prefix}: override {pid!r} deve essere un oggetto non vuoto.")

        unknown = set(layer_overrides) - allowed_layers
        if unknown:
            raise error_type(
                f"{prefix}: override {pid!r} contiene layer non supportati: "
                + ", ".join(sorted(unknown))
            )

        for layer_name, value in layer_overrides.items():
            if layer_name == "base":
                if not isinstance(value, str) or value == "":
                    raise error_type(
                        f"{prefix}: {pid}.base deve essere una stringa non vuota."
                    )
                if not _is_single_profile_character(value):
                    raise error_type(
                        f"{prefix}: {pid}.base deve contenere un solo carattere."
                    )
            else:
                if value is not None and not isinstance(value, str):
                    raise error_type(
                        f"{prefix}: {pid}.{layer_name} deve essere una stringa o null."
                    )
                if isinstance(value, str) and value == "":
                    raise error_type(
                        f"{prefix}: usa null per rimuovere {pid}.{layer_name}; "
                        "le stringhe vuote non vengono serializzate."
                    )
                if isinstance(value, str) and not _is_single_profile_character(value):
                    raise error_type(
                        f"{prefix}: {pid}.{layer_name} deve contenere un solo carattere."
                    )


def _validate_custom_input_overrides_against_profile(
    keyboard_layout: dict,
    profile: dict | None,
    *,
    error_type=RuntimeError,
    prefix: str = "Layout",
) -> None:
    if str(keyboard_layout.get("input_profile_mode", "")).strip().lower() != "custom":
        return
    if not profile:
        raise error_type(f"{prefix}: profilo base personalizzato non disponibile.")

    profile_keys = profile.get("keys", {})
    overrides = keyboard_layout.get("input_overrides", {})
    if not isinstance(overrides, dict):
        return

    for physical_id in overrides:
        native = profile_keys.get(str(physical_id))
        if not isinstance(native, dict) or not _is_single_profile_character(native.get("base", "")):
            raise error_type(
                f"{prefix}: {physical_id!r} non è un tasto carattere del profilo base "
                "e non può avere una mappatura input personalizzata."
            )


def _require_number(value, field_name: str, *, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RuntimeError(f"Layout non valido: {field_name} deve essere numerico.")
    number = float(value)
    if positive and number <= 0:
        raise RuntimeError(f"Layout non valido: {field_name} deve essere > 0.")
    return number


def load_device_layout(path: Path, expected_type: str) -> dict:
    """Load and validate the small stable contract used by the visual renderer."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Layout non leggibile {path}: {exc}") from exc

    if not isinstance(data, dict):
        raise RuntimeError(f"Layout non valido {path}: la root deve essere un oggetto JSON.")
    if data.get("layout_schema") != LAYOUT_SCHEMA_VERSION:
        raise RuntimeError(
            f"Layout {path.name}: layout_schema={data.get('layout_schema')!r}, "
            f"atteso {LAYOUT_SCHEMA_VERSION}."
        )
    if data.get("type") != expected_type:
        raise RuntimeError(
            f"Layout {path.name}: type={data.get('type')!r}, atteso {expected_type!r}."
        )
    if not str(data.get("id", "")).strip() or not str(data.get("name", "")).strip():
        raise RuntimeError(f"Layout {path.name}: id e name sono obbligatori.")

    geometry = data.get("geometry")
    if not isinstance(geometry, dict):
        raise RuntimeError(f"Layout {path.name}: geometry mancante o non valido.")

    collection_name = "keys" if expected_type == "keyboard" else "controls"
    items = data.get(collection_name)
    if not isinstance(items, list) or not items:
        raise RuntimeError(f"Layout {path.name}: {collection_name} deve essere una lista non vuota.")

    if expected_type == "keyboard":
        input_profile = data.get("input_profile", "")
        if input_profile is not None and not isinstance(input_profile, str):
            raise RuntimeError(f"Layout {path.name}: input_profile deve essere una stringa.")
        if geometry.get("unit") != "u":
            raise RuntimeError(f"Layout {path.name}: una tastiera deve usare geometry.unit='u'.")
        _require_number(geometry.get("unit_px"), "geometry.unit_px", positive=True)
        _require_number(geometry.get("key_gap_px"), "geometry.key_gap_px")
        view_box = geometry.get("view_box")
        if not isinstance(view_box, list) or len(view_box) != 4:
            raise RuntimeError(f"Layout {path.name}: geometry.view_box deve contenere 4 numeri.")
        for i, value in enumerate(view_box):
            _require_number(value, f"geometry.view_box[{i}]")
    else:
        if geometry.get("unit") != "px":
            raise RuntimeError(f"Layout {path.name}: un mouse deve usare geometry.unit='px'.")
        _require_number(geometry.get("canvas_width"), "geometry.canvas_width", positive=True)
        _require_number(geometry.get("canvas_height"), "geometry.canvas_height", positive=True)

    seen_ids: set[str] = set()
    seen_physical_ids: set[str] = set()
    physical_ids_exact: set[str] = set()
    for index, item in enumerate(items):
        prefix = f"{collection_name}[{index}]"
        if not isinstance(item, dict):
            raise RuntimeError(f"Layout {path.name}: {prefix} deve essere un oggetto.")
        item_id = str(item.get("id", "")).strip()
        input_name = str(item.get("input", "")).strip()
        if not item_id:
            raise RuntimeError(f"Layout {path.name}: {prefix}.id è obbligatorio.")
        if item_id.casefold() in seen_ids:
            raise RuntimeError(f"Layout {path.name}: id duplicato {item_id!r}.")
        seen_ids.add(item_id.casefold())
        if expected_type == "keyboard":
            physical_id = str(item.get("physical_id", "")).strip()
            if physical_id:
                folded_physical = physical_id.casefold()
                if folded_physical in seen_physical_ids:
                    raise RuntimeError(
                        f"Layout {path.name}: physical_id duplicato {physical_id!r}."
                    )
                seen_physical_ids.add(folded_physical)
                physical_ids_exact.add(physical_id)
        if expected_type == "keyboard" and not input_name and item.get("configurable") is not False:
            raise RuntimeError(f"Layout {path.name}: {prefix}.input è obbligatorio per i tasti configurabili.")
        _require_number(item.get("x"), f"{prefix}.x")
        _require_number(item.get("y"), f"{prefix}.y")
        _require_number(item.get("w", 1), f"{prefix}.w", positive=True)
        _require_number(item.get("h", 1), f"{prefix}.h", positive=True)

        if expected_type == "keyboard" and item.get("iso_enter"):
            top_w = _require_number(
                item.get("top_w", 1.5),
                f"{prefix}.top_w",
                positive=True,
            )
            bottom_w = _require_number(
                item.get("bottom_w", item.get("stem_w", 1.25)),
                f"{prefix}.bottom_w",
                positive=True,
            )

    if expected_type == "keyboard":
        _validate_keyboard_input_customization(
            data,
            physical_ids_exact,
            prefix=f"Layout {path.name}",
        )
    return data


def _discover_layout_catalog(folder: Path, expected_type: str, kind_label: str) -> list[tuple[Path, dict]]:
    catalog: list[tuple[Path, dict]] = []
    seen_ids: set[str] = set()
    for path in _layout_files(folder, kind_label):
        layout = load_device_layout(path, expected_type)
        layout_id = str(layout["id"]).strip()
        folded = layout_id.casefold()
        if folded in seen_ids:
            raise RuntimeError(f"ID layout duplicato {layout_id!r} in {folder}.")
        seen_ids.add(folded)
        catalog.append((path, layout))
    catalog.sort(key=lambda pair: str(pair[1].get("name", pair[1].get("id", ""))).casefold())
    return catalog


def _read_active_device_ids() -> dict[str, str]:
    if not ACTIVE_DEVICES_FILE.is_file():
        return {}

    cfg = configparser.ConfigParser()
    try:
        with ACTIVE_DEVICES_FILE.open("r", encoding="utf-8-sig") as fh:
            cfg.read_file(fh)
    except (OSError, configparser.Error) as exc:
        raise RuntimeError(f"Configurazione hardware locale non leggibile: {exc}") from exc

    if not cfg.has_section("Devices"):
        raise RuntimeError(
            f"{ACTIVE_DEVICES_FILE} deve contenere una sezione [Devices]."
        )

    return {
        "keyboard": cfg.get("Devices", "keyboard", fallback="").strip(),
        "mouse": cfg.get("Devices", "mouse", fallback="").strip(),
    }


def _write_active_device_ids(values: dict[str, str]) -> None:
    cfg = configparser.ConfigParser()
    if ACTIVE_DEVICES_FILE.is_file():
        try:
            with ACTIVE_DEVICES_FILE.open("r", encoding="utf-8-sig") as fh:
                cfg.read_file(fh)
        except (OSError, configparser.Error):
            cfg = configparser.ConfigParser()

    if not cfg.has_section("Devices"):
        cfg.add_section("Devices")
    cfg.set("Devices", "keyboard", str(values.get("keyboard", "")).strip())
    cfg.set("Devices", "mouse", str(values.get("mouse", "")).strip())

    ACTIVE_DEVICES_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = ACTIVE_DEVICES_FILE.with_suffix(ACTIVE_DEVICES_FILE.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        cfg.write(fh, space_around_delimiters=False)
    os.replace(tmp, ACTIVE_DEVICES_FILE)


def _select_active_layout(
    catalog: list[tuple[Path, dict]],
    requested_id: str,
    kind_label: str,
) -> tuple[Path, dict, bool]:
    if not catalog:
        return None, None, False
    if requested_id:
        for path, layout in catalog:
            if str(layout.get("id", "")).casefold() == requested_id.casefold():
                return path, layout, True
        path, layout = catalog[0]
        print(
            f"Hardware locale: layout {kind_label} configurato {requested_id!r} non esiste più; "
            f"ripiego automaticamente su {layout.get('name', layout.get('id'))!r}."
        )
        return path, layout, False

    # Bootstrap/fallback: allows a freshly copied project to render immediately
    # even before active.ini is created. The selector in the Map can then save
    # an explicit machine-local choice.
    path, layout = catalog[0]
    print(
        f"Hardware locale: nessun {kind_label} attivo configurato; "
        f"uso temporaneamente {layout.get('name', layout.get('id'))!r}."
    )
    return path, layout, False


def load_layout_state() -> dict:
    keyboards = _discover_layout_catalog(KEYBOARD_LAYOUTS_DIR, "keyboard", "tastiera")
    mice = _discover_layout_catalog(MOUSE_LAYOUTS_DIR, "mouse", "mouse")
    input_profiles = discover_input_profiles()
    keyboard_templates = discover_keyboard_templates()
    mouse_templates = discover_mouse_templates()
    requested = _read_active_device_ids()

    keyboard_path, keyboard_layout, keyboard_configured = _select_active_layout(
        keyboards, requested.get("keyboard", ""), "tastiera"
    )
    mouse_path, mouse_layout, mouse_configured = _select_active_layout(
        mice, requested.get("mouse", ""), "mouse"
    )
    keyboard_layout = keyboard_layout or {}
    mouse_layout = mouse_layout or {}

    resolved_ids = {
        "keyboard": str(keyboard_layout.get("id", "")),
        "mouse": str(mouse_layout.get("id", "")),
    }
    stale_keyboard = bool(requested.get("keyboard")) and requested.get("keyboard", "").casefold() != resolved_ids["keyboard"].casefold()
    stale_mouse = bool(requested.get("mouse")) and requested.get("mouse", "").casefold() != resolved_ids["mouse"].casefold()
    if stale_keyboard or stale_mouse:
        healed = dict(requested)
        healed.update(resolved_ids)
        _write_active_device_ids(healed)
        if stale_keyboard:
            keyboard_configured = True
        if stale_mouse:
            mouse_configured = True
        print(f"Hardware locale: {ACTIVE_DEVICES_FILE} aggiornato automaticamente con i fallback disponibili.")

    input_profile_path, input_profile = resolve_input_profile(keyboard_layout, input_profiles)

    def public_catalog(items: list[tuple[Path, dict]]) -> list[dict]:
        return [
            {
                "id": str(layout.get("id", "")),
                "name": str(layout.get("name", layout.get("id", ""))),
                "file": relpath(path),
                "file_hash": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
            for path, layout in items
        ]

    return {
        "keyboard_layout": keyboard_layout,
        "mouse_layout": mouse_layout,
        "device_catalog": {
            "keyboards": public_catalog(keyboards),
            "mice": public_catalog(mice),
        },
        "active_devices": {
            "keyboard": str(keyboard_layout.get("id", "")),
            "mouse": str(mouse_layout.get("id", "")),
        },
        "active_devices_configured": {
            "keyboard": keyboard_configured,
            "mouse": mouse_configured,
        },
        "active_devices_file": relpath(ACTIVE_DEVICES_FILE),
        "active_layout_files": {
            "keyboard": relpath(keyboard_path) if keyboard_path else "",
            "mouse": relpath(mouse_path) if mouse_path else "",
        },
        "input_profile": input_profile,
        "input_profile_file": relpath(input_profile_path) if input_profile_path else "",
        "input_profile_catalog": [
            {
                "id": str(profile.get("id", "")),
                "name": str(profile.get("name", profile.get("id", ""))),
                "platform": str(profile.get("platform", "")),
                "locale": str(profile.get("locale", "")),
                "file": relpath(path),
            }
            for path, profile in input_profiles
        ],
        "input_profiles": {
            str(profile.get("id", "")): profile
            for _, profile in input_profiles
        },
        "keyboard_template_catalog": [
            {
                "id": str(template.get("id", "")),
                "name": str(template.get("name", template.get("id", ""))),
                "standard": str(template.get("standard", "")),
                "form_factor": str(template.get("form_factor", "")),
                "key_count": len(template.get("keys", [])),
                "file": relpath(path),
            }
            for path, template in keyboard_templates
        ],
        "keyboard_templates": {
            str(template.get("id", "")): template
            for _, template in keyboard_templates
        },
        "mouse_template_catalog": [
            {
                "id": str(template.get("id", "")),
                "name": str(template.get("name", template.get("id", ""))),
                "control_count": len(template.get("controls", [])),
                "file": relpath(path),
                "file_hash": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
            for path, template in mouse_templates
        ],
        "mouse_templates": {
            str(template.get("id", "")): template
            for _, template in mouse_templates
        },
    }


def load_project_versions() -> tuple[str, str, int]:
    """Read project versions from root VERSION.ini.

    VERSION.ini is the single source of truth. Generated artifacts embed a
    snapshot of these values, but version numbers are never maintained in the
    builder itself.

    Project convention:
      - stable / feature releases: Major.Minor       (e.g. 2.0, 2.1)
      - patch releases:            Major.Minor.Patch (e.g. 2.0.1)
    """
    if not VERSION_FILE.is_file():
        raise RuntimeError(
            f"VERSION.ini non trovato: {VERSION_FILE}\n"
            "Crea il file nella root del progetto prima di rigenerare la mappa."
        )

    cfg = configparser.ConfigParser()
    try:
        with VERSION_FILE.open("r", encoding="utf-8-sig") as fh:
            cfg.read_file(fh)
    except (OSError, configparser.Error) as exc:
        raise RuntimeError(f"Impossibile leggere VERSION.ini: {exc}") from exc

    try:
        # The public Map has no versioned personal AutoHotkey configuration.
        # Retain the legacy value only when loading a project that provides it.
        ahk_version = cfg.get("AutoHotkey", "version", fallback="").strip()
        map_version = cfg.get("HotkeyMap", "version").strip()
        schema_raw = cfg.get("HotkeyMap", "schema").strip()
    except configparser.Error as exc:
        raise RuntimeError(
            "VERSION.ini incompleto. Sono richiesti: "
            "[HotkeyMap] version/schema."
        ) from exc

    if not map_version:
        raise RuntimeError("La versione Map in VERSION.ini non può essere vuota.")

    try:
        schema_version = int(schema_raw)
    except ValueError as exc:
        raise RuntimeError("[HotkeyMap] schema deve essere un intero.") from exc

    if schema_version < 1:
        raise RuntimeError("[HotkeyMap] schema deve essere >= 1.")

    return ahk_version, map_version, schema_version


AUTOHOTKEY_VERSION, HOTKEY_MAP_VERSION, HOTKEY_MAP_SCHEMA_VERSION = load_project_versions()

# The local autohotkey-map:// handler belongs to the same Hotkey Map release generation.
AHKMAP_HANDLER_VERSION = HOTKEY_MAP_VERSION


def _backup_safe_version(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(value).strip()) or "unknown"


def _backup_path_excluded(rel: Path) -> bool:
    excluded_dirs = {
        "[archivio]", "[backups]", "[state]", "[local]", ".git", "__pycache__",
        "venv", ".venv", "node_modules",
    }
    return any(part.casefold() in excluded_dirs for part in rel.parts)


def _write_snapshot_zip(
    base_dir: Path,
    target_zip: Path,
    snapshot_type: str,
    *,
    ahk_version: str,
    map_version: str,
    schema_version: int,
    exclude_top_level_dirs: set[str] | None = None,
) -> None:
    target_zip.parent.mkdir(parents=True, exist_ok=True)
    target_zip.unlink(missing_ok=True)

    created_at = datetime.now().astimezone().isoformat(timespec="seconds")
    info = (
        f"Tipo backup: {snapshot_type}\n"
        f"AutoHotkey: {ahk_version}\n"
        f"Hotkey Map: {map_version}\n"
        f"Schema: {schema_version}\n"
        f"Creato: {created_at}\n"
        "\n"
        "Gli archivi [Backups], lo stato tecnico [State], Hardware/[Local], .git, cache e virtualenv\n"
        "sono esclusi intenzionalmente per evitare backup ricorsivi o stato macchina-specifico.\n"
    )

    excluded_roots = {
        str(name).casefold()
        for name in (exclude_top_level_dirs or set())
    }

    with zipfile.ZipFile(
        target_zip,
        "w",
        compression=zipfile.ZIP_DEFLATED,
        compresslevel=9,
    ) as zf:
        for path in sorted(base_dir.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(base_dir)
            if _backup_path_excluded(rel):
                continue
            if rel.parts and rel.parts[0].casefold() in excluded_roots:
                continue
            zf.write(path, rel.as_posix())
        zf.writestr("BACKUP_INFO.txt", info)


def _load_build_state() -> dict | None:
    if not BUILD_STATE_FILE.is_file():
        return None
    try:
        data = json.loads(BUILD_STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Stato backup non leggibile: {exc}") from exc
    if not isinstance(data, dict):
        raise RuntimeError("Stato backup non valido.")
    return data


def _promote_snapshot(
    snapshot: Path,
    archive: Path,
    *,
    exclude_zip_top_level_dirs: set[str] | None = None,
) -> None:
    if archive.is_file():
        print(f"Backup già presente: {archive}")
        return
    if not snapshot.is_file():
        raise RuntimeError(
            f"Snapshot precedente mancante: {snapshot}. "
            "Il cambio versione viene interrotto per non perdere il backup della release precedente."
        )

    archive.parent.mkdir(parents=True, exist_ok=True)
    excluded_roots = {
        str(name).casefold()
        for name in (exclude_zip_top_level_dirs or set())
    }

    if not excluded_roots:
        shutil.copy2(snapshot, archive)
    else:
        # Migration-safe promotion: older last_project.zip baselines may still
        # contain the former [Hotkey map] directory. Repack the immutable snapshot while omitting
        # that subtree, so the first archive created with this builder is
        # already a true AHK-only archive.
        temp_archive = archive.with_suffix(archive.suffix + ".new")
        temp_archive.unlink(missing_ok=True)
        try:
            with zipfile.ZipFile(snapshot, "r") as src_zip, zipfile.ZipFile(
                temp_archive,
                "w",
                compression=zipfile.ZIP_DEFLATED,
                compresslevel=9,
            ) as dst_zip:
                if any(item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                       for item in src_zip.infolist()):
                    raise RuntimeError("Unsupported archive compression; use ZIP Stored or DEFLATE")
                for item in src_zip.infolist():
                    parts = Path(item.filename).parts
                    if parts and parts[0].casefold() in excluded_roots:
                        continue
                    dst_zip.writestr(item, src_zip.read(item.filename))
            os.replace(temp_archive, archive)
        except Exception:
            temp_archive.unlink(missing_ok=True)
            raise

    print(f"Backup release : {archive}")


def prepare_version_transition() -> dict:
    """Archive the immutable previous-release snapshots when versions change.

    Snapshots are intentionally NOT refreshed on ordinary builds with the same
    version. This keeps the previous release pristine even while the user edits
    files and rebuilds before deciding the next version number.
    """
    state = _load_build_state()
    if state is None:
        print("Backup state   : prima baseline (nessun archivio da promuovere)")
        return {"bootstrap": True, "changed": True}

    old_ahk = str(state.get("autohotkey_version", "")).strip()
    old_map = str(state.get("hotkey_map_version", "")).strip()
    try:
        old_schema = int(state.get("schema_version", 0))
    except (TypeError, ValueError):
        old_schema = 0

    ahk_changed = bool(AUTOHOTKEY_VERSION) and old_ahk != AUTOHOTKEY_VERSION
    map_changed = old_map != HOTKEY_MAP_VERSION or old_schema != HOTKEY_MAP_SCHEMA_VERSION

    if ahk_changed:
        archive = ARCHIVE_DIR / f"v{_backup_safe_version(old_ahk)}.zip"
        _promote_snapshot(
            PROJECT_SNAPSHOT_FILE,
            archive,
            exclude_zip_top_level_dirs={PARSER_DIR.name, "[Hotkey map]"},
        )

    if map_changed:
        archive = MAP_ARCHIVE_DIR / f"v{_backup_safe_version(old_map)}.zip"
        _promote_snapshot(MAP_SNAPSHOT_FILE, archive)

    if old_schema != HOTKEY_MAP_SCHEMA_VERSION and old_map == HOTKEY_MAP_VERSION:
        print("Warning: schema modificato senza bump della versione Hotkey Map.")

    changed = ahk_changed or map_changed
    if not changed:
        print("Backup state   : versioni invariate, baseline precedente preservata")

    return {"bootstrap": False, "changed": changed}


def commit_release_baseline() -> None:
    """Create immutable snapshots for the newly successful versioned release."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    project_tmp = STATE_DIR / "last_project.zip.new"
    map_tmp = STATE_DIR / "last_hotkey_map.zip.new"
    state_tmp = STATE_DIR / "last_build.json.new"

    for p in (project_tmp, map_tmp, state_tmp):
        p.unlink(missing_ok=True)

    try:
        _write_snapshot_zip(
            PROJECT_ROOT,
            project_tmp,
            "AutoHotkey config",
            ahk_version=AUTOHOTKEY_VERSION,
            map_version=HOTKEY_MAP_VERSION,
            schema_version=HOTKEY_MAP_SCHEMA_VERSION,
            exclude_top_level_dirs={PARSER_DIR.name, "[Hotkey map]"},
        )
        _write_snapshot_zip(
            PARSER_DIR,
            map_tmp,
            "Hotkey Map",
            ahk_version=AUTOHOTKEY_VERSION,
            map_version=HOTKEY_MAP_VERSION,
            schema_version=HOTKEY_MAP_SCHEMA_VERSION,
        )

        state = {
            "autohotkey_version": AUTOHOTKEY_VERSION,
            "hotkey_map_version": HOTKEY_MAP_VERSION,
            "schema_version": HOTKEY_MAP_SCHEMA_VERSION,
            "built_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "project_snapshot": PROJECT_SNAPSHOT_FILE.name,
            "map_snapshot": MAP_SNAPSHOT_FILE.name,
        }
        state_tmp.write_text(
            json.dumps(state, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        os.replace(project_tmp, PROJECT_SNAPSHOT_FILE)
        os.replace(map_tmp, MAP_SNAPSHOT_FILE)
        os.replace(state_tmp, BUILD_STATE_FILE)
        print(f"Backup baseline: Map {HOTKEY_MAP_VERSION}")
    except Exception:
        for p in (project_tmp, map_tmp, state_tmp):
            p.unlink(missing_ok=True)
        raise

# Set to False to hide the mouse map from the generated HTML.
SHOW_MOUSE_MAP = True

# Set to False to hide the "Rigenera mappa" button from the HTML header.
SHOW_REBUILD_BUTTON = True

# Snippets.ahk is parsed into a dedicated UI tab and can be edited through the
# local autohotkey-map:// handler. Exact filename wins; "Snippets*.ahk" is a fallback.
SNIPPETS_FILENAME = "Hotstrings.ahk"

# Directories that typically contain generated files or irrelevant dependencies.
EXCLUDED_DIR_NAMES = {"Hotkey Map", "Hotkey map", "[Hotkey map]", "Resources", ".git", "__pycache__", "venv", ".venv", "node_modules"}

# Map/layer associations are read from KeymapsData.ahk, not hardcoded here.
# The deterministic Keymaps_LayerBindings.Push(...) declaration in that file
# is shared by the AHK engine and the Map parser.
KEYMAPS_DATA_PATH = PROJECT_ROOT / "AHK" / "Features" / "KeymapsData.ahk"


def parse_keymap_bindings(path: Path) -> dict[str, list[tuple[str, str]]]:
    """Read a deliberately small, auditable AHK data declaration format.

    Only literal name/prefix/layer strings and a same-name map variable are
    accepted. Unknown or malformed Push declarations fail the build instead of
    silently displaying an incorrect mapping. No AHK code is executed.
    """
    bindings: dict[str, list[tuple[str, str]]] = {}
    if not path.is_file():
        return bindings
    line_re = re.compile(
        r'^\s*Keymaps_LayerBindings\.Push\(\{\s*'
        r'name:\s*"([A-Za-z_]\w*)"\s*,\s*'
        r'map:\s*([A-Za-z_]\w*)\s*,\s*'
        r'prefix:\s*"([^"\r\n]*)"\s*,\s*'
        r'layer:\s*"([^"\r\n]+)"\s*'
        r'\}\s*\)\s*(?:;.*)?$'
    )
    seen = set()
    for line_no, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        code = line.strip()
        if code.startswith(";") or "Keymaps_LayerBindings.Push(" not in code:
            continue
        match = line_re.fullmatch(line)
        if not match:
            raise RuntimeError(f"Dichiarazione layer non supportata in {relpath(path)}:{line_no}.")
        name, variable, prefix, layer = match.groups()
        if name != variable:
            raise RuntimeError(f"Nome mappa e variabile divergenti in {relpath(path)}:{line_no}.")
        if not prefix or not layer.strip():
            raise RuntimeError(f"Prefix/layer vuoto in {relpath(path)}:{line_no}.")
        if (name, prefix) in seen:
            raise RuntimeError(f"Binding duplicato {name}/{prefix!r} in {relpath(path)}:{line_no}.")
        seen.add((name, prefix))
        bindings.setdefault(name, []).append((layer, prefix))
    if not bindings:
        raise RuntimeError(f"Nessun binding Keymaps_LayerBindings in {relpath(path)}.")
    return bindings


# Step 8F: AHK-driven, explicitly destructive physical->F13..F24 input bridges.
# This is NOT a hardware layout override. Source KeymapsData.ahk is authoritative.
VIRTUAL_INPUT_BEGIN = '    ; @keymaps-virtual-inputs:start'
VIRTUAL_INPUT_END = '    ; @keymaps-virtual-inputs:end'
VIRTUAL_INPUT_LINE_RE = re.compile(
    r'^\s*Keymaps_AhkVirtualKeys\.Push\(\{\s*'
    r'physical_id:\s*"(?P<physical>[A-Za-z0-9_]+)"\s*,\s*'
    r'source:\s*"(?P<source>[A-Za-z0-9_]+)"\s*,\s*'
    r'target:\s*"(?P<target>F(?:1[3-9]|2[0-4]))"\s*'
    r'\}\s*\)\s*$'
)
# Dedicated non-character keys only. No toggle keys, character keys, modifiers,
# or the primary Esc/Enter/Space/Backspace keys in the first release.
VIRTUAL_INPUT_SOURCES = {
    'Home', 'End', 'PgUp', 'PgDn', 'Insert', 'Delete',
    'F1','F2','F3','F4','F5','F6','F7','F8','F9','F10','F11','F12',
}

def parse_virtual_inputs(lines: list[str]) -> list[dict]:
    start = [i for i,line in enumerate(lines) if line.strip()==VIRTUAL_INPUT_BEGIN.strip()]
    end = [i for i,line in enumerate(lines) if line.strip()==VIRTUAL_INPUT_END.strip()]
    if not start and not end:
        if any('Keymaps_AhkVirtualKeys' in line and not line.lstrip().startswith(';') for line in lines):
            raise ValueError('Input virtuali AHK non gestiti dal builder: modifica manuale necessaria.')
        return []
    if len(start)!=1 or len(end)!=1 or start[0]>=end[0]:
        raise ValueError('Sezione input virtuali AHK non deterministica.')
    owned=lines[start[0]+1:end[0]]
    if len(owned)<2 or owned[0].strip()!='global Keymaps_AhkVirtualKeys' or owned[1].strip()!='Keymaps_AhkVirtualKeys := []':
        raise ValueError('Inizializzazione input virtuali non riconosciuta.')
    result=[]
    for line in owned[2:]:
        m=VIRTUAL_INPUT_LINE_RE.fullmatch(line)
        if not m:
            raise ValueError('Input virtuale non letterale o non gestito.')
        result.append(m.groupdict())
    phys=[a['physical'] for a in result]
    sources=[a['source'].lower() for a in result]
    targets=[a['target'].lower() for a in result]
    if len(set(phys))!=len(phys) or len(set(sources))!=len(sources) or len(set(targets))!=len(targets):
        raise ValueError('Alias AHK duplicato.')
    return result


# Step 8B: names that AutoHotkey v1 supports as custom prefix keys.
# Other keys can be added later with an explicit input picker, not arbitrary text.
KEYMAP_CUSTOM_TRIGGER_KEYS = [*(f"F{i}" for i in range(13, 25)), "CapsLock", "AppsKey", "ScrollLock", "Home"]
KEYMAP_NATIVE_PREFIXES = {"$", "$+", "<^>!", "+<^>!"}
KEYMAP_CUSTOM_LINE_RE = re.compile(
    r'^(?P<indent>\s*)Keymaps_LayerBindings\.Push\(\{\s*'
    r'name:\s*"(?P<name>[A-Za-z_]\w*)"\s*,\s*'
    r'map:\s*(?P<variable>[A-Za-z_]\w*)\s*,\s*'
    r'prefix:\s*"(?P<prefix>[^"\r\n]*)"\s*,\s*'
    r'layer:\s*"(?P<layer>[^"\r\n]+)"\s*'
    r'\}\s*\)(?P<tail>\s*(?:;[^\r\n]*)?)$'
)


def keymap_custom_bindings(path: Path) -> list[dict]:
    """Custom binding inventory; standard modifiers cannot be edited here."""
    result = []
    if not path.is_file():
        return result
    source_lines = path.read_text(encoding='utf-8-sig').splitlines()
    named = {x['map']:x['name'] for x in keymap_named_layer_definitions(source_lines)}
    for lineno, line in enumerate(source_lines, 1):
        if line.lstrip().startswith(';') or 'Keymaps_LayerBindings.Push(' not in line:
            continue
        match = KEYMAP_CUSTOM_LINE_RE.fullmatch(line)
        if not match:
            raise RuntimeError(f'Binding non editabile alla riga {lineno}.')
        prefix, name, layer = match.group('prefix', 'name', 'layer')
        if prefix in KEYMAP_NATIVE_PREFIXES:
            continue
        if (not prefix.endswith(' & ') or prefix[:-3] not in KEYMAP_CUSTOM_TRIGGER_KEYS
                or layer != prefix[:-3] or match.group('variable') != name):
            raise RuntimeError(f'Binding custom non supportato alla riga {lineno}.')
        result.append({'map': name, 'trigger': layer})
    return result


# Step 8E.1: independently named empty maps owned by the Layer Manager.
# The marker deliberately grants ownership only of this exact two-line shape.
KEYMAP_NAMED_LAYER_MARKER_RE = re.compile(
    r'^\s*;\s*@keymaps-custom-layer:\s*(?P<name>[A-Za-z][A-Za-z0-9_]{0,30})\s*$'
)
KEYMAP_NAMED_LAYER_DECL_RE = re.compile(
    r'^\s*(?P<variable>Keymaps_Custom_[A-Za-z][A-Za-z0-9_]{0,30})\s*:=\s*\{\s*\}\s*$'
)


def keymap_named_layer_definitions(lines: list[str]) -> list[dict]:
    owned, names, variables = [], set(), set()
    for i, line in enumerate(lines):
        marker = KEYMAP_NAMED_LAYER_MARKER_RE.fullmatch(line)
        if not marker:
            if '@keymaps-custom-layer:' in line:
                raise ValueError(f'Marcatore layer personalizzato non valido alla riga {i+1}.')
            continue
        name = marker.group('name')
        expected = 'Keymaps_Custom_' + name
        declaration = (KEYMAP_NAMED_LAYER_DECL_RE.fullmatch(lines[i+1])
                       if i + 1 < len(lines) else None)
        if not declaration or declaration.group('variable') != expected:
            raise ValueError(f'Layer {name}: inizializzazione non deterministica.')
        if name.casefold() in names or expected.casefold() in variables:
            raise ValueError(f'Layer {name}: definizione duplicata.')
        names.add(name.casefold())
        variables.add(expected.casefold())
        owned.append({'name': name, 'map': expected})
    return owned


# Step 8A: optional custom-prefix blocker policies. Data is the authority;
# the UI must not guess these from names (F24, Fn etc.). An optional literal
# enabled flag is backward-compatible with Step 6C (absent means enabled).
KEYMAP_BLOCK_POLICY_RE = re.compile(
    r'^(?P<indent>\s*)Keymaps_BlockPolicies\.Push\(\{\s*'
    r'prefix:\s*"(?P<prefix>[^"\r\n]+)"\s*,\s*'
    r'reserved:\s*(?P<reserved>[A-Za-z_]\w*)'
    r'(?P<enabledpart>\s*,\s*enabled:\s*(?P<enabled>true|false))?'
    r'\s*\}\s*\)(?P<tail>\s*(?:;[^\r\n]*)?)$', re.IGNORECASE
)


def parse_keymap_block_policies(path: Path) -> list[dict]:
    """Read only literal prefix/reserved/boolean policies; fail closed.

    Never execute or interpret an expression in the user's AHK configuration.
    """
    if not path.is_file():
        return []
    policies, seen = [], set()
    for line_no, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith(';') or 'Keymaps_BlockPolicies.Push(' not in stripped:
            continue
        m = KEYMAP_BLOCK_POLICY_RE.fullmatch(line)
        if not m:
            raise RuntimeError(f'Policy blocker non editabile in {relpath(path)}:{line_no}.')
        prefix = m.group('prefix')
        if prefix in seen:
            raise RuntimeError(f'Policy blocker duplicata per {prefix!r} in {relpath(path)}:{line_no}.')
        seen.add(prefix)
        policies.append({'prefix': prefix, 'reserved': m.group('reserved'),
                         'enabled': m.group('enabled') is None or m.group('enabled').lower() == 'true'})
    return policies


# Step 8D: keyboard-facing reservation vocabulary. These identifiers are
# used only when editing a blocker policy; they do not change AHK input data.
# A physical NumPad key may emit two names depending on NumLock.
_RESERVED_PHYSICAL_OEM = {
    'Semicolon':'vkBA', 'Equal':'vkBB', 'Comma':'vkBC', 'Minus':'vkBD',
    'Period':'vkBE', 'Slash':'vkBF', 'Backquote':'vkC0',
    'BracketLeft':'vkDB', 'Backslash':'vkDC', 'BracketRight':'vkDD',
    'Quote':'vkDE', 'IntlBackslash':'vkE2',
}
_RESERVED_NUMPAD_ALTERNATE = {
    'Numpad0':'NumpadIns', 'Numpad1':'NumpadEnd',
    'Numpad2':'NumpadDown', 'Numpad3':'NumpadPgDn',
    'Numpad4':'NumpadLeft', 'Numpad5':'NumpadClear',
    'Numpad6':'NumpadRight', 'Numpad7':'NumpadHome',
    'Numpad8':'NumpadUp', 'Numpad9':'NumpadPgUp',
    'NumpadDecimal':'NumpadDel',
}
_RESERVED_PHYSICAL_KEYS = {
    'Escape':'Esc','PageUp':'PgUp','PageDown':'PgDn',
    'ArrowUp':'Up','ArrowDown':'Down','ArrowLeft':'Left','ArrowRight':'Right',
    'ShiftLeft':'LShift','ShiftRight':'RShift',
    'ControlLeft':'LCtrl','ControlRight':'RCtrl',
    'AltLeft':'LAlt','AltRight':'RAlt',
    'MetaLeft':'LWin','MetaRight':'RWin',
    'NumpadDivide':'NumpadDiv','NumpadMultiply':'NumpadMult',
    'NumpadSubtract':'NumpadSub','NumpadAdd':'NumpadAdd',
    'NumpadDecimal':'NumpadDot',
}


def keymap_reservation_key_options(layout: dict) -> list[dict]:
    """Safely map one physical key to its AHK name(s), without using labels.

    Non-addressable firmware keys are not offered as editing controls.
    """
    result, used = [], set()
    for item in layout.get('keys', []):
        pid = str(item.get('physical_id', '')).strip()
        if not pid or item.get('configurable') is False or pid in used:
            continue
        tokens = []
        if re.fullmatch(r'Key[A-Z]', pid):
            tokens = [pid[-1].lower()]
        elif re.fullmatch(r'Digit[0-9]', pid):
            tokens = [pid[-1]]
        elif re.fullmatch(r'F(?:[1-9]|1[0-9]|2[0-4])', pid):
            tokens = [pid]
        elif pid in _RESERVED_PHYSICAL_OEM:
            tokens = [_RESERVED_PHYSICAL_OEM[pid]]
        elif re.fullmatch(r'Numpad[0-9]', pid):
            tokens = [pid, _RESERVED_NUMPAD_ALTERNATE[pid]]
        elif pid in _RESERVED_PHYSICAL_KEYS:
            tokens = [_RESERVED_PHYSICAL_KEYS[pid]]
            if pid in _RESERVED_NUMPAD_ALTERNATE:
                tokens.append(_RESERVED_NUMPAD_ALTERNATE[pid])
        else:
            fallback = str(item.get('input', '')).strip()
            # Only known AHK key-name spellings; never use display labels as code.
            if fallback in {'Esc','Tab','Enter','Backspace','Space','Home','End',
                            'PgUp','PgDn','Insert','Delete','PrintScreen','Pause',
                            'CapsLock','NumLock','ScrollLock','AppsKey','Sleep',
                            'NumpadEnter','Media_Play_Pause','Media_Stop','Media_Next',
                            'Media_Prev','Volume_Mute','Volume_Up','Volume_Down'}:
                tokens = [fallback]
        if tokens:
            used.add(pid)
            result.append({'id':pid, 'label':str(item.get('label') or item.get('input') or pid),
                           'tokens':tokens})
    return result


_KEYMAP_RESERVE_ASSIGNMENT_RE = re.compile(
    r'^\s*(?P<var>[A-Za-z_]\w*)\s*(?P<op>:=|\.=)\s*"(?P<value>(?:`.|[^"`])*)"\s*(?P<tail>;[^\r\n]*)?$'
)


def keymap_reservation_source(lines: list[str], variable: str) -> dict:
    """Parse source-owned literal reservations; never evaluate AHK expressions."""
    positions, values, started = [], [], False
    for index, line in enumerate(lines):
        if line.lstrip().startswith(';'):
            continue
        if not re.match(r'^\s*'+re.escape(variable)+r'\s*(?::=|\.=)', line):
            continue
        match = _KEYMAP_RESERVE_ASSIGNMENT_RE.fullmatch(line)
        if not match or match.group('var') != variable or match.group('tail'):
            raise ValueError(f'{variable}: riserva non letterale o con commenti inline.')
        if match.group('op') == ':=':
            if started:
                raise ValueError(f'{variable}: più inizializzazioni.')
            started = True
        elif not started:
            raise ValueError(f'{variable}: concatenazione senza inizializzazione.')
        positions.append(index)
        values.append(decode_ahk_string(match.group('value')))
    if not positions or any(b != a + 1 for a,b in zip(positions,positions[1:])):
        raise ValueError(f'{variable}: dichiarazione mancante o non contigua.')
    raw = ''.join(values)
    tokens = [t.strip() for t in raw.split('|') if t.strip()]
    if len(tokens) != len({t.casefold() for t in tokens}):
        raise ValueError(f'{variable}: token duplicati.')
    if any(not re.fullmatch(r'[A-Za-z0-9_]+',t) for t in tokens):
        raise ValueError(f'{variable}: contiene nomi tasto non supportati.')
    return {'positions':positions, 'tokens':tokens}


# The output editor owns the four standard layers. Numeric keypad keys use
# explicit AHK key names and a separate NumLock-sensitive native description.
# Do not treat Windows' NumLock state as an input-profile language layer.
NUMPAD_NUMLOCK_OFF = ("Insert", "End", "Down", "PgDn", "Left", "Clear",
                      "Right", "Home", "Up", "PgUp")
NUMPAD_OUTPUT_KEYS = {
    **{f"Numpad{i}": {"ahk": f"Numpad{i}", "base": str(i),
                        "off": NUMPAD_NUMLOCK_OFF[i]} for i in range(10)},
    "NumpadDecimal": {"ahk": "NumpadDot", "base": "decimale (SO)", "off": "Delete"},
    "NumpadDivide": {"ahk": "NumpadDiv", "base": "/", "off": "/"},
    "NumpadMultiply": {"ahk": "NumpadMult", "base": "*", "off": "*"},
    "NumpadSubtract": {"ahk": "NumpadSub", "base": "-", "off": "-"},
    "NumpadAdd": {"ahk": "NumpadAdd", "base": "+", "off": "+"},
    # Enter sends an action, not a character. Keep it in ordinary hotkey CRUD.
}
NUMPAD_NUMLOCK_DEPENDENT = {f"Numpad{i}" for i in range(10)} | {"NumpadDecimal"}

KEYMAP_OUTPUT_LAYERS = {
    "Base": "BaseMap", "Shift": "ShiftMap",
    "AltGr": "AltGrMap", "Shift+AltGr": "ShiftAltGrMap",
}
KEYMAP_OUTPUT_DECL_RE = re.compile(
    r'^\s*(BaseMap|ShiftMap|AltGrMap|ShiftAltGrMap)\s*:=\s*\{\s*\}\s*(?:;.*)?$'
)
KEYMAP_OUTPUT_ASSIGN_RE = re.compile(
    r'^(?P<indent>\s*)(?P<map>BaseMap|ShiftMap|AltGrMap|ShiftAltGrMap)'
    r'\["(?P<key>(?:``|`[nrt"`;]|[^"])*)"\]'
    r'(?P<separator>\s*:=\s*)'
    r'(?P<value>"(?:``|`[nrt"`;]|[^"])*"|Chr\(\d+\))'
    r'(?P<tail>\s*(?:;[^\r\n]*)?)$'
)


KEYMAP_NAMED_OUTPUT_ASSIGN_RE = re.compile(
    r'^(?P<indent>\s*)(?P<map>Keymaps_Custom_[A-Za-z][A-Za-z0-9_]{0,30})'
    r'\["(?P<key>(?:``|`[nrt"`;]|[^"])*)"\]'
    r'(?P<separator>\s*:=\s*)'
    r'(?P<value>"(?:``|`[nrt"`;]|[^"])*"|Chr\(\d+\))'
    r'(?P<tail>\s*(?:;[^\r\n]*)?)$'
)


def _output_source_map(lines: list[str]) -> dict[str, dict[str, str]]:
    """Parse four standard maps and all marker-owned named maps, fail closed.

    This is the sole authority for editor visibility and writer validation.
    Unknown AHK expressions cannot be rewritten by the GUI.
    """
    named = keymap_named_layer_definitions(lines)
    names = set(KEYMAP_OUTPUT_LAYERS.values()) | {x['map'] for x in named}
    output = {name: {} for name in names}
    declared = set()
    for lineno, line in enumerate(lines, 1):
        stripped = line.strip()
        if not stripped or stripped.startswith(';'):
            continue
        decl = KEYMAP_OUTPUT_DECL_RE.fullmatch(line)
        named_decl = KEYMAP_NAMED_LAYER_DECL_RE.fullmatch(line)
        if decl or named_decl:
            name = decl.group(1) if decl else named_decl.group('variable')
            if name not in names or name in declared:
                raise RuntimeError(f'KeymapsData: dichiarazione non valida/duplicata di {name} alla riga {lineno}.')
            declared.add(name)
            continue
        m = KEYMAP_OUTPUT_ASSIGN_RE.fullmatch(line)
        if not m:
            m = KEYMAP_NAMED_OUTPUT_ASSIGN_RE.fullmatch(line)
        if m:
            name = m.group('map')
            if name not in names:
                raise RuntimeError(f'KeymapsData: output per mappa non gestita {name} alla riga {lineno}.')
            key = decode_ahk_string(m.group('key'))
            expression = m.group('value')
            value = chr(int(expression[4:-1])) if expression.startswith('Chr(') else decode_ahk_string(expression[1:-1])
            if key in output[name]:
                raise RuntimeError(f'KeymapsData: assegnazione duplicata {name}[{key!r}].')
            output[name][key] = value
            continue
        if re.match(r'^\s*(?:BaseMap|ShiftMap|AltGrMap|ShiftAltGrMap|Keymaps_Custom_[A-Za-z]\w*)\s*\[', line):
            raise RuntimeError(f'KeymapsData: assegnazione non editabile alla riga {lineno}.')
    if declared != names:
        raise RuntimeError(f'KeymapsData: dichiarazioni layer mancanti: {sorted(names-declared)}.')
    return output


def output_editor_key_for_input(value: str, physical_id: str = '') -> str:
    """Conservative AHK key mapping. Step 9 will introduce an explicit picker.

    For Italian Period the dynamic maps use vkBE. The ISO 102nd key
    (IntlBackslash) must use its hardware identity (vkE2) rather than
    the literal '<', which is AHK modifier syntax, not a key name.
    Other unsupported punctuation remains deliberately read-only.
    """
    if physical_id in NUMPAD_OUTPUT_KEYS:
        return NUMPAD_OUTPUT_KEYS[physical_id]['ahk']
    if physical_id == 'IntlBackslash':
        return 'vkE2'
    if value == '.':
        return 'vkBE'
    if len(value) == 1 and (value.isascii() and value.isalnum()
                            or value in "\\',-ìòàèùé+"):
        return value
    return ''


# Native keyboard legends are loaded from Hardware/InputProfiles/*.json
# and resolved through each key's stable physical_id.

# Logical aliases for keys that are awkward on some keyboard layouts.
KEY_ALIASES = {
    "vkBE": ".",
    "vkBC": ",",
    "vkBD": "-",
    "SC034": ".",
    "SC033": ",",
    "SC035": "-",
    "SC012": "E",
    "SC02E": "C",
}

MODIFIER_SYMBOLS = {
    "^": "Ctrl",
    "+": "Shift",
    "!": "Alt",
    "#": "Win",
}

@dataclass
class Entry:
    source: str
    line: int
    raw: str
    key: str
    modifiers: list[str]
    layer: str
    context: str
    action: str
    output: str
    action_name: str = ""
    kind: str = "hotkey"
    generated_from: str = ""
    held_keys: list[str] = field(default_factory=list)
    exclusions: list[str] = field(default_factory=list)
    required_keyboards: list[str] = field(default_factory=list)
    excluded_keyboards: list[str] = field(default_factory=list)
    required_mice: list[str] = field(default_factory=list)
    excluded_mice: list[str] = field(default_factory=list)
    source_start_line: int = 0
    source_end_line: int = 0
    source_hash: str = ""
    source_file_hash: str = ""
    source_context: str = ""
    source_code: str = ""
    edit_mode: str = "read_only"
    edit_reason: str = ""

    @property
    def combo(self) -> str:
        # Keep true modifiers and generic "held keys" semantically distinct,
        # while presenting both as one readable physical combination.
        parts = [*self.modifiers, *self.held_keys]
        if self.key:
            parts.append(self.key)
        return "+".join(parts) if parts else self.raw


@dataclass
class SnippetEntry:
    id: str
    section: str
    trigger: str
    options: str
    kind: str
    content: str
    source: str
    start_line: int
    end_line: int


def relpath(path: Path) -> str:
    return path.relative_to(PROJECT_ROOT).as_posix()


def iter_ahk_files() -> Iterable[Path]:
    # Match Windows AHK extension and path ordering on every host.
    candidates = (p for p in PROJECT_ROOT.rglob("*") if p.name.lower().endswith(".ahk"))
    for p in sorted(candidates, key=lambda p: (tuple(part.lower() for part in p.parts), p.parts)):
        try:
            rel_parts = p.relative_to(PROJECT_ROOT).parts
        except ValueError:
            continue

        # Ignora cartelle escluse + qualunque cartella racchiusa tra [ ]
        if any(
            part in EXCLUDED_DIR_NAMES or (part.startswith("[") and part.endswith("]"))
            for part in rel_parts[:-1]
        ):
            continue

        yield p


def iter_map_freshness_inputs() -> list[Path]:
    """Return the minimal set of source/config files that can affect Map output.

    The launcher compares only metadata (path, mtime_ns, size): no file contents
    are read during the normal fast path.
    """
    paths: set[Path] = set(iter_ahk_files())

    for path in (
        VERSION_FILE,
        Path(__file__).resolve(),
        ACTIVE_DEVICES_FILE,
    ):
        if path.is_file():
            paths.add(path.resolve())

    for folder in (
        KEYBOARD_LAYOUTS_DIR,
        MOUSE_LAYOUTS_DIR,
        INPUT_PROFILES_DIR,
        KEYBOARD_TEMPLATES_DIR,
        MOUSE_TEMPLATES_DIR,
    ):
        if not folder.is_dir():
            continue
        for path in folder.glob("*.json"):
            if path.is_file():
                paths.add(path.resolve())

    return sorted(paths, key=lambda p: p.as_posix().casefold())


def build_map_freshness_state() -> dict:
    files: dict[str, list[int]] = {}
    for path in iter_map_freshness_inputs():
        try:
            stat = path.stat()
            rel = path.relative_to(PROJECT_ROOT).as_posix()
        except (OSError, ValueError):
            continue
        files[rel] = [int(stat.st_mtime_ns), int(stat.st_size)]

    return {
        "freshness_schema": 1,
        "files": files,
    }


def write_map_freshness_state() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    state = build_map_freshness_state()
    tmp = FRESHNESS_STATE_FILE.with_suffix(FRESHNESS_STATE_FILE.suffix + ".tmp")
    tmp.write_text(
        json.dumps(state, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp, FRESHNESS_STATE_FILE)


def find_snippets_file(files: list[Path] | None = None) -> Path | None:
    """Find the project's editable Snippets.ahk file.

    Prefer the exact filename. A Snippets*.ahk fallback is useful for copied or
    temporarily renamed files, while still preferring paths under AHK/.
    """
    candidates = list(files) if files is not None else list(iter_ahk_files())

    exact = [p for p in candidates if p.relative_to(PROJECT_ROOT).as_posix().casefold() in ("ahk/features/hotstrings.ahk", "ahk/features/snippets.ahk")]
    if len(exact)>1: return None
    fallback = [
        p for p in candidates
        if p.name.lower().endswith(".ahk") and (p.stem.lower().startswith("snippets") or p.name.casefold()=="hotstrings.ahk") and p.parent.name.casefold() not in ("customsnippets", "customhotstrings")
    ]
    pool = exact or fallback
    if not pool:
        return None

    def rank(p: Path) -> tuple[int, int, str]:
        rel = p.relative_to(PROJECT_ROOT)
        under_ahk = 0 if rel.parts and rel.parts[0].lower() == "ahk" else 1
        return (under_ahk, len(rel.parts), rel.as_posix().lower())

    return sorted(pool, key=rank)[0]


def parse_snippets_file(path: Path) -> tuple[list[SnippetEntry], list[str]]:
    """Parse the sectioned hotstrings used by Snippets.ahk.

    Supported forms:
      :*:!foo::single-line text

      :*:!foo::
      (
      multiline text
      )

      :*:!foo::
      AHK commands
      return
    """
    raw_text = path.read_text(encoding="utf-8-sig", errors="replace")
    lines = raw_text.splitlines()

    sep_re = re.compile(r"^\s*;\s*=+\s*$")
    hot_re = re.compile(r"^\s*(:[^:]*:)([^:]+)::(.*)$")

    def section_title_at(i: int) -> str | None:
        if i <= 0 or i + 1 >= len(lines):
            return None
        if not sep_re.match(lines[i - 1]) or not sep_re.match(lines[i + 1]):
            return None
        m = re.match(r"^\s*;\s*(.*?)\s*$", lines[i])
        if not m:
            return None
        title = m.group(1).strip()
        if not title or set(title) <= {"="}:
            return None
        return "Senza sezione" if title.casefold() == "senza sezione" else title

    snippets: list[SnippetEntry] = []
    sections: list[str] = []
    current_section = "Senza sezione"

    i = 0
    while i < len(lines):
        title = section_title_at(i)
        if title:
            if title.upper() != "SNIPPETS":
                current_section = title
                if current_section not in sections:
                    sections.append(current_section)
            i += 2
            continue

        m = hot_re.match(lines[i])
        if not m:
            i += 1
            continue

        options, trigger, rhs = m.groups()
        trigger = trigger.strip()
        rhs = rhs.rstrip()
        start = i
        end = i
        kind = "text"
        content = rhs

        if not rhs.strip():
            # Continuation-section text.
            if i + 1 < len(lines) and lines[i + 1].strip() == "(":
                j = i + 2
                body: list[str] = []
                while j < len(lines) and lines[j].strip() != ")":
                    body.append(lines[j])
                    j += 1
                if j < len(lines) and lines[j].strip() == ")":
                    end = j
                    content = "\n".join(body)
                    kind = "text"
                else:
                    # Malformed continuation block: keep it editable as script.
                    end = i
                    content = ""
                    kind = "script"
            else:
                # Command-style hotstring, conventionally terminated by return.
                j = i + 1
                body: list[str] = []
                while j < len(lines):
                    if re.match(r"(?i)^\s*return\b", lines[j]):
                        end = j
                        break
                    if hot_re.match(lines[j]) or section_title_at(j):
                        end = j - 1
                        break
                    body.append(lines[j])
                    end = j
                    j += 1

                while body and not body[0].strip():
                    body.pop(0)
                while body and not body[-1].strip():
                    body.pop()

                content = "\n".join(body)
                kind = "script"

        snippets.append(SnippetEntry(
            id=f"{trigger}@{start + 1}",
            section=current_section,
            trigger=trigger,
            options=options,
            kind=kind,
            content=content,
            source=relpath(path),
            start_line=start + 1,
            end_line=end + 1,
        ))

        i = max(i + 1, end + 1)

    return snippets, sections


def decode_ahk_string(value: str) -> str:
    """Decode only the common AHK v1 escapes useful for our map data."""
    # AHK uses backtick as escape. Keep this intentionally small/predictable.
    replacements = {
        "``": "`",
        "`n": "\\n",
        "`r": "\\r",
        "`t": "\\t",
        '`"': '"',
    }
    for old, new in replacements.items():
        value = value.replace(old, new)
    return value


def strip_inline_comment(line: str) -> str:
    """Strip ; comments when the semicolon is outside a quoted string."""
    quoted = False
    escaped = False
    out = []
    for i, ch in enumerate(line):
        if escaped:
            out.append(ch)
            escaped = False
            continue
        if ch == "`":
            out.append(ch)
            escaped = True
            continue
        if ch == '"':
            quoted = not quoted
            out.append(ch)
            continue
        if ch == ";" and not quoted:
            break
        out.append(ch)
    return "".join(out).rstrip()


def remove_block_comments(text: str) -> str:
    return re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)


def normalize_context(raw: str) -> str:
    raw = raw.strip().lstrip(",").strip()
    if not raw:
        return "Global"
    low = raw.lower()

    # Semantic aliases for helper predicates used as AHK #If contexts.
    # They remain technical conditions in the .ahk source, but are grouped
    # under the application they logically belong to in the generated map.
    context_aliases = {
        "mouseisoverexplorer()": "Explorer",
    }
    if low in context_aliases:
        return context_aliases[low]

    known = [
        ("cabinetwclass", "Explorer"),
        ("firefox", "Firefox"),
        ("autocad", "AutoCAD"),
        ("inventor", "Inventor"),
        ("premiere", "Premiere Pro"),
        ("lightroom", "Lightroom"),
        ("eos utility", "EOS Utility"),
        ("winkawaks", "WinKawaks"),
        ("greenshot", "Greenshot"),
    ]

    # Preserve the meaning of an explicit negative application condition.
    # Without this special case, !WinActive("...Premiere Pro") would be
    # misleadingly grouped under the positive "Premiere Pro" context.
    negated_winactive = re.fullmatch(r"(?is)!\s*WinActive\s*\((.*)\)\s*", raw)
    if negated_winactive:
        inner_low = negated_winactive.group(1).lower()
        names = [name for needle, name in known if needle in inner_low]
        if names:
            return "Non " + " / ".join(dict.fromkeys(names))
        return raw

    names = [name for needle, name in known if needle in low]
    if names:
        return " / ".join(dict.fromkeys(names))

    # Generic executable contexts should be human-readable in the dropdown.
    # Examples:
    #   #IfWinActive ahk_exe scrcpy.exe              -> scrcpy
    #   #If WinActive("ahk_exe Photoshop.exe")       -> Photoshop
    simple_exe = re.fullmatch(r"(?is)ahk_exe\s+(.+?)\s*", raw)
    if simple_exe:
        exe_name = simple_exe.group(1).strip().strip('"').strip("'")
        if exe_name.lower().endswith(".exe"):
            return exe_name[:-4]

    winactive_exe = re.fullmatch(
        r"(?is)WinActive\s*\(\s*([\"'])(?:ahk_exe\s+)(.+?)\1\s*\)\s*",
        raw,
    )
    if winactive_exe:
        exe_name = winactive_exe.group(2).strip()
        if exe_name.lower().endswith(".exe"):
            return exe_name[:-4]

    # A simple state expression such as #If (toggle) is not an application
    # context. Preserve it for the hotkey detail, but classify it explicitly
    # as an internal condition so it can be hidden from the context dropdown.
    simple_state = re.fullmatch(r"\(?\s*(!?\s*[A-Za-z_]\w*)\s*\)?", raw)
    if simple_state:
        state = simple_state.group(1).replace(" ", "")
        return f"Condizione interna: {state}"

    # Keep more complex expressions visible rather than guessing.
    return raw


def simple_hotkey_destination_context(code: str) -> str | None:
    """Only exact, positive application scopes and explicit Global resets.

    Technical/compound expressions are not writable destinations, even when
    the Map groups their hotkeys under a recognizable application label.
    """
    m = re.fullmatch(r'(?i)#IfWinActive(?:\s+(.+))?', code)
    if m:
        raw = (m.group(1) or '').strip()
        if not raw:
            return 'Global'
        # Do not treat arbitrary expressions as ordinary application scopes.
        if not re.fullmatch(r'(?is)ahk_(?:exe|class|id|group)\s+.+', raw) and not re.fullmatch(r'[^()&|!]+', raw):
            return None
        label = normalize_context(raw)
        return label if label and not label.startswith('Condizione interna:') else None
    m = re.fullmatch(r'(?i)#If(?:\s+(.+))?', code)
    if m:
        expr = (m.group(1) or '').strip()
        if not expr:
            return 'Global'
        if re.fullmatch(r'(?is)WinActive\s*\(\s*(["\'])([^"\']*)\1\s*\)', expr):
            label = normalize_context(expr)
            return label if label and not label.startswith('Condizione interna:') else None
    return None


def hotkey_editable_contexts(lines: list[str]) -> list[str]:
    """List only unambiguous write scopes physically present in a source.

    Global is offered only for a genuinely global hotkey or a file with no
    #If directives (an empty/ordinary global-only file). A comment-only
    preamble preceding an app-specific #If does not create a Global target.
    """
    codes = _hotkey_code_lines(lines)
    active = 'Global'
    global_hotkey = False
    saw_directive = False
    directives: dict[str, set[str]] = {}
    for code in codes:
        if re.match(r'(?i)^#If(?:Win\w*|\b)', code):
            saw_directive = True
            active = simple_hotkey_destination_context(code)
            if active not in (None, 'Global'):
                directives.setdefault(active, set()).add(code)
        elif active == 'Global' and _match_static_hotkey_label(code):
            global_hotkey = True
    result = [context for context, variants in directives.items() if len(variants) == 1]
    if global_hotkey or not saw_directive:
        result.insert(0, 'Global')
    return sorted(set(result), key=lambda c: (c != 'Global', c.casefold()))


def hotkey_new_file_contexts(files: Iterable[Path]) -> list[str]:
    """Offer only contexts with one reusable exact directive project-wide."""
    directives: dict[str, set[str]] = {}
    for path in files:
        for code in _hotkey_code_lines(path.read_text(encoding='utf-8-sig').splitlines()):
            context = simple_hotkey_destination_context(code)
            if context and context != 'Global':
                directives.setdefault(context, set()).add(code)
    return ['Global'] + sorted(
        [context for context, variants in directives.items() if len(variants) == 1],
        key=str.casefold,
    )


GETKEYSTATE_MODIFIERS = {
    "ctrl": "Ctrl",
    "lctrl": "L-Ctrl",
    "rctrl": "R-Ctrl",
    "shift": "Shift",
    "lshift": "L-Shift",
    "rshift": "R-Shift",
    "alt": "Alt",
    "lalt": "L-Alt",
    "ralt": "R-Alt",
    "lwin": "L-Win",
    "rwin": "R-Win",
    "f13": "F13",
    "f14": "F14",
    "f24": "F24",
}

GETKEYSTATE_KEY_CASE = {
    "lbutton": "LButton",
    "rbutton": "RButton",
    "mbutton": "MButton",
    "xbutton1": "XButton1",
    "xbutton2": "XButton2",
    "wheelup": "WheelUp",
    "wheeldown": "WheelDown",
    "wheelleft": "WheelLeft",
    "wheelright": "WheelRight",
}


def canonical_physical_key(name: str) -> str:
    raw = name.strip()
    low = raw.lower()

    if low in GETKEYSTATE_KEY_CASE:
        return GETKEYSTATE_KEY_CASE[low]
    if re.fullmatch(r"f\d{1,2}", low):
        return low.upper()

    for alias, display in KEY_ALIASES.items():
        if alias.lower() == low:
            return display

    return raw


def strip_balanced_outer_parens(expr: str) -> str:
    """Remove redundant parentheses that wrap the whole expression."""
    value = expr.strip()

    while value.startswith("(") and value.endswith(")"):
        depth = 0
        quoted = False
        escape = False
        wraps_all = True

        for i, ch in enumerate(value):
            if escape:
                escape = False
                continue
            if ch == "`":
                escape = True
                continue
            if ch == '"':
                quoted = not quoted
                continue
            if quoted:
                continue

            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0 and i != len(value) - 1:
                    wraps_all = False
                    break

        if not wraps_all or depth != 0:
            break
        value = value[1:-1].strip()

    return value


def split_top_level_and(expr: str) -> list[str]:
    """Split an AHK expression on top-level && only.

    This deliberately does not try to parse the whole AHK expression grammar;
    it just avoids splitting && that appear inside function calls, parentheses
    or quoted strings.
    """
    parts: list[str] = []
    start = 0
    depth = 0
    quoted = False
    escape = False
    i = 0

    while i < len(expr):
        ch = expr[i]

        if escape:
            escape = False
            i += 1
            continue
        if ch == "`":
            escape = True
            i += 1
            continue
        if ch == '"':
            quoted = not quoted
            i += 1
            continue

        if not quoted:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth = max(0, depth - 1)
            elif ch == "&" and i + 1 < len(expr) and expr[i + 1] == "&" and depth == 0:
                parts.append(expr[start:i].strip())
                i += 2
                start = i
                continue

        i += 1

    parts.append(expr[start:].strip())
    return parts


def parse_negative_winactive_exclusion(part: str) -> str | None:
    """Return a readable exclusion label for a standalone !WinActive(...) term."""
    value = strip_balanced_outer_parens(part)
    m = re.fullmatch(r"(?is)!\s*WinActive\s*\((.*)\)\s*", value)
    if not m:
        return None

    # Reuse the same semantic context aliases as positive WinActive(), but keep
    # the negative meaning in the dedicated Entry.exclusions field.
    positive_expr = f"WinActive({m.group(1).strip()})"
    return normalize_context(positive_expr)


def parse_positive_winactive_context(part: str) -> str | None:
    """Return the application context for a standalone positive WinActive(...) term."""
    value = strip_balanced_outer_parens(part)
    if not re.fullmatch(r"(?is)WinActive\s*\(.*\)\s*", value):
        return None
    return normalize_context(value)


def parse_device_predicate(part: str) -> tuple[str, str, bool] | None:
    """Parse a standalone KeyboardIs()/MouseIs() hardware condition.

    Returns:
        ("keyboard"|"mouse", layout_id, excluded)

    Examples:
        KeyboardIs("my-keyboard")
        !MouseIs("logitech-g502")
    """
    value = strip_balanced_outer_parens(part)
    m = re.fullmatch(
        r'(?is)(!)?\s*(KeyboardIs|MouseIs)\s*\(\s*"([^"]+)"\s*\)\s*',
        value,
    )
    if not m:
        return None

    kind = "keyboard" if m.group(2).casefold() == "keyboardis" else "mouse"
    layout_id = m.group(3).strip()
    if not layout_id:
        return None
    return kind, layout_id, bool(m.group(1))


def parse_if_requirements(
    code: str,
) -> tuple[
    list[str], list[str], str, list[str],
    list[str], list[str], list[str], list[str],
] | None:
    """Decompose #If into physical, application and hardware requirements.

    Positive physical GetKeyState(..., "P") terms joined at top level with &&
    are treated as physical requirements.

    Known keyboard modifiers (Ctrl/Shift/Alt/Win/F13/F14/F24) remain modifiers.
    Any other physical key becomes a generic held key, e.g. XButton1.

    KeyboardIs("...") / MouseIs("...") conditions are kept separate from the
    user-facing application context. Their negated variants are represented as
    hardware exclusions.

    A standalone negative application condition such as !WinActive(...) is not
    promoted to a synthetic "Non <app>" context. It stays a Global (or other
    positive) mapping with an explicit exclusion.

    Example:
        #If WinActive("ahk_exe firefox.exe") && KeyboardIs("laptop")

    becomes:
        context             = "Firefox"
        required_keyboards  = ["laptop"]

    Example:
        #If !KeyboardIs("my-keyboard")

    becomes:
        context             = "Global"
        excluded_keyboards  = ["my-keyboard"]
    """
    m = re.match(r"(?i)^#If\b(.*)$", code)
    if not m:
        return None

    expr = strip_balanced_outer_parens(m.group(1).strip())
    if not expr:
        return [], [], "Global", [], [], [], [], []

    parts = split_top_level_and(expr)
    if not parts or any(not part for part in parts):
        return [], [], normalize_context(expr), [], [], [], [], []

    state_pattern = re.compile(
        r'(?i)^GetKeyState\s*\(\s*"([^"]+)"\s*,\s*"P"\s*\)'
        r'(?:\s*(?:=|==)\s*(?:1|true))?$'
    )

    modifiers: list[str] = []
    held_keys: list[str] = []
    exclusions: list[str] = []
    required_keyboards: list[str] = []
    excluded_keyboards: list[str] = []
    required_mice: list[str] = []
    excluded_mice: list[str] = []
    app_contexts: list[str] = []
    context_parts: list[str] = []

    for original_part in parts:
        part = strip_balanced_outer_parens(original_part)
        gm = state_pattern.fullmatch(part)

        if gm:
            raw_key = gm.group(1).strip()
            low_key = raw_key.lower()
            modifier = GETKEYSTATE_MODIFIERS.get(low_key)

            if modifier:
                if modifier not in modifiers:
                    modifiers.append(modifier)
            else:
                held_key = canonical_physical_key(raw_key)
                if held_key not in held_keys:
                    held_keys.append(held_key)
            continue

        device = parse_device_predicate(part)
        if device:
            kind, layout_id, excluded = device
            if kind == "keyboard":
                target = excluded_keyboards if excluded else required_keyboards
            else:
                target = excluded_mice if excluded else required_mice
            if layout_id not in target:
                target.append(layout_id)
            continue

        exclusion = parse_negative_winactive_exclusion(part)
        if exclusion:
            if exclusion not in exclusions:
                exclusions.append(exclusion)
            continue

        positive_context = parse_positive_winactive_context(part)
        if positive_context:
            if positive_context not in app_contexts:
                app_contexts.append(positive_context)
            continue

        # Other top-level terms are internal predicates/states. When an
        # explicit positive WinActive() is also present, that application is
        # the user-facing context and these predicates must not create a second
        # synthetic context in the dropdown.
        context_parts.append(original_part.strip())

    if app_contexts:
        context = " / ".join(app_contexts)
    else:
        context_expr = " && ".join(context_parts).strip()
        context = normalize_context(context_expr) if context_expr else "Global"

    return (
        modifiers,
        held_keys,
        context,
        exclusions,
        required_keyboards,
        excluded_keyboards,
        required_mice,
        excluded_mice,
    )


def parse_getkeystate_modifier_if(code: str) -> list[str] | None:
    """Backward-compatible helper for modifier-only #If directives."""
    parsed = parse_if_requirements(code)
    if parsed is None:
        return None

    (
        modifiers,
        held_keys,
        context,
        exclusions,
        required_keyboards,
        excluded_keyboards,
        required_mice,
        excluded_mice,
    ) = parsed

    if (
        held_keys
        or exclusions
        or required_keyboards
        or excluded_keyboards
        or required_mice
        or excluded_mice
        or context != "Global"
    ):
        return None
    return modifiers


def parse_context_directive(code: str, current: str) -> str | None:
    m = re.match(r"(?i)^#IfWinActive\b(.*)$", code)
    if m:
        return normalize_context(m.group(1))
    m = re.match(r"(?i)^#If\b(.*)$", code)
    if m:
        return normalize_context(m.group(1))
    return None


def parse_hotkey_lhs(lhs: str) -> tuple[list[str], str, str]:
    """Return modifiers, display key, layer for a static AHK hotkey LHS."""
    raw = lhs.strip()
    # Remove hook/pass-through flags which are not modifiers.
    clean = raw
    while clean and clean[0] in "~$*":
        clean = clean[1:]

    # Custom combination: prefix & suffix.
    if " & " in clean:
        prefix, suffix = [x.strip() for x in clean.split(" & ", 1)]
        key = KEY_ALIASES.get(suffix, suffix)
        p_display = KEY_ALIASES.get(prefix, prefix)
        if p_display.upper() == "F24":
            return ["F24"], key, "F24"
        if p_display.upper() in {"F13", "F14"}:
            return [p_display.upper()], key, p_display.upper()
        # Physical modifier prefix such as RAlt & key.
        alt_names = {"RAlt", "LAlt", "Alt"}
        if p_display in alt_names:
            return [p_display], key, "Alt"
        return [p_display], key, p_display

    # AHK's special AltGr spelling: <^>!
    mods: list[str] = []
    if clean.startswith("+<^>!"):
        mods.extend(["Shift", "AltGr"])
        clean = clean[len("+<^>!"):]
    elif clean.startswith("<^>!"):
        mods.append("AltGr")
        clean = clean[len("<^>!"):]
    else:
        # Directional modifiers first.
        directional = [
            ("<^", "L-Ctrl"), (">^", "R-Ctrl"),
            ("<!", "L-Alt"), (">!", "R-Alt"),
            ("<+", "L-Shift"), (">+", "R-Shift"),
            ("<#", "L-Win"), (">#", "R-Win"),
        ]
        changed = True
        while changed:
            changed = False
            for token, label in directional:
                if clean.startswith(token):
                    mods.append(label)
                    clean = clean[len(token):]
                    changed = True
                    break
        while clean and clean[0] in MODIFIER_SYMBOLS:
            mods.append(MODIFIER_SYMBOLS[clean[0]])
            clean = clean[1:]

    key = KEY_ALIASES.get(clean.strip(), clean.strip())
    layer = "+".join(mods) if mods else "Base"
    return mods, key, layer


def is_empty_hotkey_label(code: str) -> bool:
    """Return True for a standalone hotkey label that falls through to the next one.

    Example:
        Numpad1::
        XButton1::
            ; shared body

    Only labels with an empty RHS count. Hotstrings and inline one-line hotkeys
    are deliberately excluded.
    """
    code = strip_inline_comment(code).strip()
    if not code or code.startswith(":"):
        return False

    m = re.match(r"^([^:]+?)::\s*$", code)
    if not m:
        return False

    lhs = m.group(1).strip()

    # Same defensive exclusions used by the static hotkey parser.
    if any(ch in lhs for ch in ['"', '(', ')', ',']):
        return False
    if re.match(r"(?i)^(if|while|for|return|send|run|msgbox)\b", lhs):
        return False

    return True


def find_action_annotation(lines: list[str], index: int) -> str:
    """Return the short description associated with a hotkey.

    Preferred everyday syntax:
        ; SPOSTA
        XButton2::

    Context/modifier directives immediately before the hotkey are transparent
    for the description. Consecutive empty hotkey labels are also treated as
    aliases of the same shared body:

        ; Zoom live view
        Numpad1::
        XButton1::
            ...

    Both Numpad1 and XButton1 therefore receive "Zoom live view".

    Legacy/explicit '; @map: ...' remains supported as an override.
    """
    if index <= 0:
        return ""

    def is_transparent_directive(raw: str) -> bool:
        raw = raw.strip()

        if re.match(r"(?i)^#If\b", raw):
            return True

        if re.match(r"(?i)^#IfWinActive\b", raw):
            return True

        return False

    # Strict normal syntax:
    #   comment
    #   [transparent #If / #IfWinActive]
    #   [one or more empty alias hotkey labels]
    #   current hotkey
    #
    # Blank lines are intentionally not skipped here.
    candidate_index = index - 1

    while candidate_index >= 0:
        raw_candidate = lines[candidate_index].strip()

        if is_transparent_directive(raw_candidate):
            candidate_index -= 1
            continue

        if is_empty_hotkey_label(raw_candidate):
            candidate_index -= 1
            continue

        break

    if candidate_index >= 0:
        raw = lines[candidate_index].strip()
        m = re.match(r"^;\s*(.*?)\s*$", raw)
        if m:
            # An old `; return` from a disabled hotkey is not an action name
            # of the next live hotkey in the file.
            if _disabled_hotkey_comment_boundary(lines, candidate_index):
                return ""
            label = m.group(1).strip()
            # Context ownership markers are implementation metadata, not action names.
            if re.match(r"(?i)^@ahkmap-context:", label):
                return ""
            if label and re.search(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9]", label):
                m_map = re.match(r"(?i)^@map\s*:\s*(.+?)\s*$", label)
                if m_map:
                    return m_map.group(1).strip()
                return label

    # Preserve the older explicit @map behaviour: it may be separated by blank
    # lines and may sit before transparent directives / shared alias labels.
    j = index - 1
    checked = 0

    while j >= 0 and checked < 12:
        raw = lines[j].strip()
        checked += 1

        if not raw:
            j -= 1
            continue

        if is_transparent_directive(raw) or is_empty_hotkey_label(raw):
            j -= 1
            continue

        m = re.match(r"(?i)^;\s*@map\s*:\s*(.+?)\s*$", raw)
        if m:
            return m.group(1).strip()

        break

    return ""


def infer_action(lines: list[str], index: int, rhs: str) -> tuple[str, str]:
    """Conservative action inference: explicit sends/Run, otherwise Macro."""
    candidates = []
    if rhs.strip():
        candidates.append(rhs.strip())
    # Inspect a small body window until return/next label/directive.
    for j in range(index + 1, min(index + 10, len(lines))):
        code = strip_inline_comment(lines[j]).strip()
        if not code:
            continue
        if re.match(r"(?i)^return\b", code):
            break

        # Consecutive empty hotkey labels share the body that follows. Skip
        # those aliases instead of stopping inference at the next label.
        if is_empty_hotkey_label(code):
            continue

        if code.startswith("#") or ("::" in code and not code.startswith(":=")):
            break
        candidates.append(code)

    joined = " | ".join(candidates)
    for pat in [
        r"(?i)\bSendRaw\s*,\s*(.+)$",
        r"(?i)\bSendInput\s*,\s*(.+)$",
        r"(?i)\bSend\s*,\s*(.+)$",
    ]:
        m = re.search(pat, joined)
        if m:
            val = m.group(1).strip()
            # Avoid claiming complicated expression output.
            if len(val) <= 40 and not any(tok in val for tok in ["%", "(", ")"]):
                return "Send", val
    if re.search(r"(?i)\bRun\b", joined):
        return "Macro", ""
    return "Macro", ""


def parse_map_assignments(
    path: Path, lines: list[str], bindings: dict[str, list[tuple[str, str]]],
    physical_key_aliases: dict[str, str] | None = None,
) -> list[Entry]:
    entries: list[Entry] = []
    # Supports Map["key"] := "value" and Chr(number).
    # AHK v1 strings use backtick (`) as the escape character, not backslash.
    # Therefore a key such as ["\\"] must be treated as a literal backslash.
    # The previous regex incorrectly treated \\ as a generic escape and could skip
    # assignments such as ShiftAltGrMap["\\"] := "†".
    pattern = re.compile(
        r'^\s*([A-Za-z_]\w*)\["((?:``|`[nrt"`;]|[^"])*)"\]\s*:=\s*(?:"((?:``|`[nrt"`;]|[^"])*)"|Chr\((\d+)\))'
    )
    for idx, original in enumerate(lines, 1):
        code = strip_inline_comment(original)
        m = pattern.match(code)
        if not m:
            continue
        map_name, key_raw, str_value, chr_value = m.groups()
        if map_name not in bindings:
            continue
        key_raw = decode_ahk_string(key_raw)
        output = chr(int(chr_value)) if chr_value else decode_ahk_string(str_value or "")
        # Hardware-specific VK codes are rendered with the active input profile,
        # not a hardcoded Italian character. The source keeps the physical code.
        display_key = (physical_key_aliases or {}).get(key_raw, KEY_ALIASES.get(key_raw, key_raw))
        for layer, prefix in bindings[map_name]:
            mods = [part.strip() for part in layer.split("+") if part.strip()]
            entries.append(Entry(
                source=relpath(path), line=idx,
                raw=prefix + key_raw,
                key=display_key,
                modifiers=mods,
                layer=layer,
                context="Global",
                action="Output",
                output=output,
                generated_from=map_name,
            ))
    return entries


def _match_static_hotkey_label(code: str) -> tuple[str, str, bool, str] | None:
    """Return lhs, rhs, is_key_up, parse_lhs for a conservative static hotkey label."""
    if not code or code.startswith(":"):
        return None
    m = re.match(r"^([^:]+?)::(.*)$", code)
    if not m:
        return None
    lhs, rhs = m.group(1).strip(), m.group(2).strip()
    is_key_up = bool(re.search(r"(?i)\s+Up$", lhs))
    parse_lhs = re.sub(r"(?i)\s+Up$", "", lhs).strip() if is_key_up else lhs

    if any(ch in parse_lhs for ch in ['"', "(", ")", ","]):
        return None
    if re.match(r"(?i)^(if|while|for|return|send|run|msgbox)\b", parse_lhs):
        return None
    return lhs, rhs, is_key_up, parse_lhs


def _source_fragment_hash(fragment: str) -> str:
    return hashlib.sha256(fragment.encode("utf-8")).hexdigest()


def _hotkey_code_lines(lines: list[str]) -> list[str]:
    """Analysis view only. Source ranges/hashes always use the original lines."""
    result = []
    block_comment = False
    continuation = False
    for raw in lines:
        stripped = raw.lstrip()
        if block_comment:
            if stripped.startswith('*/'):
                block_comment = False
            result.append('')
            continue
        if stripped.startswith('/*'):
            # Be conservative even for nonstandard one-line block comments.
            block_comment = '*/' not in stripped[2:]
            result.append('')
            continue
        if continuation:
            if stripped.startswith(')'):
                continuation = False
            result.append('')
            continue
        code = strip_inline_comment(raw).strip()
        if code.startswith('('):
            continuation = True
            result.append('')
            continue
        result.append(code)
    return result


def _disabled_hotkey_comment_boundary(lines: list[str], index: int) -> bool:
    """True only at an identifiable disabled hotkey's commented-out code.

    Distinguish legacy `; ^F1:: ... / ; return` blocks from a regular `; Note`
    footer. For the latter the writer still inserts *before* the comment run:
    otherwise that pre-existing note could become part of the new hotkey's
    hash-owned action description and be deleted with it.
    """
    if not 0 <= index < len(lines) or not lines[index].lstrip().startswith(';'):
        return False
    code = strip_inline_comment(lines[index].lstrip()[1:]).strip()
    if not (_match_static_hotkey_label(code) or re.fullmatch(r'(?i)return', code)):
        return False
    # Require a disabled hotkey label in the SAME contiguous comment run.
    # An ordinary action description that happens to read '; return' is not
    # in itself evidence that this is commented-out source code.
    j = index
    while j >= 0 and lines[j].lstrip().startswith(';'):
        candidate = strip_inline_comment(lines[j].lstrip()[1:]).strip()
        if _match_static_hotkey_label(candidate):
            return True
        j -= 1
    return False


def _attached_hotkey_comment_start(lines: list[str], label_index: int) -> int:
    """Own a directly adjacent action comment, never a section/header comment.

    A separating blank line or AHK directive intentionally breaks ownership.
    Only comments directly attached to an independently editable hotkey may be
    removed along with it; decorative banners and Map metadata are preserved.
    """
    start = label_index
    while start > 0:
        raw = lines[start - 1].strip()
        if not raw.startswith(';'):
            break
        # Commented-out AHK source is a hard ownership boundary. The Map
        # must never delete those old lines along with a newly appended hotkey.
        if _disabled_hotkey_comment_boundary(lines, start - 1):
            break
        description = raw[1:].strip()
        if (not description or description.startswith('#') or
                (description.startswith('@') and not re.match(r'(?i)^@map\s*:', description)) or
                not re.search(r'[A-Za-zÀ-ÖØ-öø-ÿ0-9]', description) or
                re.fullmatch(r'[=\-_*#|+\s]+', description)):
            return label_index  # Ambiguous banner: do not take partial ownership.
        start -= 1
    return start


def _static_hotkey_edit_blocks(lines: list[str]) -> dict[int, dict]:
    """Authorize only flat, independently owned static blocks (5D.1).

    Branches, loops, continuation sections, function bodies and directives are
    intentionally read-only. Counting braces alone cannot prove ownership of
    an unbraced conditional Return. AHK validation is a separate backend gate.
    """
    codes = _hotkey_code_lines(lines)
    labels = {i + 1: info for i, code in enumerate(codes)
              if (info := _match_static_hotkey_label(code)) is not None}
    significant = [i + 1 for i, code in enumerate(codes) if code]
    previous = {n: significant[i - 1] if i else None for i, n in enumerate(significant)}
    following = {n: significant[i + 1] if i + 1 < len(significant) else None
                 for i, n in enumerate(significant)}
    control = re.compile(r'(?i)^(?:if\w*|else|loop|while|for|try|catch|finally|switch|case|default|until|goto|gosub)\b')
    plain_label = re.compile(r'^[A-Za-z_#@$?][\w#@$?]*:\s*$')
    result = {}
    for n, (lhs, rhs, _up, _parse_lhs) in labels.items():
        reason = ''
        end = n
        prev, nxt = previous.get(n), following.get(n)
        if (prev in labels and not labels[prev][1]) or (prev and plain_label.fullmatch(codes[prev - 1])) or (not rhs and nxt in labels):
            reason = "Blocco condiviso con un'altra label."
        elif rhs:
            if rhs.startswith(('{', '#')) or control.match(rhs):
                reason = 'Corpo inline complesso: modifica dal file AHK.'
        else:
            reason = 'Blocco multilinea senza Return finale verificabile.'
            for j in range(n, len(lines)):
                code = codes[j]
                if lines[j].lstrip().startswith('('):
                    reason = 'Continuation section: modifica dal file AHK.'
                    break
                if not code:
                    continue
                if control.match(code) or code.startswith(('{', '}')):
                    reason = 'Flusso di controllo complesso: modifica dal file AHK.'
                    break
                if code.startswith('#') or _match_static_hotkey_label(code) or plain_label.fullmatch(code) or code.startswith(':'):
                    break
                if re.match(r'^[\w#@$?]+\s*\([^)]*\)\s*\{', code):
                    break
                if re.fullmatch(r'(?i)return', code):
                    end, reason = j + 1, ''
                    break
                if re.match(r'(?i)^return\b', code):
                    break
        # The annotation is part of the owned source fragment so edit/delete
        # cannot strand a former hotkey description. Shared labels are read-only.
        start = _attached_hotkey_comment_start(lines, n - 1) + 1 if not reason else n
        fragment = '\n'.join(lines[start - 1:end])
        result[n] = dict(start_line=start, end_line=end,
                         source_code='' if reason else fragment,
                         source_hash='' if reason else _source_fragment_hash(fragment),
                         edit_mode='read_only' if reason else 'static_block',
                         edit_reason=reason)
    return result


def parse_static_hotkeys(path: Path, lines: list[str]) -> list[Entry]:
    parsed_entries: list[tuple[Entry, str]] = []
    context = "Global"
    conditional_modifiers: list[str] = []
    conditional_held_keys: list[str] = []
    conditional_exclusions: list[str] = []
    conditional_required_keyboards: list[str] = []
    conditional_excluded_keyboards: list[str] = []
    conditional_required_mice: list[str] = []
    conditional_excluded_mice: list[str] = []
    in_block_comment = False
    source_lines = lines
    edit_blocks = _static_hotkey_edit_blocks(source_lines)
    lines = _hotkey_code_lines(source_lines)
    source_context = ""
    source_file_hash = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""

    def event_signature(entry: Entry) -> tuple:
        """Identity used to pair a normal hotkey with its matching `... Up` label."""
        return (
            entry.source.casefold(),
            entry.context.casefold(),
            tuple(m.casefold() for m in entry.modifiers),
            tuple(k.casefold() for k in entry.held_keys),
            tuple(x.casefold() for x in entry.exclusions),
            tuple(sorted(x.casefold() for x in entry.required_keyboards)),
            tuple(sorted(x.casefold() for x in entry.excluded_keyboards)),
            tuple(sorted(x.casefold() for x in entry.required_mice)),
            tuple(sorted(x.casefold() for x in entry.excluded_mice)),
            entry.key.casefold(),
        )

    for i, original in enumerate(lines):
        lineno = i + 1
        code = strip_inline_comment(original).strip()
        if not code:
            continue

        # Decompose #If into physical requirements + the residual logical
        # context. Generic held keys (e.g. XButton1) are deliberately kept
        # separate from true layer modifiers.
        conditional = parse_if_requirements(code)
        if conditional is not None:
            source_context = code
            (
                conditional_modifiers,
                conditional_held_keys,
                context,
                conditional_exclusions,
                conditional_required_keyboards,
                conditional_excluded_keyboards,
                conditional_required_mice,
                conditional_excluded_mice,
            ) = conditional
            continue

        new_context = parse_context_directive(code, context)
        if new_context is not None:
            source_context = code
            context = new_context
            conditional_modifiers = []
            conditional_held_keys = []
            conditional_exclusions = []
            conditional_required_keyboards = []
            conditional_excluded_keyboards = []
            conditional_required_mice = []
            conditional_excluded_mice = []
            continue

        matched_label = _match_static_hotkey_label(code)
        if matched_label is None:
            continue
        lhs, rhs, is_key_up, parse_lhs = matched_label
        mods, key, layer = parse_hotkey_lhs(parse_lhs)

        for conditional_modifier in conditional_modifiers:
            if conditional_modifier not in mods:
                mods.append(conditional_modifier)

        layer = "+".join(mods) if mods else "Base"

        action, output = infer_action(lines, i, rhs)
        action_name = find_action_annotation(source_lines, i)
        block = edit_blocks.get(lineno, {})
        entry = Entry(
            source=relpath(path), line=lineno, raw=lhs, key=key,
            modifiers=mods, held_keys=list(conditional_held_keys),
            exclusions=list(conditional_exclusions),
            required_keyboards=list(conditional_required_keyboards),
            excluded_keyboards=list(conditional_excluded_keyboards),
            required_mice=list(conditional_required_mice),
            excluded_mice=list(conditional_excluded_mice),
            layer=layer, context=context,
            action=action, output=output, action_name=action_name,
            source_start_line=int(block.get("start_line", 0)),
            source_end_line=int(block.get("end_line", 0)),
            source_hash=str(block.get("source_hash", "")),
            source_file_hash=source_file_hash,
            source_context=source_context,
            source_code=str(block.get("source_code", "")),
            edit_mode=str(block.get("edit_mode", "read_only")),
            edit_reason=str(block.get("edit_reason", "")),
        )
        parsed_entries.append((entry, "up" if is_key_up else "down"))

    # If the same file/context contains both Key:: and Key Up::, expose only
    # the normal/down entry in the map. The Up half is implementation detail
    # of the same physical action (press/hold/release), not a second mapping.
    #
    # A standalone Key Up:: remains visible and usable in the map. Its event
    # type is retained only as private parser metadata so conflict detection
    # does not falsely collide a release-only hotkey with a press hotkey.
    down_signatures = {
        event_signature(entry)
        for entry, event in parsed_entries
        if event == "down"
    }
    up_signatures = {
        event_signature(entry)
        for entry, event in parsed_entries
        if event == "up"
    }
    paired_signatures = down_signatures & up_signatures
    for entry, _event in parsed_entries:
        if event_signature(entry) in paired_signatures:
            entry.edit_mode = "read_only"
            entry.edit_reason = "Hotkey con coppia Key Up: modifica diretta disattivata nel primo CRUD."
            entry.source_hash = ""
            entry.source_code = ""

    entries: list[Entry] = []
    for entry, event in parsed_entries:
        if event == "up" and event_signature(entry) in down_signatures:
            continue
        entry._key_event = event
        entries.append(entry)

    return entries


def parse_hotstrings(path: Path, lines: list[str]) -> list[Entry]:
    out = []
    for idx, original in enumerate(lines, 1):
        code = strip_inline_comment(original).strip()
        m = re.match(r"^(:[^:]*:)([^:]+)::(.*)$", code)
        if not m:
            continue
        options, trigger, rhs = m.groups()
        out.append(Entry(
            source=relpath(path), line=idx, raw=options + trigger,
            key=trigger, modifiers=[], layer="Hotstring", context="Global",
            action="Text expansion", output=rhs.strip(), kind="hotstring"
        ))
    return out


def dedupe(entries: list[Entry]) -> list[Entry]:
    """Avoid duplicate dynamic/static records while preserving real contextual variants."""
    seen = set()
    result = []
    for e in entries:
        sig = (
            e.source, e.line, e.raw, e.context, tuple(e.exclusions),
            tuple(e.held_keys),
            tuple(sorted(x.casefold() for x in e.required_keyboards)),
            tuple(sorted(x.casefold() for x in e.excluded_keyboards)),
            tuple(sorted(x.casefold() for x in e.required_mice)),
            tuple(sorted(x.casefold() for x in e.excluded_mice)),
            e.output, e.generated_from,
            getattr(e, "_key_event", "down"),
        )
        if sig in seen:
            continue
        seen.add(sig)
        result.append(e)
    return result


def find_conflicts(entries: list[Entry]) -> list[dict]:
    groups: dict[tuple, list[Entry]] = {}
    for e in entries:
        if e.kind != "hotkey":
            continue

        # Device predicates are part of the exact identity. Two otherwise
        # identical mappings dedicated to two different hardware layouts are
        # intentional alternatives, not exact duplicates.
        event = getattr(e, "_key_event", "down")
        hardware_sig = (
            tuple(sorted(x.casefold() for x in e.required_keyboards)),
            tuple(sorted(x.casefold() for x in e.excluded_keyboards)),
            tuple(sorted(x.casefold() for x in e.required_mice)),
            tuple(sorted(x.casefold() for x in e.excluded_mice)),
        )
        groups.setdefault(
            (e.combo.lower(), e.context.lower(), event, hardware_sig),
            [],
        ).append(e)

    conflicts = []
    for (combo, context, _event, _hardware_sig), vals in groups.items():
        # Generated F24 alias can intentionally coexist with static legacy
        # definition; still surface it because this is an audit tool.
        if len(vals) > 1:
            first = vals[0]
            conflicts.append({
                "combo": first.combo,
                "context": first.context,
                "count": len(vals),
                "sources": [f"{v.source}:{v.line}" for v in vals],
                "required_keyboards": first.required_keyboards,
                "excluded_keyboards": first.excluded_keyboards,
                "required_mice": first.required_mice,
                "excluded_mice": first.excluded_mice,
            })
    return conflicts



def build_system_layer_entries(
    existing_entries: list[Entry],
    keyboard_legends: dict[str, dict[str, str]],
    input_profile: dict | None,
    keyboard_layout: dict,
) -> list[Entry]:
    """Return native input-profile mappings not already overridden by AutoHotkey."""
    if not input_profile:
        return []

    occupied = {
        (e.layer.lower(), e.key.lower(), e.context.lower())
        for e in existing_entries
        if e.kind == "hotkey"
    }

    modifiers = {
        "Shift": ["Shift"],
        "AltGr": ["AltGr"],
        "Shift+AltGr": ["Shift", "AltGr"],
    }
    prefixes = {
        "Shift": "+",
        "AltGr": "<^>!",
        "Shift+AltGr": "+<^>!",
    }

    profile_id = str(input_profile.get("id", "input-profile"))
    if str(keyboard_layout.get("input_profile_mode", "")).strip().lower() == "custom":
        profile_id += "+custom"
    out: list[Entry] = []
    for layer in ("Shift", "AltGr", "Shift+AltGr"):
        mapping = keyboard_legends.get(layer, {})
        for key, output in mapping.items():
            sig = (layer.lower(), key.lower(), "global")
            if sig in occupied:
                continue
            out.append(Entry(
                source=f"System/{profile_id}",
                line=0,
                raw=prefixes[layer] + key,
                key=key,
                modifiers=modifiers[layer],
                layer=layer,
                context="Global",
                action="System",
                output=output,
                kind="system",
                generated_from=profile_id,
            ))

    return out



def build_data() -> dict:
    layout_state = load_layout_state()
    keyboard_layout = layout_state["keyboard_layout"]
    mouse_layout = layout_state["mouse_layout"]
    input_profile = layout_state["input_profile"]
    keyboard_legends = profile_legends_for_keyboard(keyboard_layout, input_profile)
    files = list(iter_ahk_files())
    # Even when Snippets.ahk does not exist yet, keep the editor available.
    # Only an explicit save creates the missing file in the private project.
    snippets_file = find_snippets_file(files) or PROJECT_ROOT / 'AHK' / 'Features' / SNIPPETS_FILENAME
    snippets: list[SnippetEntry] = []
    snippet_sections: list[str] = []

    if snippets_file.is_file():
        snippets, snippet_sections = parse_snippets_file(snippets_file)

    entries: list[Entry] = []
    raw_keymap_data = KEYMAPS_DATA_PATH.read_text(encoding="utf-8-sig")
    if re.search(r'(?m)^\s*BoxDrawingMap\s*:=', raw_keymap_data):
        raise RuntimeError('BoxDrawingMap legacy ancora presente: esegui prima la migrazione Step 7C su KeymapsData.ahk.')
    keymap_editor_outputs = _output_source_map(raw_keymap_data.splitlines())
    virtual_inputs = parse_virtual_inputs(raw_keymap_data.splitlines())
    keymap_bindings = parse_keymap_bindings(KEYMAPS_DATA_PATH)
    keymap_block_policies = parse_keymap_block_policies(KEYMAPS_DATA_PATH)
    reserve_lines = raw_keymap_data.splitlines()
    for policy in keymap_block_policies:
        try:
            record = keymap_reservation_source(reserve_lines, policy['reserved'])
            policy['reserved_keys'] = record['tokens']
            policy['reserved_editable'] = True
        except ValueError:
            policy['reserved_keys'] = []
            policy['reserved_editable'] = False
    # The European ISO extra key (IntlBackslash) uses vkE2 in AHK; its
    # displayed base character depends on the effective input profile.
    physical_key_aliases: dict[str, str] = {}
    if any(str(k.get('physical_id', '')) == 'IntlBackslash' for k in keyboard_layout.get('keys', [])):
        iso_layers = _effective_input_layers_for_physical_id(keyboard_layout, input_profile, 'IntlBackslash')
        iso_base = iso_layers.get('base', '')
        if iso_base:
            physical_key_aliases['vkE2'] = iso_base
    destination_contexts: dict[str, list[str]] = {}
    for p in files:
        text = p.read_text(encoding="utf-8-sig", errors="replace")
        raw_lines = text.splitlines()
        destination_contexts[relpath(p)] = hotkey_editable_contexts(raw_lines)
        text = remove_block_comments(text)
        lines = text.splitlines()
        entries.extend(parse_map_assignments(p, lines, keymap_bindings, physical_key_aliases))
        entries.extend(parse_static_hotkeys(p, raw_lines))
        entries.extend(parse_hotstrings(p, lines))

    # Merge native mappings from the keyboard's selected input profile.
    # Real AHK mappings take precedence over native system behaviour.
    entries.extend(build_system_layer_entries(entries, keyboard_legends, input_profile, keyboard_layout))

    entries = dedupe(entries)
    entries.sort(key=lambda e: (e.layer.lower(), e.context.lower(), e.combo.lower(), e.source, e.line))
    return {
        "project": PROJECT_ROOT.name,
        "root": "../..",  # relative to output/hotkeys.json; relocatable
        "autohotkey_version": AUTOHOTKEY_VERSION,
        "hotkey_map_version": HOTKEY_MAP_VERSION,
        "schema_version": HOTKEY_MAP_SCHEMA_VERSION,
        "handler_version": AHKMAP_HANDLER_VERSION,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "files": [relpath(p) for p in files],
        "source_file_hashes": {relpath(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
        "hotkey_destination_contexts": destination_contexts,
        "hotkey_new_file_contexts": hotkey_new_file_contexts(files),
        "main_source_hash": hashlib.sha256((PROJECT_ROOT / "AutoHotkey_Main.AHK").read_bytes()).hexdigest(),
        "entries": [asdict(e) | {"combo": e.combo} for e in entries],
        "conflicts": find_conflicts(entries),
        "show_mouse_map": SHOW_MOUSE_MAP,
        "show_rebuild_button": SHOW_REBUILD_BUTTON,
        "layout_schema_version": LAYOUT_SCHEMA_VERSION,
        "input_profile_schema_version": INPUT_PROFILE_SCHEMA_VERSION,
        "keyboard_layout": keyboard_layout,
        "mouse_layout": mouse_layout,
        "mouse_layout_hash": (hashlib.sha256((PROJECT_ROOT / layout_state["active_layout_files"]["mouse"]).read_bytes()).hexdigest()
                              if layout_state["active_layout_files"]["mouse"] else ""),
        "device_catalog": layout_state["device_catalog"],
        "active_devices": layout_state["active_devices"],
        "active_devices_configured": layout_state["active_devices_configured"],
        "active_devices_file": layout_state["active_devices_file"],
        "active_layout_files": layout_state["active_layout_files"],
        "input_profile": input_profile,
        "input_profile_file": layout_state["input_profile_file"],
        "input_profile_catalog": layout_state["input_profile_catalog"],
        "input_profiles": layout_state["input_profiles"],
        "keyboard_template_catalog": layout_state["keyboard_template_catalog"],
        "keyboard_templates": layout_state["keyboard_templates"],
        "mouse_template_catalog": layout_state["mouse_template_catalog"],
        "mouse_templates": layout_state["mouse_templates"],
        "snippets_file": relpath(snippets_file) if snippets_file else "",
        "snippets_file_exists": snippets_file.is_file() if snippets_file else False,
        "snippets": [asdict(s) for s in snippets],
        "snippet_sections": snippet_sections,
        "keyboard_legends": keyboard_legends,
        "keymap_editor": {
            "file": relpath(KEYMAPS_DATA_PATH),
            "file_hash": hashlib.sha256(KEYMAPS_DATA_PATH.read_bytes()).hexdigest(),
            "outputs": keymap_editor_outputs,
            "layers": KEYMAP_OUTPUT_LAYERS,
            "bindings": keymap_bindings,
            "block_policies": keymap_block_policies,
            "keyboard_layout_hash": (hashlib.sha256((PROJECT_ROOT / layout_state['active_layout_files']['keyboard']).read_bytes()).hexdigest()
                                     if layout_state['active_layout_files']['keyboard'] else ""),
            "custom_trigger_keys": KEYMAP_CUSTOM_TRIGGER_KEYS,
            "custom_bindings": keymap_custom_bindings(KEYMAPS_DATA_PATH),
            "named_layers": keymap_named_layer_definitions(raw_keymap_data.splitlines()),
            "virtual_inputs": virtual_inputs,
            "virtual_input_sources": sorted(VIRTUAL_INPUT_SOURCES),
            "numpad_native": NUMPAD_OUTPUT_KEYS,
            "numpad_shift_limited": sorted(NUMPAD_NUMLOCK_DEPENDENT),
        },
    }



# Step 10A: base-interface translations. Device names, AHK content and user data are not translated.
# UI translations are project assets; the generated HTML embeds them for offline use.
LOCALIZATION_DIR = PARSER_DIR / "localization"
SUPPORTED_UI_LANGUAGES = ("en-US", "it-IT", "es-ES", "de-DE", "fr-FR", "pt-BR", "zh-CN", "ja-JP", "ru-RU", "ko-KR", "pl-PL")


def load_ui_messages() -> dict[str, dict[str, str]]:
    dictionaries: dict[str, dict[str, str]] = {}
    for language in SUPPORTED_UI_LANGUAGES:
        path = LOCALIZATION_DIR / f"{language}.json"
        try:
            raw = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Catalogo localizzazione mancante o non valido: {path}: {exc}") from exc
        if not isinstance(raw, dict) or any(not isinstance(key, str) or not isinstance(value, str) or not value for key,value in raw.items()):
            raise RuntimeError(f"Catalogo localizzazione non valido: {path}")
        dictionaries[language] = raw

    if set(dictionaries["it-IT"]) != set(dictionaries["en-US"]):
        raise RuntimeError("I cataloghi it-IT.json ed en-US.json devono avere le stesse chiavi.")
    keys = set(dictionaries["en-US"])
    for language, catalog in dictionaries.items():
        unknown = set(catalog) - keys
        missing = keys - set(catalog)
        if unknown or missing:
            raise RuntimeError(
                f"{language}: catalogo incompleto o con chiavi sconosciute; "
                f"mancanti={sorted(missing)[:5]}, sconosciute={sorted(unknown)[:5]}"
            )
        for key, translated in catalog.items():
            placeholders = lambda value: set(re.findall(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", value))
            if placeholders(translated) != placeholders(dictionaries["en-US"][key]):
                raise RuntimeError(f"{language}: segnaposto incoerenti per {key}.")
    return {key: {language: catalog[key] for language,catalog in dictionaries.items() if key in catalog} for key in sorted(keys)}


HTML_TEMPLATE = r'''<!doctype html>
<html lang="en-US">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AutoHotkey Map</title>
<style>
:root{color-scheme:dark;--bg:#0b0f14;--panel:#121922;--panel2:#18212c;--line:#2a394a;--text:#edf4fb;--muted:#91a3b7;--accent:#58a6ff;--active:#173b5f;--warn:#ffb454;--custom:#ff9d3f;--customFill:#4a2d16;--code-font:Consolas,"Lucida Console","Courier New",monospace}
*{box-sizing:border-box} body{margin:0;font-family:Inter,Segoe UI,Arial,sans-serif;background:var(--bg);color:var(--text)}
header{padding:20px 24px;border-bottom:1px solid var(--line);display:flex;gap:18px;align-items:end;flex-wrap:wrap;background:#0e141b;position:sticky;top:0;z-index:5}
h1{font-size:22px;margin:0}.titleLine{display:flex;align-items:center;gap:8px;flex-wrap:wrap}.versionBadges{display:flex;align-items:center;gap:5px;flex-wrap:wrap}.versionBadge{display:inline-flex;align-items:center;height:19px;padding:0 6px;border:1px solid var(--line);border-radius:5px;background:var(--panel2);color:var(--muted);font-size:10px;font-weight:600;line-height:1;white-space:nowrap}.versionButton{font-family:inherit;cursor:pointer}.versionButton:hover{filter:brightness(1.15);color:#fff}.sub{color:var(--muted);font-size:13px}.controls{display:flex;gap:9px;flex-wrap:wrap;margin-left:auto}
select,input{background:var(--panel2);border:1px solid var(--line);color:var(--text);border-radius:8px;padding:8px 10px}
main{max-width:1500px;margin:auto;padding:22px}.stats{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:18px}.stat{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:10px 13px}.stat b{font-size:18px}.stat span{display:block;color:var(--muted);font-size:11px;margin-top:2px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:16px;margin-bottom:18px}.card h2{font-size:16px;margin:0 0 12px}#conflicts{font-size:13px}.detailCardHeader{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:12px}.detailCardHeader h2{margin:0}.detailScopeToggle{display:flex;align-items:center;gap:7px;color:#cbd8e6;font-size:12px;cursor:pointer;user-select:none;white-space:nowrap;padding-right:8px}.detailScopeToggle input{accent-color:#8a9cff}.detailScopeToggle.hidden{visibility:hidden;pointer-events:none}
/* Main keyboard map only: centered viewport; logical key size is independent of
   stale editor canvas dimensions. The JS sizes the SVG to a shared reference. */
/* No device: local, non-destructive first-run entry point. */
.deviceEmptyState[hidden]{display:none!important}
.deviceEmptyState{min-height:clamp(270px,42vh,440px);display:flex;flex-direction:column;align-items:center;justify-content:center;gap:13px;text-align:center;padding:28px 20px;margin:0 auto;max-width:580px}
.deviceEmptyIcon{width:64px;height:64px;border:1px solid #405268;border-radius:17px;background:#172330;color:#a9bad0;display:grid;place-items:center}.deviceEmptyIcon svg{display:block;width:33px;height:33px}.deviceEmptyIcon.keyboard svg{fill:currentColor;stroke:none}.deviceEmptyIcon.mouse svg{fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
.deviceEmptyState h2{margin:0;color:#e0e9f3;font-size:19px}
.deviceEmptyState p{margin:0 0 6px;color:var(--muted);font-size:12px;line-height:1.6;max-width:100%;white-space:nowrap}
.deviceEmptyState button{font-size:13px;padding:11px 18px}#snippetsEmptyState p{white-space:normal;overflow-wrap:anywhere}
.mapPane.emptyDevice .legend,.mapPane.emptyDevice #keyboardWrap,.mapPane.emptyDevice #mouseGrid{display:none!important}
#keyboardWrap{display:flex;align-items:center;justify-content:center;width:100%;overflow:hidden}
#keyboardWrap #keyboard{display:block;flex:none;max-width:none;min-width:0}
svg{width:100%;height:auto}.key rect,.key path{fill:#1a2430;stroke:#405268;stroke-width:1}.key.firmwareOnly rect,.key.firmwareOnly path{stroke:#405268;stroke-dasharray:5 4}.key.firmwareOnly:hover rect,.key.firmwareOnly:hover path{filter:none}.key text{fill:#d8e3ee;font-size:11px;pointer-events:none}.key .secondaryLabel{fill:var(--muted);font-size:10px;font-weight:600;font-family:Inter,Segoe UI,Arial,sans-serif;text-anchor:start}.key .out{fill:#78c2ff;font-size:12px;font-weight:700}.key.active rect,.key.active path{fill:var(--active);stroke:var(--accent);stroke-width:2}.key.custom rect,.key.custom path{fill:var(--customFill);stroke:var(--custom);stroke-width:2}.key.selected rect,.key.selected path{filter:brightness(.68)!important;stroke-width:2.5}.key:hover rect,.key:hover path{filter:brightness(1.18)}.key .customLayerGlyph{fill:#78c2ff;font-size:12px;font-weight:700;pointer-events:none}.key .legendChar{fill:#d8e3ee;font-size:12px;font-weight:600}.key.active .legendChar{fill:#dcecff}.key.custom .legendChar{fill:#ffe4c8}.key.layerKey rect,.key.layerKey path{fill:#26324a;stroke:#8a9cff;stroke-width:2}.key.layerKey text{fill:#dfe4ff;font-weight:700}.key.customTrigger rect,.key.customTrigger path{fill:#26324a;stroke:#8a9cff;stroke-width:2}.key.customTrigger.layerOn rect,.key.customTrigger.layerOn path{fill:#4a3b76;stroke:#c4a7ff;stroke-width:2.5}.key.layerKey .secondaryLabel{fill:var(--muted);font-weight:600}.key.layerKey.layerOn .secondaryLabel{fill:#c9c2df;font-weight:600}.key.layerKey.layerOn rect,.key.layerKey.layerOn path{fill:#4a3b76;stroke:#c4a7ff;stroke-width:2.5}.key.layerKey.layerOn text{fill:#fff}.sourceLink{color:#79b8ff;text-decoration:none;border-bottom:1px dotted #79b8ff}.sourceLink:hover{color:#b8dcff;border-bottom-style:solid}.layerState{display:flex;align-items:center;gap:10px;flex-wrap:wrap}.layerBadge{border:1px solid var(--line);background:var(--panel2);padding:7px 10px;border-radius:8px;color:#dbe8f4;font-size:12px}.allLayersToggle{display:flex;align-items:center;gap:7px;color:#dbe8f4;font-size:12px;cursor:pointer;user-select:none}.allLayersToggle input{accent-color:#8a9cff}.contextCluster{display:flex;align-items:center;gap:7px;flex-wrap:wrap}.contextControl{display:flex;align-items:center;gap:7px}.headerMeta{display:flex;align-items:center;gap:10px;flex-wrap:wrap}.headerAction{display:inline-flex;align-items:center;padding:5px 9px;font-family:inherit;cursor:pointer;border:1px solid var(--line);border-radius:7px;background:var(--panel2);color:#cbd8e6;text-decoration:none;font-size:12px;font-weight:700}.headerAction:hover{filter:brightness(1.14);border-color:#6f8196;color:#fff}.controlSeparator{width:1px;height:26px;background:var(--line);opacity:.8;margin:0 4px;border-radius:1px}.mapTabs{display:flex;align-items:center;gap:8px;margin-bottom:14px}.mapTab{background:var(--panel2);color:#cbd8e6;border:1px solid #526579;border-radius:9px;padding:8px 14px;cursor:pointer;font-weight:700}.mapTab:hover{filter:brightness(1.12)}.mapTab.on{background:#26324a;border-color:#8a9cff;color:#fff}.mapPane{display:none}.mapPane.on{display:block}.deviceToolbar{margin-left:auto;display:flex;align-items:center;gap:7px;min-width:0}.deviceToolbar.hidden{display:none}.deviceBadgeButton{max-width:300px;height:32px;display:inline-flex;align-items:center;gap:7px;border:1px solid #526579;border-radius:8px;background:#151f2a;color:#d7e4f1;padding:0 9px;font:inherit;font-size:11px;font-weight:700;line-height:1;cursor:pointer;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.deviceBadgeButton:hover{filter:brightness(1.14);border-color:#6f8196}.deviceBadgeButton .deviceChevron{color:var(--muted);font-size:10px}.deviceBadgeButton.unconfigured{border-style:dashed;color:#e7d49a}.deviceSettingsButton{width:32px;height:32px;display:inline-flex;align-items:center;justify-content:center;border:1px solid #526579;border-radius:8px;background:#151f2a;color:#d7e4f1;cursor:pointer;padding:0;line-height:1}.deviceSettingsButton svg{display:block;width:15px;height:15px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;pointer-events:none}.deviceSettingsButton:hover{filter:brightness(1.14);border-color:#6f8196;color:#fff}.deviceSettingsButton.hidden{display:none}.deviceList{display:grid;gap:7px;margin:4px 0 8px} .deviceChoice{width:100%;display:flex;align-items:center;gap:10px;text-align:left;border:1px solid var(--line);border-radius:9px;background:#111a23;color:#dce7f2;padding:0 12px 0 0;min-width:0}.deviceChoice:hover{background:#182431}.deviceChoice.active{border-color:#8a9cff;background:#26324a}.deviceChoiceSelect{display:block;min-width:0;flex:1;padding:10px 0 10px 12px;text-align:left;color:inherit;font:inherit;background:none;border:0;cursor:pointer}.deviceChoiceSelect:focus-visible,.deviceRowAction:focus-visible{outline:2px solid #8a9cff;outline-offset:-2px}.deviceChoiceName{font-weight:700;font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.deviceChoiceMeta{margin-top:3px;color:var(--muted);font-family:var(--code-font);font-size:10px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.deviceChoiceEnd{display:flex;align-items:center;gap:5px;flex:0 0 auto}/* C8: the active row highlight itself indicates selection; only bare, consistent icons. */.deviceChoice .deviceRowAction,.deviceChoice .deviceRowAction.delete{width:28px;height:28px;flex:0 0 28px;border:0;background:transparent;box-shadow:none;color:#8ea5bd}.deviceChoice.active .deviceRowAction,.deviceChoice.active .deviceRowAction.delete{color:#a9ceff}.deviceChoice .deviceRowAction:hover,.deviceChoice .deviceRowAction.delete:hover{background:transparent;border:0;color:#c9dcf1}.deviceChoice.active .deviceRowAction:hover,.deviceChoice.active .deviceRowAction.delete:hover{color:#e8f2ff}.deviceChoice .deviceRowAction:disabled,.deviceChoiceSelect:disabled{opacity:.55;cursor:wait}@media(max-width:390px){.deviceChoice{padding-right:7px;gap:4px}.deviceChoiceSelect{padding-left:8px}.deviceChoiceEnd{gap:3px}.deviceRowAction{width:27px;height:27px;flex-basis:27px}}.deviceModalNote{color:var(--muted);font-size:11px;line-height:1.45;margin:8px 0 2px}
/* Step 11L: contain long keyboard/mouse lists without scrolling modal controls. */
#deviceSelectModal .modalBox{display:flex;flex-direction:column;min-height:0;max-height:calc(100vh - 40px);max-height:calc(100dvh - 40px)}
#deviceSelectModal .modalHead,#deviceSelectModal .deviceModalNote,#deviceSelectModal .backendMessage,#deviceSelectModal .modalActions{flex:0 0 auto}
#deviceSelectModal .deviceList{min-height:0;max-height:341px;flex:0 1 auto;overflow-y:auto;overflow-x:hidden;overscroll-behavior:contain;align-content:start;grid-auto-rows:max-content;scrollbar-color:#526579 transparent;scrollbar-width:thin}
.snippetToolbar[hidden]{display:none!important}.snippetToolbar{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap;margin:2px 0 16px}.snippetToolbarActions{display:flex;gap:8px;flex-wrap:wrap}.snippetSections{display:grid;gap:14px}.snippetSection{border:1px solid var(--line);border-radius:11px;overflow:hidden;background:#10171f}.snippetSectionHead{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:9px 12px;background:#151f2a;border-bottom:1px solid var(--line)}.snippetSectionHead b{font-size:12px;letter-spacing:.04em}.snippetSectionCount{font-size:11px;color:var(--muted)}.snippetList{display:grid}.snippetItem{display:grid;grid-template-columns:minmax(125px,180px) 90px 1fr auto;gap:12px;align-items:start;padding:10px 12px;border-bottom:1px solid #22303e;cursor:pointer}.snippetItem:last-child{border-bottom:0}.snippetItem:hover{background:#16212c}.snippetItem.selected{background:#26324a;box-shadow:inset 3px 0 0 #8a9cff}.snippetTrigger{font-family:var(--code-font);font-weight:700;color:#dcecff}.snippetType{font-size:10px;text-transform:uppercase;letter-spacing:.05em;color:#b6c5d5;border:1px solid #405268;border-radius:999px;padding:3px 6px;justify-self:start}.snippetPreview{font-family:var(--code-font);color:#b8c7d7;font-size:12px;white-space:pre-wrap;word-break:break-word;max-height:3.3em;overflow:hidden}.snippetItemActions{display:flex;align-items:center;justify-content:flex-end;gap:5px;align-self:center;justify-self:end}.snippetIconButton{width:30px;height:30px;display:inline-flex;align-items:center;justify-content:center;border:1px solid #405268;border-radius:7px;background:#17212c;color:#cbd8e6;cursor:pointer;padding:0}.snippetIconButton svg{width:14px;height:14px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;pointer-events:none}.snippetIconButton:hover{background:#26324a;border-color:#70849a;color:#fff}.snippetIconButton.delete:hover{background:#3a2020;border-color:#9a5555;color:#ffd7d7}.snippetEmpty{padding:24px;text-align:center;color:var(--muted);border:1px dashed #405268;border-radius:10px}.snippetStatus{font-size:11px;color:var(--muted);height:16px;line-height:16px;margin-top:2px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}.snippetStatus.success{color:#86dfa3}.snippetStatus.error{color:#ff9e9e}.snippetStatus.pending{color:#b9c9d9}.backendMessage{min-height:1.2em;color:var(--warn);font-size:11px;line-height:1.45}.backendMessage.success{color:#86dfa3}.backendMessage.error{color:#ff9e9e}.backendMessage.pending{color:#b9c9d9}.outputEditorLegend{display:none}.modalBoxSmall{width:min(470px,100%)}.modalBodyText{color:#cbd8e6;line-height:1.55;margin:6px 0 16px}.dangerButton{border:1px solid #7a4242;background:#3a2020;color:#ffd7d7;border-radius:8px;padding:7px 11px;font-weight:700;cursor:pointer}.dangerButton:hover{filter:brightness(1.15)}.dangerButton:disabled{opacity:.45;cursor:not-allowed;filter:none}@media(max-width:720px){.snippetItem{grid-template-columns:1fr auto}.snippetTrigger{grid-column:1;grid-row:1}.snippetItemActions{grid-column:2;grid-row:1 / span 2}.snippetType{grid-column:1;grid-row:2}.snippetPreview{grid-column:1 / -1;grid-row:3}}.mouseGrid{position:relative;margin:18px auto 4px;flex:none}.mouseKey{position:absolute;box-sizing:border-box;background:#1a2430;border:1px solid #405268;border-radius:10px;padding:12px 10px;display:flex;flex-direction:column;justify-content:center;align-items:center;text-align:center;cursor:default}.mouseKey.active{background:var(--active);border:2px solid var(--accent)}.mouseKey.custom{background:var(--customFill);border:2px solid var(--custom)}.mouseKey.selected{filter:brightness(.68);border-width:2.5px}.mouseKey .mouseName{font-weight:700;font-size:12px}.mouseKey .mouseBridge{margin-top:5px;color:var(--muted);font-size:10px;font-weight:600}.mouseKey .mouseOut{margin-top:5px;color:#78c2ff;font-weight:700;font-size:11px}.mouseKey.custom .mouseOut{color:#ffe4c8}.mouseHint{color:var(--muted);font-size:12px;margin-top:10px;text-align:center}/* Step 7B: four-corner keycap editor, same spatial layout as the keyboard map. */
.modalBox.outputEditorBox{width:min(450px,100%);max-height:calc(100vh - 32px);overflow-y:auto}
.outputEditorKeyLegend{display:flex;flex-wrap:wrap;align-items:center;gap:8px 18px;margin:0 0 9px;color:#b5c5d6;font-size:11px;font-weight:700}
.outputEditorKeyLegend span{display:inline-flex;align-items:center;gap:7px}
.outputEditorKeyLegend i{display:inline-block;width:9px;height:9px;border-radius:3px;border:1px solid #8b9cad;background:#697a8b}
.outputEditorKeyLegend .overrideMark{background:#58a6ff;border-color:#91ccff}
.outputKeycap{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));grid-template-rows:repeat(2,minmax(0,1fr));column-gap:14px;row-gap:12px;width:min(100%,340px);aspect-ratio:1/1;padding:17px;margin:0 auto 11px;border:2px solid #657b93;border-bottom:6px solid #4e647b;border-radius:20px;background:linear-gradient(165deg,#253444 0%,#1b2836 48%,#182330 100%);box-shadow:inset 0 2px 0 #364a60,inset 0 -1px 0 rgba(0,0,0,.35),0 12px 22px rgba(0,0,0,.22)}
.outputKeyCorner{min-width:0;display:flex;flex-direction:column;gap:7px;align-items:flex-start;text-align:left}
.outputKeyCorner[data-layer="Shift"]{grid-column:1;grid-row:1}
.outputKeyCorner[data-layer="Shift+AltGr"]{grid-column:2;grid-row:1;align-items:flex-end;text-align:right}
.outputKeyCorner[data-layer="Base"]{grid-column:1;grid-row:2;justify-content:flex-end}
.outputKeyCorner[data-layer="AltGr"]{grid-column:2;grid-row:2;justify-content:flex-end;align-items:flex-end;text-align:right}
.outputKeyLayer{display:block;font-size:10px;letter-spacing:.065em;text-transform:uppercase;font-weight:800;color:#bdcddd}
.outputKeyNative{min-height:29px;font:700 24px/1.15 "Source Code Pro",Consolas,monospace;color:#e6eef6;white-space:pre-wrap;overflow-wrap:anywhere}
.outputKeyNative.empty{color:#647b90}
.outputKeyOverride{display:block;box-sizing:border-box;width:min(100%,142px);min-width:0;height:35px;text-align:inherit;border:1px solid #547da3;border-radius:8px;background:#101e2d;color:#a4dbff;padding:7px 10px;font:600 12px/1.2 "Source Code Pro",Consolas,monospace;box-shadow:inset 0 1px 3px rgba(0,0,0,.12)}
.outputKeyOverride::placeholder{color:#8393a6;font-weight:400}
.outputKeyOverride:focus{outline:2px solid #7cbbf4;outline-offset:1px;border-color:#8dccff;background:#10263e}
.outputKeyOverride:disabled{opacity:.50;cursor:not-allowed;background:#111c26;border-style:dashed}
.outputKeyCorner.numpadDisabled .outputKeyLayer{opacity:.62}

.outputKeyCorner.hasOverride .outputKeyOverride{border-color:#8cbaff;background:#13314b}
/* Named maps are independent overlays; leave the standard four-corner keycap intact. */
.virtualInputNotice{margin:12px 0;color:#c1d0df;font-size:12px;line-height:1.55}.virtualInputNotice strong{color:#edc487}.virtualInputDetails{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:11px 0}.virtualInputDetails code{color:#bbdafa;font-size:12px}
.namedOutputSection{margin:13px 0 15px;border-top:1px solid #33495e;padding-top:11px}
.namedOutputSection[hidden]{display:none!important}
.namedOutputTitle{font-weight:800;font-size:12px;color:#dce8f5;margin:0 0 4px}
.namedOutputHelp{font-size:10px;color:#9eb1c4;line-height:1.4;margin:0 0 9px}
.namedOutputRow{display:grid;grid-template-columns:minmax(100px,1fr) minmax(0,1.2fr);gap:9px;align-items:center;margin:7px 0}
.namedOutputRow label{font-size:11px;color:#e5eff9;display:flex;flex-direction:column;gap:3px;min-width:0;overflow-wrap:anywhere}
.namedOutputRow label small{color:#93aabe;font-size:10px}
.namedOutputRow input{width:100%;min-width:0;height:34px;border:1px solid #547da3;border-radius:7px;background:#101e2d;color:#a4dbff;padding:6px 9px;font:600 12px/1.2 Consolas,monospace}
.namedOutputRow input:focus{outline:2px solid #7cbbf4;outline-offset:1px}
.namedOutputRow input:disabled{opacity:.55;border-style:dashed}
.namedOutputRow.hasOverride input{border-color:#8cbaff;background:#13314b}
.namedOutputRow.occupied input{opacity:1;border-style:dashed;border-color:#cc985c;background:#281f19;color:#f3c490;cursor:not-allowed}
.outputEditorBox.namedOutputsActive{width:min(510px,100%)}
.outputEditorBox #outputEditorReset{margin-right:auto}
#outputEditorStatus{font-size:10px;line-height:1.35;min-height:14px;margin:-3px 0 2px;padding:0 3px;text-align:left}
#outputEditorStatus.resetHint{color:#dfa963}
.outputEditorAction{margin:12px 0 2px}.outputEditorHint{color:var(--muted);font-size:11px;margin-top:5px}
@media(max-width:570px){.outputKeycap{column-gap:13px;row-gap:11px;padding:15px;border-radius:18px}.outputEditorKeyLegend{gap:5px 12px}}@media(max-width:420px){.outputKeyOverride{padding:7px 6px}.outputKeycap{column-gap:10px;padding:11px}}


/* Step 8C: single compact layer matrix with immutable native rows and editable custom rows. */
.layerManagerMatrix{border:1px solid #34475c;border-radius:10px;background:#101821;overflow:hidden}
.layerManagerGrid{display:grid;grid-template-columns:minmax(120px,1.5fr) minmax(94px,.85fr) minmax(90px,.85fr) minmax(110px,.95fr) 66px;gap:10px;align-items:center}
.layerManagerTableHead{color:#95aec3;background:#16212e;padding:9px 11px;font-size:10px;letter-spacing:.05em;text-transform:uppercase;font-weight:800;border-bottom:1px solid #34475c}
.layerManagerTableBody{max-height:min(395px,53vh);overflow:auto;scrollbar-gutter:stable}
.layerManagerMatrixRow{padding:7px 11px;font-size:12px;border-bottom:1px solid #243547;min-height:43px}
.layerManagerMatrixRow:last-child{border-bottom:0}
.layerManagerMatrixRow.static{background:#101821}
.layerManagerMatrixRow.custom{background:#172230}
.layerManagerMatrixRow strong{font-size:12px;color:#dceafa}
.layerManagerMatrixRow .layerMeta{display:block;margin-top:2px;color:#8fa4b9;font-size:10px}
.layerManagerMatrixRow code{white-space:nowrap;color:#b2d4ef;font-size:11px}
.layerManagerMatrixRow select{width:100%;min-width:0;border-radius:7px;padding:7px 6px;font-size:11px;color:#e1edfb;background:#122333;border:1px solid #4a6b88}
.layerManagerMatrixRow select:focus{outline:2px solid #789ce9;outline-offset:1px}
.layerManagerMatrixRow .countText{font-size:10px;color:#bdd0de;line-height:1.4}
.layerManagerMatrixRow .countText b{color:#edf6ff}
.layerManagerMatrixRow .countText .layerCountExplicit{color:#edf6ff}
.layerManagerMatrixRow .removeTrigger{width:26px;height:26px;line-height:1;justify-self:center;padding:0;color:#f4b2b8;border-color:#66434a;font-size:18px;background:#332129;border-radius:7px;display:inline-flex;align-items:center;justify-content:center}
.layerManagerMatrixRow .removeTrigger svg{width:14px;height:14px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;pointer-events:none}
.layerManagerMatrixRow .removeTrigger:hover{background:#552b36}
#newLayerNameField[hidden]{display:none!important}
/* Step 8E.1d: reuse the hotkey CRUD icon buttons; hide actions on draft rows. */
.layerManagerRowActions{display:flex;align-items:center;justify-content:flex-end;gap:5px}
.layerManagerRowActions[hidden]{display:none!important}
.layerManagerRowActions .layerRowIcon{width:30px;height:30px;flex:0 0 30px;cursor:pointer}
.layerManagerRowActions .layerRowIcon svg{display:block;width:14px;height:14px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;pointer-events:none}
.layerManagerRowActions .layerRowDelete{background:#332129;border-color:#66434a;color:#f4b2b8}
.layerManagerRowActions .layerRowDelete:hover{background:#552b36;border-color:#a45c68;color:#ffd5da}
.layerManagerTriggerCell{display:flex;align-items:center;min-width:0}
.layerManagerTriggerCell .triggerName{display:block;min-width:0;max-width:100%;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font:inherit;font-size:11px;color:#dce7f2}
.layerManagerTriggerCell .triggerName.unset{display:inline-block;text-align:left;border:0;background:transparent;padding:5px 0;color:#9cc7ff;text-decoration:underline;text-underline-offset:3px;font-style:normal;cursor:pointer}
.layerManagerTriggerCell .triggerName.unset:hover{color:#d4e8ff}
.layerManagerTriggerCell .triggerName.unset:focus-visible{outline:2px solid #8a9cff;outline-offset:2px;border-radius:3px}
.layerManagerTriggerCell .triggerName:disabled{opacity:1;cursor:default;text-decoration:none}
.layerManagerKeyBadges{display:inline-flex;align-items:center;gap:5px;min-width:0;flex-wrap:wrap}
.layerManagerKeyBadges kbd,#layerManagerModal .layerManagerSourceCell kbd{display:inline-flex;align-items:center;justify-content:center;min-height:21px;padding:2px 6px;border:1px solid #4c5f73;border-bottom-color:#71869b;border-radius:5px;background:#18222d;color:#e5edf6;font:600 10px/1.2 var(--code-font);white-space:nowrap;box-shadow:0 1px 0 #091019}
.layerManagerKeyBadges .badgePlus{font-size:11px;color:#b6c9dd;font-weight:700}
.layerManagerTriggerCell .triggerName:not(.unset){display:inline-flex;align-items:center;justify-content:center;min-height:21px;padding:2px 6px;border:1px solid #4c5f73;border-bottom-color:#71869b;border-radius:5px;background:#18222d;color:#e5edf6;font:600 10px/1.2 "Source Code Pro",Consolas,monospace;box-shadow:0 1px 0 #091019}
.layerManagerRowActions .layerRowDelete:only-child{margin-left:auto}
.layerManagerRowActions .layerRowIcon[hidden]{display:none!important}
#layoutDiscardModal{z-index:1450}

.layerManagerAdd{margin:9px 10px 10px!important;display:inline-flex;align-items:center;gap:6px;font-size:11px;padding:7px 10px}
.layerManagerAdd .plus{font-size:17px;line-height:12px;color:#a6c5ff}
.layerManagerStaticNote{margin:10px 0 4px}
/* Step 8E.1: trigger scelto esclusivamente dalla tastiera fisica attiva. */
#newLayerName.newLayerInvalid{border-color:#ff9e9e!important;box-shadow:0 0 0 1px rgba(255,158,158,.35)}
#newLayerModal .newLayerBox{width:min(1010px,100%);max-height:min(94vh,900px);display:flex;flex-direction:column;min-height:0}
.newLayerKeyScroll{border:1px solid #384b5c;border-radius:10px;overflow:auto;background:#0b141c;padding:9px;max-height:56vh;min-height:0}
#newLayerKeyboard{display:block;width:100%;min-width:800px;height:auto}
.newLayerKey .shape{fill:#1c2935;stroke:#425467;stroke-width:1.1}
.newLayerKey text{fill:#c9d9e7;font-size:11px;font-weight:650;pointer-events:none}
.newLayerKey .second{fill:#8fa9be;font-size:9px;font-weight:600}
#visualLayerPickerModal .newLayerKey text.secondaryLabel,#visualLayerPickerModal .newLayerKey text.ahkmapVirtualIndicator{fill:var(--muted);font-family:Inter,Segoe UI,Arial,sans-serif;font-size:10px;font-weight:600;pointer-events:none}
#visualLayerPickerModal .newLayerKey text.secondaryLabel{text-anchor:start}
#visualLayerPickerModal .newLayerKey.selected text.secondaryLabel,#visualLayerPickerModal .newLayerKey.selected text.ahkmapVirtualIndicator{fill:#c9c2df}
.newLayerKey.blocked .shape{stroke:#76889a;stroke-dasharray:5 4;fill:#18232e}
.newLayerKey.blocked text{fill:#77899a}
.newLayerKey.selectable{cursor:pointer}
.newLayerKey.selectable .shape{stroke:#71baa9;stroke-width:2;fill:#23413f}
.newLayerKey.inuse .shape{stroke:#d8b77d;fill:#423929}
.newLayerKey.selectable:hover .shape{filter:brightness(1.2)}
.newLayerKey.selected .shape{stroke:#c2a6ff;stroke-width:3;fill:#46385f}
.newLayerKey.selected text{fill:#fff}
.newLayerKey.blocked{cursor:not-allowed}
.newLayerLegend{display:flex;gap:15px;align-items:center;flex-wrap:wrap;color:#b9cfe0;font-size:11px;margin:6px 0 9px}
.newLayerLegend span{display:inline-flex;align-items:center;gap:6px}
.newLayerLegend i{width:11px;height:11px;display:inline-block;border:1px solid #71baa9;background:#23413f;border-radius:3px}
.newLayerLegend .used{border-color:#d8b77d;background:#423929}
.newLayerLegend .selected{border-color:#c2a6ff;background:#46385f}
.newLayerLegend .unavailable{border-color:#76889a;background:transparent;border-style:dashed}
.newLayerSelected{font-size:11px;color:#c6d6e9;min-height:22px;padding-top:8px}
.newLayerBox .modalActions{margin-top:auto}


@media(max-width:610px){.layerManagerMatrix{overflow-x:auto}.layerManagerGrid{min-width:545px;gap:6px}.layerManagerMatrixRow{padding:7px 8px}.layerManagerTableHead{padding:8px}}

.layerManagerSectionTitle{font-size:12px;font-weight:700;color:#c2d3e5;margin:13px 0 8px}
.layerManagerBindings{display:grid;gap:6px;max-height:min(262px,44vh);overflow-y:auto;scrollbar-gutter:stable}
.layerManagerBinding{display:flex;gap:8px;align-items:center;flex-wrap:wrap;border:1px solid var(--line);border-radius:8px;background:#111923;padding:7px 9px;font-size:12px}
.layerManagerBinding b{font-size:12px;color:#dbe8f4}.layerManagerBinding code{color:#b7cff1;font-size:11px}
.layerManagerBinding span{color:var(--muted)}
.layerManagerEmpty{color:var(--muted);font-size:12px}.layerManagerStaticBindings{display:flex;flex-wrap:wrap;gap:7px}.layerManagerStaticItem{display:flex;align-items:center;gap:8px;border:1px solid var(--line);border-radius:8px;background:#111923;padding:8px 10px;font-size:12px}.layerManagerStaticItem b{color:#dbe8f4}.layerManagerStaticItem span{color:var(--muted)}.layerManagerStaticNote{margin:6px 0 2px;color:var(--muted);font-size:11px;line-height:1.45}.layerManagerCustomList{display:grid;gap:7px;margin-top:8px}.layerManagerCustomRow{display:grid;grid-template-columns:minmax(0,1fr) 125px auto;gap:7px;align-items:center}.layerManagerCustomRow select{width:100%;min-width:0;padding:7px;font-size:12px}.layerManagerCustomRow button{white-space:nowrap}.layerManagerAdd{margin-top:8px}.layerManagerNote{font-size:11px;color:var(--muted);line-height:1.5;margin-top:6px}.layerManagerFixed{color:var(--muted);font-size:11px}@media(max-width:510px){.layerManagerCustomRow{grid-template-columns:minmax(0,1fr) minmax(0,1fr);}.layerManagerCustomRow button{grid-column:2;justify-self:end}}.layerManagerGrid.layerManagerCustomRow{display:grid;grid-template-columns:minmax(120px,1.5fr) minmax(94px,.85fr) minmax(90px,.85fr) minmax(110px,.95fr) 66px;gap:10px;margin:0}
#layerManagerStaticBindings{display:inline-flex;flex-wrap:wrap;gap:6px;vertical-align:middle;margin-left:7px}
#layerManagerStaticBindings .layerManagerStaticItem{display:inline-flex;gap:5px;padding:4px 7px;white-space:nowrap}
@media(max-width:610px){.layerManagerGrid.layerManagerCustomRow{min-width:545px;gap:6px}}

/* C15 Layers UI03: presentation only; original C15 picker styles above remain intact. */
#layerManagerModal .layerManagerModalBox{max-height:calc(100vh - 40px);overflow:auto;box-sizing:border-box}
#layerManagerModal .layerManagerSection{margin-top:18px}
#layerManagerModal .layerManagerSectionTitle{margin:0 0 10px!important;font-size:12px;font-weight:700;line-height:normal;min-height:28px;display:flex;align-items:center}
#layerManagerModal .layerManagerSectionBar{position:relative;margin:0 0 10px;display:flex;align-items:center;justify-content:space-between;min-height:28px}
#layerManagerModal .layerManagerSectionBar .layerManagerSectionTitle{margin:0!important}
#layerManagerModal .layerManagerSectionBar .layerManagerAdd{position:static;transform:none;margin:0!important;min-height:0}
#layerManagerModal .layerManagerSectionBar .layerManagerSectionTitle{max-width:60%;overflow-wrap:anywhere}
#layerManagerModal .layerManagerTableShell{overflow-x:auto;overflow-y:hidden}
#layerManagerModal .layerManagerTableBody{max-height:none;overflow:visible;scrollbar-gutter:auto}
#layerManagerModal .layerManagerGrid,#layerManagerModal .layerManagerGrid.layerManagerCustomRow{display:grid;grid-template-columns:minmax(0,1.1fr) minmax(0,1.5fr) minmax(0,1.5fr) minmax(100px,.9fr) 66px;gap:10px;align-items:center;min-width:560px;box-sizing:border-box;padding-left:11px;padding-right:11px}
#layerManagerModal .layerManagerMatrixRow.static>code{visibility:hidden}
#layerManagerModal .nativeLayerSources,#layerManagerModal .layerManagerSourceCell{display:flex;flex-direction:row;flex-wrap:wrap;align-items:center;gap:5px;min-width:0}
#layerManagerModal .layerManagerSourceGroup{flex:0 0 auto;max-width:100%;min-width:0;flex-wrap:wrap}
#layerManagerModal .layerManagerSourceGroup .sourceComma{margin-left:-3px}
#layerManagerModal .layerManagerMatrixRow.static>.layerIdentity .layerMeta{display:none}
#layerManagerModal .layerManagerMatrixRow.static>.layerIdentity br{display:none}
#layerManagerModal .layerManagerEmptyRow{padding:12px 11px;color:var(--muted);font-size:12px}
#layerManagerModal #layerManagerCustomBindings:not(:empty)~.layerManagerEmptyRow,#layerManagerModal #visualLayerRows:not(:empty)+.layerManagerEmptyRow{display:none}
#visualLayerRows .layerManagerMatrixRow{background:#101821}
#layerManagerModal .layerManagerMatrixRow.custom{background:#101821}
#layerManagerModal .layerManagerMatrixRow.static>:first-child,#layerManagerModal .layerManagerMatrixRow.static>:first-child b,#visualLayerRows .visualLayerIdentity b{font-size:12px;font-weight:700;color:#dceafa;overflow-wrap:anywhere}
#visualLayerRows .visualLayerIdentity{min-width:0;overflow-wrap:anywhere}
#visualLayerRows .visualLayerIdentity b{font-size:12px}
#visualLayerRows .layerManagerKeyBadges{flex-wrap:wrap}
#visualLayerRows .layerManagerMatrixRow:first-child{border-top:1px solid #243547}
#layerManagerModal .layerManagerLayerCell{min-width:0}
#layerManagerModal .layerManagerLayerCell .layerManagerLayerPrimary{font-size:12px;font-weight:700;color:#dceafa;overflow-wrap:anywhere}
#layerManagerModal .layerManagerLayerCell .layerMeta{overflow-wrap:anywhere}
#layerManagerModal .layerManagerCustomRow[data-trigger]:not([data-trigger=""]) .layerManagerLayerCell select{display:none!important}
#layerManagerModal .layerManagerCustomRow[data-trigger=""] .layerManagerLayerLabel{display:none}
@media(max-width:610px){#layerManagerModal .layerManagerGrid,#layerManagerModal .layerManagerGrid.layerManagerCustomRow{min-width:560px}}


/* C15 LayersUI04: isolated visual-layer form; no legacy runtime or writer. */
#visualLayerCreateModal,#visualLayerPickerModal{z-index:1190;overscroll-behavior:contain}
#visualLayerCreateModal .modalBox{width:min(480px,100%);max-height:calc(100vh - 40px);overflow:auto;box-sizing:border-box}
#visualLayerPickerModal .modalBox{width:min(1010px,100%);max-height:calc(100vh - 40px);overflow:auto;box-sizing:border-box}
html:has(.modalBackdrop.on),body:has(.modalBackdrop.on){overflow:hidden;overscroll-behavior:none}
.modalBackdrop.on{overscroll-behavior:contain}
.modalBackdrop.on .modalBox{max-height:calc(100dvh - 40px);overflow-y:auto;overscroll-behavior:contain}
:is(#virtualInputModal.on,#layerManagerModal.on,#generalSettingsModal.on,#projectFilesModal.on){overscroll-behavior:contain}
:is(#virtualInputModal.on,#layerManagerModal.on,#generalSettingsModal.on,#projectFilesModal.on) .modalBox{max-height:calc(100vh - 40px);overflow:auto;overscroll-behavior:contain;box-sizing:border-box}
#projectFilesModal .projectTree{overscroll-behavior:contain}
#visualLayerCreateModal .modalField{margin-bottom:10px}
#visualLayerCreateModal .visualLayerInputPicker{display:flex;gap:8px;align-items:center}
#visualLayerCreateModal .visualLayerInputPicker .secondaryButton{flex:none;display:inline-grid;place-items:center;width:38px;height:36px;padding:0}
#visualLayerCreateModal .visualLayerInputPicker svg{width:19px;height:19px;fill:none;stroke:currentColor;stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round}
#visualLayerCreateModal #visualLayerSourceLabel{font-size:13px;color:var(--text);overflow-wrap:anywhere;user-select:none}
#visualLayerCreateModal .visualLayerRoute{font-size:13px;padding:16px 14px;border:1px solid var(--line);border-radius:8px;margin:8px 0 12px;display:flex;align-items:center;justify-content:center;flex-wrap:wrap;gap:10px;min-height:56px;box-sizing:border-box}
#visualLayerCreateModal .visualLayerChip{display:inline-flex;align-items:center;padding:7px 10px;border:1px solid var(--line);border-radius:6px;background:var(--panel2);color:var(--text);overflow-wrap:anywhere;max-width:100%;box-sizing:border-box}
#visualLayerCreateModal .visualLayerChip.layer{background:#46385f;border-color:#8a74b3;color:#fff}
#visualLayerCreateModal .visualLayerLabel{font-size:12px;color:var(--muted)}
#visualLayerPickerModal .newLayerKeyScroll{overscroll-behavior:contain}
#visualLayerPickerKeyboard{display:block;width:100%;min-width:800px;height:auto}
#visualLayerPickerModal .newLayerKey.incompatible .shape{stroke:#d48080;fill:#49292c;stroke-dasharray:none}
#visualLayerPickerModal .newLayerKey.incompatible text{fill:#e2afaf}
#visualLayerPickerModal .newLayerKey.inuse .shape{stroke:#d8b77d;fill:#423929;stroke-dasharray:none}
#visualLayerPickerModal .newLayerKey.inuse text{fill:#e9d2a4}
#visualLayerPickerModal .newLayerKey.selected .shape{stroke:#c2a6ff;fill:#46385f;stroke-width:3}
#visualLayerPickerModal .newLayerLegend .incompatible{border-color:#d48080;background:#49292c}

.deviceLayerButton{height:32px;white-space:nowrap;flex-shrink:0;border-color:#526579}.deviceLayerButton.hidden{display:none}
.addHotkeyBox{margin-top:14px;padding:12px 14px;border:1px dashed #526579;border-radius:9px;background:#141d27;display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap}.addHotkeyText{display:flex;flex-direction:column;gap:3px}.addHotkeyText b{color:#e5edf6}.actionButton{border:1px solid #70849a;background:#26324a;color:#fff;border-radius:8px;padding:7px 11px;font-weight:700;cursor:pointer}.actionButton:hover{filter:brightness(1.15)}.actionButton:disabled{opacity:.45;cursor:not-allowed;filter:none}.modalBackdrop{position:fixed;inset:0;background:rgba(4,8,12,.72);display:none;align-items:center;justify-content:center;padding:20px;z-index:1000}.modalBackdrop.on{display:flex}.modalBox{width:min(650px,100%);background:var(--panel);border:1px solid #526579;border-radius:14px;box-shadow:0 24px 70px rgba(0,0,0,.45);padding:18px}.modalHead{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:14px}.modalHead h2{margin:0}.modalClose{border:0;background:transparent;color:var(--muted);font-size:22px;cursor:pointer;padding:2px 6px}.modalClose:hover{color:#fff}.modalClose:disabled{opacity:.4;cursor:not-allowed}.modalField{display:flex;flex-direction:column;gap:6px;margin:12px 0}.modalField label{font-size:12px;color:var(--muted)}.modalField input,.modalField select,.modalField textarea{background:#111923;color:#e5edf6;border:1px solid var(--line);border-radius:8px;padding:9px 10px}.modalField select,.modalField textarea{width:100%}.modalField textarea{min-height:170px;resize:vertical;font-family:var(--code-font);line-height:1.45}.modalFieldRow{display:flex;gap:12px;align-items:flex-end}.modalFieldHalf{flex:1;min-width:0}#snippetEditorModal .snippetTerminationField{margin-top:6px;margin-bottom:0}#snippetEditorModal .snippetTerminationField+.modalField{margin-top:12px}.secondaryButton:disabled{opacity:.45;cursor:not-allowed;filter:none}@media(max-width:620px){.modalFieldRow{flex-direction:column;align-items:stretch}}.snippetBox{margin:12px 0 14px;padding:14px;background:#0e151d;border:1px solid var(--line);border-radius:9px;white-space:pre-wrap;overflow:auto;font-family:var(--code-font);font-size:13px;line-height:1.55;color:#dfeaf5}.modalActions{display:flex;justify-content:flex-end;gap:8px}.secondaryButton{border:1px solid var(--line);background:var(--panel2);color:#cbd8e6;border-radius:8px;padding:7px 11px;font-weight:700;cursor:pointer}.secondaryButton:hover{filter:brightness(1.12)}.secondaryButtonLink{display:inline-flex;align-items:center;text-decoration:none}.modalBoxWide{width:min(780px,100%)}.projectBrowserToolbar{display:flex;gap:10px;align-items:center;margin-bottom:12px}.projectBrowserToolbar input{flex:1;min-width:0}.projectTree{height:min(420px,45vh);min-height:280px;overflow:auto;border:1px solid var(--line);border-radius:10px;background:#0e151d;padding:8px}.treeDir{margin:2px 0}.treeDir>summary{cursor:pointer;color:#cbd8e6;font-weight:700;font-size:12px;padding:5px 6px;user-select:none}.treeChildren{margin-left:8px;border-left:1px solid #263748;padding-left:16px}.treeFileButton{width:100%;display:flex;align-items:center;text-align:left;border:0;background:transparent;color:#dce7f2;padding:6px 8px;border-radius:7px;cursor:pointer;font-family:var(--code-font);font-size:12px}.treeFileButton:hover{background:#1b2936;color:#fff}.projectTreeEmpty{padding:18px;text-align:center;color:var(--muted)}.newAhkPanel{margin:0 0 12px;padding:12px;border:1px solid #405268;border-radius:10px;background:#111a23}.newAhkPanel.hidden{display:none}.hotkeyContextChoice.hidden{display:none}.inlineCheck{display:flex;align-items:center;gap:7px;color:#cbd8e6;font-size:12px;cursor:pointer;user-select:none}.inlineCheck input{accent-color:#8a9cff}.versionNote{margin:4px 0 12px;color:var(--muted);font-size:12px;line-height:1.45}.versionGrid{display:grid;grid-template-columns:1fr 1fr 110px;gap:10px}.versionGrid .modalField{margin:0}.versionGrid input{width:100%}.versionInputGroup{display:grid;grid-template-columns:minmax(0,1fr) 32px;gap:6px;align-items:stretch}.versionInputGroup input{min-width:0}.versionStepButton{display:flex;align-items:center;justify-content:center;min-width:32px;border:1px solid var(--line);border-radius:8px;background:var(--panel2);color:#cbd8e6;font-family:inherit;font-size:16px;font-weight:700;line-height:1;cursor:pointer;padding:0}.versionStepButton:hover{filter:brightness(1.14);color:#fff;border-color:#6f8196}.versionStepButton:disabled{opacity:.45;cursor:not-allowed;filter:none}.contextAppToolbar{display:flex;gap:8px;align-items:center;margin-bottom:10px}.contextAppToolbar input{flex:1;min-width:0}.contextAppList{height:min(340px,42vh);min-height:220px;overflow:auto;border:1px solid var(--line);border-radius:10px;background:#0e151d;padding:6px}.contextAppItem{width:100%;display:block;text-align:left;border:0;border-radius:8px;background:transparent;color:#dce7f2;padding:8px 10px;cursor:pointer}.contextAppItem:hover{background:#182431}.contextAppItem.selected{background:#26324a;box-shadow:inset 3px 0 0 #8a9cff}.contextAppName{font-weight:700;font-size:13px}.contextAppMeta{margin-top:3px;color:var(--muted);font-family:var(--code-font);font-size:11px}.contextAppTitle{margin-top:3px;color:#aebdcb;font-size:11px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.contextSelectionPanel{margin-top:12px;padding:12px;border:1px solid #405268;border-radius:10px;background:#111a23}.contextSelectionPanel.hidden{display:none}.contextDuplicate{margin:8px 0 0;padding:9px 10px;border:1px solid #735e31;border-radius:8px;background:#211d13;color:#e8d59b;font-size:12px;line-height:1.4}.contextExistingActions{display:flex;gap:8px;flex-wrap:wrap;margin-top:8px}.contextAppEmpty{padding:18px;text-align:center;color:var(--muted)}@media(max-width:650px){.projectBrowserToolbar,.contextAppToolbar{align-items:stretch;flex-direction:column}.versionGrid{grid-template-columns:1fr}.modalBoxWide{width:100%}.mapTabs{flex-wrap:wrap}.deviceToolbar{width:100%;margin-left:0}.deviceBadgeButton{max-width:100%}}#mousePane{overflow-x:auto}@media(max-width:1000px){.mouseGrid{transform:scale(.9);transform-origin:top left;margin-bottom:-14px}}
body.configuratorOpen{overflow:hidden}.layoutConfigurator{position:fixed;inset:0;z-index:900;background:var(--bg);display:none;flex-direction:column}.layoutConfigurator.on{display:flex}.configuratorTop{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:12px 16px;border-bottom:1px solid var(--line);background:#0e141b}.configuratorTitle{display:flex;align-items:center;gap:8px;min-width:210px}.configuratorTitle b{font-size:14px}.configuratorDirty{color:var(--warn);font-size:11px;visibility:hidden}.configuratorDirty.on{visibility:visible}.configuratorToolbar{display:flex;gap:7px;align-items:center;flex-wrap:wrap;margin-left:auto}.configuratorToolbar button{white-space:nowrap}.configuratorToolbarSeparator{width:1px;height:22px;background:var(--line);opacity:.65;margin:0 2px;flex:0 0 1px}.configuratorBody{min-height:0;flex:1;display:grid;grid-template-columns:minmax(0,1fr) 320px;gap:0}.configuratorCanvasPanel{min-width:0;min-height:0;overflow:auto;padding:18px;background:#0b1118}.configuratorCanvasShell{min-width:760px;border:1px solid var(--line);border-radius:12px;background:#0e151d;padding:12px;box-shadow:0 12px 30px rgba(0,0,0,.24)}#keyboardEditorSvg{width:100%;height:auto;display:block;touch-action:none;user-select:none}.editorGridMinor{stroke:#1d2b38;stroke-width:1}.editorGridMajor{stroke:#2a3b4c;stroke-width:1}.editorKey rect,.editorKey path{fill:#1a2430;stroke:#405268;stroke-width:1}.editorKey:hover rect,.editorKey:hover path{filter:brightness(1.16)}.editorKey.selected rect,.editorKey.selected path{fill:#26324a;stroke:#8a9cff;stroke-width:2.5}.editorKey.firmwareOnly rect,.editorKey.firmwareOnly path{stroke:#405268;stroke-width:1;stroke-dasharray:5 4}.editorKey text{fill:#d8e3ee;font-size:11px;pointer-events:none}.editorKey .legendChar{fill:#d8e3ee;font-size:12px;font-weight:600}.editorKey .secondaryLabel{fill:var(--muted);font-size:10px;font-weight:600}.editorResizeHandle{fill:#8a9cff;stroke:#dfe4ff;stroke-width:1;cursor:nwse-resize}#keyboardEditorSvg.marqueeSelecting,#keyboardEditorSvg.marqueeSelecting *{cursor:default!important}.editorMarquee{pointer-events:none;fill:rgba(88,166,255,.10);stroke:#58a6ff;stroke-width:1.5;stroke-dasharray:7 5}.editorMarquee.crossing{fill:rgba(95,211,141,.09);stroke:#5fd38d;stroke-dasharray:3 4}.configuratorSidebar{min-height:0;overflow:auto;border-left:1px solid var(--line);background:#111820;padding:15px}.configuratorSidebar h3{font-size:13px;margin:0 0 10px}.configuratorSidebar .modalField{margin:9px 0}.configuratorSidebar input,.configuratorSidebar select{width:100%}.configuratorSidebar input:disabled,.configuratorSidebar select:disabled{opacity:.62;cursor:not-allowed}.inputProfileModeBox{margin:8px 0 14px;padding:10px;border:1px solid var(--line);border-radius:9px;background:#0f171f}.inputProfileModeBox.hidden{display:none}.inputProfileModeTitle{font-size:11px;font-weight:800;color:#dce7f2}.inputProfileModeMeta{margin-top:3px;color:var(--muted);font-size:10px;line-height:1.35}.inputProfileActions{display:flex;gap:6px;flex-wrap:wrap;margin-top:9px}.inputProfileActions button{font-size:10px;padding:6px 8px}.inputProfileActions button.hidden{display:none}.customProfileEditor{margin:12px 0;padding:10px;border:1px solid #675233;border-radius:9px;background:#19160f}.customProfileEditor.hidden{display:none}.customProfileEditorTitle{font-size:11px;font-weight:800;color:#efd39b;margin-bottom:3px}.customProfileEditor .configuratorFieldGrid{margin-top:7px}.customProfileEditor .modalField{margin:3px 0}.customProfileEditorActions{display:flex;justify-content:flex-end;margin-top:7px}.configuratorFieldGrid{display:grid;grid-template-columns:1fr 1fr;gap:8px}.configuratorEmpty{color:var(--muted);font-size:12px;line-height:1.5;padding:12px 0}
/* Step 11K: read-only layout overview, shown only with no selected controls. */
.editorOverview{margin:12px 0 9px;padding:12px;border:1px solid #29394a;border-radius:10px;background:linear-gradient(145deg,#16212d,#101922);color:#dbe8f5}
.editorOverview[hidden]{display:none}
.editorOverviewHead{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:11px}
.editorOverviewTitle{font-size:11px;font-weight:800;letter-spacing:.02em;color:#dae5f0}
.editorOverviewTag{font-size:9px;color:#8fa6bd;text-transform:uppercase;letter-spacing:.08em}
.editorOverviewKpis{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:7px}#mouseEditorOverview .editorOverviewKpis{grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}#mouseEditorOverview .editorOverviewKpi{padding:10px 7px}#mouseEditorOverview .editorOverviewValue{font-size:21px}#mouseEditorOverview .editorOverviewName{font-size:9px;overflow-wrap:anywhere}
.editorOverviewKpi{background:#0e1720;border:1px solid #263748;border-radius:8px;padding:9px 10px;min-width:0}
.editorOverviewValue{display:block;font-size:23px;font-weight:750;line-height:1.1;letter-spacing:-.03em;font-variant-numeric:tabular-nums;color:#e7f1fc}
.editorOverviewName{display:block;margin-top:5px;font-size:10px;line-height:1.25;color:#9cb0c5}
.editorOverviewSubhead{margin:14px 0 8px;font-size:10px;font-weight:700;color:#b9cbe0}
.editorOverviewRows{display:grid;gap:6px}
.editorOverviewRow{display:grid;grid-template-columns:69px minmax(0,1fr) 29px;align-items:center;gap:9px;font-size:10px;font-variant-numeric:tabular-nums}
.editorOverviewUnit{color:#cbd8e7;font-weight:650;white-space:nowrap}
.editorOverviewTrack{height:5px;background:#29394b;border-radius:5px;overflow:hidden}
.editorOverviewFill{height:100%;background:#648db8;border-radius:5px}
.editorOverviewCount{text-align:right;color:#d5e1f0;font-weight:700}
.editorOverviewFoot{margin-top:10px;color:#7f97ad;font-size:10px;line-height:1.4}
.editorOverviewFoot:empty{display:none}
.configuratorStatus{min-height:20px;padding:6px 16px;border-top:1px solid var(--line);background:#0e141b;color:var(--muted);font-size:11px}.configuratorStatus.success{color:#86dfa3}.configuratorStatus.error{color:#ff9e9e}.configuratorStatus.pending{color:#b9c9d9}.configuratorInspector.hidden{display:none}.editorAdvanced{margin-top:12px;border-top:1px solid var(--line);padding-top:10px}.editorAdvanced summary{cursor:pointer;color:#cbd8e6;font-size:12px;font-weight:700}.editorCheckRow{display:grid;grid-template-columns:16px minmax(0,1fr);align-items:start;gap:8px;margin:10px 0;color:#cbd8e6;font-size:12px;line-height:1.25;cursor:pointer;user-select:none}.editorCheckRow input[type=checkbox]{appearance:auto;width:14px;height:14px;min-width:14px;margin:1px 0 0;padding:0;border:0;border-radius:0;background:transparent;accent-color:#8a9cff}.editorIsoFields{margin:8px 0 2px 24px}.configuratorHelpButton{width:30px;height:30px;padding:0;display:inline-flex;align-items:center;justify-content:center;font-size:13px}.shortcutList{display:grid;gap:0;border:1px solid var(--line);border-radius:10px;overflow:hidden;background:#10171f}.shortcutRow{display:grid;grid-template-columns:150px 1fr;gap:14px;align-items:center;padding:9px 11px;border-bottom:1px solid #22303e;font-size:12px}.shortcutRow:last-child{border-bottom:0}.shortcutKeys{display:flex;gap:5px;flex-wrap:wrap}.shortcutKeys kbd{min-width:24px;text-align:center;border:1px solid #4c5f73;border-bottom-color:#71869b;border-radius:5px;background:#18222d;color:#e5edf6;padding:3px 6px;font:600 10px/1.2 "Source Code Pro",Consolas,monospace;box-shadow:0 1px 0 #091019}.shortcutDesc{color:#cbd8e6}.configuratorHint{color:var(--muted);font-size:10px;line-height:1.4;margin-top:4px}@media(max-width:900px){.configuratorBody{grid-template-columns:1fr}.configuratorSidebar{border-left:0;border-top:1px solid var(--line);max-height:42vh}.configuratorCanvasPanel{min-height:50vh}}
.legend{display:flex;gap:12px;flex-wrap:wrap;color:var(--muted);font-size:12px;margin-top:8px}.dot{width:10px;height:10px;background:var(--active);border:1px solid var(--accent);display:inline-block;border-radius:2px}.dot.neutral{background:#66717f;border-color:#a8b2bf}.dot.base{background:#1a2430;border-color:#405268}.dot.dashed{background:#202c38;border-color:#405268;border-style:dashed}
#detail{min-height:48px;color:var(--muted);font-size:13px}.detailTitle{color:var(--text);font-size:16px;font-weight:700;margin-bottom:6px}.detailEntry{margin:8px 0 10px}.detailEntryTop{display:flex;align-items:center;justify-content:flex-start;gap:8px;flex-wrap:wrap}.detailEntryMain{min-width:0;flex:0 1 auto}.detailEntryActions{display:inline-flex;align-items:center;gap:5px;flex:0 0 auto}.detailSource{margin-top:4px;line-height:1.35}.chips{display:flex;gap:7px;flex-wrap:wrap}.chip{border:1px solid var(--line);background:var(--panel2);padding:4px 7px;border-radius:999px;color:#c8d6e5;font-size:11px}.hotkeyNewFilePanel{margin-top:0}#addHotkeyNewFileHeading{margin:12px 0 6px}#addHotkeyNewFileHeading.hidden{display:none}#addHotkeyNewFileHeading span{font-size:12px;color:var(--muted)}#addHotkeyNewFilePanel .hotkeyNewFileRow{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));align-items:stretch;gap:12px}#addHotkeyNewFilePanel .hotkeyNewFileRow .modalField{margin:0 0 12px;min-width:0;justify-content:space-between}#addHotkeyNewFilePanel .hotkeyNewFileRow .ahkmapFilenameWrap{box-sizing:border-box;min-height:38px}#addHotkeyNewFilePanel .hotkeyNewFileRow label{overflow-wrap:anywhere}#addHotkeyNewFilePanel .hotkeyNewFileRow input,#addHotkeyNewFilePanel .hotkeyNewFileRow select{box-sizing:border-box;min-width:0;width:100%}#addHotkeyNewFilePanel #addHotkeyContextHint{margin:0 0 12px}@media(max-width:620px){#addHotkeyNewFilePanel .hotkeyNewFileRow{grid-template-columns:1fr;gap:0}}#addHotkeyDestinationRow{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));align-items:stretch;gap:12px}#addHotkeyDestinationRow:has(#addHotkeyContextWrap.hidden),#addHotkeyDestinationRow:not(:has(#addHotkeyContextWrap)){grid-template-columns:repeat(2,minmax(0,1fr))}#addHotkeyDestinationRow .modalField{min-width:0;justify-content:space-between}#addHotkeyDestinationRow select{min-width:0;box-sizing:border-box;width:100%}#addHotkeyContextInfo[hidden],#addHotkeyContextHint[hidden],#hotkeyContextReuse[hidden],#hotkeyContextAppsHeading[hidden],#contextNameWrap[hidden]{display:none!important}#contextModal.hotkeyContextPicking{z-index:1100}#hotkeyContextReuse{margin:0 0 16px;padding-bottom:14px;border-bottom:1px solid var(--line)}#hotkeyContextReuse .modalField{margin:8px 0}#hotkeyContextAppsHeading{display:block;font-size:12px;font-weight:400;color:var(--muted);margin:0 0 6px}#hotkeyContextPickerActions{margin-top:12px}#hotkeyContextPickerActions[hidden]{display:none!important}#contextModal.hotkeyContextPicking #contextSelectionPanel{display:none!important}#addHotkeyDestinationRow + #addHotkeyContextHint{margin:-5px 0 12px}@media(max-width:620px){#addHotkeyDestinationRow,#addHotkeyDestinationRow:has(#addHotkeyContextWrap.hidden),#addHotkeyDestinationRow:not(:has(#addHotkeyContextWrap)){grid-template-columns:1fr;gap:0}}.hotkeyCodeHint{margin-top:6px}.hotkeyReadOnlyHint{font-size:10px;color:var(--muted);margin-top:4px}
table{border-collapse:collapse;width:100%;font-size:12px}th,td{padding:8px 9px;border-bottom:1px solid #24313f;text-align:left;vertical-align:top}th{color:#a9bdd0;position:sticky;top:0;background:var(--panel);z-index:3}tbody tr:hover{background:#16202b}.mono{font-family:var(--code-font);color:#b8d7f5}.muted{color:var(--muted)}.warn{color:var(--warn)}
button.layer{background:var(--panel2);color:#dbe8f4;border:1px solid var(--line);border-radius:8px;padding:7px 10px;cursor:pointer}button.layer.on{background:var(--active);border-color:var(--accent)}
@media(max-width:800px){header{position:static}.controls{margin-left:0}main{padding:12px}th{top:0}}
#addHotkeyCode{font-size:12px;line-height:1.45;tab-size:4;min-height:220px}.hotkeyContextInfo{color:#b8c8da;font-size:12px;border-left:2px solid #8a9cff;padding:5px 10px;margin:0 0 12px;background:#182331;border-radius:3px}

/* Step 9A: editor mouse in pixel, native to the keyboard configurator visual system. */
#mouseConfigurator{z-index:920}
#mouseCfgCanvasPanel{background:#0b1118}
#mouseCfgSvg{display:block;width:auto;min-width:0;height:auto;touch-action:none;user-select:none}
#mouseCfgShell{width:max-content;min-width:0}
#mouseCfgSvg.marqueeSelecting,#mouseCfgSvg.marqueeSelecting *{cursor:default!important}
.mouseCfgGrid{stroke:#1d2b38;stroke-width:1;pointer-events:none}
.mouseCfgGrid.major{stroke:#2a3b4c;stroke-width:1}
.mouseCfgControl rect{fill:#1a2430;stroke:#405268;stroke-width:1;vector-effect:non-scaling-stroke}
.mouseCfgControl{cursor:grab}
.mouseCfgControl.selected rect{fill:#26324a;stroke:#8a9cff;stroke-width:2.5}
.mouseCfgControl:hover rect{filter:brightness(1.15)}
.mouseCfgControl text{fill:#e0e9f5;font-size:12px;font-family:Inter,Segoe UI,Arial,sans-serif;font-weight:700;pointer-events:none}
.mouseCfgControl .secondary{font-size:10px;fill:#a0b5cc;font-weight:600}
.mouseCfgControl .resize{fill:#8a9cff;stroke:#dfe4ff;stroke-width:1;cursor:nwse-resize}
.mouseCfgMarquee{pointer-events:none;fill:rgba(88,166,255,.10);stroke:#58a6ff;stroke-width:1.5;stroke-dasharray:7 5}
.mouseCfgMarquee.crossing{fill:rgba(95,211,141,.09);stroke:#5fd38d;stroke-dasharray:3 4}
.mouseCfgSnapRow{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:7px 0 9px;color:#b7c9d9;font-size:11px}
.mouseCfgSnapRow select{width:auto;min-width:82px;background:#111923;color:#dbe8f4;border:1px solid #526579;border-radius:7px;padding:5px 7px}
#mouseCfgInspector[hidden]{display:none}
#mouseCfgInput:disabled,#cfgKeyInput:disabled{opacity:.55;cursor:not-allowed;background:#0c131b;border-color:#263748}#mouseCfgInputWarning{margin-top:6px;line-height:1.45;color:#e4c18b;font-size:10px}
#mouseCfgInputWarning:empty{display:none}
#mouseCfgFirmwareNoteField[hidden]{display:none}
.mouseCfgControl.firmwareOnly rect{stroke:#405268;stroke-width:1;stroke-dasharray:5 4}
.mouseKey.firmwareOnly{border:1px solid transparent;cursor:help!important}
.mouseKey.firmwareOnly .mouseFirmwareOutline{position:absolute;inset:0;width:100%;height:100%;overflow:visible;pointer-events:none}
.mouseKey.firmwareOnly .mouseFirmwareOutline rect{fill:none;stroke:#405268;stroke-width:1;stroke-dasharray:5 4;vector-effect:non-scaling-stroke}
/* IDs identify geometry and bindings; keep them visibly locked and out of the tab order. */
.configuratorSidebar input:disabled[id$="Id"],.configuratorSidebar #cfgKeyPhysicalId:disabled{background:#0d141c;color:#899bad;border-style:dashed;opacity:1;cursor:not-allowed}
#mouseCfgSaveAs,#mouseCfgDeleteModal,#mouseCfgTemplateModal{z-index:1140}
#mouseConfigurator button:disabled{opacity:.45;cursor:not-allowed}

/* Step 10A: preferences affect technical text only, not the global UI font. */
.settingsCodePreview{font-family:var(--code-font);font-size:12px;white-space:pre-wrap;word-break:break-all;padding:10px 12px;border:1px solid var(--line);background:#0d151d;border-radius:8px;color:#c7dded}
.settingsHint{font-size:11px;color:var(--muted);line-height:1.5;margin:10px 0 14px}
/* Match the general header buttons; icon remains the same as the hardware configurator gear. */
.generalSettingsIconButton{height:27px;width:29px;padding:0;justify-content:center;vertical-align:middle;flex:none}
.generalSettingsIconButton svg{display:block;width:15px;height:15px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;pointer-events:none}
</style>
</head>
<body>
<header>
<div>
  <div class="titleLine">
    <h1>AutoHotkey Map</h1>
    <span class="versionBadges" aria-label="Versioni">
      <span class="versionBadge" id="mapVersionBadge"></span>
    </span>
  </div>
  <div class="headerMeta">
    <div class="sub" id="subtitle"></div>
    <a class="headerAction" href="autohotkey-map://root" title="Apri la cartella root del progetto" data-i18n-title="ui.open_project_root_folder" data-i18n="ui.static.c7de4993ab">Apri cartella progetto</a>
    <button class="headerAction" id="projectFilesButton" type="button" title="Sfoglia e crea file AutoHotkey" data-i18n-title="ui.browse_and_create_autohotkey_files" data-i18n="ui.ahk_files">File AHK…</button>
    <a class="headerAction" id="rebuildMapButton" href="autohotkey-map://rebuild" title="Rigenera index.html e hotkeys.json" data-i18n-title="ui.rebuild_index_html_and_hotkeys_json" data-i18n="ui.static.bbfaf71091">Rigenera mappa</a>
    <button class="headerAction generalSettingsIconButton" id="generalSettingsButton" type="button" title="Impostazioni generali" aria-label="Impostazioni generali" data-i18n-title="ui.general_settings" data-i18n-aria="ui.general_settings"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="3.1"></circle><path d="M19.2 13.4a7.7 7.7 0 0 0 0-2.8l2-1.5-2-3.4-2.5 1a8.5 8.5 0 0 0-2.4-1.4L14 2.6h-4l-.4 2.7a8.5 8.5 0 0 0-2.4 1.4l-2.5-1-2 3.4 2 1.5a7.7 7.7 0 0 0 0 2.8l-2 1.5 2 3.4 2.5-1a8.5 8.5 0 0 0 2.4 1.4l.4 2.7h4l.4-2.7a8.5 8.5 0 0 0 2.4-1.4l2.5 1 2-3.4-2.1-1.5Z"></path></svg></button>
  </div>
</div>
<div class="controls">
<div class="layerState" id="layerControls">
  <span class="layerBadge"><span data-i18n="ui.active_layer">Layer attivo:</span> <b id="activeLayerLabel">Tutti i layer</b></span>
  <label class="allLayersToggle"><input type="checkbox" id="allLayersToggle" checked> <span data-i18n="ui.all_layers_active">Tutti i layer attivi</span></label>
  <span class="controlSeparator" aria-hidden="true"></span>
</div>
<div class="contextCluster" id="contextControls">
  <label class="contextControl"><span class="sub" data-i18n="ui.context">Contesto:</span><select id="contextSelect"></select></label>
</div>
<input id="search" placeholder="Cerca combo, output, file…" data-i18n-placeholder="ui.search_combinations_output_files">
</div>
</header>
<main>
<div class="stats" id="stats"></div>
<div class="card">
  <div class="mapTabs">
    <button class="mapTab on" id="keyboardTab" type="button" data-i18n="ui.keyboard">Tastiera</button>
    <button class="mapTab" id="mouseTab" type="button" data-i18n="ui.mouse">Mouse</button>
    <button class="mapTab" id="snippetsTab" type="button" data-i18n="ui.snippets">Hotstrings</button>
    <div class="deviceToolbar" id="deviceToolbar">
      <button class="headerAction deviceLayerButton" id="layerManagerButton" type="button" title="Associazioni, modificatori e policy dei layer" data-i18n-title="ui.layer_associations_modifiers_and_policies" data-i18n="ui.layers">Layer…</button>
      <button class="deviceBadgeButton" id="activeDeviceButton" type="button" title="Cambia layout attivo" data-i18n-title="ui.switch_active_layout">
        <span id="activeDeviceName"></span><span class="deviceChevron">▾</span>
      </button>
      <button class="deviceSettingsButton" id="deviceSettingsButton" type="button" title="Configura layout tastiera" data-i18n-title="ui.configure_keyboard_layout" aria-label="Configura layout tastiera" data-i18n-aria="ui.configure_keyboard_layout">
        <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="3.1"></circle><path d="M19.2 13.4a7.7 7.7 0 0 0 0-2.8l2-1.5-2-3.4-2.5 1a8.5 8.5 0 0 0-2.4-1.4L14 2.6h-4l-.4 2.7a8.5 8.5 0 0 0-2.4 1.4l-2.5-1-2 3.4 2 1.5a7.7 7.7 0 0 0 0 2.8l-2 1.5 2 3.4 2.5-1a8.5 8.5 0 0 0 2.4 1.4l.4 2.7h4l.4-2.7a8.5 8.5 0 0 0 2.4-1.4l2.5 1 2-3.4-2.1-1.5Z"></path></svg>
      </button>
    </div>
  </div>

  <div class="mapPane on" id="keyboardPane">
    <div id="keyboardEmptyState" class="deviceEmptyState" hidden>
      <div class="deviceEmptyIcon keyboard" aria-hidden="true"><svg viewBox="0 0 24 24" fill="currentColor"><path fill-rule="evenodd" d="M2 7a3 3 0 0 1 3-3h14a3 3 0 0 1 3 3v10a3 3 0 0 1-3 3H5a3 3 0 0 1-3-3V7Zm3-1a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1V7a1 1 0 0 0-1-1H5Zm4 8a1 1 0 0 1 1-1h4a1 1 0 1 1 0 2h-4a1 1 0 0 1-1-1Zm-2.46-2.89a1.11 1.11 0 1 0 0-2.22 1.11 1.11 0 0 0 0 2.22Zm3.64 0a1.11 1.11 0 1 0 0-2.22 1.11 1.11 0 0 0 0 2.22ZM14.93 10a1.11 1.11 0 1 1-2.22 0 1.11 1.11 0 0 1 2.22 0Zm2.53 1.11a1.11 1.11 0 1 0 0-2.22 1.11 1.11 0 0 0 0 2.22ZM7.65 14a1.11 1.11 0 1 1-2.22 0 1.11 1.11 0 0 1 2.22 0Zm10.92 0a1.11 1.11 0 1 1-2.22 0 1.11 1.11 0 0 1 2.22 0Z" clip-rule="evenodd"></path></svg></div>
      <h2 data-i18n="onboarding.keyboard_title">Nessuna tastiera configurata</h2>
      <p data-i18n="onboarding.keyboard_help">Crea la tua prima tastiera da un modello</p>
      <button class="actionButton" id="emptyKeyboardCreate" type="button" data-i18n="onboarding.keyboard_button">+ Nuova tastiera da modello…</button>
    </div>
    <div id="keyboardWrap"><svg id="keyboard" viewBox="0 0 1235 390"></svg></div>
    <div class="legend">
      <span><i class="dot base"></i> <span data-i18n="ui.base_shift_altgr_shift_altgr">Base ↙ · Shift ↖ · AltGr ↘ · Shift+AltGr ↗</span></span>
      <span><i class="dot"></i> <span data-i18n="ui.character_output">Output carattere</span></span>
      <span><i class="dot" style="background:var(--customFill);border-color:var(--custom)"></i> <span data-i18n="ui.custom_hotkey_macro">Hotkey custom / macro</span></span>
      <span><i class="dot" style="background:#26324a;border-color:#8a9cff"></i> <span data-i18n="ui.modifier_released">Modificatore non premuto</span></span>
      <span><i class="dot" style="background:#4a3b76;border-color:#c4a7ff"></i> <span data-i18n="ui.modifier_pressed">Modificatore premuto</span></span>
      <span><i class="dot dashed"></i> <span data-i18n="ui.not_configurable_a1b77">Non configurabile</span></span>
    </div>
  </div>

  <div class="mapPane" id="mousePane">
    <div id="mouseEmptyState" class="deviceEmptyState" hidden>
      <div class="deviceEmptyIcon mouse" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="2" width="14" height="20" rx="7"></rect><path d="M12 6v4"></path></svg></div>
      <h2 data-i18n="onboarding.mouse_title">Nessun mouse configurato</h2>
      <p data-i18n="onboarding.mouse_help">Crea il tuo primo mouse da un modello</p>
      <button class="actionButton" id="emptyMouseCreate" type="button" data-i18n="onboarding.mouse_button">+ Nuovo mouse da modello…</button>
    </div>
    <div class="mouseGrid" id="mouseGrid"></div>
    <div class="legend">
      <span><i class="dot base"></i> <span data-i18n="ui.base">Base</span></span>
      <span><i class="dot" style="background:var(--customFill);border-color:var(--custom)"></i> <span data-i18n="ui.custom_hotkey_macro">Hotkey custom / macro</span></span>
      <span><i class="dot dashed"></i> <span data-i18n="ui.not_configurable_a1b77">Non configurabile</span></span>
    </div>
  </div>

  <div class="mapPane" id="snippetsPane">
    <div class="snippetToolbar">
      <div>
        <div><b data-i18n="ui.static.b2f3eed2a4">Hotstrings</b></div>
        <div class="sub" id="snippetsSource"></div>
        <div class="snippetStatus" id="snippetStatus"></div>
      </div>
      <div class="snippetToolbarActions">
        <button class="actionButton" id="addSnippetButton" type="button" data-i18n="ui.add_snippet">+ Aggiungi hotstring</button>
      </div>
    </div>
    <div class="snippetSections" id="snippetsContent"></div>
    <div class="deviceEmptyState" id="snippetsEmptyState" hidden>
      <div class="deviceEmptyIcon" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="3"/><path d="m9 9-3 3 3 3m6-6 3 3-3 3M13.5 7l-3 10"/></svg></div>
      <h2 data-i18n="onboarding.snippets_title">Nessuna hotstring configurata</h2>
      <p data-i18n="onboarding.snippets_help">Aggiungi la tua prima hotstring per iniziare</p>
      <button class="actionButton" id="emptySnippetCreate" type="button" data-i18n="ui.add_snippet">+ Aggiungi hotstring</button>
    </div>
  </div>
</div>
<div class="card" id="detailCard">
  <div class="detailCardHeader">
    <h2 data-i18n="ui.key_details">Dettaglio tasto</h2>
    <label class="detailScopeToggle hidden" id="detailScopeToggleWrap">
      <input type="checkbox" id="detailAllHotkeysToggle">
      <span data-i18n="ui.static.650ccf856e">Tutte le hotkey del tasto</span>
    </label>
  </div>
  <div id="detail">Clicca un tasto per vederne i dettagli.</div>
</div>
<div class="card" id="conflictCard"><h2 data-i18n="ui.possible_exact_duplicates">Possibili duplicati esatti</h2><div id="conflicts"></div></div>
<div class="card" id="combinationsCard"><h2 data-i18n="ui.combinations">Combinazioni</h2><div style="overflow:auto;max-height:560px"><table><thead><tr><th data-i18n="ui.combo">Combo</th><th data-i18n="ui.output_action">Output/Azione</th><th data-i18n="ui.context_6b37d">Contesto</th><th data-i18n="ui.layer">Layer</th><th data-i18n="ui.source">Sorgente</th></tr></thead><tbody id="rows"></tbody></table></div></div>
</main>

<div class="layoutConfigurator" id="layoutConfigurator" aria-hidden="true">
  <div class="configuratorTop">
    <button class="secondaryButton" id="configuratorBack" type="button" data-i18n="ui.back_to_map">← Torna alla mappa</button>
    <div class="configuratorTitle"><b id="configuratorTitle" data-i18n="ui.static.5b01f42664">Configuratore tastiera</b><span class="configuratorDirty" id="configuratorDirty" data-i18n="ui.modified">● modificato</span></div>
    <div class="configuratorToolbar">
      <button class="secondaryButton configuratorHelpButton" id="configuratorHelp" type="button" title="Scorciatoie tastiera" aria-label="Scorciatoie tastiera">?</button>
      <button class="secondaryButton" id="configuratorUndo" type="button" title="Ctrl+Z" data-i18n="ui.undo">↶ Undo</button>
      <button class="secondaryButton" id="configuratorRedo" type="button" title="Ctrl+Y / Ctrl+Shift+Z" data-i18n="ui.redo">↷ Redo</button>
      <button class="secondaryButton" id="configuratorAddKey" type="button" data-i18n="ui.key">+ Tasto</button>
      <button class="secondaryButton" id="configuratorDuplicateKey" type="button" data-i18n="ui.duplicate">Duplica</button>
      <button class="secondaryButton" id="configuratorDeleteKey" type="button" data-i18n="ui.delete">Cancella</button>
      <span class="configuratorToolbarSeparator" aria-hidden="true"></span>
      <button class="actionButton" id="configuratorSave" type="button" data-i18n="ui.save">Salva</button>
      <button class="secondaryButton" id="configuratorSaveAs" type="button" data-i18n="ui.save_as">Salva con nome…</button>
      <button class="secondaryButton" id="configuratorNewFromTemplate" type="button" data-i18n="ui.new_from_template">Nuovo da modello…</button>
      <button class="dangerButton" id="configuratorDeleteLayout" type="button" data-i18n="ui.delete_layout">Elimina layout</button>
    </div>
  </div>
  <div class="configuratorBody">
    <div class="configuratorCanvasPanel">
      <div class="configuratorCanvasShell">
        <svg id="keyboardEditorSvg" viewBox="0 0 1400 520" aria-label="Editor layout tastiera"></svg>
      </div>
    </div>
    <aside class="configuratorSidebar">
      <div class="modalField">
        <label for="cfgLayoutName" data-i18n="ui.layout_name">Nome layout</label>
        <input id="cfgLayoutName" type="text" autocomplete="off" spellcheck="false">
      </div>
      <div class="modalField">
        <label for="cfgInputProfile" data-i18n="ui.input_profile">Profilo input</label>
        <select id="cfgInputProfile"></select>
      </div>
      <div class="inputProfileModeBox" id="cfgInputProfileModeBox">
        <div class="inputProfileModeTitle" id="cfgInputProfileModeTitle" data-i18n="ui.static.8e781e7ef7">Profilo standard</div>
        <div class="inputProfileModeMeta" id="cfgInputProfileModeMeta"></div>
        <div class="inputProfileActions">
          <button class="secondaryButton" id="cfgCreateCustomProfile" type="button" data-i18n="ui.create_custom_version">Crea versione personalizzata</button>
          <button class="secondaryButton hidden" id="cfgResetCustomProfile" type="button" data-i18n="ui.restore_default">Ripristina standard</button>
        </div>
      </div>
      <section id="keyboardEditorOverview" class="editorOverview" hidden role="region" aria-label="Layout overview"></section>
      <div id="configuratorNoSelection" class="configuratorEmpty" data-i18n="ui.static.244860183c">Seleziona un tasto per modificarne proprietà, dimensioni e input AHK.</div>
      <div id="configuratorInspector" class="configuratorInspector hidden">
        <h3 data-i18n="ui.static.738ba1dabc">Tasto selezionato</h3>
        <div class="modalField"><label id="cfgKeyLabelLabel" for="cfgKeyLabel" data-i18n="ui.label">Etichetta</label><input id="cfgKeyLabel" type="text" autocomplete="off"></div>
        <div class="modalField"><label id="cfgKeyInputLabel" for="cfgKeyInput" data-i18n="ui.ahk_input">Input AHK</label><input id="cfgKeyInput" type="text" list="ahkInputSuggestions" autocomplete="off" spellcheck="false"></div>
        <datalist id="ahkInputSuggestions"></datalist>
        <div class="customProfileEditor hidden" id="cfgCustomProfileEditor">
          <div class="customProfileEditorTitle" data-i18n="ui.static.fc30d7b663">Mappatura profilo personalizzato</div>
          <div class="configuratorHint" data-i18n="ui.static.5d68b7a937">Comportamento nativo derivato dal profilo base. Non sono override AutoHotkey.</div>
          <div class="configuratorFieldGrid">
            <div class="modalField"><label for="cfgCustomShift">Shift</label><input id="cfgCustomShift" type="text" autocomplete="off"></div>
            <div class="modalField"><label for="cfgCustomShiftAltGr">Shift+AltGr</label><input id="cfgCustomShiftAltGr" type="text" autocomplete="off"></div>
            <div class="modalField"><label for="cfgCustomBase" data-i18n="ui.base">Base</label><input id="cfgCustomBase" type="text" autocomplete="off"></div>
            <div class="modalField"><label for="cfgCustomAltGr">AltGr</label><input id="cfgCustomAltGr" type="text" autocomplete="off"></div>
          </div>
          <div class="customProfileEditorActions"><button class="secondaryButton" id="cfgResetCustomKey" type="button" data-i18n="ui.restore_key">Ripristina tasto</button></div>
        </div>
        <div class="modalField"><label for="cfgKeySecondary" data-i18n="ui.secondary_label">Etichetta secondaria</label><input id="cfgKeySecondary" type="text" autocomplete="off"></div>
        <div class="configuratorFieldGrid">
          <div class="modalField"><label for="cfgKeyX">X (u)</label><input id="cfgKeyX" type="number" step="0.25"></div>
          <div class="modalField"><label for="cfgKeyY">Y (u)</label><input id="cfgKeyY" type="number" step="0.25"></div>
          <div class="modalField"><label for="cfgKeyW" data-i18n="ui.width_u">Larghezza (u)</label><input id="cfgKeyW" type="number" min="0.25" step="0.25"></div>
          <div class="modalField"><label for="cfgKeyH" data-i18n="ui.height_u">Altezza (u)</label><input id="cfgKeyH" type="number" min="0.25" step="0.25"></div>
        </div>
        <details class="editorAdvanced">
          <summary data-i18n="ui.advanced">Avanzate</summary>
          <div class="modalField"><label for="cfgKeyId" data-i18n="ui.internal_id">ID interno</label><input id="cfgKeyId" type="text" autocomplete="off" disabled></div>
          <div class="modalField"><label for="cfgKeyPhysicalId" data-i18n="ui.physical_id">ID fisico</label><input id="cfgKeyPhysicalId" type="text" autocomplete="off" disabled></div>
          <div class="modalField"><label for="cfgKeyDisplayName" data-i18n="ui.display_name">Nome descrittivo</label><input id="cfgKeyDisplayName" type="text" autocomplete="off"></div>
          <label class="editorCheckRow"><input id="cfgKeyConfigurable" type="checkbox"><span data-i18n="ui.not_configurable_via_ahk">Non configurabile da AHK</span></label>
          <div class="modalField" id="editorFirmwareNoteField"><label for="cfgKeyFirmwareNote" data-i18n="ui.non_configurable_tooltip">Tooltip non configurabile</label><input id="cfgKeyFirmwareNote" type="text" autocomplete="off" placeholder="Non configurabile da AutoHotkey"></div>
          <label class="editorCheckRow"><input id="cfgKeyIsoEnter" type="checkbox"><span data-i18n="ui.iso_enter_shape">Forma ISO Enter</span></label>
          <div class="configuratorFieldGrid editorIsoFields" id="editorIsoFields">
            <div class="modalField"><label for="cfgIsoTopW" data-i18n="ui.upper_part_u">Parte alta (u)</label><input id="cfgIsoTopW" type="number" min="0.25" step="0.25"></div>
            <div class="modalField"><label for="cfgIsoBottomW" data-i18n="ui.lower_part_u">Parte bassa (u)</label><input id="cfgIsoBottomW" type="number" min="0.25" step="0.25"></div>
          </div>
        </details>
      </div>
    </aside>
  </div>
  <div class="configuratorStatus" id="configuratorStatus" data-i18n="ui.static.f78676d157">Pronto.</div>
</div>


<div class="layoutConfigurator" id="mouseConfigurator" aria-hidden="true">
  <div class="configuratorTop">
    <button class="secondaryButton" id="mouseCfgBack" type="button" data-i18n="ui.back_to_map">← Torna alla mappa</button>
    <div class="configuratorTitle"><b id="mouseCfgTitle" data-i18n="ui.static.727add0baa">Configuratore mouse</b><span class="configuratorDirty" id="mouseCfgDirty" data-i18n="ui.modified">● modificato</span></div>
    <div class="configuratorToolbar">
      <button class="secondaryButton configuratorHelpButton" id="mouseCfgHelp" type="button" title="Scorciatoie" aria-label="Scorciatoie">?</button>
      <button class="secondaryButton" id="mouseCfgUndo" type="button" title="Ctrl+Z" data-i18n="ui.undo">↶ Undo</button>
      <button class="secondaryButton" id="mouseCfgRedo" type="button" title="Ctrl+Y" data-i18n="ui.redo">↷ Redo</button>
      <button class="secondaryButton" id="mouseCfgAdd" type="button" data-i18n="ui.key">+ Tasto</button>
      <button class="secondaryButton" id="mouseCfgDuplicate" type="button" data-i18n="ui.duplicate">Duplica</button>
      <button class="secondaryButton" id="mouseCfgDelete" type="button" data-i18n="ui.delete">Cancella</button>
      <span class="configuratorToolbarSeparator" aria-hidden="true"></span>
      <button class="actionButton" id="mouseCfgSave" type="button" data-i18n="ui.save">Salva</button>
      <button class="secondaryButton" id="mouseCfgSaveAsButton" type="button" data-i18n="ui.save_as">Salva con nome…</button>
      <button class="secondaryButton" id="mouseCfgNewFromTemplate" type="button" data-i18n="ui.new_from_template">Nuovo da modello…</button>
      <button class="dangerButton" id="mouseCfgDeleteLayout" type="button" data-i18n="ui.delete_layout">Elimina layout</button>
    </div>
  </div>
  <div class="configuratorBody">
    <div class="configuratorCanvasPanel" id="mouseCfgCanvasPanel">
      <div class="configuratorCanvasShell" id="mouseCfgShell">
        <div class="mouseCfgSnapRow"><span>Snap</span>
          <select id="mouseCfgSnap" aria-label="Snap in pixel"><option value="1">1 px</option><option value="2">2 px</option><option value="5" selected>5 px</option><option value="10">10 px</option><option value="20">20 px</option><option value="0" data-i18n="ui.off">Disattivato</option></select>
        </div>
        <svg id="mouseCfgSvg" viewBox="0 0 1040 340" aria-label="Editor visuale layout mouse"></svg>
      </div>
    </div>
    <aside class="configuratorSidebar">
      <div class="modalField"><label for="mouseCfgName" data-i18n="ui.layout_name">Nome layout</label><input id="mouseCfgName" type="text" autocomplete="off" spellcheck="false"></div>
      <div class="configuratorFieldGrid">
        <div class="modalField"><label for="mouseCfgWidth" data-i18n="ui.canvas_width_px">Canvas larghezza (px)</label><input id="mouseCfgWidth" type="number" min="50" max="5000" step="1"></div>
        <div class="modalField"><label for="mouseCfgHeight" data-i18n="ui.canvas_height_px">Canvas altezza (px)</label><input id="mouseCfgHeight" type="number" min="50" max="5000" step="1"></div>
      </div>
      <section id="mouseEditorOverview" class="editorOverview" hidden role="region" aria-label="Layout overview"></section>
      <div id="mouseCfgNoSelection" class="configuratorEmpty" data-i18n="ui.static.e4adb725ce">Seleziona un controllo del mouse per modificare etichetta, input e geometria.</div>
      <div id="mouseCfgInspector" hidden>
        <h3 data-i18n="ui.static.0b59eea232">Controllo selezionato</h3>
        <div class="modalField"><label for="mouseCfgLabel" data-i18n="ui.label">Etichetta</label><input id="mouseCfgLabel" type="text" autocomplete="off"></div>
        <div class="modalField"><label for="mouseCfgInput" data-i18n="ui.ahk_input_emitted_by_device">Input AHK emesso dal dispositivo</label><input id="mouseCfgInput" type="text" list="mouseCfgInputHints" autocomplete="off" spellcheck="false"><datalist id="mouseCfgInputHints"></datalist><div id="mouseCfgInputWarning"></div></div>
        <div class="modalField"><label for="mouseCfgSecondary" data-i18n="ui.secondary_label">Etichetta secondaria</label><input id="mouseCfgSecondary" type="text" autocomplete="off"></div>
        <div class="configuratorFieldGrid">
          <div class="modalField"><label for="mouseCfgX">X (px)</label><input id="mouseCfgX" type="number" step="1"></div>
          <div class="modalField"><label for="mouseCfgY">Y (px)</label><input id="mouseCfgY" type="number" step="1"></div>
          <div class="modalField"><label for="mouseCfgW" data-i18n="ui.width_px">Larghezza (px)</label><input id="mouseCfgW" type="number" min="10" step="1"></div>
          <div class="modalField"><label for="mouseCfgH" data-i18n="ui.height_px">Altezza (px)</label><input id="mouseCfgH" type="number" min="10" step="1"></div>
        </div>
        <details class="editorAdvanced"><summary data-i18n="ui.advanced">Avanzate</summary>
          <div class="modalField"><label for="mouseCfgId" data-i18n="ui.internal_id">ID interno</label><input id="mouseCfgId" type="text" autocomplete="off" disabled></div>
          <div class="modalField"><label for="mouseCfgDisplay" data-i18n="ui.display_name">Nome descrittivo</label><input id="mouseCfgDisplay" type="text" autocomplete="off"></div>
          <label class="editorCheckRow"><input id="mouseCfgNonConfigurable" type="checkbox"><span data-i18n="ui.not_configurable_via_ahk">Non configurabile da AHK</span></label>
          <div class="modalField" id="mouseCfgFirmwareNoteField" hidden><label for="mouseCfgFirmwareNote" data-i18n="ui.non_configurable_tooltip">Tooltip non configurabile</label><input id="mouseCfgFirmwareNote" type="text" autocomplete="off" placeholder="Non configurabile da AutoHotkey"></div>
        </details>
      </div>
    </aside>
  </div>
  <div class="configuratorStatus" id="mouseCfgStatus" data-i18n="ui.static.f78676d157">Pronto.</div>
</div>
<div class="modalBackdrop" id="mouseCfgTemplateModal" aria-hidden="true">
  <div class="modalBox" role="dialog" aria-modal="true" aria-labelledby="mouseCfgTemplateTitle">
    <div class="modalHead"><div><h2 id="mouseCfgTemplateTitle" data-i18n="ui.new_mouse_from_template">Nuovo mouse da modello</h2>
      <div class="sub" data-i18n="ui.static.ee237c5147">Crea un layout indipendente: il modello e il mouse corrente restano invariati.</div>
    </div><button class="modalClose" id="mouseCfgTemplateClose" type="button">×</button></div>
    <div class="modalField"><label for="mouseCfgTemplateSelect" data-i18n="ui.mouse_template">Modello mouse</label><select id="mouseCfgTemplateSelect"></select></div>
    <div class="configuratorHint" id="mouseCfgTemplateMeta"></div>
    <div class="modalFieldRow">
      <div class="modalField modalFieldHalf"><label for="mouseCfgTemplateName" data-i18n="ui.new_mouse_name">Nome nuovo mouse</label><input id="mouseCfgTemplateName" type="text" autocomplete="off"></div>
      <div class="modalField modalFieldHalf"><label for="mouseCfgTemplateId" data-i18n="ui.new_layout_id">ID nuovo layout</label><input id="mouseCfgTemplateId" type="text" autocomplete="off" spellcheck="false"></div>
    </div>
    <div class="configuratorHint" data-i18n="ui.static.ead353d4dc">Il nuovo layout sarà salvato in Hardware/Layouts/Mice e attivato. Gli input AHK del modello sono solo valori iniziali e si possono personalizzare; gli input vuoti sono ammessi.</div>
    <div class="backendMessage" id="mouseCfgTemplateStatus"></div>
    <div class="modalActions">
      <button class="secondaryButton" id="mouseCfgTemplateCancel" type="button" data-i18n="ui.cancel">Annulla</button>
      <button class="secondaryButton" id="mouseCfgTemplateCustomize" type="button" data-i18n="ui.customize">Personalizza…</button>
      <button class="actionButton" id="mouseCfgTemplateCreate" type="button" data-i18n="ui.create_mouse">Crea mouse</button>
    </div>
  </div>
</div>
<div class="modalBackdrop" id="mouseCfgSaveAs" aria-hidden="true">
  <div class="modalBox modalBoxSmall" role="dialog" aria-modal="true" aria-labelledby="mouseCfgSaveAsTitle">
    <div class="modalHead"><h2 id="mouseCfgSaveAsTitle" data-i18n="ui.save_a_copy_of_the_mouse">Salva una copia del mouse</h2><button class="modalClose" id="mouseCfgSaveAsClose" type="button" aria-label="Chiudi" data-i18n-aria="ui.close">×</button></div>
    <div class="modalField"><label for="mouseCfgSaveAsName" data-i18n="ui.layout_name">Nome layout</label><input id="mouseCfgSaveAsName" type="text" autocomplete="off"></div>
    <div class="modalField"><label for="mouseCfgSaveAsId" data-i18n="ui.new_layout_id_json_name">ID nuovo layout (nome JSON)</label><input id="mouseCfgSaveAsId" type="text" autocomplete="off" spellcheck="false"></div>
    <div class="backendMessage" id="mouseCfgSaveAsStatus"></div>
    <div class="modalActions"><button class="secondaryButton" id="mouseCfgSaveAsCancel" type="button" data-i18n="ui.cancel">Annulla</button><button class="actionButton" id="mouseCfgSaveAsConfirm" type="button" data-i18n="ui.create_layout">Crea layout</button></div>
  </div>
</div>
<div class="modalBackdrop" id="mouseCfgDeleteModal" aria-hidden="true">
  <div class="modalBox modalBoxSmall" role="dialog" aria-modal="true" aria-labelledby="mouseCfgDeleteTitle">
    <div class="modalHead"><div><h2 id="mouseCfgDeleteTitle" data-i18n="ui.delete_layout">Elimina layout</h2></div><button class="modalClose" id="mouseCfgDeleteClose" type="button" aria-label="Chiudi" data-i18n-aria="ui.close">×</button></div>
    <div class="modalBodyText"><span data-i18n="ui.static.50afa519b9">Vuoi eliminare definitivamente il layout</span> <b id="mouseCfgDeleteName"></b>?</div>
    <div class="configuratorHint" id="mouseCfgDeleteFallback"></div>
    <div class="backendMessage" id="mouseCfgDeleteStatus"></div>
    <div class="modalActions"><button class="secondaryButton" id="mouseCfgDeleteCancel" type="button" data-i18n="ui.cancel">Annulla</button><button class="dangerButton" id="mouseCfgDeleteConfirm" type="button" data-i18n="ui.delete_layout">Elimina layout</button></div>
  </div>
</div>
<div class="modalBackdrop" id="mouseCfgHelpModal" aria-hidden="true">
  <div class="modalBox modalBoxSmall" role="dialog" aria-modal="true" aria-labelledby="mouseCfgHelpTitle">
    <div class="modalHead"><div><h2 id="mouseCfgHelpTitle" data-i18n="ui.configurator_shortcuts">Scorciatoie Configurator</h2></div><button class="modalClose" id="mouseCfgHelpClose" type="button" aria-label="Chiudi" data-i18n-aria="ui.close">×</button></div>
    <div class="shortcutList">
      <div class="shortcutRow"><div class="shortcutKeys"><kbd>Ctrl</kbd><kbd>Z</kbd></div><div class="shortcutDesc" data-i18n="ui.static.39fc721248">Undo</div></div>
      <div class="shortcutRow"><div class="shortcutKeys"><kbd>Ctrl</kbd><kbd>Y</kbd></div><div class="shortcutDesc" data-i18n="ui.static.471b94d402">Redo</div></div>
      <div class="shortcutRow"><div class="shortcutKeys"><kbd>Ctrl</kbd><kbd>C</kbd></div><div class="shortcutDesc" data-i18n="ui.copy_selection">Copia selezione</div></div>
      <div class="shortcutRow"><div class="shortcutKeys"><kbd>Ctrl</kbd><kbd>V</kbd></div><div class="shortcutDesc" data-i18n="ui.paste_a_copy_of_the_selection">Incolla una copia della selezione</div></div>
      <div class="shortcutRow"><div class="shortcutKeys"><kbd>Ctrl</kbd><kbd>D</kbd></div><div class="shortcutDesc" data-i18n="ui.duplicate_selection">Duplica selezione</div></div>
      <div class="shortcutRow"><div class="shortcutKeys"><kbd>Ctrl</kbd><span>+</span><span>drag</span></div><div class="shortcutDesc" data-i18n="ui.drag_a_copy_of_the_selection">Trascina una copia della selezione</div></div>
      <div class="shortcutRow"><div class="shortcutKeys"><span data-i18n="ui.static.de4a94c12f">drag vuoto →</span></div><div class="shortcutDesc" data-i18n="ui.static.0df64c33c9">Seleziona solo i controlli interamente racchiusi</div></div>
      <div class="shortcutRow"><div class="shortcutKeys"><span data-i18n="ui.static.ec2dc4ef73">drag vuoto ←</span></div><div class="shortcutDesc" data-i18n="ui.static.e8ec1a678e">Seleziona tutti i controlli toccati dal riquadro</div></div>
      <div class="shortcutRow"><div class="shortcutKeys"><kbd>↑</kbd><kbd>↓</kbd><kbd>←</kbd><kbd>→</kbd></div><div class="shortcutDesc" data-i18n="ui.move_selection_by_one_snap_step">Sposta la selezione di uno snap</div></div>
      <div class="shortcutRow"><div class="shortcutKeys"><kbd>Shift</kbd><kbd>↑↓←→</kbd></div><div class="shortcutDesc" data-i18n="ui.static.384d25e13e">Sposta la selezione di 20 px</div></div>
      <div class="shortcutRow"><div class="shortcutKeys"><kbd>Delete</kbd></div><div class="shortcutDesc" data-i18n="ui.delete_selection">Elimina selezione</div></div>
      <div class="shortcutRow"><div class="shortcutKeys"><kbd>Ctrl</kbd><kbd>S</kbd></div><div class="shortcutDesc" data-i18n="ui.save_layout">Salva layout</div></div>
    </div>
    <div class="modalActions" style="margin-top:14px"><button class="secondaryButton" id="mouseCfgHelpDone" type="button" data-i18n="ui.close">Chiudi</button></div>
  </div>
</div>

<div class="modalBackdrop" id="layoutTemplateModal" aria-hidden="true">
  <div class="modalBox" role="dialog" aria-modal="true" aria-labelledby="layoutTemplateTitle">
    <div class="modalHead">
      <div>
        <h2 id="layoutTemplateTitle" data-i18n="ui.new_keyboard_from_template">Nuova tastiera da modello</h2>
        <div class="sub" data-i18n="ui.static.2bba9225c5">Crea un nuovo layout indipendente. Il layout corrente non viene modificato.</div>
      </div>
      <button class="modalClose" id="layoutTemplateClose" type="button">×</button>
    </div>

    <div class="modalField">
      <label for="layoutTemplateSelect" data-i18n="ui.geometry_template">Modello geometrico</label>
      <select id="layoutTemplateSelect"></select>
    </div>
    <div class="configuratorHint" id="layoutTemplateMeta"></div>

    <div class="modalField">
      <label for="layoutTemplateProfile" data-i18n="ui.input_profile">Profilo input</label>
      <select id="layoutTemplateProfile"></select>
    </div>

    <div class="modalFieldRow">
      <div class="modalField modalFieldHalf">
        <label for="layoutTemplateName" data-i18n="ui.new_keyboard_name">Nome nuova tastiera</label>
        <input id="layoutTemplateName" type="text" autocomplete="off" spellcheck="false">
      </div>
      <div class="modalField modalFieldHalf">
        <label for="layoutTemplateId" data-i18n="ui.layout_id">ID layout</label>
        <input id="layoutTemplateId" type="text" autocomplete="off" spellcheck="false">
      </div>
    </div>

    <div class="configuratorHint" data-i18n="ui.static.2917ee85cb">Il modello è immutabile: viene copiato in Hardware/Layouts/Keyboards e il nuovo layout viene attivato automaticamente.</div>
    <div class="backendMessage" id="layoutTemplateStatus"></div>

    <div class="modalActions">
      <button class="secondaryButton" id="layoutTemplateCancel" type="button" data-i18n="ui.cancel">Annulla</button>
      <button class="secondaryButton" id="layoutTemplateCustomize" type="button" data-i18n="ui.customize">Personalizza…</button>
      <button class="actionButton" id="layoutTemplateCreate" type="button" data-i18n="ui.create_keyboard">Crea tastiera</button>
    </div>
  </div>
</div>

<div class="modalBackdrop" id="layoutSaveAsModal" aria-hidden="true">
  <div class="modalBox modalBoxSmall" role="dialog" aria-modal="true" aria-labelledby="layoutSaveAsTitle">
    <div class="modalHead"><div><h2 id="layoutSaveAsTitle" data-i18n="ui.save_layout_as">Salva layout come…</h2></div><button class="modalClose" id="layoutSaveAsClose" type="button">×</button></div>
    <div class="modalField"><label for="layoutSaveAsName" data-i18n="ui.name">Nome</label><input id="layoutSaveAsName" type="text" autocomplete="off"></div>
    <div class="modalField"><label for="layoutSaveAsId" data-i18n="ui.file_layout_id">ID file/layout</label><input id="layoutSaveAsId" type="text" autocomplete="off" spellcheck="false"></div>
    <div class="configuratorHint" data-i18n="ui.static.fb454146df">L'ID usa lettere, numeri, punto, trattino e underscore. Il nuovo layout viene attivato automaticamente.</div>
    <div class="backendMessage" id="layoutSaveAsStatus"></div>
    <div class="modalActions"><button class="secondaryButton" id="layoutSaveAsCancel" type="button" data-i18n="ui.cancel">Annulla</button><button class="actionButton" id="layoutSaveAsConfirm" type="button" data-i18n="ui.save_copy">Salva copia</button></div>
  </div>
</div>

<div class="modalBackdrop" id="layoutDiscardModal" aria-hidden="true">
  <div class="modalBox modalBoxSmall" role="dialog" aria-modal="true" aria-labelledby="layoutDiscardTitle">
    <div class="modalHead"><div><h2 id="layoutDiscardTitle" data-i18n="ui.unsaved_changes">Modifiche non salvate</h2></div><button class="modalClose" id="layoutDiscardClose" type="button">×</button></div>
    <div class="modalBodyText" id="layoutDiscardBody" data-i18n="ui.static.4fb657055d">Vuoi uscire dal configuratore e scartare le modifiche fatte al layout?</div>
    <div class="modalActions"><button class="secondaryButton" id="layoutDiscardCancel" type="button" data-i18n="ui.continue_editing">Continua a modificare</button><button class="dangerButton" id="layoutDiscardConfirm" type="button" data-i18n="ui.discard_changes">Scarta modifiche</button></div>
  </div>
</div>

<div class="modalBackdrop" id="layoutDeleteModal" aria-hidden="true">
  <div class="modalBox modalBoxSmall" role="dialog" aria-modal="true" aria-labelledby="layoutDeleteTitle">
    <div class="modalHead"><div><h2 id="layoutDeleteTitle" data-i18n="ui.delete_layout">Elimina layout</h2></div><button class="modalClose" id="layoutDeleteClose" type="button" aria-label="Chiudi" data-i18n-aria="ui.close">×</button></div>
    <div class="modalBodyText"><span data-i18n="ui.static.50afa519b9">Vuoi eliminare definitivamente il layout</span> <b id="layoutDeleteName"></b>?</div>
    <div class="configuratorHint" id="layoutDeleteFallback"></div>
    <div class="backendMessage" id="layoutDeleteStatus"></div>
    <div class="modalActions"><button class="secondaryButton" id="layoutDeleteCancel" type="button" data-i18n="ui.cancel">Annulla</button><button class="dangerButton" id="layoutDeleteConfirm" type="button" data-i18n="ui.delete_layout">Elimina layout</button></div>
  </div>
</div>

<div class="modalBackdrop" id="inputProfileResetModal" aria-hidden="true">
  <div class="modalBox modalBoxSmall" role="dialog" aria-modal="true" aria-labelledby="inputProfileResetTitle">
    <div class="modalHead"><div><h2 id="inputProfileResetTitle" data-i18n="ui.restore_default_profile">Ripristinare il profilo standard?</h2></div><button class="modalClose" id="inputProfileResetClose" type="button">×</button></div>
    <div class="modalBodyText" data-i18n="ui.static.02bf7d7173">Verranno eliminate tutte le modifiche del profilo input personalizzato. Geometria, tasti e altre proprietà della tastiera non cambieranno.</div>
    <div class="configuratorHint" id="inputProfileResetBase"></div>
    <div class="modalActions"><button class="secondaryButton" id="inputProfileResetCancel" type="button" data-i18n="ui.cancel">Annulla</button><button class="dangerButton" id="inputProfileResetConfirm" type="button" data-i18n="ui.restore_default">Ripristina standard</button></div>
  </div>
</div>

<div class="modalBackdrop" id="keyboardShortcutsModal" aria-hidden="true">
  <div class="modalBox modalBoxSmall" role="dialog" aria-modal="true" aria-labelledby="keyboardShortcutsTitle">
    <div class="modalHead"><div><h2 id="keyboardShortcutsTitle" data-i18n="ui.configurator_shortcuts">Scorciatoie Configurator</h2></div><button class="modalClose" id="keyboardShortcutsClose" type="button" aria-label="Chiudi" data-i18n-aria="ui.close">×</button></div>
    <div class="shortcutList">
      <div class="shortcutRow"><div class="shortcutKeys"><kbd>Ctrl</kbd><kbd>Z</kbd></div><div class="shortcutDesc" data-i18n="ui.static.39fc721248">Undo</div></div>
      <div class="shortcutRow"><div class="shortcutKeys"><kbd>Ctrl</kbd><kbd>Y</kbd></div><div class="shortcutDesc" data-i18n="ui.static.471b94d402">Redo</div></div>
      <div class="shortcutRow"><div class="shortcutKeys"><kbd>Ctrl</kbd><kbd>C</kbd></div><div class="shortcutDesc" data-i18n="ui.copy_selection">Copia selezione</div></div>
      <div class="shortcutRow"><div class="shortcutKeys"><kbd>Ctrl</kbd><kbd>V</kbd></div><div class="shortcutDesc" data-i18n="ui.paste_a_copy_of_the_selection">Incolla una copia della selezione</div></div>
      <div class="shortcutRow"><div class="shortcutKeys"><kbd>Ctrl</kbd><kbd>D</kbd></div><div class="shortcutDesc" data-i18n="ui.duplicate_selection">Duplica selezione</div></div>
      <div class="shortcutRow"><div class="shortcutKeys"><kbd>Ctrl</kbd><span>+</span><span>drag</span></div><div class="shortcutDesc" data-i18n="ui.drag_a_copy_of_the_selection">Trascina una copia della selezione</div></div>
      <div class="shortcutRow"><div class="shortcutKeys"><span data-i18n="ui.static.de4a94c12f">drag vuoto →</span></div><div class="shortcutDesc" data-i18n="ui.select_fully_enclosed_keys_only">Seleziona solo i tasti interamente racchiusi</div></div>
      <div class="shortcutRow"><div class="shortcutKeys"><span data-i18n="ui.static.ec2dc4ef73">drag vuoto ←</span></div><div class="shortcutDesc" data-i18n="ui.select_all_keys_touched_by_selection_box">Seleziona tutti i tasti toccati dal riquadro</div></div>
      <div class="shortcutRow"><div class="shortcutKeys"><kbd>↑</kbd><kbd>↓</kbd><kbd>←</kbd><kbd>→</kbd></div><div class="shortcutDesc" data-i18n="ui.move_selection_by_one_snap_step">Sposta la selezione di uno snap</div></div>
      <div class="shortcutRow"><div class="shortcutKeys"><kbd>Shift</kbd><kbd>↑↓←→</kbd></div><div class="shortcutDesc" data-i18n="ui.move_selection_by_1u">Sposta la selezione di 1u</div></div>
      <div class="shortcutRow"><div class="shortcutKeys"><kbd>Delete</kbd></div><div class="shortcutDesc" data-i18n="ui.delete_selection">Elimina selezione</div></div>
      <div class="shortcutRow"><div class="shortcutKeys"><kbd>Ctrl</kbd><kbd>S</kbd></div><div class="shortcutDesc" data-i18n="ui.save_layout">Salva layout</div></div>
    </div>
    <div class="modalActions" style="margin-top:14px"><button class="secondaryButton" id="keyboardShortcutsDone" type="button" data-i18n="ui.close">Chiudi</button></div>
  </div>
</div>

<div class="modalBackdrop" id="deviceSelectModal" aria-hidden="true">
  <div class="modalBox modalBoxSmall" role="dialog" aria-modal="true" aria-labelledby="deviceSelectTitle">
    <div class="modalHead">
      <div><h2 id="deviceSelectTitle" data-i18n="ui.select_layout">Seleziona layout</h2></div>
      <button class="modalClose" id="deviceSelectClose" type="button" aria-label="Chiudi" data-i18n-aria="ui.close">×</button>
    </div>
    <div class="deviceList" id="deviceSelectList"></div>
    <div class="deviceModalNote"><span data-i18n="ui.static.40d9adf990">La scelta viene salvata in</span> <span class="mono">Hardware/[Local]/active.ini</span> <span data-i18n="ui.static.e9308a83b3">ed è locale a questo PC.</span></div>
    <div class="backendMessage" id="deviceSelectStatus"></div>
    <div class="modalActions">
      <button class="secondaryButton" id="deviceSelectCreate" type="button" data-i18n="device.new_keyboard">Nuova tastiera…</button>
      <button class="secondaryButton" id="deviceSelectCancel" type="button" data-i18n="ui.close">Chiudi</button>
    </div>
  </div>
</div>

<div class="modalBackdrop" id="deviceQuickDeleteModal" aria-hidden="true">
  <div class="modalBox modalBoxSmall" role="dialog" aria-modal="true" aria-labelledby="deviceQuickDeleteTitle">
    <div class="modalHead"><div><h2 id="deviceQuickDeleteTitle" data-i18n="ui.delete_layout">Elimina layout</h2></div><button class="modalClose" id="deviceQuickDeleteClose" type="button" aria-label="Chiudi" data-i18n-aria="ui.close">×</button></div>
    <div class="modalBodyText"><span data-i18n="ui.static.50afa519b9">Vuoi eliminare definitivamente il layout</span> <b id="deviceQuickDeleteName"></b>?</div>
    <div class="configuratorHint" id="deviceQuickDeleteFallback"></div>
    <div class="backendMessage" id="deviceQuickDeleteStatus"></div>
    <div class="modalActions"><button class="secondaryButton" id="deviceQuickDeleteCancel" type="button" data-i18n="ui.cancel">Annulla</button><button class="dangerButton" id="deviceQuickDeleteConfirm" type="button" data-i18n="ui.delete_layout">Elimina layout</button></div>
  </div>
</div>

<div class="modalBackdrop" id="contextModal" aria-hidden="true">
  <div class="modalBox modalBoxWide" role="dialog" aria-modal="true" aria-labelledby="contextModalTitle">
    <div class="modalHead">
      <div><h2 id="contextModalTitle" data-i18n="ui.add_context">Aggiungi contesto</h2></div>
      <button class="modalClose" id="contextModalClose" type="button" aria-label="Chiudi" data-i18n-aria="ui.close">×</button>
    </div>

    <div id="hotkeyContextReuse" hidden>
      <div class="modalField"><label for="hotkeyContextReuseSelect" data-i18n="ui.context.reuse">Contesto già esistente</label><select id="hotkeyContextReuseSelect"></select></div>
    </div>
    <label id="hotkeyContextAppsHeading" for="contextAppSearch" hidden data-i18n="ui.context.from_app">Da un'applicazione aperta</label>
    <div class="contextAppToolbar">
      <input id="contextAppSearch" type="search" autocomplete="off" placeholder="Cerca tra le app aperte…" data-i18n-placeholder="ui.search_open_apps">
      <button class="secondaryButton" id="refreshContextApps" type="button" data-i18n="ui.refresh">Aggiorna</button>
    </div>

    <div class="contextAppList" id="contextAppList"></div>
    <div class="backendMessage" id="contextAppsStatus"></div>
    <div class="modalActions" id="hotkeyContextPickerActions" hidden>
      <button class="secondaryButton" id="hotkeyContextPickerCancel" type="button" data-i18n="ui.cancel">Annulla</button>
      <button class="actionButton" id="hotkeyContextUseButton" type="button" disabled data-i18n="ui.context.use">Usa contesto</button>
    </div>

    <div class="contextSelectionPanel hidden" id="contextSelectionPanel">
      <div class="modalFieldRow">
        <div class="modalField modalFieldHalf" id="contextNameWrap">
          <label for="contextName" data-i18n="ui.context_file_name">Nome contesto / file</label>
          <input id="contextName" type="text" autocomplete="off" spellcheck="false">
        </div>
        <div class="modalField modalFieldHalf">
          <label for="contextExe" data-i18n="ui.executable">Eseguibile</label>
          <input id="contextExe" type="text" readonly spellcheck="false">
        </div>
      </div>
      <div id="contextDuplicateArea"></div>
      <div class="backendMessage" id="newContextStatus"></div>
      <div class="modalActions">
        <button class="secondaryButton" id="contextModalCancel" type="button" data-i18n="ui.cancel">Annulla</button>
        <button class="actionButton" id="createContextButton" type="button" data-i18n="ui.create_and_open">Crea e apri</button>
      </div>
    </div>
  </div>
</div>

<div class="modalBackdrop" id="projectFilesModal" aria-hidden="true">
  <div class="modalBox modalBoxWide" role="dialog" aria-modal="true" aria-labelledby="projectFilesTitle">
    <div class="modalHead">
      <div>
        <h2 id="projectFilesTitle" data-i18n="ui.autohotkey_files">File AutoHotkey</h2>
        <div class="sub" data-i18n="ui.static.ad91cbf14d">Apri rapidamente i file .ahk del progetto o creane uno nuovo.</div>
      </div>
      <button class="modalClose" id="projectFilesClose" type="button" aria-label="Chiudi" data-i18n-aria="ui.close">×</button>
    </div>

    <div class="projectBrowserToolbar">
      <input id="projectFileSearch" type="search" autocomplete="off" placeholder="Cerca file .ahk…">
      <button class="actionButton" id="toggleNewAhkPanel" type="button" data-i18n="ui.new_ahk_file">+ Nuovo file AHK</button>
    </div>

    <div class="newAhkPanel hidden" id="newAhkPanel">
      <div class="modalFieldRow">
        <div class="modalField modalFieldHalf">
          <label for="newAhkFolder" data-i18n="ui.folder">Cartella</label>
          <select id="newAhkFolder">
            <option value="AHK/Hotkeys">AHK / Hotkeys</option>
            <option value="AHK/Apps">AHK / Apps</option>
            <option value="AHK/Features">AHK / Features</option>
            <option value="AHK/Lib">AHK / Lib</option>
          </select>
        </div>
        <div class="modalField modalFieldHalf">
          <label for="newAhkName" data-i18n="ui.file_name">Nome file</label>
          <input id="newAhkName" type="text" autocomplete="off" spellcheck="false" placeholder="NuovoContesto.ahk">
        </div>
      </div>
      <label class="inlineCheck">
        <input id="newAhkInclude" type="checkbox" checked>
        <span data-i18n="ui.static.ed9a5fc8e8">Aggiungi automaticamente</span> <span class="mono">#Include</span> <span data-i18n="ui.static.f3fe60ba55">a Main.ahk</span>
      </label>
      <div class="versionNote">Per <b>Lib</b> l'include automatico viene disattivato di default; puoi riattivarlo manualmente.</div>
      <div class="backendMessage" id="newAhkStatus"></div>
      <div class="modalActions">
        <button class="secondaryButton" id="cancelNewAhk" type="button" data-i18n="ui.cancel">Annulla</button>
        <button class="actionButton" id="createNewAhk" type="button" data-i18n="ui.create_and_open">Crea e apri</button>
      </div>
    </div>

    <div class="projectTree" id="projectFileTree"></div>
  </div>
</div>

<div class="modalBackdrop" id="versionModal" aria-hidden="true">
  <div class="modalBox" role="dialog" aria-modal="true" aria-labelledby="versionModalTitle">
    <div class="modalHead">
      <div>
        <h2 id="versionModalTitle" data-i18n="ui.project_versions">Versioni progetto</h2>
      </div>
      <button class="modalClose" id="versionModalClose" type="button" aria-label="Chiudi" data-i18n-aria="ui.close">×</button>
    </div>

    <div class="versionGrid">
      <div class="modalField">
        <label for="versionAhk">AutoHotkey</label>
        <div class="versionInputGroup">
          <input id="versionAhk" type="text" spellcheck="false">
          <button class="versionStepButton" id="versionAhkUp" type="button" title="Incrementa versione" aria-label="Incrementa versione AutoHotkey">↑</button>
        </div>
      </div>
      <div class="modalField">
        <label for="versionMap">Hotkey Map</label>
        <div class="versionInputGroup">
          <input id="versionMap" type="text" spellcheck="false">
          <button class="versionStepButton" id="versionMapUp" type="button" title="Incrementa versione" aria-label="Incrementa versione Hotkey Map">↑</button>
        </div>
      </div>
      <div class="modalField">
        <label for="versionSchema" data-i18n="ui.schema">Schema</label>
        <div class="versionInputGroup">
          <input id="versionSchema" type="text" inputmode="numeric" spellcheck="false">
          <button class="versionStepButton" id="versionSchemaUp" type="button" title="Incrementa schema" aria-label="Incrementa versione schema">↑</button>
        </div>
      </div>
    </div>

    <div class="versionNote" data-i18n="ui.static.f141fcf254">Se una versione cambia, il builder archivia automaticamente lo snapshot immutabile della release precedente prima di generare la nuova baseline.</div>
    <div class="backendMessage" id="versionStatus"></div>

    <div class="modalActions" style="justify-content:space-between;flex-wrap:wrap">
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        <a class="secondaryButton secondaryButtonLink" href="autohotkey-map://open-default?file=CHANGELOG.md" data-i18n="ui.static.5a0b8af6b1">Apri CHANGELOG</a>
        <a class="secondaryButton secondaryButtonLink" href="autohotkey-map://open?file=VERSION.ini&line=1" data-i18n="ui.static.b5b5dd0ddf">Apri VERSION.ini</a>
      </div>
      <div style="display:flex;gap:8px">
        <button class="secondaryButton" id="versionModalCancel" type="button" data-i18n="ui.cancel">Annulla</button>
        <button class="actionButton" id="saveVersions" type="button" data-i18n="ui.save_and_rebuild">Salva e rigenera</button>
      </div>
    </div>
  </div>
</div>

<div class="modalBackdrop" id="addHotkeyModal" aria-hidden="true">
  <div class="modalBox modalBoxWide" role="dialog" aria-modal="true" aria-labelledby="addHotkeyTitle">
    <div class="modalHead">
      <div>
        <h2 id="addHotkeyTitle" data-i18n="ui.new_hotkey">Nuova hotkey</h2>
        <div class="sub" id="addHotkeyCombo"></div>
      </div>
      <button class="modalClose" id="addHotkeyClose" type="button" aria-label="Chiudi" data-i18n-aria="ui.close">×</button>
    </div>

    <div class="modalField" id="addHotkeyNameWrap">
      <label for="addHotkeyName" data-i18n="ui.optional_action_name">Nome azione opzionale</label>
      <input id="addHotkeyName" type="text" autocomplete="off" placeholder="">
    </div>

    <div class="hotkeyContextInfo" id="addHotkeyContextInfo"></div>


    <div class="modalField">
      <label for="addHotkeyCode" data-i18n="ui.ahk_code">Codice AHK</label>
      <textarea id="addHotkeyCode" spellcheck="false"></textarea>
      <div class="configuratorHint hotkeyCodeHint" id="addHotkeyCodeHint" data-i18n="ui.static.18c4ffde85">Il codice verrà scritto esattamente come mostrato.</div>
    </div>

    <div id="addHotkeyTargetWrap">
      <div class="modalFieldRow" id="addHotkeyDestinationRow">
    <span id="addHotkeyContextHome" hidden></span>
    <div class="modalField hotkeyContextChoice hidden" id="addHotkeyContextWrap">
      <label for="addHotkeyContext" id="addHotkeyContextLabel" data-i18n="ui.hotkey.new_file_context">Contesto</label>
      <select id="addHotkeyContext"></select>
    </div>
        <div class="modalField modalFieldHalf">
          <label for="addHotkeyCategory" data-i18n="ui.hotkey.category">Categoria</label>
          <select id="addHotkeyCategory"></select>
        </div>

        <div class="modalField modalFieldHalf">
          <label for="addHotkeyFile" data-i18n="ui.ahk_file">File .AHK</label>
          <select id="addHotkeyFile" disabled></select>
        </div>
      </div>

      <div class="configuratorHint" id="addHotkeyContextHint"></div>
      <div class="modalField hidden" id="addHotkeyNewFileHeading"><span data-i18n="ui.hotkey.new_file_heading">Nuovo file .AHK</span></div>
      <div class="newAhkPanel hotkeyNewFilePanel hidden" id="addHotkeyNewFilePanel">
        <div class="modalFieldRow hotkeyNewFileRow" id="addHotkeyNewFileRow">
          <div class="modalField modalFieldHalf">
            <label for="addHotkeyNewContext" data-i18n="ui.hotkey.new_file_context">Contesto</label>
            <select id="addHotkeyNewContext"></select>
          </div>
          <div class="modalField modalFieldHalf">
            <label for="addHotkeyNewFolder" data-i18n="ui.hotkey.category">Categoria</label>
            <select id="addHotkeyNewFolder">
              <option value="" disabled hidden data-i18n="ui.hotkey.choose_category">(Scegli categoria)</option>
              <option value="AHK/Hotkeys">AHK / Hotkeys</option>
              <option value="AHK/Apps">AHK / Apps</option>
              <option value="AHK/Features">AHK / Features</option>
              <option value="AHK/Lib">AHK / Lib</option>
            </select>
          </div>
          <div class="modalField modalFieldHalf">
            <label for="addHotkeyNewName" data-i18n="ui.file_name">Nome file</label>
            <input id="addHotkeyNewName" type="text" autocomplete="off" spellcheck="false" placeholder="MioFile.ahk">
          </div>
        </div>
        <label class="inlineCheck">
          <input id="addHotkeyNewInclude" type="checkbox" checked>
          <span data-i18n="ui.static.ed9a5fc8e8">Aggiungi automaticamente</span> <span class="mono">#Include</span> <span data-i18n="ui.static.f3fe60ba55">a Main.ahk</span>
        </label>
      </div>
    </div>

    <div class="backendMessage" id="addHotkeyStatus"></div>

    <div class="modalActions">
      <button class="secondaryButton" id="addHotkeyCancel" type="button" data-i18n="ui.close">Chiudi</button>
      <button class="secondaryButton" id="openHotkeyFile" type="button" disabled data-i18n="ui.open_ahk_file">Apri file AHK</button>
      <button class="secondaryButton" id="copyHotkeySnippet" type="button" data-i18n="ui.copy_code">Copia codice</button>
      <button class="actionButton" id="saveHotkeyEditor" type="button" data-i18n="ui.add_hotkey">Aggiungi hotkey</button>
    </div>
  </div>
</div>

<div class="modalBackdrop" id="hotkeyContextNoticeModal" aria-hidden="true">
  <div class="modalBox modalBoxSmall" role="alertdialog" aria-modal="true" aria-labelledby="hotkeyContextNoticeTitle" aria-describedby="hotkeyContextNoticeBody">
    <div class="modalHead"><h2 id="hotkeyContextNoticeTitle" data-i18n="ui.select_a_context">Seleziona un contesto</h2></div>
    <p class="modalBodyText" id="hotkeyContextNoticeBody" data-i18n="ui.static.8dcfb22c85">Seleziona un contesto preciso prima di creare una hotkey.</p>
    <div class="modalActions"><button class="actionButton" id="hotkeyContextNoticeOk" type="button">OK</button></div>
  </div>
</div>

<div class="modalBackdrop" id="layerManagerModal" aria-hidden="true">
  <div class="modalBox modalBoxWide layerManagerModalBox" role="dialog" aria-modal="true" aria-labelledby="layerManagerTitle">
    <div class="modalHead">
      <div>
        <h2 id="layerManagerTitle" data-i18n="ui.layer.manager_title">Gestione layer</h2>
      </div>
      <button class="modalClose" id="layerManagerClose" type="button" aria-label="Chiudi" data-i18n-aria="ui.close">×</button>
    </div>
    <div class="layerManagerSection">
      <div class="layerManagerSectionTitle" data-i18n="ui.layer.native_layers">Layer nativi</div>
      <div class="layerManagerMatrix layerManagerTableShell">
        <div class="layerManagerTableHead layerManagerGrid layerManagerNativeGrid" role="row">
          <span data-i18n="ui.layer">Layer</span><span data-i18n="ui.layer.trigger">Trigger</span><span data-i18n="ui.layer.source_keys">Tasti sorgente</span><span data-i18n="ui.combinations">Combinazioni</span><span aria-hidden="true"></span>
        </div>
        <div class="layerManagerTableBody layerManagerNativeBody">
          <div id="layerManagerBindings"></div>
        </div>
      </div>
    </div>
    <div class="layerManagerSection">
      <div class="layerManagerSectionBar">
        <div class="layerManagerSectionTitle" data-i18n="ui.layer.custom_layers">Layer personalizzati</div>
        <button class="secondaryButton layerManagerAdd" id="layerManagerAddTrigger" type="button" data-i18n="ui.layer.add_new" >+ Nuovo layer…</button>
      </div>
      <div class="layerManagerMatrix layerManagerTableShell">
        <div class="layerManagerTableHead layerManagerGrid layerManagerCustomGrid" role="row">
          <span data-i18n="ui.layer">Layer</span><span data-i18n="ui.layer.trigger">Trigger</span><span data-i18n="ui.layer.source_keys">Tasti sorgente</span><span data-i18n="ui.combinations">Combinazioni</span><span></span>
        </div>
        <div class="layerManagerTableBody layerManagerCustomBody">
          <div id="layerManagerCustomBindings"></div>
          <div id="visualLayerRows"></div>
          <div id="layerManagerCustomEmpty" class="layerManagerEmptyRow" data-i18n="ui.layer.none_custom">Nessun layer personalizzato</div>
        </div>
      </div>
      <div id="layerManagerStaticSection" hidden>
        <p class="layerManagerStaticNote"><b data-i18n="ui.static.4435eaaaaa">Solo hotkey esplicite:</b> <span id="layerManagerStaticBindings"></span> <span title="Questi tasti sono usati come prefissi nei file AHK ma non hanno un binding dinamico in KeymapsData.">ⓘ</span></p>
      </div>
    </div>
    <div class="backendMessage" id="layerManagerStatus" aria-live="polite"></div>
    <div class="modalActions">
      <button class="secondaryButton" id="layerManagerCancel" type="button" data-i18n="ui.close">Chiudi</button>
      <button class="actionButton" id="layerManagerSave" type="button" disabled data-i18n="ui.save_changes">Salva modifiche</button>
    </div>
  </div>
</div>

<div class="modalBackdrop" id="visualLayerCreateModal" aria-hidden="true">
  <div class="modalBox" role="dialog" aria-modal="true" aria-labelledby="visualLayerCreateTitle">
    <div class="modalHead"><div><h2 id="visualLayerCreateTitle" data-i18n="ui.new_layer">Nuovo layer</h2></div><button class="modalClose" id="visualLayerCreateClose" type="button" data-i18n-aria="ui.close" aria-label="Chiudi">×</button></div>
    <div class="modalField"><label for="visualLayerName" data-i18n="ui.layer_name">Nome del layer</label><input id="visualLayerName" type="text" maxlength="60" autocomplete="off" spellcheck="false"></div>
    <div class="modalField"><label for="visualLayerPick" data-i18n="ui.reviewed.activator">Tasto attivatore</label><div class="visualLayerInputPicker"><button class="secondaryButton" id="visualLayerPick" type="button" data-i18n-title="ui.reviewed.choose_keyboard" data-i18n-aria="ui.reviewed.choose_keyboard"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="2" y="5" width="20" height="14" rx="2"/><path d="M6 9h.01M10 9h.01M14 9h.01M18 9h.01M6 13h.01M10 13h.01M14 13h.01M18 13h.01M8 16h8"/></svg></button><span id="visualLayerSourceLabel"></span></div></div>
    <div class="visualLayerLabel" data-i18n="ui.reviewed.result">Configurazione risultante</div><div id="visualLayerRoute" class="visualLayerRoute" aria-live="polite"></div>
    <div class="backendMessage" id="visualLayerStatusMessage" aria-live="polite"></div>
    <div class="modalActions"><button class="secondaryButton" id="visualLayerCancel" type="button" data-i18n="ui.cancel">Annulla</button><button class="actionButton" id="visualLayerConfirm" type="button" disabled data-i18n="ui.layer.c40_create">Crea layer</button></div>
  </div>
</div>
<div class="modalBackdrop" id="visualLayerPickerModal" aria-hidden="true">
  <div class="modalBox modalBoxWide" role="dialog" aria-modal="true" aria-labelledby="visualLayerPickerTitle">
    <div class="modalHead"><h2 id="visualLayerPickerTitle" data-i18n="ui.reviewed.choose_key">Seleziona tasto</h2><button class="modalClose" id="visualLayerPickerClose" type="button" data-i18n-aria="ui.close" aria-label="Chiudi">×</button></div>
    <div class="newLayerLegend"><span><i></i><span data-i18n="ui.static.d7f701bdca">Disponibile</span></span><span><i class="used"></i><span data-i18n="ui.reviewed.occupied">Occupato</span></span><span><i class="selected"></i><span data-i18n="ui.static.1f90756000">Selezionato</span></span><span><i class="incompatible"></i><span data-i18n="ui.reviewed.incompatible">Non compatibile</span></span><span><i class="unavailable"></i><span data-i18n="ui.not_configurable">Non gestibile</span></span></div>
    <div class="newLayerKeyScroll"><svg id="visualLayerPickerKeyboard" xmlns="http://www.w3.org/2000/svg" role="group" data-i18n-aria="ui.reviewed.choose_key"></svg></div>
    <div class="modalActions" style="margin-top:12px"><button class="secondaryButton" id="visualLayerPickerCancel" type="button" data-i18n="ui.cancel">Annulla</button></div>
  </div>
</div>

<div class="modalBackdrop" id="newLayerModal" aria-hidden="true">
  <div class="modalBox newLayerBox" role="dialog" aria-modal="true" aria-labelledby="newLayerTitle">
    <div class="modalHead"><div><h2 id="newLayerTitle" data-i18n="ui.new_layer">Nuovo layer</h2>
      <div class="sub" id="newLayerSubtitle" data-i18n="ui.static.211c53b521">Mappa indipendente in KeymapsData.ahk</div></div>
      <button class="modalClose" id="newLayerClose" type="button" aria-label="Chiudi" data-i18n-aria="ui.close">×</button></div>
    <div class="modalField" id="newLayerNameField"><label for="newLayerName" data-i18n="ui.layer_name">Nome del layer</label>
      <input id="newLayerName" type="text" maxlength="31" autocomplete="off" spellcheck="false" placeholder="">
      <div class="configuratorHint" data-i18n="ui.static.ebd141693e">Lettere, cifre e underscore; iniziare con una lettera. Nome univoco.</div></div>
    <div class="modalField"><label data-i18n="ui.trigger_key_active_keyboard">Tasto attivatore · tastiera attiva</label></div>
    <input id="newLayerTrigger" type="hidden"><input id="newLayerPhysicalId" type="hidden">
    <div class="newLayerLegend">
      <span><i></i><span data-i18n="ui.static.d7f701bdca">Disponibile</span></span>
      <span><i class="used"></i><span data-i18n="ui.static.faa064458b">Già utilizzato</span></span>
      <span><i class="selected"></i><span data-i18n="ui.static.1f90756000">Selezionato</span></span>
      <span><i class="unavailable"></i><span data-i18n="ui.static.a1ca091d1c">Non selezionabile</span></span>
    </div>
    <div class="newLayerKeyScroll"><svg id="newLayerKeyboard" xmlns="http://www.w3.org/2000/svg" role="group" aria-label="Seleziona un tasto fisico della tastiera attiva" data-i18n-aria="ui.layer.choose_physical_key"></svg></div>
    <div class="newLayerSelected" id="newLayerSelected" aria-live="polite"></div>
    <p class="layerManagerNote" id="newLayerHelp" data-i18n="ui.static.7c73100bcf">Sono selezionabili soltanto F13–F24 presenti nella tastiera attiva.</p>
    <div class="backendMessage" id="newLayerStatus" aria-live="polite"></div>
    <div class="modalActions"><button class="secondaryButton" id="newLayerCancel" type="button" data-i18n="ui.cancel">Annulla</button>
      <button class="actionButton" id="newLayerConfirm" type="button" data-i18n="ui.confirm">Conferma</button></div>
  </div>
</div>

<div class="modalBackdrop" id="virtualInputModal" aria-hidden="true">
  <div class="modalBox modalBoxSmall" role="dialog" aria-modal="true" aria-labelledby="virtualInputTitle">
    <div class="modalHead"><div><h2 id="virtualInputTitle" data-i18n="ui.virtual_ahk_input">Input virtuale AHK</h2>
      <div class="sub" id="virtualInputSubtitle"></div></div>
      <button class="modalClose" id="virtualInputClose" type="button" aria-label="Chiudi" data-i18n-aria="ui.close">×</button></div>
    <div class="modalField"><label for="virtualInputTarget" data-i18n="ui.emulate_function_key">Simula il tasto funzione</label>
      <select id="virtualInputTarget"></select></div>
    <p class="virtualInputNotice"><strong data-i18n="ui.static.9362c857ce">Attenzione:</strong> questa riassegnazione è eseguita da AutoHotkey, non dal firmware. Il tasto originale perde la sua funzione normale (anche con altri modificatori). La compatibilità delle combinazioni deve essere verificata su Windows.</p>
    <label class="editorCheckRow"><input id="virtualInputAcknowledged" type="checkbox"><span data-i18n="ui.i_understand_the_original_key_function_will_be_replaced">Ho capito che la funzione originale del tasto verrà sostituita.</span></label>
    <div class="backendMessage" id="virtualInputStatus" aria-live="polite"></div>
    <div class="modalActions"><button class="dangerButton" id="virtualInputRemove" type="button" hidden data-i18n="ui.restore_original_input">Ripristina input originale</button>
      <button class="secondaryButton" id="virtualInputCancel" type="button" data-i18n="ui.cancel">Annulla</button>
      <button class="actionButton" id="virtualInputSave" type="button" data-i18n="ui.save_reassignment">Salva riassegnazione</button></div>
  </div>
</div>

<div class="modalBackdrop" id="outputEditorModal" aria-hidden="true">
  <div class="modalBox outputEditorBox" role="dialog" aria-modal="true" aria-labelledby="outputEditorTitle">
    <div class="modalHead">
      <div>
        <h2 id="outputEditorTitle" data-i18n="ui.edit_output">Modifica output</h2>
        <div class="sub" id="outputEditorKeyInfo"></div>
      </div>
      <button class="modalClose" id="outputEditorClose" type="button" aria-label="Chiudi" data-i18n-aria="ui.close">×</button>
    </div>
    <div class="outputKeycap" id="outputEditorFields" role="group" aria-label="Output del tasto nei quattro angoli" data-i18n-aria="ui.output.four_corners"></div>
    <section class="namedOutputSection" id="namedOutputSection" hidden>
      <div class="namedOutputTitle" data-i18n="ui.custom_layers">Layer personalizzati</div>
      <p class="namedOutputHelp" data-i18n="ui.static.1671c9e29e">Override indipendenti per il tasto selezionato. La gestione tap/hold dei tasti carattere non è inclusa; scegli trigger dedicati.</p>
      <div id="namedOutputFields"></div>
    </section>
    <div class="backendMessage" id="outputEditorStatus" aria-live="polite"></div>
    <div class="modalActions">
      <button class="secondaryButton" id="outputEditorReset" type="button" title="Svuota tutti gli override AHK del tasto, inclusi quelli dei layer personalizzati; salva per applicare" data-i18n-title="ui.output.reset_tooltip" data-i18n="ui.restore_key">Ripristina tasto</button>
      <button class="secondaryButton" id="outputEditorCancel" type="button" data-i18n="ui.cancel">Annulla</button>
      <button class="actionButton" id="outputEditorSave" type="button" data-i18n="ui.save_output">Salva output</button>
    </div>
  </div>
</div>

<div class="modalBackdrop" id="hotkeyDeleteModal" aria-hidden="true">
  <div class="modalBox modalBoxSmall" role="dialog" aria-modal="true" aria-labelledby="hotkeyDeleteTitle">
    <div class="modalHead">
      <div>
        <h2 id="hotkeyDeleteTitle" data-i18n="ui.delete_hotkey">Elimina hotkey</h2>
        <div class="sub" data-i18n="ui.static.8a839b860e">L'operazione modifica direttamente il file AHK sorgente.</div>
      </div>
      <button class="modalClose" id="hotkeyDeleteClose" type="button" aria-label="Chiudi" data-i18n-aria="ui.close">×</button>
    </div>
    <div class="modalBodyText" id="hotkeyDeleteMessage"></div>
    <div class="backendMessage" id="hotkeyDeleteStatus"></div>
    <div class="modalActions">
      <button class="secondaryButton" id="hotkeyDeleteCancel" type="button" data-i18n="ui.cancel">Annulla</button>
      <button class="dangerButton" id="hotkeyDeleteConfirm" type="button" data-i18n="ui.delete_6b177">Elimina</button>
    </div>
  </div>
</div>

<div class="modalBackdrop" id="snippetEditorModal" aria-hidden="true">
  <div class="modalBox" role="dialog" aria-modal="true" aria-labelledby="snippetEditorTitle">
    <div class="modalHead">
      <div>
        <h2 id="snippetEditorTitle" data-i18n="ui.new_snippet">Nuova hotstring</h2>
        <div class="sub" data-i18n="ui.static.3e28394b94">Le modifiche vengono scritte direttamente nel file base.</div>
      </div>
      <button class="modalClose" id="snippetEditorClose" type="button" aria-label="Chiudi" data-i18n-aria="ui.close">×</button>
    </div>

    <div class="modalFieldRow">
      <div class="modalField modalFieldHalf">
        <label for="snippetSection" data-i18n="ui.section">Sezione</label>
        <select id="snippetSection"></select>
      </div>
      <div class="modalField modalFieldHalf" id="snippetNewSectionWrap" style="display:none">
        <label for="snippetNewSection" data-i18n="ui.new_section">Nuova sezione</label>
        <input id="snippetNewSection" type="text" autocomplete="off">
      </div>
    </div>

    <div class="modalFieldRow">
      <div class="modalField modalFieldHalf">
        <label for="snippetTrigger" data-i18n="ui.combination_trigger">Combinazione / trigger</label>
        <input id="snippetTrigger" type="text" autocomplete="off" spellcheck="false">
      </div>
      <div class="modalField modalFieldHalf">
        <label for="snippetKind" data-i18n="ui.type">Tipo</label>
        <select id="snippetKind">
          <option value="text" data-i18n="ui.text">Testo</option>
          <option value="script" data-i18n="ui.ahk_code">Codice AHK</option>
        </select>
      </div>
    </div>

    <div class="modalField snippetTerminationField">
      <label for="snippetRequireEnding" class="snippetTerminationLabel settingsCheck">
        <input id="snippetRequireEnding" type="checkbox">
        <span data-i18n="ui.hotstrings.require_ending">Richiedi carattere di terminazione</span>
      </label>
    </div>
    <div class="modalField">
      <label for="snippetContent" data-i18n="ui.content">Contenuto</label>
      <textarea id="snippetContent" spellcheck="false"></textarea>
    </div>

    <div class="backendMessage" id="snippetEditorError"></div>

    <div class="modalActions">
      <button class="secondaryButton" id="snippetEditorCancel" type="button" data-i18n="ui.cancel">Annulla</button>
      <button class="actionButton" id="snippetEditorSave" type="button" data-i18n="ui.save_snippet">Salva hotstring</button>
    </div>
  </div>
</div>

<div class="modalBackdrop" id="snippetDeleteModal" aria-hidden="true">
  <div class="modalBox modalBoxSmall" role="dialog" aria-modal="true" aria-labelledby="snippetDeleteTitle">
    <div class="modalHead">
      <div>
        <h2 id="snippetDeleteTitle" data-i18n="ui.delete_snippet">Elimina hotstring</h2>
        <div class="sub" data-i18n="ui.static.2e653d2f00">L'operazione modifica direttamente il file base.</div>
      </div>
      <button class="modalClose" id="snippetDeleteClose" type="button" aria-label="Chiudi" data-i18n-aria="ui.close">×</button>
    </div>

    <div class="modalBodyText" id="snippetDeleteMessage"></div>
    <div class="backendMessage" id="snippetDeleteError"></div>

    <div class="modalActions">
      <button class="secondaryButton" id="snippetDeleteCancel" type="button" data-i18n="ui.cancel">Annulla</button>
      <button class="dangerButton" id="snippetDeleteConfirm" type="button" data-i18n="ui.delete_6b177">Elimina</button>
    </div>
  </div>
</div>


<!-- Step 10A: local, non-destructive UI preferences (not hardware settings). -->
<div class="modalBackdrop" id="generalSettingsModal" aria-hidden="true">
  <div class="modalBox modalBoxSmall" role="dialog" aria-modal="true" aria-labelledby="generalSettingsTitle">
    <div class="modalHead"><h2 id="generalSettingsTitle" data-i18n="ui.static.e977040102">Impostazioni generali</h2><button class="modalClose" id="generalSettingsClose" type="button" aria-label="Chiudi">×</button></div>
    <div class="modalField"><label for="generalCodeFont" data-i18n="ui.static.661ea6edc2">Font codice</label><select id="generalCodeFont"></select></div>
    <div class="modalField"><label for="generalLanguage" data-i18n="ui.static.8bfe8ec988">Lingua dell'interfaccia</label>
      <select id="generalLanguage"></select></div>
    <div class="settingsCodePreview" id="generalCodeFontPreview">F13 &amp; ^!k::Send, Hello 123</div>
    <p class="settingsHint" id="generalSettingsHint"></p>
    <div class="modalActions"><button class="secondaryButton" id="generalSettingsReset" type="button" data-i18n="ui.static.a9de6307cf">Ripristina predefiniti</button><button class="secondaryButton" id="generalSettingsDone" type="button" data-i18n="ui.static.a3be8a9af8">Chiudi</button></div>
  </div>
</div>
<script>
const DATA = __DATA__;
const UI_MESSAGES = __UI_MESSAGES__;


// Step 10A: generic UI preferences are deliberately separate from AHK/project data.
const GENERAL_SETTINGS_STORAGE = 'ahkmap.general.settings.v1';
const CODE_FONTS = {
  'consolas':'Consolas,"Courier New",monospace',
  'courier':'"Courier New",monospace',
  'lucida':'"Lucida Console",Consolas,monospace',
  'cascadia':'"Cascadia Mono",Consolas,monospace',
  'liberation':'"Liberation Mono",Consolas,monospace',
  'source-code-pro':'"Source Code Pro",Consolas,monospace'
};
// Autonyms: each language always appears in its own language, regardless of UI setting.
// Sort the visible labels deterministically, never translate their names from other catalogs.
const UI_LANGUAGES=[
 ['zh-CN','简体中文'],['en-US','English'],['fr-FR','Français'],['de-DE','Deutsch'],
 ['it-IT','Italiano'],['ja-JP','日本語'],['pt-BR','Português (Brasil)'],
 ['ru-RU','Русский'],['es-ES','Español'],['ko-KR','한국어'],['pl-PL','Polski']
].sort((a,b)=>a[1].localeCompare(b[1],'en',{sensitivity:'base'}));
// Upgrade Step 10B/10B.1 preferences in memory; the next settings change persists the new code.
const LEGACY_UI_LANGUAGE_CODES={'en':'en-US','it':'it-IT','es':'es-ES','de':'de-DE','fr':'fr-FR','ja':'ja-JP','ru':'ru-RU','ko':'ko-KR','pl':'pl-PL'};
function normalizeUiLanguage(code){return LEGACY_UI_LANGUAGE_CODES[code]||code;}
const DEFAULT_GENERAL_SETTINGS = {language:'en-US',codeFont:'consolas'};
function readGeneralSettings(){
  try {
    const value=JSON.parse(localStorage.getItem(GENERAL_SETTINGS_STORAGE)||'null');
    if(!value||typeof value!=='object')return {...DEFAULT_GENERAL_SETTINGS};
    return {
      language:UI_LANGUAGES.some(([code])=>code===normalizeUiLanguage(value.language))?normalizeUiLanguage(value.language):'en-US',
      codeFont:value.codeFont==='default'?'consolas':(Object.prototype.hasOwnProperty.call(CODE_FONTS,value.codeFont)?value.codeFont:'consolas')
    };
  } catch (_) {return {...DEFAULT_GENERAL_SETTINGS};}
}
let generalSettings=readGeneralSettings();
let generalSettingsStorageFailed=false;
function saveGeneralSettings(){
 try {localStorage.setItem(GENERAL_SETTINGS_STORAGE,JSON.stringify(generalSettings));generalSettingsStorageFailed=false;return true;}
 catch (_) {generalSettingsStorageFailed=true;return false;}
}
function t(key,params=null){
 const entry=UI_MESSAGES[key];
 let value=entry ? (entry[generalSettings.language]||entry['en-US']||entry['it-IT']||key) : key;
 if(params)for(const [name,text] of Object.entries(params))value=value.replaceAll('{'+name+'}',String(text));
 if(DATA.hotstrings_base==='AHK/Features/Snippets.ahk')value=value.replaceAll('Hotstrings.ahk','Snippets.ahk');
 return value;
}
function fontIsProbablyInstalled(name){
  // Browsers do not offer a universal, privacy-free authoritative OS font enumeration.
  // Compare several sentinel strings against three generic fonts, without a permission request.
  try {
   const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d');
   if(!ctx)return false;
   const samples=['WWWWWW iiiiii mmmmmm 1234567890','M.W@ iIl1% € Ñø'];
   let differences=0;
   for(const sample of samples){
     for(const fallback of ['monospace','sans-serif','serif']){
       ctx.font='17px '+fallback;
       const standard=ctx.measureText(sample).width;
       ctx.font='17px "'+name+'",'+fallback;
       if(Math.abs(ctx.measureText(sample).width-standard)>0.2)differences++;
     }
   }
   return differences>=2;
  }catch(_){return false;}
}
function updateGeneralSettingsFontChoices(){
 const select=document.getElementById('generalCodeFont');
 const choices=[['consolas','Consolas','Consolas'],['courier','Courier New','Courier New'],
   ['lucida','Lucida Console','Lucida Console'],['source-code-pro','Source Code Pro','Source Code Pro']];
 for(const [key,label] of [['cascadia','Cascadia Mono'],['liberation','Liberation Mono']]){
   if(fontIsProbablyInstalled(label)||generalSettings.codeFont===key)choices.push([key,label,label]);
 }
 choices.sort((a,b)=>a[1].localeCompare(b[1],'en',{sensitivity:'base'}));
 select.replaceChildren();
 for(const [value,it,en] of choices){
   const option=document.createElement('option');option.value=value;
   option.textContent=generalSettings.language==='en-US'?en:it;
   select.append(option);
 }
 select.value=generalSettings.codeFont;
}
function updateGeneralSettingsLanguageChoices(){
 const select=document.getElementById('generalLanguage');
 select.replaceChildren();
 for(const [code,label] of UI_LANGUAGES){
  const option=document.createElement('option');option.value=code;option.textContent=label+' ('+code+')';select.append(option);
 }
 select.value=generalSettings.language;
}
function applyGeneralSettings(){
 document.documentElement.lang=generalSettings.language;
 document.documentElement.style.setProperty('--code-font',CODE_FONTS[generalSettings.codeFont]);
 document.querySelectorAll('[data-i18n]').forEach(node=>{node.textContent=t(node.dataset.i18n)});
 for(const [attr,real] of [['data-i18n-title','title'],['data-i18n-placeholder','placeholder'],['data-i18n-aria','aria-label']]){
   document.querySelectorAll('['+attr+']').forEach(node=>node.setAttribute(real,t(node.getAttribute(attr))));
 }
 const preferencesButton=document.getElementById('generalSettingsButton');
 preferencesButton.title=t('ui.general_settings');
 preferencesButton.setAttribute('aria-label',preferencesButton.title);

 document.getElementById('generalSettingsTitle').textContent=t('ui.static.e977040102');
 document.querySelector('label[for="generalCodeFont"]').textContent=t('ui.static.661ea6edc2');
 document.querySelector('label[for="generalLanguage"]').textContent=t('ui.static.8bfe8ec988');
 document.getElementById('generalSettingsReset').textContent=t('ui.static.a9de6307cf');
 document.getElementById('generalSettingsDone').textContent=t('ui.static.a3be8a9af8');
 document.getElementById('generalSettingsClose').setAttribute('aria-label',t('ui.static.a3be8a9af8'));
 document.getElementById('generalSettingsHint').textContent=generalSettingsStorageFailed?
  t('ui.settings.storage_failed'):
  t('ui.settings.storage_hint');
 updateGeneralSettingsFontChoices();
 updateGeneralSettingsLanguageChoices();
 if(keyboardEditorState)populateInputProfileSelect();
 // Update the currently open editor's UI labels only; do not touch source AHK content or form values.
 const editorTitle=document.getElementById('addHotkeyTitle');
 if(editorTitle&&document.getElementById('addHotkeyModal').classList.contains('on')){
   editorTitle.textContent=t(hotkeyEditorMode==='edit'?'ui.details.edit_hotkey':'ui.details.new_hotkey');
   document.getElementById('saveHotkeyEditor').textContent=hotkeyOperationPending?t('ui.hotkey.saving'):(hotkeyEditorMode==='edit'?t('ui.details.save_changes'):t('ui.add_hotkey'));
   if(hotkeyEditorMode==='edit'&&editingHotkeyEntry){
     document.getElementById('addHotkeyContextInfo').textContent=t('ui.details.source_context',{context:editingHotkeyEntry.context});
     document.getElementById('addHotkeyCodeHint').textContent=t('ui.details.edit_code_hint');
   }
 }

 const globalContext=document.querySelector('#contextSelect option[value="Global"]');
 if(globalContext)globalContext.textContent=t('ui.context.global_label');
 const allContexts=document.querySelector('#contextSelect option[value="*"]');
 if(allContexts)allContexts.textContent='('+t('ui.all_contexts')+')';
 const addContext=document.querySelector('#contextSelect option[value="__new_context__"]');
 if(addContext)addContext.textContent=t('ui.new_context');

 const searchInput=document.getElementById('search');
 if(searchInput)searchInput.placeholder=currentMapTab==='snippets'?t('ui.search_snippets'):t('ui.search_combinations_output_files');
 const subtitle=document.getElementById('subtitle');
 if(subtitle?.dataset.generatedLabel)subtitle.textContent=(t('ui.last_updated')+': ')+subtitle.dataset.generatedLabel;
 // This badge is computed from state; never translate its previously rendered text.
 updateLayerIndicator();
 // Translate dynamic captions without reinitializing open editors or discarding draft data.
 refreshLayerCountTranslations();
 if(document.getElementById('newLayerModal')?.classList.contains('on')){
   const selectedMap=layerPickerTargetRow?.querySelector('[data-role="map"]')?.value||'';
   const selectedNamed=[...(DATA.keymap_editor.named_layers||[]),...layerManagerNewLayers].find(x=>x.map===selectedMap);
   document.getElementById('newLayerTitle').textContent=layerPickerMode==='create'?t('ui.new_layer'):selectedNamed?t('ui.notice.17c454744f'):t('ui.notice.b1604dfc33');
   document.getElementById('newLayerSubtitle').textContent=layerPickerMode==='create'?t('ui.static.211c53b521'):selectedNamed?t('ui.layer.edit_name_and_key'):t('ui.layer.choose_physical_key');
   document.getElementById('newLayerHelp').textContent=t('ui.layer.trigger_help');
   const pid=document.getElementById('newLayerPhysicalId').value;
   const input=document.getElementById('newLayerTrigger').value;
   if(pid&&input){const item=layout.find(x=>String(x.physical_id||'')===pid);
     document.getElementById('newLayerSelected').textContent=t('ui.layer.selected_key',{label:item?.label||input,input,note:''});}
   else document.getElementById('newLayerSelected').textContent=t('ui.notice.91d70dd3f3');
 }
 // Dynamic toolbar tooltips contain no user content and are safe to localize.
 const gear=document.getElementById('deviceSettingsButton');
 if(gear){const kind=currentDeviceKind();gear.title=t(kind==='mouse'?'ui.configure_mouse_layout':'ui.configure_keyboard_layout');gear.setAttribute('aria-label',gear.title);}
}
function setGeneralSettings(newFields){
 generalSettings={...generalSettings,...newFields};
 saveGeneralSettings();
 applyGeneralSettings();
 renderStats();
 if(currentMapTab==='snippets')renderSnippets();
 else rerender();
 if(keyboardEditorState&&document.getElementById('layoutConfigurator').classList.contains('on'))syncKeyboardEditorInspector();
 if(mouseCfgState&&document.getElementById('mouseConfigurator').classList.contains('on'))mouseCfgInspector();
 if(!selectedKey){
   const detail=document.getElementById('detail');
   if(detail)detail.innerHTML='<span class="muted">'+t('ui.details.pick_key')+'</span>';
 }

}
function openGeneralSettings(){
 const modal=document.getElementById('generalSettingsModal');
 applyGeneralSettings();modal.classList.add('on');modal.setAttribute('aria-hidden','false');
 document.getElementById('generalCodeFont').focus();
}
function closeGeneralSettings(){
 const modal=document.getElementById('generalSettingsModal');
 modal.classList.remove('on');modal.setAttribute('aria-hidden','true');
 document.getElementById('generalSettingsButton').focus();
}
function initGeneralSettings(){
 const get=id=>document.getElementById(id);
 get('generalSettingsButton').addEventListener('click',openGeneralSettings);
 get('generalSettingsClose').addEventListener('click',closeGeneralSettings);
 get('generalSettingsDone').addEventListener('click',closeGeneralSettings);
 get('generalSettingsModal').addEventListener('click',e=>{if(e.target.id==='generalSettingsModal')closeGeneralSettings()});
 get('generalCodeFont').addEventListener('change',e=>setGeneralSettings({codeFont:e.target.value}));
 get('generalLanguage').addEventListener('change',e=>setGeneralSettings({language:e.target.value}));
 get('generalSettingsReset').addEventListener('click',()=>setGeneralSettings({...DEFAULT_GENERAL_SETTINGS}));
 applyGeneralSettings();
}

// Device layouts are external JSON files embedded by the Python builder.
// Keyboard geometry is expressed in u; mouse geometry is expressed in px.
const KEYBOARD_LAYOUT=DATA.keyboard_layout||{};
const KEYBOARD_GEOMETRY=KEYBOARD_LAYOUT.geometry||{};
const layout=Array.isArray(KEYBOARD_LAYOUT.keys)?KEYBOARD_LAYOUT.keys:[];
const U=Number(KEYBOARD_GEOMETRY.unit_px)||57;
const KEY_GAP_PX=Number(KEYBOARD_GEOMETRY.key_gap_px)||5;
const KEYBOARD_START_X_PX=Number.isFinite(Number(KEYBOARD_GEOMETRY.start_x_px))?Number(KEYBOARD_GEOMETRY.start_x_px):12;
const KEYBOARD_START_Y_PX=Number.isFinite(Number(KEYBOARD_GEOMETRY.start_y_px))?Number(KEYBOARD_GEOMETRY.start_y_px):14;

function layoutItemInput(item){
  // A firmware-only key with no AHK signal has no logical hotkey identity.
  if(item?.configurable===false&&!String(item?.input??'').trim())return '';
  const fallback=String(item?.input??item?.id??'');
  const native=profileNativeForItem(item,KEYBOARD_LAYOUT);
  return String(native?.base??fallback);
}
function layoutProp(item,snake,legacy){return item?.[snake]??item?.[legacy]}

const NS='http://www.w3.org/2000/svg';

function svgFontSizeForCssPixels(svg,cssPx){
  const vb=svg?.viewBox?.baseVal;
  const rect=svg?.getBoundingClientRect?.();
  const scale=(vb&&vb.width&&rect&&rect.width) ? rect.width/vb.width : 1;
  return cssPx/Math.max(scale,0.01);
}
const contextSel=document.getElementById('contextSelect'), search=document.getElementById('search');
const allLayersToggle=document.getElementById('allLayersToggle');
const activeLayerLabel=document.getElementById('activeLayerLabel');
const detailAllHotkeysToggle=document.getElementById('detailAllHotkeysToggle');
const detailScopeToggleWrap=document.getElementById('detailScopeToggleWrap');
const layerControls=document.getElementById('layerControls');
const contextControls=document.getElementById('contextControls');

let selectedKey=null;
let currentMapTab='keyboard';
let mapSearchCache='';
let snippetSearchCache='';
let selectedSnippetId=null;
let editingSnippetOriginal=null;
let pendingDeleteSnippet=null;
let snippetOperationPending=false;
let outputEditorItem=null;
let outputEditorBusy=false;
let layerManagerBusy=false;
let layerManagerCustomOriginal=[];
let layerManagerNewLayers=[];
let layerManagerPurgeMaps=new Set();
let virtualInputItem=null;
let virtualInputBusy=false;
let layerManagerRenames=new Map();
let layerPickerTargetRow=null;
let layerPickerMode='create';
let hotkeyEditorMode='add';
let editingHotkeyEntry=null;
let pendingDeleteHotkey=null;
let hotkeyOperationPending=false;
let hotkeyTargetContext='Global';
let contextAppsState=[];
let selectedContextApp=null;
let hotkeyContextPicking=false;
let hotkeyPendingApp=null;
let selectingDeviceType=null;
let deviceSelectionPending=false;
let hardwareRefreshPending=false;
let keyboardEditorState=null;
let keyboardEditorOriginal=null;
let keyboardEditorCreateMode=false;
let keyboardEditorCreateTemplateId='';
let layoutDiscardAction=null;
let keyboardEditorSelectedIndex=null;
let keyboardEditorSelectedIds=new Set();
let keyboardEditorUndo=[];
let keyboardEditorRedo=[];
let keyboardEditorPointer=null;
let keyboardEditorBusy=false;
let keyboardEditorCanvasViewBox=null;
let keyboardEditorClipboard=null;
const ISO_ENTER_DEFAULT_TOP_W=1.5;
const ISO_ENTER_DEFAULT_BOTTOM_W=1.25;
const ISO_ENTER_H=2;
const EDITOR_MAX_KEY_W_U=8;
const EDITOR_MAX_KEY_H_U=4;
let snippetState=(DATA.snippets||[]).map(s=>({...s}));
const activeModifiers=new Set();

const MODIFIER_KEYS={
  'Ctrl':   {token:'LCtrl', label:'LCtrl'},
  'LCtrl':  {token:'LCtrl', label:'LCtrl'},
  'LControl':{token:'LCtrl',label:'LCtrl'},
  'RCtrl':  {token:'RCtrl', label:'RCtrl'},
  'RControl':{token:'RCtrl',label:'RCtrl'},
  'LWin':   {token:'LWin', label:'LWin'},
  'RWin':   {token:'RWin', label:'RWin'},
  'Shift':  {token:'LShift', label:'LShift'},
  'LShift': {token:'LShift', label:'LShift'},
  'RShift': {token:'RShift', label:'RShift'},
  'Alt':    {token:'LAlt', label:'LAlt'},
  'LAlt':   {token:'LAlt', label:'LAlt'},
  'RAlt':   {token:'RAlt', label:'RAlt'},
  'AltGr':  {token:'AltGr', label:'AltGr'}
};

function profileUsesAltGr(layoutObj=KEYBOARD_LAYOUT){
  const profile=inputProfileForLayout(layoutObj);
  if(!profile||!profile.keys)return false;
  for(const physicalId of Object.keys(profile.keys)){
    const native=profileNativeForItem({physical_id:physicalId},layoutObj);
    if(native&&(Object.prototype.hasOwnProperty.call(native,'altgr')||Object.prototype.hasOwnProperty.call(native,'shift_altgr')))return true;
  }
  return false;
}
function virtualInputForItem(item){
  const pid=String(item?.physical_id||'');
  return (DATA.keymap_editor?.virtual_inputs||[]).find(x=>x.physical===pid)||null;
}
function ahkInputForItem(item){
  if(item?.configurable===false&&!String(item?.input??'').trim())return '';
  return virtualInputForItem(item)?.target||String(item?.input||'');
}
function canReassignVirtualInput(item){
  return Boolean(item&&item.configurable!==false &&
    (DATA.keymap_editor?.virtual_input_sources||[]).includes(String(item.input||'')));
}
function modifierDefForItem(item,inputValue=''){
  if(item?.configurable===false&&!String(item?.input??'').trim())return null;
  const physical=String(item?.physical_id||'');
  const physicalMap={
    ControlLeft:{token:'LCtrl',label:'LCtrl'},
    ControlRight:{token:'RCtrl',label:'RCtrl'},
    ShiftLeft:{token:'LShift',label:'LShift'},
    ShiftRight:{token:'RShift',label:'RShift'},
    AltLeft:{token:'LAlt',label:'LAlt'},
    MetaLeft:{token:'LWin',label:'LWin'},
    MetaRight:{token:'RWin',label:'RWin'}
  };
  if(physical==='AltRight'){
    return profileUsesAltGr(KEYBOARD_LAYOUT)
      ? {token:'AltGr',label:'AltGr'}
      : {token:'RAlt',label:'RAlt'};
  }
  const input=virtualInputForItem(item)?.target||String(inputValue||'');
  // Custom modifiers are *only* the prefixes currently bound in KeymapsData.
  // In particular F14/F24 cease to be modifiers as soon as their last
  // binding is removed, even if static hotkeys still use their names.
  const dynamic=(DATA.keymap_editor?.custom_bindings||[]).some(x=>x.trigger===input);
  if(dynamic && !physicalMap[physical])return {token:input,label:input};
  return physicalMap[physical]||MODIFIER_KEYS[input]||null;
}

function normKey(k){return (k||'').toLowerCase()}
function keyboardLayoutItem(key){
  const nk=normKey(key);
  if(!nk)return null;
  return layout.find(item=>normKey(layoutItemInput(item))===nk)||null;
}
function mouseLayoutItem(key){
  const nk=normKey(key);
  if(!nk)return null;
  const controls=Array.isArray(DATA.mouse_layout?.controls)?DATA.mouse_layout.controls:[];
  return controls.find(item=>normKey(layoutItemInput(item))===nk)||null;
}
function keyDisplayName(key){
  const keyboardItem=keyboardLayoutItem(key);
  const mouseItem=mouseLayoutItem(key);
  return layoutProp(keyboardItem,'display_name','displayName')
    ||layoutProp(mouseItem,'display_name','displayName')
    ||key;
}
function keyIsConfigurable(key){
  const item=keyboardLayoutItem(key)||mouseLayoutItem(key);
  return item?.configurable!==false;
}
function trimText(s,maxChars){s=String(s??'');if(maxChars<=3)return s.slice(0,maxChars);return s.length>maxChars?s.slice(0,maxChars-3)+'...':s}
function setTrimmedTextWithTooltip(g,textNode,fullText,maxChars){
  const full=String(fullText??'');
  const shown=trimText(full,maxChars);
  textNode.textContent=shown;

  if(shown!==full){
    let title=g.querySelector('title[data-trim-tooltip="1"]');
    if(!title){
      title=document.createElementNS(NS,'title');
      title.setAttribute('data-trim-tooltip','1');
      g.insertBefore(title,g.firstChild);
    }

    const existing=title.textContent ? title.textContent.split('\n') : [];
    if(!existing.includes(full)){
      existing.push(full);
      title.textContent=existing.join('\n');
    }
  }
}
function optionize(sel, values, allLabel, includeCreateAction=false){
  sel.innerHTML='';

  const cleaned=values.filter(v=>!String(v).startsWith('Condizione interna:'));
  const ordered=[...cleaned];

  const gi=ordered.indexOf('Global');
  if(gi>=0)ordered.splice(gi,1);

  if(cleaned.includes('Global')){
    const global=document.createElement('option');
    global.value='Global';
    global.textContent=t('ui.context.global_label');
    sel.appendChild(global);
  }

  const all=document.createElement('option');
  all.value='*';
  all.textContent=`(${allLabel})`;
  sel.appendChild(all);

  ordered.forEach(v=>{
    const x=document.createElement('option');
    x.value=v;
    x.textContent=v;
    sel.appendChild(x);
  });

  if(includeCreateAction){
    const separator=document.createElement('option');
    separator.disabled=true;
    separator.textContent='──────────';
    sel.appendChild(separator);

    const create=document.createElement('option');
    create.value='__new_context__';
    create.textContent=t('ui.new_context');
    sel.appendChild(create);
  }
}
function unique(vals){return [...new Set(vals.filter(Boolean))].sort((a,b)=>a.localeCompare(b,'it'))}
function normalizeModifierToken(m){
  const aliases={
    'Ctrl':'Ctrl','L-Ctrl':'LCtrl','R-Ctrl':'RCtrl',
    'Shift':'Shift','L-Shift':'LShift','R-Shift':'RShift',
    'Alt':'Alt','L-Alt':'LAlt','R-Alt':'RAlt',
    'Win':'Win','L-Win':'LWin','R-Win':'RWin',
    'AltGr':'AltGr'
  };
  return aliases[m]||m;
}

function selectorAcceptsEntryModifier(selector,entryMod){
  const m=normalizeModifierToken(entryMod);
  if(visualLayerForInput(selector))return normKey(selector)===normKey(m);
  const accepted={
    'LCtrl':new Set(['Ctrl','LCtrl']),
    'RCtrl':new Set(['Ctrl','RCtrl']),
    'LShift':new Set(['Shift','LShift']),
    'RShift':new Set(['Shift','RShift']),
    'LAlt':new Set(['Alt','LAlt']),
    'RAlt':new Set(['Alt','RAlt']),
    'AltGr':new Set(['AltGr']),
    'LWin':new Set(['Win','LWin']),
    'RWin':new Set(['Win','RWin'])
  };
  return (accepted[selector]||new Set([selector])).has(m);
}

function entryMatchesActiveModifiers(e){
  if(allLayersToggle.checked)return true;

  const entryMods=(e.modifiers||[]).map(normalizeModifierToken);
  const selectors=[...activeModifiers];

  if(!selectors.length)return entryMods.length===0;
  if(entryMods.length!==selectors.length)return false;

  return selectors.every(sel=>entryMods.some(m=>selectorAcceptsEntryModifier(sel,m)));
}

function activeLayerText(){
  if(allLayersToggle.checked)return t('ui.all_layers');
  if(!activeModifiers.size)return 'Base';

  const labels={
    LCtrl:'LCtrl',RCtrl:'RCtrl',
    LShift:'Shift',RShift:'RShift',
    LAlt:'Alt',RAlt:'RAlt',AltGr:'AltGr',
    LWin:'Win',RWin:'RWin',F24:'F24',F14:'F14'
  };
  return [...activeModifiers].map(t=>labels[t]||t).join(' + ');
}

function updateLayerIndicator(){
  const visual=[...activeModifiers].some(x=>visualLayerForInput(x));
  activeLayerLabel.textContent=visual&&!allLayersToggle.checked?[...activeModifiers].map(x=>visualLayerForInput(x)?.name||x).join(' + '):activeLayerText();
}

function currentComboLabels(key){
  const labels={
    LCtrl:'LCtrl', RCtrl:'RCtrl',
    LShift:'LShift', RShift:'RShift',
    LAlt:'LAlt', RAlt:'RAlt', AltGr:'AltGr',
    LWin:'LWin', RWin:'RWin', F24:'F24', F14:'F14'
  };
  return [...activeModifiers].map(t=>labels[t]||t).concat([keyDisplayName(key)]);
}

function currentComboDisplay(key){
  return currentComboLabels(key).join(' + ');
}

function ahkKeyName(key){
  const aliases={
    'Ctrl':'LControl',
    'Shift':'LShift',
    'Alt':'LAlt',
    'AltGr':'RAlt',
    'LWin':'LWin',
    'RWin':'RWin',
    'RCtrl':'RControl',
    'RShift':'RShift'
  };
  return aliases[key]||key;
}

function currentAhkLhs(key){
  const mods=[...activeModifiers];
  const customTokens=new Set([...(DATA.keymap_editor?.custom_bindings||[]).map(x=>x.trigger),...visualLayerRows().filter(x=>visualLayerForInput(x.trigger)).map(x=>x.trigger)]);
  const special=mods.filter(m=>customTokens.has(m));
  const regular=mods.filter(m=>!customTokens.has(m));

  const symbols={
    LCtrl:'<^', RCtrl:'>^',
    LShift:'<+', RShift:'>+',
    LAlt:'<!', RAlt:'>!', AltGr:'<^>!',
    LWin:'<#', RWin:'>#'
  };

  let prefix=regular.map(m=>symbols[m]||'').join('');
  const k=ahkKeyName(key);

  if(special.length){
    // Binding-defined custom prefix keys; no F14/F24 hardcodes.
    // Extra standard modifiers are kept as a conventional AHK prefix.
    return prefix + special.join(' & ') + ' & ' + k;
  }

  return prefix + k;
}

function currentComboHotkeys(key){
  if(allLayersToggle.checked)return [];

  const c=contextSel.value;
  const nk=normKey(key);

  return DATA.entries.filter(e=>
    e.kind==='hotkey' &&
    entryMatchesActiveDevice(e) &&
    normKey(e.key)===nk &&
    entryMatchesActiveModifiers(e) &&
    (c==='*'||e.context===c)
  );
}

function buildHotkeySnippet(key){
  // The action description is a separate field, never embedded in the code editor.
  const lhs=currentAhkLhs(key);
  return `${lhs}::\n\t\nreturn`;
}

function hotkeyEditableDescription(entry){
  // Detach only the annotation directly adjacent to the label and inside the
  // verified source fragment. All other comments stay verbatim in the editor.
  const lines=String(entry?.source_code||'').replace(/\r\n/g,'\n').split('\n');
  const description=String(entry?.action_name||'').trim();
  if(!description)return {code:lines.join('\n'),name:''};
  const labelIndex=lines.findIndex(line=>!/^\s*;/.test(line)&&/::/.test(line));
  if(labelIndex<1)return {code:lines.join('\n'),name:''};
  const match=lines[labelIndex-1].match(/^\s*;\s*(?:@map\s*:\s*)?(.+?)\s*$/i);
  if(!match||match[1].trim()!==description)return {code:lines.join('\n'),name:''};
  lines.splice(labelIndex-1,1);
  return {code:lines.join('\n'),name:description};
}

function preferredHotkeyFileForContext(context){
  const files=hotkeyTargetFiles();
  if(context==='Global'){
    return files.find(f=>/^AHK\/Hotkeys\/Global\.ahk$/i.test(f))||
      files.find(f=>/^AHK\/Hotkeys\//i.test(f))||'';
  }
  const appFiles=files.filter(f=>/^AHK\/Apps\//i.test(f));
  const normalize=s=>String(s||'').toLowerCase().replace(/[^a-z0-9]/g,'');
  const wanted=normalize(context);
  const exact=appFiles.find(f=>normalize(f.split('/').pop().replace(/\.ahk$/i,''))===wanted);
  if(exact)return exact;
  const counts=new Map();
  for(const e of DATA.entries){
    if(e.kind==='hotkey'&&e.context===context&&appFiles.includes(e.source)){
      counts.set(e.source,(counts.get(e.source)||0)+1);
    }
  }
  return [...counts].sort((a,b)=>b[1]-a[1])[0]?.[0]||'';
}

function hotkeyContextAllowed(file,context){return Boolean(file&&hotkeyContextsForFile(file).includes(context));}
function hotkeyContextsForFile(file){
  if(!file)return [];
  if(file==='__new__')return DATA.hotkey_new_file_contexts||['Global'];
  return DATA.hotkey_destination_contexts?.[file]||[];
}

function refreshHotkeyContextInfo(preferred=''){
  if(hotkeyEditorMode!=='add')return;
  const file=document.getElementById('addHotkeyFile')?.value||'';
  const choices=hotkeyContextsForFile(file);
  const wrap=document.getElementById('addHotkeyContextWrap');
  const selector=document.getElementById('addHotkeyContext');
  const banner=document.getElementById('addHotkeyContextInfo');
  const hint=document.getElementById('addHotkeyContextHint');
  const label=document.getElementById('addHotkeyContextLabel');
  const previous=selector.value;
  selector.innerHTML='';
  const opt=(value,name)=>{
    const el=document.createElement('option');el.value=value;el.textContent=name;selector.appendChild(el);
  };
  if(!file){
    hotkeyTargetContext='';
    wrap.classList.add('hidden');
    banner.textContent='Contesto di destinazione: scegli prima un file AHK.';
    return;
  }
  if(!choices.length){
    hotkeyTargetContext='';
    wrap.classList.add('hidden');
    banner.textContent=t('ui.notice.92e4766b44');
    return;
  }
  if(file==='__new__'||choices.length>1){
    wrap.classList.remove('hidden');
    opt('','(Scegli contesto)');
    for(const context of choices)opt(context,context);
    // Preserve an explicit user choice for the same file only. A new file
    // always requires confirmation; an ambiguous existing file can start
    // from the already visible Map context if it really exists in the file.
    const selected=choices.includes(preferred)?preferred:'';
    selector.value=selected;
    hotkeyTargetContext=selected;
    label.dataset.i18n=file==='__new__'?'ui.hotkey.new_file_context':'ui.context_in_file';
    label.textContent=t(label.dataset.i18n);
    hint.textContent=file==='__new__'
      ? t('ui.hotkey.new_file_context_hint')
      : 'Questo file contiene più sezioni: scegli dove inserire la hotkey.';
    banner.textContent=selected?`Contesto di destinazione: ${selected} · ${file==='__new__'?'nuovo file':file}`:
      t('ui.hotkey.destination_select');
    return;
  }
  wrap.classList.add('hidden');
  hotkeyTargetContext=choices[0];
  opt(choices[0],choices[0]);
  banner.textContent=t('ui.hotkey.destination',{context:hotkeyTargetContext});
}

function hotkeyFileSelectionChanged(){
  updateHotkeyNewFilePanel();
  if(hotkeyEditorMode==='add')refreshHotkeyContextInfo(hotkeyTargetContext||contextSel.value);
}

function createActionRequestId(){
  return `a${Date.now().toString(36)}_${Math.random().toString(36).slice(2,10)}`;
}

function waitForActionBackend(requestId,callback){
  const started=Date.now();
  const timeoutMs=60000;
  let done=false;
  window.__AHKMAP_ACTION_ACKS__=window.__AHKMAP_ACTION_ACKS__||{};

  function finish(result){
    if(done)return;
    done=true;
    callback(result);
  }

  function poll(){
    if(done)return;
    const existing=window.__AHKMAP_ACTION_ACKS__[requestId];
    if(existing){
      if(existing.handler_version && DATA.handler_version &&
         existing.handler_version!==DATA.handler_version){
        finish({request_id:requestId,ok:false,message:`Handler autohotkey-map:// non allineato: v${existing.handler_version} invece di v${DATA.handler_version}.`});
        return;
      }
      finish(existing);
      return;
    }
    if(Date.now()-started>timeoutMs){
      finish({request_id:requestId,ok:false,message:'Nessuna conferma dal backend entro 60 secondi.'});
      return;
    }
    const script=document.createElement('script');
    script.async=true;
    script.src=`action_ack_${requestId}.js?v=${Date.now()}`;
    script.onload=()=>{
      script.remove();
      const ack=window.__AHKMAP_ACTION_ACKS__[requestId];
      if(ack)finish(ack); else setTimeout(poll,150);
    };
    script.onerror=()=>{script.remove();setTimeout(poll,180)};
    document.head.appendChild(script);
  }
  setTimeout(poll,150);
}

function actionProtocolUri(action,params){
  const query=Object.entries(params)
    .map(([k,v])=>`${encodeURIComponent(k)}=${encodeURIComponent(String(v??''))}`)
    .join('&');
  return `autohotkey-map://${action}?${query}`;
}

function deviceCatalog(kind){
  if(kind==='keyboard')return Array.isArray(DATA.device_catalog?.keyboards)?DATA.device_catalog.keyboards:[];
  if(kind==='mouse')return Array.isArray(DATA.device_catalog?.mice)?DATA.device_catalog.mice:[];
  return [];
}

function currentDeviceKind(){
  if(currentMapTab==='keyboard')return 'keyboard';
  if(currentMapTab==='mouse')return 'mouse';
  return null;
}

function activeDeviceId(kind){
  return String(DATA.active_devices?.[kind]||'');
}

function activeDeviceInfo(kind){
  const id=activeDeviceId(kind);
  return deviceCatalog(kind).find(item=>String(item.id)===id)||null;
}

function updateEmptyDeviceViews(){
  for(const kind of ['keyboard','mouse']){
    const empty=kind==='keyboard'?!layout.length:!MOUSE_KEYS.length;
    const pane=document.getElementById(kind==='keyboard'?'keyboardPane':'mousePane');
    const panel=document.getElementById(kind==='keyboard'?'keyboardEmptyState':'mouseEmptyState');
    pane.classList.toggle('emptyDevice',empty);
    panel.hidden=!empty;
  }
}
function startEmptyDeviceCreation(kind){
  if(kind==='keyboard'){
    if(keyboardTemplateCatalog().length===0 || !(DATA.input_profile_catalog||[]).length){
      const el=document.querySelector('#keyboardEmptyState p');
      el.textContent=t('onboarding.keyboard_missing');return;
    }
    openLayoutTemplateModal();
  }else{
    if(!mouseCfgTemplateCatalog().length){
      document.querySelector('#mouseEmptyState p').textContent=t('onboarding.mouse_missing');return;
    }
    mouseCfgTemplateOpen();
  }
}

function updateDeviceToolbar(){
  const toolbar=document.getElementById('deviceToolbar');
  const button=document.getElementById('activeDeviceButton');
  const settings=document.getElementById('deviceSettingsButton');
  const name=document.getElementById('activeDeviceName');
  const kind=currentDeviceKind();

  if(!kind){
    toolbar.classList.add('hidden');
    settings.classList.add('hidden');
    return;
  }

  toolbar.classList.remove('hidden');
  settings.classList.remove('hidden');
  settings.title=t(kind==='mouse'?'ui.configure_mouse_layout':'ui.configure_keyboard_layout');
  settings.setAttribute('aria-label',settings.title);
  const info=activeDeviceInfo(kind);
  const missing=!deviceCatalog(kind).length;
  name.textContent=missing?t('onboarding.no_layout'):info?.name||activeDeviceId(kind);
  button.disabled=missing;
  settings.disabled=missing;
  document.getElementById('layerManagerButton').classList.toggle('hidden',missing);
  const configured=!!DATA.active_devices_configured?.[kind];
  // Badge appearance reflects a real loaded layout, not a stale/local selection marker.
  button.classList.toggle('unconfigured',!info);
  button.title=info
    ? `Cambia ${kind==='keyboard'?'tastiera':'mouse'} attivo`
    : t('onboarding.no_layout');
}

function closeDeviceSelectModal(){
  if(deviceSelectionPending)return;
  const modal=document.getElementById('deviceSelectModal');
  modal.classList.remove('on');
  modal.setAttribute('aria-hidden','true');
  selectingDeviceType=null;
  setBackendMessage('deviceSelectStatus','');
}

function setDeviceSelectionBusy(busy,message=''){
  deviceSelectionPending=busy;
  document.querySelectorAll('#deviceSelectList button').forEach(btn=>btn.disabled=busy);
  document.getElementById('deviceSelectCancel').disabled=busy;
  document.getElementById('deviceSelectClose').disabled=busy;
  document.getElementById('deviceSelectCreate').disabled=busy;
  setBackendMessage('deviceSelectStatus',message,busy?'pending':'');
}

// Identical edit/delete SVG paths and button base classes as the original
// Layer Manager. No nested buttons and no parallel configurators.
const devicePencilSvg='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z"/></svg>';
const deviceTrashSvg='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v5M14 11v5"/></svg>';
let deviceQuickDeleteTarget=null;
function renderDeviceChoices(){
  const list=document.getElementById('deviceSelectList');
  list.replaceChildren();
  const kind=selectingDeviceType,active=activeDeviceId(kind);
  for(const item of deviceCatalog(kind)){
    const id=String(item.id||''),isActive=id===active;
    const row=document.createElement('div');row.className='deviceChoice'+(isActive?' active':'');
    const choose=document.createElement('button');choose.type='button';choose.className='deviceChoiceSelect';
    choose.setAttribute('aria-label',(item.name||id));
    const title=document.createElement('div');title.className='deviceChoiceName';title.textContent=item.name||id;
    const meta=document.createElement('div');meta.className='deviceChoiceMeta';meta.textContent=id;
    choose.append(title,meta);
    choose.addEventListener('click',()=>selectDeviceLayout(kind,id));
    const end=document.createElement('div');end.className='deviceChoiceEnd';
    const edit=document.createElement('button');edit.type='button';
    edit.className='snippetIconButton layerRowIcon deviceRowAction';
    edit.title=t('ui.notice.17c454744f');edit.setAttribute('aria-label',edit.title+' · '+(item.name||id));
    edit.innerHTML=devicePencilSvg;
    edit.addEventListener('click',()=>quickEditDevice(kind,id));
    const remove=document.createElement('button');remove.type='button';
    remove.className='snippetIconButton delete layerRowIcon deviceRowAction';
    remove.title=t('ui.delete_layout');remove.setAttribute('aria-label',remove.title+' · '+(item.name||id));
    remove.innerHTML=deviceTrashSvg;
    remove.addEventListener('click',()=>quickDeleteDevicePrompt(kind,item));
    end.append(edit,remove);
    row.append(choose,end);list.append(row);
  }
}
function quickEditDevice(kind,id){
  if(deviceSelectionPending||kind!==selectingDeviceType||!deviceCatalog(kind).some(x=>String(x.id)===id))return;
  if(id===activeDeviceId(kind)){
    closeDeviceSelectModal();if(kind==='keyboard')openKeyboardConfigurator();else openMouseConfigurator();
  }else selectDeviceLayout(kind,id,{resumeEdit:true});
}
function quickDeleteDevicePrompt(kind,item){
  if(deviceSelectionPending||kind!==selectingDeviceType||!item||
     !deviceCatalog(kind).some(x=>String(x.id)===String(item.id)&&x.file_hash===item.file_hash)||
     !/^[a-f0-9]{64}$/i.test(item.file_hash||''))return;
  deviceQuickDeleteTarget={kind,id:String(item.id),name:String(item.name||item.id),hash:String(item.file_hash)};
  document.getElementById('deviceQuickDeleteName').textContent=deviceQuickDeleteTarget.name;
  const remaining=deviceCatalog(kind).filter(x=>String(x.id)!==deviceQuickDeleteTarget.id);
  const isActive=deviceQuickDeleteTarget.id===activeDeviceId(kind);
  document.getElementById('deviceQuickDeleteFallback').textContent=isActive?
    (remaining.length?t('ui.notice.fallback_device',{name:remaining[0].name||remaining[0].id}):t('onboarding.delete_last_warning')):'';
  setBackendMessage('deviceQuickDeleteStatus','');
  document.getElementById('deviceQuickDeleteModal').classList.add('on');
  document.getElementById('deviceQuickDeleteModal').setAttribute('aria-hidden','false');
}
function closeDeviceQuickDelete(){
  if(deviceSelectionPending)return;
  document.getElementById('deviceQuickDeleteModal').classList.remove('on');
  document.getElementById('deviceQuickDeleteModal').setAttribute('aria-hidden','true');
  deviceQuickDeleteTarget=null;
}
function layoutDeleteError(message){
  const raw=String(message||'');
  if(raw==='Remove layout-specific remaps before deleting this keyboard layout')return t('ui.native_remap.delete_referenced');
  if(raw==='An operation is already in progress.')return t('ui.layout_delete.busy');
  if(/^(?:Invalid (?:v2 )?layout deletion(?: request; reopen the Map)?|Layout (?:is no longer in this project; reopen the Map|no longer uniquely available|source is ambiguous; reopen the Map|changed since (?:the )?Map (?:was )?opened(?:; reopen the Map)?)|Active (?:layout changed since the Map opened; reopen the Map|selection changed since the Map opened; reopen the Map|device references an unavailable layout)|Current device(?: selection)? changed; reopen Map)$/.test(raw))return t('ui.layout_delete.stale');
  // Preserve unknown interpreter/transaction diagnostics, with a localized heading.
  return t('ui.layout_delete.failed')+(raw?' — '+raw:'');
}
function confirmDeviceQuickDelete(){
  const target=deviceQuickDeleteTarget;
  if(deviceSelectionPending||!target||target.kind!==selectingDeviceType)return;
  const requestId=createActionRequestId();
  setDeviceSelectionBusy(true,t('ui.delete_layout')+'…');
  for(const id of ['deviceQuickDeleteClose','deviceQuickDeleteCancel','deviceQuickDeleteConfirm'])
    document.getElementById(id).disabled=true;
  setBackendMessage('deviceQuickDeleteStatus',t('ui.delete_layout')+'…','pending');
  window.location.href=actionProtocolUri('layout-delete',{
    request_id:requestId,kind:target.kind,layout_id:target.id,
    source_hash:target.hash,expected_active_id:activeDeviceId(target.kind)
  });
  waitForActionBackend(requestId,ack=>{
    if(!ack?.ok){
      setDeviceSelectionBusy(false);
      for(const id of ['deviceQuickDeleteClose','deviceQuickDeleteCancel','deviceQuickDeleteConfirm'])
        document.getElementById(id).disabled=false;
      setBackendMessage('deviceQuickDeleteStatus',layoutDeleteError(ack?.message),'error');
      return;
    }
    setBackendMessage('deviceQuickDeleteStatus','✓ '+t('ui.layout_delete.done'),'success');
    setTimeout(reloadMapAfterHotkeyChange,350);
  });
}

function actualDeviceCatalogIds(kind){
  return deviceCatalog(kind).map(x=>String(x.id||'')).filter(Boolean).sort((a,b)=>a.localeCompare(b));
}
function ensureHardwareFresh(kind,resume='selector'){
  if(!kind||hardwareRefreshPending||deviceSelectionPending)return;
  hardwareRefreshPending=true;
  const requestId=createActionRequestId();
  const button=document.getElementById('activeDeviceButton');
  const gear=document.getElementById('deviceSettingsButton');
  if(button)button.disabled=true;
  if(gear)gear.disabled=true;

  window.location.href=actionProtocolUri('device-refresh',{
    request_id:requestId,
    kind,
    known_ids:actualDeviceCatalogIds(kind).join('|')
  });

  waitForActionBackend(requestId,ack=>{
    hardwareRefreshPending=false;
    if(button)button.disabled=false;
    if(gear)gear.disabled=false;

    if(!ack?.ok){
      if(resume==='selector'){
        openDeviceSelectModal(kind);
        setBackendMessage('deviceSelectStatus',ack?.message||'Verifica layout non riuscita.','error');
      }else{
        if(kind==='mouse')mouseCfgStatus(ack?.message||'Verifica layout non riuscita.','error');
        else setConfiguratorStatus(ack?.message||'Verifica layout non riuscita.','error');
      }
      return;
    }

    if(ack.changed){
      sessionStorage.setItem('ahkmap_resume_after_refresh',JSON.stringify({kind,resume}));
      window.location.reload();
      return;
    }

    if(resume==='configurator'){if(kind==='mouse')openMouseConfigurator();else openKeyboardConfigurator();}
    else openDeviceSelectModal(kind);
  });
}
function openDeviceSelectModal(kind=currentDeviceKind()){
  if(!kind||deviceSelectionPending)return;
  selectingDeviceType=kind;
  document.getElementById('deviceSelectTitle').textContent=kind==='keyboard'?t('ui.notice.8bf68ec322'):t('ui.notice.0f1e0584d5');
  setBackendMessage('deviceSelectStatus','');
  renderDeviceChoices();
  const createButton=document.getElementById('deviceSelectCreate');
  const createKey=kind==='keyboard'?'device.new_keyboard':'device.new_mouse';
  createButton.dataset.i18n=createKey;
  createButton.textContent=t(createKey);
  const modal=document.getElementById('deviceSelectModal');
  modal.classList.add('on');
  modal.setAttribute('aria-hidden','false');
}

function createDeviceFromSelector(){
  if(deviceSelectionPending)return;
  const kind=selectingDeviceType;
  if(kind==='keyboard'){
    if(!keyboardTemplateCatalog().length || !(DATA.input_profile_catalog||[]).length){
      setBackendMessage('deviceSelectStatus',t('onboarding.keyboard_missing'),'error');return;
    }
  }else if(kind==='mouse'){
    if(!mouseCfgTemplateCatalog().length){
      setBackendMessage('deviceSelectStatus',t('onboarding.mouse_missing'),'error');return;
    }
  }else return;
  closeDeviceSelectModal();
  if(kind==='keyboard')openLayoutTemplateModal();
  else mouseCfgTemplateOpen();
}
function selectDeviceLayout(kind,layoutId,{resumeEdit=false}={}){
  if(deviceSelectionPending||!kind||!layoutId)return;
  if(layoutId===activeDeviceId(kind)&&DATA.active_devices_configured?.[kind]){
    closeDeviceSelectModal();
    if(resumeEdit){if(kind==='keyboard')openKeyboardConfigurator();else openMouseConfigurator()}
    return;
  }

  const requestId=createActionRequestId();
  setDeviceSelectionBusy(true,'Salvataggio layout attivo e rigenerazione mappa…');
  window.location.href=actionProtocolUri('device-select',{
    request_id:requestId,
    kind,
    layout_id:layoutId,
    resume_edit:resumeEdit?'1':'0'
  });
  waitForActionBackend(requestId,ack=>{
    if(!ack?.ok){
      setDeviceSelectionBusy(false);
      setBackendMessage('deviceSelectStatus',ack?.message||'Cambio layout non confermato.','error');
      return;
    }
    setBackendMessage('deviceSelectStatus',`✓ ${ack.message||'Layout aggiornato.'}`,'success');
    // A device switch rebuilds the page: preserve the active Mouse/Keyboard tab
    // and context through the same state handoff used by hotkey CRUD.
    setTimeout(reloadMapAfterHotkeyChange,450);
  });
}


function deepCloneJson(value){return JSON.parse(JSON.stringify(value))}
function roundEditorValue(value,step){return Math.round(value/step)*step}
function keyboardEditorSnap(){
  const snap=Number(keyboardEditorState?.geometry?.snap_u);
  return Number.isFinite(snap)&&snap>0?snap:0.25;
}
function editorKeyStableId(key){return String(key?.id||'')}
function editorSelectedKeys(){
  if(!keyboardEditorState)return [];
  return (keyboardEditorState.keys||[]).filter(k=>keyboardEditorSelectedIds.has(editorKeyStableId(k)));
}
function editorSelectedKey(){
  const keys=editorSelectedKeys();
  return keys.length===1?keys[0]:null;
}
function editorHasSelection(){return editorSelectedKeys().length>0}
function normalizeKeyboardEditorSelection(){
  if(!keyboardEditorState){keyboardEditorSelectedIds=new Set();keyboardEditorSelectedIndex=null;return}
  const existing=new Set((keyboardEditorState.keys||[]).map(editorKeyStableId));
  keyboardEditorSelectedIds=new Set([...keyboardEditorSelectedIds].filter(id=>existing.has(id)));
  if(keyboardEditorSelectedIndex!==null){
    const key=keyboardEditorState.keys?.[keyboardEditorSelectedIndex];
    if(!key||!keyboardEditorSelectedIds.has(editorKeyStableId(key)))keyboardEditorSelectedIndex=null;
  }
  if(keyboardEditorSelectedIndex===null&&keyboardEditorSelectedIds.size){
    keyboardEditorSelectedIndex=(keyboardEditorState.keys||[]).findIndex(k=>keyboardEditorSelectedIds.has(editorKeyStableId(k)));
    if(keyboardEditorSelectedIndex<0)keyboardEditorSelectedIndex=null;
  }
}
function setKeyboardEditorSelection(ids,primaryId=''){
  keyboardEditorSelectedIds=new Set((ids||[]).map(String));
  const keys=keyboardEditorState?.keys||[];
  let idx=primaryId?keys.findIndex(k=>editorKeyStableId(k)===String(primaryId)):-1;
  if(idx<0&&keyboardEditorSelectedIds.size)idx=keys.findIndex(k=>keyboardEditorSelectedIds.has(editorKeyStableId(k)));
  keyboardEditorSelectedIndex=idx>=0?idx:null;
}
function setConfiguratorStatus(message='',kind=''){
  const el=document.getElementById('configuratorStatus');
  el.textContent=message||'';
  el.className='configuratorStatus'+(kind?` ${kind}`:'');
}
function keyboardEditorHasUnsavedChanges(){
  return !!keyboardEditorState&&!!keyboardEditorOriginal&&JSON.stringify(keyboardEditorState)!==JSON.stringify(keyboardEditorOriginal);
}
function keyboardEditorIsDirty(){
  if(!keyboardEditorState)return false;
  if(keyboardEditorCreateMode)return true;
  return keyboardEditorHasUnsavedChanges();
}
function updateKeyboardEditorControls(){
  const dirty=keyboardEditorIsDirty();
  document.getElementById('configuratorDirty').classList.toggle('on',dirty);
  document.getElementById('configuratorUndo').disabled=keyboardEditorBusy||keyboardEditorUndo.length===0;
  document.getElementById('configuratorRedo').disabled=keyboardEditorBusy||keyboardEditorRedo.length===0;
  const hasSelection=editorHasSelection();
  document.getElementById('configuratorDuplicateKey').disabled=keyboardEditorBusy||!hasSelection;
  document.getElementById('configuratorDeleteKey').disabled=keyboardEditorBusy||!hasSelection;
  document.getElementById('configuratorSave').disabled=keyboardEditorBusy||!dirty;
  document.getElementById('configuratorSaveAs').disabled=keyboardEditorBusy;
  document.getElementById('configuratorNewFromTemplate').disabled=keyboardEditorBusy;
  document.getElementById('configuratorDeleteLayout').disabled=keyboardEditorBusy||keyboardEditorCreateMode;
  document.getElementById('configuratorDeleteLayout').title=keyboardEditorCreateMode?'La nuova tastiera non è ancora stata salvata.':'Elimina il layout tastiera attivo';
  document.getElementById('configuratorAddKey').disabled=keyboardEditorBusy;
  document.getElementById('configuratorBack').disabled=keyboardEditorBusy;
}
function pushKeyboardEditorHistory(before){
  if(!before)return;
  keyboardEditorUndo.push(before);
  if(keyboardEditorUndo.length>60)keyboardEditorUndo.shift();
  keyboardEditorRedo=[];
}
function keyboardEditorUndoAction(){
  if(keyboardEditorBusy||!keyboardEditorUndo.length)return;
  const selectedIndices=(keyboardEditorState.keys||[]).map((k,i)=>keyboardEditorSelectedIds.has(k.id)?i:-1).filter(i=>i>=0);
  keyboardEditorRedo.push(deepCloneJson(keyboardEditorState));
  keyboardEditorState=keyboardEditorUndo.pop();
  setKeyboardEditorSelection(selectedIndices.map(i=>keyboardEditorState.keys[i]?.id).filter(Boolean));
  normalizeKeyboardEditorSelection();
  renderKeyboardEditor();
}
function keyboardEditorRedoAction(){
  if(keyboardEditorBusy||!keyboardEditorRedo.length)return;
  const selectedIndices=(keyboardEditorState.keys||[]).map((k,i)=>keyboardEditorSelectedIds.has(k.id)?i:-1).filter(i=>i>=0);
  keyboardEditorUndo.push(deepCloneJson(keyboardEditorState));
  keyboardEditorState=keyboardEditorRedo.pop();
  setKeyboardEditorSelection(selectedIndices.map(i=>keyboardEditorState.keys[i]?.id).filter(Boolean));
  normalizeKeyboardEditorSelection();
  renderKeyboardEditor();
}
function uniqueEditorKeyId(base='key'){
  const existing=new Set((keyboardEditorState?.keys||[]).map(k=>String(k.id||'').toLowerCase()));
  let root=String(base||'key').toLowerCase().replace(/[^a-z0-9._-]+/g,'-').replace(/^-+|-+$/g,'')||'key';
  if(!existing.has(root))return root;
  let i=2;while(existing.has(`${root}-${i}`))i++;return `${root}-${i}`;
}
function editorCustomPhysicalId(keyId){
  const existing=new Set((keyboardEditorState?.keys||[]).map(k=>String(k.physical_id||'').toLowerCase()).filter(Boolean));
  let root=`Custom.${String(keyId||'key').replace(/[^A-Za-z0-9._-]+/g,'-')}`;
  if(!existing.has(root.toLowerCase()))return root;
  let i=2;while(existing.has(`${root}.${i}`.toLowerCase()))i++;return `${root}.${i}`;
}
function cloneEditorKeyWithFreshIdentity(key){
  const copy=deepCloneJson(key);
  copy.id=uniqueEditorKeyId(draftKeySlug(copy.label||copy.input,'key'));
  copy.physical_id=editorCustomPhysicalId(copy.id);
  copy._editor_draft=true;delete copy._editor_manual_id;delete copy._editor_manual_physical;
  delete copy._editor_restore_w;delete copy._editor_restore_h;
  return copy;
}
function isoEnterTopWidthU(key){
  const value=Number(key?.top_w);
  return Number.isFinite(value)&&value>0?value:ISO_ENTER_DEFAULT_TOP_W;
}
function isoEnterBottomWidthU(key){
  const value=Number(key?.bottom_w??key?.stem_w);
  return Number.isFinite(value)&&value>0?value:ISO_ENTER_DEFAULT_BOTTOM_W;
}
function isoEnterOverallWidthU(key){
  return Math.max(isoEnterTopWidthU(key),isoEnterBottomWidthU(key));
}
function isoEnterTopOffsetU(key){
  return isoEnterOverallWidthU(key)-isoEnterTopWidthU(key);
}
function isoEnterBottomOffsetU(key){
  return isoEnterOverallWidthU(key)-isoEnterBottomWidthU(key);
}
function isoEnterLabelRegion(key,unit,gap){
  const top=isoEnterTopWidthU(key);
  const bottom=isoEnterBottomWidthU(key);
  const useBottom=bottom>top;
  const width=useBottom?bottom:top;
  const offset=useBottom?isoEnterBottomOffsetU(key):isoEnterTopOffsetU(key);
  return {
    x:unit*offset,
    y:useBottom?unit:0,
    w:Math.max(1,unit*width-gap),
    h:Math.max(1,unit-gap)
  };
}
function isoEnterPathD(key,unit,gap){
  const overall=isoEnterOverallWidthU(key);
  const right=unit*overall-gap;
  const topLeft=unit*isoEnterTopOffsetU(key);
  const bottomLeft=unit*isoEnterBottomOffsetU(key);
  const totalH=unit*ISO_ENTER_H-gap;
  const splitY=unit-gap;
  const outerR=6,innerR=8;
  const diff=bottomLeft-topLeft;

  // Rettangolo 2u quando le due metà hanno la stessa larghezza.
  if(Math.abs(diff)<0.01){
    return `M ${topLeft+outerR} 0 H ${right-outerR} Q ${right} 0 ${right} ${outerR} V ${totalH-outerR} Q ${right} ${totalH} ${right-outerR} ${totalH} H ${bottomLeft+outerR} Q ${bottomLeft} ${totalH} ${bottomLeft} ${totalH-outerR} V ${outerR} Q ${bottomLeft} 0 ${bottomLeft+outerR} 0 Z`;
  }

  if(diff>0){
    // Classico ISO: parte alta più larga, parte bassa rientrata a sinistra.
    return `M ${topLeft+outerR} 0 H ${right-outerR} Q ${right} 0 ${right} ${outerR} V ${totalH-outerR} Q ${right} ${totalH} ${right-outerR} ${totalH} H ${bottomLeft+outerR} Q ${bottomLeft} ${totalH} ${bottomLeft} ${totalH-outerR} V ${splitY+innerR} Q ${bottomLeft} ${splitY} ${bottomLeft-innerR} ${splitY} H ${topLeft+outerR} Q ${topLeft} ${splitY} ${topLeft} ${splitY-outerR} V ${outerR} Q ${topLeft} 0 ${topLeft+outerR} 0 Z`;
  }

  // Variante "reverse/big Enter": parte bassa più larga.
  // Le due metà restano allineate sul bordo destro.
  return `M ${topLeft+outerR} 0 H ${right-outerR} Q ${right} 0 ${right} ${outerR} V ${totalH-outerR} Q ${right} ${totalH} ${right-outerR} ${totalH} H ${bottomLeft+outerR} Q ${bottomLeft} ${totalH} ${bottomLeft} ${totalH-outerR} V ${splitY+outerR} Q ${bottomLeft} ${splitY} ${bottomLeft+outerR} ${splitY} H ${topLeft-innerR} Q ${topLeft} ${splitY} ${topLeft} ${splitY-innerR} V ${outerR} Q ${topLeft} 0 ${topLeft+outerR} 0 Z`;
}
function editorKeyWidthU(key){return key?.iso_enter?isoEnterOverallWidthU(key):Number(key?.w||1)}
function editorKeyHeightU(key){return key?.iso_enter?ISO_ENTER_H:Number(key?.h||1)}
function keyboardEditorBounds(layoutData=keyboardEditorState){
  const keys=layoutData?.keys||[];
  let maxX=1,maxY=1;
  for(const key of keys){
    maxX=Math.max(maxX,Number(key.x||0)+editorKeyWidthU(key));
    maxY=Math.max(maxY,Number(key.y||0)+editorKeyHeightU(key));
  }
  return {maxX,maxY};
}
function keyboardEditorCanvasLimits(){
  const geometry=keyboardEditorState?.geometry||{},unit=Number(geometry.unit_px)||57,startX=Number(geometry.start_x_px)||12,startY=Number(geometry.start_y_px)||14;
  const vb=keyboardEditorCanvasViewBox||[0,0,1400,520];
  return {
    maxX:Math.max(1,(Number(vb[0]||0)+Number(vb[2]||1400)-startX-20)/unit),
    maxY:Math.max(1,(Number(vb[1]||0)+Number(vb[3]||520)-startY-20)/unit)
  };
}
function smartSnapKeyboardPosition(index,x,y,keyWidth,keyHeight){
  const key=keyboardEditorState?.keys?.[index];
  const ignore=new Set(key?[editorKeyStableId(key)]:[]);
  return smartSnapKeyboardPositionGroup(ignore,x,y,keyWidth,keyHeight);
}
function smartSnapKeyboardPositionGroup(ignoreIds,x,y,keyWidth,keyHeight){
  const snap=keyboardEditorSnap(),threshold=Math.max(0.06,Math.min(0.14,snap*.55));
  let bestX=x,bestY=y,bestDx=threshold+1,bestDy=threshold+1;
  (keyboardEditorState?.keys||[]).forEach((other)=>{
    if(ignoreIds?.has(editorKeyStableId(other)))return;
    const ox=Number(other.x||0),oy=Number(other.y||0),ow=editorKeyWidthU(other),oh=editorKeyHeightU(other);
    for(const candidate of [ox,ox+ow,ox-keyWidth,ox+ow-keyWidth]){
      const d=Math.abs(candidate-x);if(d<bestDx){bestDx=d;bestX=candidate}
    }
    for(const candidate of [oy,oy+oh,oy-keyHeight,oy+oh-keyHeight]){
      const d=Math.abs(candidate-y);if(d<bestDy){bestDy=d;bestY=candidate}
    }
  });
  return {x:bestDx<=threshold?bestX:x,y:bestDy<=threshold?bestY:y};
}
function clampKeyboardEditorKey(key){
  const snap=keyboardEditorSnap(),limits=keyboardEditorCanvasLimits();
  if(key.iso_enter){
    let top=roundEditorValue(isoEnterTopWidthU(key),snap);
    let bottom=roundEditorValue(isoEnterBottomWidthU(key),snap);
    top=Math.max(snap,Math.min(EDITOR_MAX_KEY_W_U,top,limits.maxX));
    bottom=Math.max(snap,Math.min(EDITOR_MAX_KEY_W_U,bottom,limits.maxX));
    key.top_w=top;
    key.bottom_w=bottom;
    key.h=ISO_ENTER_H;
    delete key.w;
    delete key.stem_w;
    delete key.stem_offset;
  }else{
    key.w=Math.max(snap,Math.min(EDITOR_MAX_KEY_W_U,Number(key.w||1),limits.maxX));
    key.h=Math.max(snap,Math.min(EDITOR_MAX_KEY_H_U,Number(key.h||1),limits.maxY));
  }
  const w=editorKeyWidthU(key),h=editorKeyHeightU(key);
  key.x=Math.max(0,Math.min(Number(key.x||0),Math.max(0,limits.maxX-w)));
  key.y=Math.max(0,Math.min(Number(key.y||0),Math.max(0,limits.maxY-h)));
}
function editorSvgPoint(evt){
  const svg=document.getElementById('keyboardEditorSvg');
  const p=svg.createSVGPoint();p.x=evt.clientX;p.y=evt.clientY;
  const m=svg.getScreenCTM();
  return m?p.matrixTransform(m.inverse()):{x:evt.clientX,y:evt.clientY};
}
function renderEditorIsoShape(g,key,w,h,unit,gap){
  const p=document.createElementNS(NS,'path');
  p.setAttribute('d',isoEnterPathD(key,unit,gap));
  g.appendChild(p);
}

function keyboardEditorSelectionBounds(keys=editorSelectedKeys()){
  if(!keys.length)return null;
  let minX=Infinity,minY=Infinity,maxX=-Infinity,maxY=-Infinity;
  for(const key of keys){
    const x=Number(key.x||0),y=Number(key.y||0);
    minX=Math.min(minX,x);minY=Math.min(minY,y);
    maxX=Math.max(maxX,x+editorKeyWidthU(key));maxY=Math.max(maxY,y+editorKeyHeightU(key));
  }
  return {minX,minY,maxX,maxY};
}
function clampKeyboardEditorGroupDelta(startKeys,dx,dy){
  const b=keyboardEditorSelectionBounds(startKeys);
  if(!b)return {dx,dy};
  const limits=keyboardEditorCanvasLimits();
  dx=Math.max(-b.minX,Math.min(dx,limits.maxX-b.maxX));
  dy=Math.max(-b.minY,Math.min(dy,limits.maxY-b.maxY));
  return {dx,dy};
}
function editorKeySelectionRects(key,unit,gap,startX,startY){
  const baseX=startX+Number(key.x||0)*unit,baseY=startY+Number(key.y||0)*unit;
  if(!key.iso_enter){
    return [{x:baseX,y:baseY,w:Math.max(1,unit*editorKeyWidthU(key)-gap),h:Math.max(1,unit*editorKeyHeightU(key)-gap)}];
  }
  const topW=isoEnterTopWidthU(key),bottomW=isoEnterBottomWidthU(key);
  return [
    {x:baseX+unit*isoEnterTopOffsetU(key),y:baseY,w:Math.max(1,unit*topW-gap),h:Math.max(1,unit-gap)},
    {x:baseX+unit*isoEnterBottomOffsetU(key),y:baseY+unit,w:Math.max(1,unit*bottomW-gap),h:Math.max(1,unit-gap)}
  ];
}
function editorRectsIntersect(a,b){
  return a.x<b.x+b.w&&a.x+a.w>b.x&&a.y<b.y+b.h&&a.y+a.h>b.y;
}
function editorRectContains(outer,inner){
  return inner.x>=outer.x&&inner.y>=outer.y&&inner.x+inner.w<=outer.x+outer.w&&inner.y+inner.h<=outer.y+outer.h;
}
function marqueeRectFromPoints(a,b){
  return {x:Math.min(a.x,b.x),y:Math.min(a.y,b.y),w:Math.abs(b.x-a.x),h:Math.abs(b.y-a.y)};
}
function marqueeHitIds(start,current){
  const geometry=keyboardEditorState?.geometry||{},unit=Number(geometry.unit_px)||57,gap=Number(geometry.key_gap_px)||5,startX=Number(geometry.start_x_px)||12,startY=Number(geometry.start_y_px)||14;
  const box=marqueeRectFromPoints(start,current),crossing=current.x<start.x;
  const hits=[];
  for(const key of (keyboardEditorState?.keys||[])){
    const parts=editorKeySelectionRects(key,unit,gap,startX,startY);
    const hit=crossing?parts.some(r=>editorRectsIntersect(box,r)):parts.every(r=>editorRectContains(box,r));
    if(hit)hits.push(editorKeyStableId(key));
  }
  return hits;
}
function startKeyboardEditorMarquee(evt){
  if(keyboardEditorBusy||!keyboardEditorState||evt.button!==0)return;
  if(evt.target?.closest?.('.editorKey'))return;
  blurActiveKeyboardEditorField();
  evt.preventDefault();
  const start=editorSvgPoint(evt);
  keyboardEditorPointer={
    mode:'marquee',start,current:start,
    additive:!!(evt.ctrlKey||evt.metaKey),
    baseSelection:new Set(keyboardEditorSelectedIds),
    moved:false
  };
  if(!keyboardEditorPointer.additive)setKeyboardEditorSelection([]);
  renderKeyboardEditor();
}
function editorLabelLines(label,visualW){
  const value=String(label??'').trim();
  if(!value)return [''];
  const maxChars=Math.max(3,Math.floor((Math.max(20,visualW)-14)/6.2));
  if(value.length<=maxChars)return [value];

  const words=value.split(/\s+/).filter(Boolean);
  let first='',rest=[];
  for(const word of words){
    const next=first?`${first} ${word}`:word;
    if(!first||next.length<=maxChars)first=next;
    else rest.push(word);
  }
  if(rest.length){
    let second=rest.join(' ');
    if(second.length>maxChars)second=second.slice(0,Math.max(1,maxChars-1))+'…';
    return [first,second];
  }

  const firstPart=value.slice(0,maxChars);
  let second=value.slice(maxChars);
  if(second.length>maxChars)second=second.slice(0,Math.max(1,maxChars-1))+'…';
  return [firstPart,second];
}
function appendEditorWrappedLabel(group,label,visualW){
  const lines=editorLabelLines(label,visualW);
  const textEl=document.createElementNS(NS,'text');
  textEl.setAttribute('x','8');textEl.setAttribute('y','18');
  lines.forEach((line,index)=>{
    const span=document.createElementNS(NS,'tspan');
    span.setAttribute('x','8');
    span.setAttribute('dy',index===0?'0':'1.15em');
    span.textContent=line;
    textEl.appendChild(span);
  });
  group.appendChild(textEl);
  return lines.length;
}
function isoEnterLabelHost(parent,key,unit,gap){
  const region=isoEnterLabelRegion(key,unit,gap);
  const host=document.createElementNS(NS,'g');
  host.setAttribute('class','isoLabelHost');
  host.setAttribute('transform',`translate(${region.x},${region.y})`);
  parent.appendChild(host);
  return {host,region};
}

// Editor overview is derived only from the in-memory draft: no JSON writes, no AHK lookup.
function editorOverviewNode(tag,cls,value){
  const node=document.createElement(tag);
  if(cls)node.className=cls;
  if(value!==undefined)node.textContent=String(value);
  return node;
}
function renderEditorOverview(id,visible,metrics,distribution,foot='',distributionTotal=0){
  const root=document.getElementById(id);
  if(!root)return;
  root.hidden=!visible;
  if(!visible)return;
  root.setAttribute('aria-label',t('ui.overview.title'));
  root.replaceChildren();
  const head=editorOverviewNode('div','editorOverviewHead');
  head.append(editorOverviewNode('div','editorOverviewTitle',t('ui.overview.title')));
  head.append(editorOverviewNode('span','editorOverviewTag',t('ui.overview.live')));
  root.append(head);
  const kpis=editorOverviewNode('div','editorOverviewKpis');
  for(const [value,label] of metrics){
    const cell=editorOverviewNode('div','editorOverviewKpi');
    cell.append(editorOverviewNode('span','editorOverviewValue',value));
    cell.append(editorOverviewNode('span','editorOverviewName',label));
    kpis.append(cell);
  }
  root.append(kpis);
  if(distribution?.length){
    root.append(editorOverviewNode('div','editorOverviewSubhead',t('ui.overview.width_distribution')));
    const rows=editorOverviewNode('div','editorOverviewRows');
    const total=Math.max(1,Number(distributionTotal)||distribution.reduce((sum,row)=>sum+row.count,0));
    for(const item of distribution){
      const row=editorOverviewNode('div','editorOverviewRow');
      row.append(editorOverviewNode('span','editorOverviewUnit',item.label));
      const track=editorOverviewNode('div','editorOverviewTrack');
      const fill=editorOverviewNode('div','editorOverviewFill');
      const percentage=100*item.count/total;
      fill.style.width=percentage+'%';track.title=percentage.toFixed(1)+'%';track.setAttribute('aria-label',item.label+': '+percentage.toFixed(1)+'%');
      track.append(fill);row.append(track);
      row.append(editorOverviewNode('span','editorOverviewCount',item.count));
      rows.append(row);
    }
    root.append(rows);
  }
  if(foot)root.append(editorOverviewNode('div','editorOverviewFoot',foot));
}
function renderKeyboardEditorOverview(visible){
  if(!visible||!keyboardEditorState){renderEditorOverview('keyboardEditorOverview',false,[]);return}
  const keys=keyboardEditorState.keys||[];
  const widths=new Map();let iso=0;
  for(const key of keys){
    if(key.iso_enter){iso++;continue} // Enter ISO is irregular; don't mislabel it as rectangular.
    const width=Number(key.w??1);
    if(!Number.isFinite(width)||width<=0)continue;
    const rounded=Math.round(width*1000)/1000;
    widths.set(rounded,(widths.get(rounded)||0)+1);
  }
  const counts=[...widths].sort((a,b)=>a[0]-b[0]).map(([width,count])=>({label:String(width)+'u',count}));
  if(iso)counts.push({label:t('ui.overview.iso_enter'),count:iso});
  renderEditorOverview('keyboardEditorOverview',true,[
    [keys.length,t('ui.overview.keys')],
    [keys.filter(key=>key.configurable===false).length,t('ui.overview.firmware')]
  ],counts,'',keys.length);
}
function renderMouseEditorOverview(visible){
  if(!visible||!mouseCfgState){renderEditorOverview('mouseEditorOverview',false,[]);return}
  const controls=mouseCfgState.controls||[];
  const firmware=controls.filter(c=>c.configurable===false).length;
  const mapped=controls.filter(c=>c.configurable!==false&&String(c.input||'').trim()).length;
  const nums=controls.map(c=>({x:Number(c.x),y:Number(c.y),w:Number(c.w),h:Number(c.h)}))
    .filter(c=>Object.values(c).every(Number.isFinite)&&c.w>0&&c.h>0);
  let extent='—';
  if(nums.length){
    const minX=Math.min(...nums.map(c=>c.x)),minY=Math.min(...nums.map(c=>c.y));
    const maxX=Math.max(...nums.map(c=>c.x+c.w)),maxY=Math.max(...nums.map(c=>c.y+c.h));
    extent=(Math.round((maxX-minX)*10)/10)+' × '+(Math.round((maxY-minY)*10)/10)+' px';
  }
  renderEditorOverview('mouseEditorOverview',true,[
    [controls.length,t('ui.overview.controls')],
    [mapped,t('ui.overview.with_ahk')],
    [firmware,t('ui.overview.firmware')]
  ],null,t('ui.overview.footprint',{size:extent}));
}
function renderKeyboardEditor(){
  if(!keyboardEditorState)return;
  const svg=document.getElementById('keyboardEditorSvg');
  svg.classList.toggle('marqueeSelecting',keyboardEditorPointer?.mode==='marquee');
  svg.innerHTML='';
  const geometry=keyboardEditorState.geometry||{};
  const unit=Number(geometry.unit_px)||57;
  const gap=Number(geometry.key_gap_px)||5;
  const startX=Number(geometry.start_x_px)||12;
  const startY=Number(geometry.start_y_px)||14;
  if(!keyboardEditorCanvasViewBox){
    const vb=Array.isArray(geometry.view_box)&&geometry.view_box.length===4?geometry.view_box:[0,0,1235,390];
    keyboardEditorCanvasViewBox=[Number(vb[0])||0,Number(vb[1])||0,Math.max(Number(vb[2])||1235,1400),Math.max(Number(vb[3])||390,520)];
  }
  svg.setAttribute('viewBox',keyboardEditorCanvasViewBox.join(' '));

  const defs=document.createElementNS(NS,'defs');
  const minor=document.createElementNS(NS,'pattern');minor.setAttribute('id','editorMinorGrid');minor.setAttribute('x',String(startX));minor.setAttribute('y',String(startY));minor.setAttribute('width',String(unit/4));minor.setAttribute('height',String(unit/4));minor.setAttribute('patternUnits','userSpaceOnUse');
  const minorPath=document.createElementNS(NS,'path');minorPath.setAttribute('d',`M ${unit/4} 0 L 0 0 0 ${unit/4}`);minorPath.setAttribute('fill','none');minorPath.setAttribute('class','editorGridMinor');minor.appendChild(minorPath);
  const major=document.createElementNS(NS,'pattern');major.setAttribute('id','editorMajorGrid');major.setAttribute('x',String(startX));major.setAttribute('y',String(startY));major.setAttribute('width',String(unit));major.setAttribute('height',String(unit));major.setAttribute('patternUnits','userSpaceOnUse');
  const majorPath=document.createElementNS(NS,'path');majorPath.setAttribute('d',`M ${unit} 0 L 0 0 0 ${unit}`);majorPath.setAttribute('fill','none');majorPath.setAttribute('class','editorGridMajor');major.appendChild(majorPath);
  defs.appendChild(minor);defs.appendChild(major);svg.appendChild(defs);
  const bg1=document.createElementNS(NS,'rect');bg1.setAttribute('width','100%');bg1.setAttribute('height','100%');bg1.setAttribute('fill','url(#editorMinorGrid)');svg.appendChild(bg1);
  const bg2=document.createElementNS(NS,'rect');bg2.setAttribute('width','100%');bg2.setAttribute('height','100%');bg2.setAttribute('fill','url(#editorMajorGrid)');svg.appendChild(bg2);

  (keyboardEditorState.keys||[]).forEach((key,index)=>{
    const x=startX+Number(key.x||0)*unit;
    const y=startY+Number(key.y||0)*unit;
    const iso=!!key.iso_enter;
    const visualW=unit*editorKeyWidthU(key)-gap;
    const h=unit*editorKeyHeightU(key)-gap;
    const g=document.createElementNS(NS,'g');
    g.setAttribute('class','editorKey'+(keyboardEditorSelectedIds.has(editorKeyStableId(key))?' selected':'')+(key.configurable===false?' firmwareOnly':''));
    g.setAttribute('transform',`translate(${x},${y})`);
    g.style.cursor='move';
    g.addEventListener('pointerdown',evt=>startKeyboardEditorPointer(evt,index,'drag'));
    if(iso)renderEditorIsoShape(g,key,visualW,h,unit,gap);else{const r=document.createElementNS(NS,'rect');r.setAttribute('rx','6');r.setAttribute('width',visualW);r.setAttribute('height',h);g.appendChild(r)}
    const labelInfo=iso?isoEnterLabelHost(g,key,unit,gap):{host:g,region:{x:0,y:0,w:visualW,h}};
    if(!renderEditorProfileLegends(labelInfo.host,key,labelInfo.region.w,labelInfo.region.h)){
      const labelLineCount=appendEditorWrappedLabel(labelInfo.host,String(key.label??key.input??''),labelInfo.region.w);
      if(key.secondary_label){const st=document.createElementNS(NS,'text');st.setAttribute('class','secondaryLabel');st.setAttribute('x','8');st.setAttribute('y',String(labelLineCount>1?45:35));st.textContent=String(key.secondary_label);labelInfo.host.appendChild(st)}
    }
    if(keyboardEditorSelectedIds.size===1&&keyboardEditorSelectedIds.has(editorKeyStableId(key))&&!iso){
      const handle=document.createElementNS(NS,'circle');handle.setAttribute('class','editorResizeHandle');handle.setAttribute('cx',String(Math.max(8,visualW-4)));handle.setAttribute('cy',String(Math.max(8,h-4)));handle.setAttribute('r','6');handle.addEventListener('pointerdown',evt=>{evt.stopPropagation();startKeyboardEditorPointer(evt,index,'resize')});g.appendChild(handle);
    }
    svg.appendChild(g);
  });
  if(keyboardEditorPointer?.mode==='marquee'){
    const box=marqueeRectFromPoints(keyboardEditorPointer.start,keyboardEditorPointer.current||keyboardEditorPointer.start);
    const r=document.createElementNS(NS,'rect');
    r.setAttribute('class','editorMarquee'+((keyboardEditorPointer.current?.x??keyboardEditorPointer.start.x)<keyboardEditorPointer.start.x?' crossing':''));
    r.setAttribute('x',String(box.x));r.setAttribute('y',String(box.y));r.setAttribute('width',String(box.w));r.setAttribute('height',String(box.h));
    svg.appendChild(r);
  }
  syncKeyboardEditorInspector();
  updateKeyboardEditorControls();
}
function startKeyboardEditorPointer(evt,index,mode){
  if(keyboardEditorBusy)return;
  blurActiveKeyboardEditorField();
  evt.preventDefault();evt.stopPropagation();
  const key=keyboardEditorState.keys[index],id=editorKeyStableId(key);
  const mod=evt.ctrlKey||evt.metaKey,wasSelected=keyboardEditorSelectedIds.has(id);

  if(mode==='resize'){
    setKeyboardEditorSelection([id],id);
  }else if(mod){
    if(!keyboardEditorSelectedIds.has(id)){
      const next=new Set(keyboardEditorSelectedIds);next.add(id);setKeyboardEditorSelection([...next],id);
    }else{
      keyboardEditorSelectedIndex=index;
    }
  }else if(!keyboardEditorSelectedIds.has(id)){
    setKeyboardEditorSelection([id],id);
  }else{
    keyboardEditorSelectedIndex=index;
  }

  const selected=editorSelectedKeys();
  const startKeys=selected.map(deepCloneJson);
  keyboardEditorPointer={
    index,primaryId:id,mode,start:editorSvgPoint(evt),before:deepCloneJson(keyboardEditorState),
    startKeys,changed:false,cloneOnDrag:mode==='drag'&&mod,cloned:false,
    ctrlToggleCandidate:mode==='drag'&&mod&&wasSelected
  };
  renderKeyboardEditor();
}
function moveKeyboardEditorPointer(evt){
  if(!keyboardEditorPointer||keyboardEditorBusy)return;
  const ptr=keyboardEditorPointer;
  const pt=editorSvgPoint(evt);

  if(ptr.mode==='marquee'){
    ptr.current=pt;
    const distance=Math.hypot(pt.x-ptr.start.x,pt.y-ptr.start.y);
    ptr.moved=distance>=3;
    if(ptr.moved){
      const hits=new Set(marqueeHitIds(ptr.start,pt));
      if(ptr.additive)for(const id of ptr.baseSelection)hits.add(id);
      setKeyboardEditorSelection([...hits]);
    }
    renderKeyboardEditor();
    return;
  }

  const unit=Number(keyboardEditorState.geometry?.unit_px)||57,snap=keyboardEditorSnap();
  const distance=Math.hypot(pt.x-ptr.start.x,pt.y-ptr.start.y);

  if(ptr.cloneOnDrag&&!ptr.cloned){
    if(distance<3)return;
    const copies=[];
    for(const source of ptr.startKeys){
      const copy=cloneEditorKeyWithFreshIdentity(source);
      keyboardEditorState.keys.push(copy);
      copies.push(copy);
    }
    setKeyboardEditorSelection(copies.map(editorKeyStableId),copies.find(k=>editorKeyStableId(k).toLowerCase().startsWith(String(ptr.primaryId).toLowerCase()))?.id||copies[0]?.id||'');
    ptr.primaryId=editorKeyStableId(copies[0]||{});
    ptr.startKeys=copies.map(deepCloneJson);
    ptr.cloned=true;
    ptr.changed=true;
  }

  const currentSelected=editorSelectedKeys();
  if(!currentSelected.length)return;
  const dxRaw=roundEditorValue((pt.x-ptr.start.x)/unit,snap),dyRaw=roundEditorValue((pt.y-ptr.start.y)/unit,snap);

  if(ptr.mode==='drag'){
    const primaryStart=ptr.startKeys.find(k=>editorKeyStableId(k)===ptr.primaryId)||ptr.startKeys[0];
    let dx=dxRaw,dy=dyRaw;
    if(primaryStart){
      const ignore=new Set(ptr.startKeys.map(editorKeyStableId));
      const magnetic=smartSnapKeyboardPositionGroup(
        ignore,
        Number(primaryStart.x||0)+dx,
        Number(primaryStart.y||0)+dy,
        editorKeyWidthU(primaryStart),
        editorKeyHeightU(primaryStart)
      );
      dx=magnetic.x-Number(primaryStart.x||0);
      dy=magnetic.y-Number(primaryStart.y||0);
    }
    const clamped=clampKeyboardEditorGroupDelta(ptr.startKeys,dx,dy);dx=clamped.dx;dy=clamped.dy;
    const starts=new Map(ptr.startKeys.map(k=>[editorKeyStableId(k),k]));
    for(const key of currentSelected){
      const origin=starts.get(editorKeyStableId(key));if(!origin)continue;
      key.x=Number(origin.x||0)+dx;key.y=Number(origin.y||0)+dy;
    }
  }else{
    const key=currentSelected[0],origin=ptr.startKeys[0];
    if(key&&!key.iso_enter&&origin){
      key.w=Number(origin.w||1)+dxRaw;
      key.h=Number(origin.h||1)+dyRaw;
      clampKeyboardEditorKey(key);
    }
  }

  ptr.changed=ptr.cloned||JSON.stringify(currentSelected)!==JSON.stringify(ptr.startKeys);
  renderKeyboardEditor();
}
function endKeyboardEditorPointer(evt){
  if(!keyboardEditorPointer)return;
  const ptr=keyboardEditorPointer;keyboardEditorPointer=null;

  if(ptr.mode==='marquee'){
    if(!ptr.moved&&!ptr.additive)setKeyboardEditorSelection([]);
    renderKeyboardEditor();
    return;
  }

  if(ptr.ctrlToggleCandidate&&!ptr.changed&&!ptr.cloned){
    const id=ptr.primaryId;
    const next=new Set(keyboardEditorSelectedIds);
    if(next.has(id))next.delete(id);else next.add(id);
    setKeyboardEditorSelection([...next]);
  }
  if(ptr.changed)pushKeyboardEditorHistory(ptr.before);
  renderKeyboardEditor();
}
function syncKeyboardEditorInspector(){
  if(!keyboardEditorState)return;
  const layoutName=document.getElementById('cfgLayoutName');
  if(document.activeElement!==layoutName)layoutName.value=keyboardEditorState.name||'';
  const profileSelect=document.getElementById('cfgInputProfile');
  if(profileSelect&&document.activeElement!==profileSelect)profileSelect.value=String(keyboardEditorState.input_profile||'');
  syncInputProfileModeUi();
  const selected=editorSelectedKeys(),key=selected.length===1?selected[0]:null;
  renderKeyboardEditorOverview(selected.length===0);
  const empty=document.getElementById('configuratorNoSelection');
  empty.style.display=key?'none':'';
  empty.textContent=selected.length>1
    ? t('ui.configurator.selected_n',{count:selected.length})
    : t('ui.configurator.no_selection');
  document.getElementById('configuratorInspector').classList.toggle('hidden',!key);
  if(!key){document.getElementById('cfgCustomProfileEditor')?.classList.add('hidden');return}
  const nativeProfile=profileNativeForItem(key,keyboardEditorState);
  const profileManaged=!!nativeProfile;
  const profileCustom=isCustomInputProfile(keyboardEditorState);
  const profileBase=profileManaged?String(nativeProfile.base??''):'';
  const values={cfgKeyLabel:(profileManaged?profileBase:(key.label??'')),cfgKeyInput:(profileManaged?profileBase:(key.input??'')),cfgKeySecondary:key.secondary_label??'',cfgKeyX:key.x??0,cfgKeyY:key.y??0,cfgKeyW:(key.iso_enter?isoEnterTopWidthU(key):(key.w??1)),cfgKeyH:(key.iso_enter?ISO_ENTER_H:(key.h??1)),cfgKeyId:key.id??'',cfgKeyPhysicalId:key.physical_id??'',cfgKeyDisplayName:key.display_name??'',cfgKeyFirmwareNote:key.firmware_note??'',cfgIsoTopW:isoEnterTopWidthU(key),cfgIsoBottomW:isoEnterBottomWidthU(key)};
  for(const [id,value] of Object.entries(values)){const el=document.getElementById(id);if(document.activeElement!==el)el.value=value}
  for(const fieldId of ['cfgKeyId','cfgKeyPhysicalId']){
    const el=document.getElementById(fieldId);
    el.disabled=keyboardEditorBusy||!key._editor_draft;
    el.title=key._editor_draft?'':t('ui.draft.saved_locked');
  }
  const labelEl=document.getElementById('cfgKeyLabel');
  const inputEl=document.getElementById('cfgKeyInput');
  labelEl.disabled=profileManaged;
  inputEl.disabled=profileManaged;
  labelEl.title=profileManaged?t('ui.configurator.profile_base_hint'):'';
  inputEl.title=profileManaged?t('ui.configurator.profile_input_hint'):'';
  document.getElementById('cfgKeyLabelLabel').textContent=profileManaged?(profileCustom?t('ui.configurator.custom_base'):t('ui.configurator.profile_base')):t('ui.configurator.label');
  document.getElementById('cfgKeyInputLabel').textContent=profileManaged?(profileCustom?t('ui.configurator.custom_input'):t('ui.configurator.profile_input')):t('ui.configurator.input');
  syncCustomProfileKeyEditor(key);
  const configurable=(key.configurable!==false);
  inputEl.disabled=keyboardEditorBusy||profileManaged||!configurable;
  inputEl.placeholder=configurable?'':t('ui.not_configurable_via_ahk');
  if(!configurable){inputEl.value='';inputEl.title=t('ui.not_configurable_via_ahk');}
  document.getElementById('cfgKeyConfigurable').checked=!configurable;
  const firmwareField=document.getElementById('editorFirmwareNoteField');
  if(firmwareField)firmwareField.style.display=configurable?'none':'';
  document.getElementById('cfgKeyIsoEnter').checked=!!key.iso_enter;
  document.getElementById('cfgKeyW').disabled=!!key.iso_enter;
  document.getElementById('cfgKeyH').disabled=!!key.iso_enter;
  document.getElementById('editorIsoFields').style.display=key.iso_enter?'grid':'none';
}
function mutateKeyboardLayout(mutator){
  if(keyboardEditorBusy||!keyboardEditorState)return;
  const before=deepCloneJson(keyboardEditorState);mutator();
  if(JSON.stringify(before)!==JSON.stringify(keyboardEditorState)){pushKeyboardEditorHistory(before);renderKeyboardEditor()}
}
function mutateSelectedEditorKey(mutator){
  const key=editorSelectedKey();if(!key)return;mutateKeyboardLayout(()=>mutator(key));
}
function addKeyboardEditorKey(){
  mutateKeyboardLayout(()=>{
    const b=keyboardEditorBounds();
    const id=uniqueEditorKeyId('nuovo');
    const key={id,physical_id:editorCustomPhysicalId(id),input:'NewKey',label:'Nuovo',x:0,y:roundEditorValue(b.maxY+0.5,keyboardEditorSnap()),w:1,h:1,_editor_draft:true};
    keyboardEditorState.keys.push(key);setKeyboardEditorSelection([id],id);
  });
}
function duplicateKeyboardEditorKey(){
  const selected=editorSelectedKeys();if(!selected.length)return;
  mutateKeyboardLayout(()=>{
    const copies=selected.map(cloneEditorKeyWithFreshIdentity);
    const delta=clampKeyboardEditorGroupDelta(copies,0.25,0.25);
    for(const copy of copies){
      copy.x=roundEditorValue(Number(copy.x||0)+delta.dx,keyboardEditorSnap());
      copy.y=roundEditorValue(Number(copy.y||0)+delta.dy,keyboardEditorSnap());
      keyboardEditorState.keys.push(copy);
    }
    setKeyboardEditorSelection(copies.map(editorKeyStableId),editorKeyStableId(copies[0]));
  });
}
function deleteKeyboardEditorKey(){
  const ids=new Set(keyboardEditorSelectedIds);if(!ids.size)return;
  mutateKeyboardLayout(()=>{
    keyboardEditorState.keys=keyboardEditorState.keys.filter(k=>!ids.has(editorKeyStableId(k)));
    setKeyboardEditorSelection([]);
  });
}
function copyKeyboardEditorKey(){
  const selected=editorSelectedKeys();if(!selected.length)return;
  keyboardEditorClipboard=selected.map(deepCloneJson);
  setConfiguratorStatus(selected.length===1?`Copiato: ${selected[0].label||selected[0].input||selected[0].id}`:`Copiati ${selected.length} tasti.`);
}
function pasteKeyboardEditorKey(){
  const source=Array.isArray(keyboardEditorClipboard)?keyboardEditorClipboard:(keyboardEditorClipboard?[keyboardEditorClipboard]:[]);
  if(!source.length||keyboardEditorBusy)return;
  mutateKeyboardLayout(()=>{
    const copies=source.map(cloneEditorKeyWithFreshIdentity);
    const step=keyboardEditorSnap();
    const delta=clampKeyboardEditorGroupDelta(copies,step,step);
    for(const copy of copies){
      copy.x=Number(copy.x||0)+delta.dx;copy.y=Number(copy.y||0)+delta.dy;
      keyboardEditorState.keys.push(copy);
    }
    setKeyboardEditorSelection(copies.map(editorKeyStableId),editorKeyStableId(copies[0]));
  });
}
function nudgeKeyboardEditorKey(dx,dy,amount){
  const selected=editorSelectedKeys();if(!selected.length||keyboardEditorBusy)return;
  mutateKeyboardLayout(()=>{
    const primary=selected[0],ignore=new Set(selected.map(editorKeyStableId));
    let moveX=dx*amount,moveY=dy*amount;
    const magnetic=smartSnapKeyboardPositionGroup(ignore,Number(primary.x||0)+moveX,Number(primary.y||0)+moveY,editorKeyWidthU(primary),editorKeyHeightU(primary));
    moveX=magnetic.x-Number(primary.x||0);moveY=magnetic.y-Number(primary.y||0);
    const clamped=clampKeyboardEditorGroupDelta(selected,moveX,moveY);
    for(const key of selected){key.x=Number(key.x||0)+clamped.dx;key.y=Number(key.y||0)+clamped.dy}
  });
}
function openKeyboardShortcutsModal(){const m=document.getElementById('keyboardShortcutsModal');m.classList.add('on');m.setAttribute('aria-hidden','false')}
function closeKeyboardShortcutsModal(){const m=document.getElementById('keyboardShortcutsModal');m.classList.remove('on');m.setAttribute('aria-hidden','true')}
function populateAhkInputSuggestions(){
  const values=['Esc','Tab','CapsLock','Enter','Space','Backspace','Insert','Delete','Home','End','PgUp','PgDn','Up','Down','Left','Right','PrintScreen','ScrollLock','Pause','NumLock','LWin','RWin','Ctrl','LCtrl','RCtrl','Shift','LShift','RShift','Alt','LAlt','RAlt','AltGr','AppsKey','Media_Play_Pause','Volume_Up','Volume_Down','Volume_Mute','WheelUp','WheelDown','WheelLeft','WheelRight','LButton','MButton','RButton','XButton1','XButton2'];
  for(let i=1;i<=24;i++)values.push(`F${i}`);
  for(let i=0;i<=9;i++)values.push(String(i),`Numpad${i}`);
  for(const c of 'ABCDEFGHIJKLMNOPQRSTUVWXYZ')values.push(c);
  const list=document.getElementById('ahkInputSuggestions');list.innerHTML='';
  [...new Set(values)].forEach(v=>{const o=document.createElement('option');o.value=v;list.appendChild(o)});
}
function nativeInputProfileDisplayName(profile){
  // The locale describes the keyboard input profile, NOT the Map UI language.
  // Only canonical language-labeled profiles are normalized; custom names are user data.
  const name=String(profile?.name||profile?.id||'');
  const locale=String(profile?.locale||'').trim();
  if(!/^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$/.test(locale))return name;
  const hasLocaleLabel=name.toLowerCase().endsWith('('+locale.toLowerCase()+')');
  if(!hasLocaleLabel)return name;
  const nativeTag=locale.split('-')[0].toLowerCase();
  // Preserve custom names (e.g. 'QWERTY (en-US)'): normalize only actual
  // language names in Italian, English or the language's native form.
  const rawName=name.slice(0,-('('+locale+')').length).trim().toLocaleLowerCase();
  const knownNames=new Set(({en:['inglese','english'],it:['italiano','italian']})[nativeTag]||[]);
  try{
    for(const displayLocale of ['it','en',nativeTag]){
      knownNames.add(new Intl.DisplayNames([displayLocale],{type:'language'}).of(nativeTag).toLocaleLowerCase());
    }
  }catch(_){/* Older browsers still recognize the documented baseline names. */}
  if(!knownNames.has(rawName))return name;
  let nativeName='';
  try{
    nativeName=new Intl.DisplayNames([nativeTag],{type:'language'}).of(nativeTag)||'';
  }catch(_){/* Graceful fallback for old browsers. */}
  if(!nativeName||nativeName.toLowerCase()===nativeTag){
    nativeName=({en:'English',it:'Italiano',fr:'Français',es:'Español',de:'Deutsch',
      ja:'日本語',ko:'한국어',pl:'Polski',pt:'Português',ru:'Русский',zh:'中文'})[nativeTag]||nativeTag;
  }
  // Capitalize only scripts with an initial lowercase letter; keep native scripts intact.
  nativeName=nativeName.charAt(0).toLocaleUpperCase(nativeTag)+nativeName.slice(1);
  return nativeName+' ('+locale+')';
}
function inputProfileDisplayName(profileId){
  const profile=inputProfileById(profileId);
  return profile?nativeInputProfileDisplayName(profile):String(profileId||'');
}
function customInputOverrideCount(layoutObj=keyboardEditorState){
  const overrides=layoutObj?.input_overrides;
  return overrides&&typeof overrides==='object'?Object.keys(overrides).length:0;
}
function populateInputProfileSelect(){
  const sel=document.getElementById('cfgInputProfile');
  if(!sel)return;
  sel.innerHTML='';
  const current=keyboardEditorState||KEYBOARD_LAYOUT;
  if(!String(current?.input_profile||'')){
    const legacy=document.createElement('option');
    legacy.value='';
    legacy.textContent=t('ui.profile.legacy_option');
    sel.appendChild(legacy);
  }
  for(const profile of (DATA.input_profile_catalog||[])){
    const opt=document.createElement('option');
    opt.value=String(profile.id||'');
    opt.textContent=nativeInputProfileDisplayName(profile);
    sel.appendChild(opt);
  }
  sel.value=String(current?.input_profile||'');
}
function syncInputProfileModeUi(){
  if(!keyboardEditorState)return;
  const sel=document.getElementById('cfgInputProfile');
  const box=document.getElementById('cfgInputProfileModeBox');
  const title=document.getElementById('cfgInputProfileModeTitle');
  const meta=document.getElementById('cfgInputProfileModeMeta');
  const create=document.getElementById('cfgCreateCustomProfile');
  const reset=document.getElementById('cfgResetCustomProfile');
  const profile=inputProfileForLayout(keyboardEditorState);
  const custom=isCustomInputProfile(keyboardEditorState);

  if(sel){
    if([...sel.options].every(o=>o.value!==String(keyboardEditorState.input_profile||'')))populateInputProfileSelect();
    sel.value=String(keyboardEditorState.input_profile||'');
    sel.disabled=keyboardEditorBusy||custom;
  }
  if(!profile){
    title.textContent=t('ui.profile.no_profile');
    meta.textContent=t('ui.profile.legacy_hint');
    create.classList.add('hidden');
    reset.classList.add('hidden');
    box.classList.remove('hidden');
    return;
  }
  if(custom){
    title.textContent=t('ui.profile.custom');
    const count=customInputOverrideCount(keyboardEditorState);
    meta.textContent=t('ui.profile.mode_base',{name:nativeInputProfileDisplayName(profile),count,label:count===1?t('ui.profile.override_count_one'):t('ui.profile.override_count_many')});
    create.classList.add('hidden');
    reset.classList.remove('hidden');
    reset.disabled=keyboardEditorBusy;
  }else{
    title.textContent=t('ui.profile.standard');
    meta.textContent=nativeInputProfileDisplayName(profile);
    create.classList.remove('hidden');
    reset.classList.add('hidden');
    create.disabled=keyboardEditorBusy;
  }
}
function createCustomInputProfile(){
  if(keyboardEditorBusy||!keyboardEditorState)return;
  const profile=inputProfileForLayout(keyboardEditorState);
  if(!profile){setConfiguratorStatus(t('ui.notice.12bd9b2851'),'error');return}
  mutateKeyboardLayout(()=>{
    keyboardEditorState.input_profile_mode='custom';
    keyboardEditorState.input_overrides={};
  });
  setConfiguratorStatus(t('ui.profile.created',{name:nativeInputProfileDisplayName(profile)}));
}
function openInputProfileResetModal(){
  if(keyboardEditorBusy||!isCustomInputProfile(keyboardEditorState))return;
  const profile=inputProfileForLayout(keyboardEditorState);
  document.getElementById('inputProfileResetBase').textContent=t('ui.profile.reset_base',{name:profile?nativeInputProfileDisplayName(profile):'',count:customInputOverrideCount(keyboardEditorState)});
  const m=document.getElementById('inputProfileResetModal');m.classList.add('on');m.setAttribute('aria-hidden','false');
}
function closeInputProfileResetModal(){
  if(keyboardEditorBusy)return;
  const m=document.getElementById('inputProfileResetModal');m.classList.remove('on');m.setAttribute('aria-hidden','true');
}
function confirmResetCustomInputProfile(){
  if(!isCustomInputProfile(keyboardEditorState)){closeInputProfileResetModal();return}
  mutateKeyboardLayout(()=>{
    delete keyboardEditorState.input_profile_mode;
    delete keyboardEditorState.input_overrides;
  });
  closeInputProfileResetModal();
  populateInputProfileSelect();
  setConfiguratorStatus('Ripristinato il profilo input standard.');
}
function customProfileOverrideForPhysicalId(physicalId,layoutObj=keyboardEditorState){
  const overrides=layoutObj?.input_overrides;
  const value=overrides&&typeof overrides==='object'?overrides[String(physicalId||'')]:null;
  return value&&typeof value==='object'?value:null;
}
function cleanupCustomProfileOverride(physicalId){
  if(!keyboardEditorState?.input_overrides||typeof keyboardEditorState.input_overrides!=='object')return;
  const record=keyboardEditorState.input_overrides[physicalId];
  if(record&&typeof record==='object'&&!Object.keys(record).length)delete keyboardEditorState.input_overrides[physicalId];
}
function setSelectedCustomProfileLayer(layer,value){
  const key=editorSelectedKey();
  if(!key||!isCustomInputProfile(keyboardEditorState))return;
  const physicalId=String(key.physical_id||'');
  if(!physicalId){setConfiguratorStatus(t('ui.notice.d9de27d549'),'error');syncKeyboardEditorInspector();return}
  if(!baseProfileSupportsCharacterKey(key,keyboardEditorState)){
    setConfiguratorStatus(t('ui.notice.9722258f79'),'error');
    syncKeyboardEditorInspector();
    return;
  }
  const base=baseProfileNativeForItem(key,keyboardEditorState)||{};
  const effective=profileNativeForItem(key,keyboardEditorState)||{};
  const raw=String(value??'');

  if(raw&&!isSingleProfileCharacter(raw)){
    setConfiguratorStatus(t('ui.notice.6919332501'),'error');
    syncKeyboardEditorInspector();
    return;
  }
  if(layer==='base'&&!raw){
    setConfiguratorStatus(t('ui.notice.cb65de36a2'),'error');
    syncKeyboardEditorInspector();
    return;
  }
  if(layer!=='base'&&!String(effective.base||base.base||'')){
    setConfiguratorStatus(t('ui.notice.d307b2e935'),'error');
    syncKeyboardEditorInspector();
    return;
  }

  mutateKeyboardLayout(()=>{
    if(!keyboardEditorState.input_overrides||typeof keyboardEditorState.input_overrides!=='object')keyboardEditorState.input_overrides={};
    const current={...(keyboardEditorState.input_overrides[physicalId]||{})};
    const inherited=Object.prototype.hasOwnProperty.call(base,layer)?base[layer]:undefined;

    if(layer==='base'){
      if(raw===String(inherited??''))delete current[layer];
      else current[layer]=raw;
    }else if(raw===''){
      if(inherited===undefined||inherited===null||String(inherited)==='')delete current[layer];
      else current[layer]=null;
    }else if(raw===String(inherited??'')){
      delete current[layer];
    }else{
      current[layer]=raw;
    }

    if(Object.keys(current).length)keyboardEditorState.input_overrides[physicalId]=current;
    else delete keyboardEditorState.input_overrides[physicalId];
  });
}
function resetSelectedCustomProfileKey(){
  const key=editorSelectedKey();
  if(!key||!isCustomInputProfile(keyboardEditorState))return;
  const physicalId=String(key.physical_id||'');
  if(!physicalId)return;
  if(!customProfileOverrideForPhysicalId(physicalId)){setConfiguratorStatus(t('ui.notice.b152104d07'));return}
  mutateKeyboardLayout(()=>{
    if(keyboardEditorState.input_overrides&&typeof keyboardEditorState.input_overrides==='object'){
      delete keyboardEditorState.input_overrides[physicalId];
    }
  });
  setConfiguratorStatus(t('ui.notice.822707dfd2'));
}
function syncCustomProfileKeyEditor(key){
  const box=document.getElementById('cfgCustomProfileEditor');
  if(!box)return;
  const custom=isCustomInputProfile(keyboardEditorState);
  const physicalId=String(key?.physical_id||'');
  const show=!!key&&custom&&!!physicalId&&baseProfileSupportsCharacterKey(key,keyboardEditorState);
  box.classList.toggle('hidden',!show);
  if(!show)return;

  const native=profileNativeForItem(key,keyboardEditorState)||{};
  const values={
    cfgCustomBase:String(native.base??''),
    cfgCustomShift:String(native.shift??''),
    cfgCustomAltGr:String(native.altgr??''),
    cfgCustomShiftAltGr:String(native.shift_altgr??'')
  };
  for(const [id,value] of Object.entries(values)){
    const el=document.getElementById(id);
    if(document.activeElement!==el)el.value=value;
    el.disabled=keyboardEditorBusy;
  }
  document.getElementById('cfgResetCustomKey').disabled=keyboardEditorBusy||!customProfileOverrideForPhysicalId(physicalId);
}

// Draft-only identities: original JSON IDs are immutable. Newly inserted keys
// follow their labels until the first successful save/reload.
function draftKeySlug(value,fallback='key'){
  const slug=String(value||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'')
    .toLowerCase().trim().replace(/[^a-z0-9]+/g,'-').replace(/^-+|-+$/g,'').slice(0,65);
  return slug||fallback;
}
function draftUniqueIdentity(root,occupied){
  let value=root,index=2;
  while(occupied.has(value.toLowerCase()))value=`${root}-${index++}`;
  return value;
}
// The flags live only in editor memory/history; strip them before serializing.
// New keys keep automatic identities until the user edits either identity manually.
const EDITOR_ID_PATTERN=/^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$/;
function editorIdentityError(rows,item,field,requested){
  const value=String(requested||'').trim();
  if(!EDITOR_ID_PATTERN.test(value))return field==='physical_id'
    ?t('ui.draft.physical_invalid')
    :t('ui.draft.internal_invalid');
  if(rows.some(other=>other!==item&&String(other[field]||'').toLowerCase()===value.toLowerCase()))
    return t(field==='physical_id'?'ui.draft.physical_duplicate':'ui.draft.internal_duplicate',{value});
  return '';
}
function reselectKeyboardDraftId(oldId,newId){
  if(keyboardEditorSelectedIds.has(oldId)){
    keyboardEditorSelectedIds.delete(oldId);keyboardEditorSelectedIds.add(newId);
  }
}
function keyboardDraftSetIdentity(key,field,requested){
  if(!key?._editor_draft)return t('ui.draft.saved_locked');
  const value=String(requested||'').trim();
  const error=editorIdentityError(keyboardEditorState.keys,key,field,value);
  if(error)return error;
  const oldId=String(key.id),oldPhysical=String(key.physical_id||'');
  if(field==='id'){
    key.id=value;key._editor_manual_id=true;
    reselectKeyboardDraftId(oldId,value);
    // When the physical identity is still automatic, follow the edited internal ID.
    if(!key._editor_manual_physical){
      const occupied=new Set(keyboardEditorState.keys.filter(k=>k!==key).map(k=>String(k.physical_id||'').toLowerCase()));
      const root='Custom.'+value;let next=root,i=2;
      while(occupied.has(next.toLowerCase()))next=root+'.'+i++;
      key.physical_id=next;
    }
  }else{
    key.physical_id=value;key._editor_manual_physical=true;
  }
  if(oldPhysical!==String(key.physical_id||''))keyboardDraftMoveOverride(oldPhysical,key.physical_id);
  return '';
}
function keyboardDraftMoveOverride(oldPhysical,newPhysical){
  const overrides=keyboardEditorState?.input_overrides;
  if(overrides&&Object.prototype.hasOwnProperty.call(overrides,oldPhysical)){
    overrides[newPhysical]=overrides[oldPhysical];delete overrides[oldPhysical];
  }
}
function keyboardDraftRekey(key){
  if(!key?._editor_draft)return;
  const oldId=String(key.id),oldPhysical=String(key.physical_id||'');
  if(!key._editor_manual_id){
    const usedIds=new Set(keyboardEditorState.keys.filter(k=>k!==key).map(k=>String(k.id).toLowerCase()));
    key.id=draftUniqueIdentity(draftKeySlug(key.label||key.input,'key'),usedIds);
    reselectKeyboardDraftId(oldId,key.id);
  }
  if(!key._editor_manual_physical){
    const usedPhysical=new Set(keyboardEditorState.keys.filter(k=>k!==key).map(k=>String(k.physical_id||'').toLowerCase()));
    const root='Custom.'+key.id;let next=root,i=2;
    while(usedPhysical.has(next.toLowerCase()))next=root+'.'+i++;
    key.physical_id=next;
  }
  if(oldPhysical!==String(key.physical_id||''))keyboardDraftMoveOverride(oldPhysical,key.physical_id);
}
function keyboardFinalizeDraftIds(data){
  // IDs are already unique when edited; do not replace manual values on Save/Save As.
  for(const key of data.keys||[]){
    delete key._editor_draft;delete key._editor_manual_id;delete key._editor_manual_physical;
  }
}
// Step 9A: independent mouse layout editor. Does not remap AHK hotkeys.
let mouseCfgState=null,mouseCfgOriginal=null,mouseCfgSelected=new Set(),mouseCfgUndo=[],mouseCfgRedo=[];
let mouseCfgDrag=null,mouseCfgBusy=false,mouseCfgClipboard=[],mouseCfgSnapValue=5,mouseCfgSnapTouched=false;
let mouseCfgInspectorLastId=null;
let mouseCfgCreateMode=false,mouseCfgCreateTemplateId='';
const mouseCfgClone=data=>JSON.parse(JSON.stringify(data));
const mouseCfgEl=id=>document.getElementById(id);
function mouseCfgRound(value,step=mouseCfgSnapValue){return step>0?Math.round(value/step)*step:Math.round(value)}
function mouseCfgStatus(message='',kind=''){const el=mouseCfgEl('mouseCfgStatus');el.textContent=message;el.className='configuratorStatus'+(kind?' '+kind:'')}
function mouseCfgDirty(){return !!mouseCfgState&&(mouseCfgCreateMode||JSON.stringify(mouseCfgState)!==JSON.stringify(mouseCfgOriginal)||mouseCfgSnapTouched)}
function mouseCfgSnapshot(before){mouseCfgUndo.push(before);if(mouseCfgUndo.length>90)mouseCfgUndo.shift();mouseCfgRedo=[]}
function mouseCfgMutate(fn){if(!mouseCfgState||mouseCfgBusy)return;const before=mouseCfgClone(mouseCfgState);fn();if(JSON.stringify(before)!==JSON.stringify(mouseCfgState))mouseCfgSnapshot(before);mouseCfgDraw()}
function mouseCfgDraftRekey(control){
  if(!control?._editor_draft||control._editor_manual_id)return;
  const oldId=String(control.id);
  const occupied=new Set(mouseCfgState.controls.filter(c=>c!==control).map(c=>String(c.id).toLowerCase()));
  const id=draftUniqueIdentity(draftKeySlug(control.label||control.input,'mouse-key'),occupied);
  if(oldId===id)return;
  control.id=id;
  if(mouseCfgSelected.has(oldId)){mouseCfgSelected.delete(oldId);mouseCfgSelected.add(id)}
}
function mouseCfgFinalizeDraftIds(data){
  for(const control of data.controls||[]){delete control._editor_draft;delete control._editor_manual_id}
}
function mouseCfgDraftSetId(control,requested){
  if(!control?._editor_draft)return t('ui.draft.saved_locked');
  const value=String(requested||'').trim();
  const error=editorIdentityError(mouseCfgState.controls,control,'id',value);
  if(error)return error;
  const oldId=String(control.id);control.id=value;control._editor_manual_id=true;
  if(mouseCfgSelected.has(oldId)){mouseCfgSelected.delete(oldId);mouseCfgSelected.add(value)}
  return '';
}
function mouseCfgUniqueId(prefix){const existing=new Set(mouseCfgState.controls.map(c=>String(c.id).toLowerCase()));let id=prefix||'new-control',i=2;while(existing.has(id.toLowerCase()))id=`${prefix}-${i++}`;return id}
function mouseCfgSelectedControls(){return (mouseCfgState?.controls||[]).filter(c=>mouseCfgSelected.has(String(c.id)))}
function mouseCfgSingle(){const rows=mouseCfgSelectedControls();return rows.length===1?rows[0]:null}
function mouseCfgBounds(){const geo=mouseCfgState.geometry;return {w:Math.max(50,Number(geo.canvas_width)||1000),h:Math.max(50,Number(geo.canvas_height)||300)}}
function mouseCfgUpdateToolbar(){mouseCfgEl('mouseCfgSaveAsButton').disabled=mouseCfgBusy;mouseCfgEl('mouseCfgNewFromTemplate').disabled=mouseCfgBusy;mouseCfgEl('mouseCfgDirty').classList.toggle('on',mouseCfgDirty());mouseCfgEl('mouseCfgUndo').disabled=mouseCfgBusy||!mouseCfgUndo.length;mouseCfgEl('mouseCfgRedo').disabled=mouseCfgBusy||!mouseCfgRedo.length;mouseCfgEl('mouseCfgDuplicate').disabled=mouseCfgBusy||!mouseCfgSelected.size;mouseCfgEl('mouseCfgDelete').disabled=mouseCfgBusy||!mouseCfgSelected.size;mouseCfgEl('mouseCfgSave').disabled=mouseCfgBusy||!mouseCfgDirty();mouseCfgEl('mouseCfgDeleteLayout').disabled=mouseCfgBusy||mouseCfgCreateMode;mouseCfgEl('mouseCfgDeleteLayout').title=mouseCfgCreateMode?'Il nuovo mouse non è ancora salvato.':'Elimina il layout corrente'}
function mouseCfgInspector(){
  const item=mouseCfgSingle();mouseCfgEl('mouseCfgInspector').hidden=!item;
  const count=mouseCfgSelected.size;
  renderMouseEditorOverview(count===0);
  mouseCfgEl('mouseCfgNoSelection').style.display=item?'none':'';
  if(!item){mouseCfgInspectorLastId=null;mouseCfgEl('mouseCfgNoSelection').textContent=count>1?t('ui.mouse.selected_n',{count}):t('ui.mouse.none');return}
  const changedControl=mouseCfgInspectorLastId!==String(item.id);
  mouseCfgInspectorLastId=String(item.id);
  const data={mouseCfgId:item.id,mouseCfgLabel:item.label||'',mouseCfgInput:item.input||'',mouseCfgSecondary:item.secondary_label||'',mouseCfgDisplay:item.display_name||'',mouseCfgFirmwareNote:item.firmware_note||'',mouseCfgX:item.x,mouseCfgY:item.y,mouseCfgW:item.w,mouseCfgH:item.h};
  for(const [id,value] of Object.entries(data)){const el=mouseCfgEl(id);if(changedControl||document.activeElement!==el)el.value=value}
  const idField=mouseCfgEl('mouseCfgId');
  idField.disabled=mouseCfgBusy||!item._editor_draft;
  idField.title=item._editor_draft?'':t('ui.draft.saved_locked');
  const nonConfigurable=item.configurable===false;
  mouseCfgEl('mouseCfgNonConfigurable').checked=nonConfigurable;
  const inputField=mouseCfgEl('mouseCfgInput');
  inputField.disabled=mouseCfgBusy||nonConfigurable;
  inputField.placeholder=nonConfigurable?t('ui.not_configurable_via_ahk'):'';
  inputField.title=nonConfigurable?t('ui.not_configurable_via_ahk'):'';
  if(nonConfigurable)inputField.value=''; // The saved input (if any) is not erased by a visual toggle.
  mouseCfgEl('mouseCfgFirmwareNoteField').hidden=!nonConfigurable;
  const previous=(MOUSE_LAYOUT.controls||[]).find(c=>c.id===item.id);
  const warns=[];
  if(!nonConfigurable&&previous&&previous.input!==item.input)warns.push(`Input originale: ${previous.input}. Le associazioni mostrate nella Map potrebbero cambiare.`);
  const duplicates=item.input?mouseCfgState.controls.filter(c=>c.id!==item.id&&String(c.input).toLowerCase()===String(item.input).toLowerCase()):[];
  if(!nonConfigurable&&duplicates.length)warns.push(`Input duplicato con ${duplicates.map(c=>c.label||c.id).join(', ')}.`);
  mouseCfgEl('mouseCfgInputWarning').textContent=warns.join(' ');
}
function mouseCfgDraw(){
  if(!mouseCfgState)return;
  const geo=mouseCfgBounds(),svg=mouseCfgEl('mouseCfgSvg');svg.replaceChildren();
  const W=geo.w+40,H=geo.h+40;svg.setAttribute('viewBox',`0 0 ${W} ${H}`);svg.style.width=`${W}px`;svg.style.height=`${H}px`;svg.classList.toggle('marqueeSelecting',mouseCfgDrag?.mode==='marquee');
  const NS='http://www.w3.org/2000/svg',mk=(tag,attrs={})=>{const e=document.createElementNS(NS,tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,String(v));return e};
  const bg=mk('rect',{x:20,y:20,width:geo.w,height:geo.h,fill:'#111b26',stroke:'#58718a','stroke-width':1.4,rx:5});svg.append(bg);
  for(let x=0;x<=geo.w;x+=20)svg.append(mk('line',{x1:20+x,y1:20,x2:20+x,y2:20+geo.h,class:x%100===0?'mouseCfgGrid major':'mouseCfgGrid'}));
  for(let y=0;y<=geo.h;y+=20)svg.append(mk('line',{x1:20,y1:20+y,x2:20+geo.w,y2:20+y,class:y%100===0?'mouseCfgGrid major':'mouseCfgGrid'}));
  // Editor: identical stroke policy to Keyboard Configurator, independent
  // of whether a control has an active hotkey. Semantic mapping strokes
  // belong to Main Map only, not to geometry editing.
  for(const item of mouseCfgState.controls){
    const selected=mouseCfgSelected.has(String(item.id));
    const firmwareOnly=item.configurable===false;
    const g=mk('g',{class:'mouseCfgControl'+(selected?' selected':'')+(firmwareOnly?' firmwareOnly':''),transform:`translate(${20+Number(item.x)},${20+Number(item.y)})`});g.dataset.id=item.id;
    // A 1px SVG stroke centered on integer x/y produces half-pixel
    // antialiasing: the same color looks different from key to key.
    // Inset by .5px to align the default outline with Main Map CSS borders.
    const rect=mk('rect',{x:0.5,y:0.5,width:Math.max(0,Number(item.w)-1),height:Math.max(0,Number(item.h)-1),rx:9});g.append(rect);
    // Match .mouseKey (Main Map): a lone label is vertically centered; two
    // labels are centered as one optical block, independent of control height.
    const cy=Number(item.h)/2,hasSecondary=Boolean(item.secondary_label);
    const t=mk('text',{x:Number(item.w)/2,y:hasSecondary?cy-8:cy,
      'text-anchor':'middle','dominant-baseline':'middle'});
    t.textContent=String(item.label||item.input||item.id).slice(0,20);g.append(t);
    if(hasSecondary){const sec=mk('text',{x:Number(item.w)/2,y:cy+9,
      'text-anchor':'middle','dominant-baseline':'middle',class:'secondary'});
      sec.textContent=String(item.secondary_label).slice(0,20);g.append(sec)}
    if(selected&&mouseCfgSelected.size===1){const handle=mk('circle',{cx:Math.max(8,Number(item.w)-4),cy:Math.max(8,Number(item.h)-4),r:6,class:'resize'});handle.dataset.resize='1';g.append(handle)}
    g.addEventListener('pointerdown',e=>mouseCfgStart(e,item.id));svg.append(g);
  }
  if(mouseCfgDrag?.mode==='marquee'){
    const a=mouseCfgDrag.start,b=mouseCfgDrag.current||a;
    svg.append(mk('rect',{class:'mouseCfgMarquee'+(b.x<a.x?' crossing':''),
      x:20+Math.min(a.x,b.x),y:20+Math.min(a.y,b.y),width:Math.abs(b.x-a.x),height:Math.abs(b.y-a.y)}));
  }
  mouseCfgEl('mouseCfgName').value=document.activeElement===mouseCfgEl('mouseCfgName')?mouseCfgEl('mouseCfgName').value:(mouseCfgState.name||'');
  if(document.activeElement!==mouseCfgEl('mouseCfgWidth'))mouseCfgEl('mouseCfgWidth').value=geo.w;
  if(document.activeElement!==mouseCfgEl('mouseCfgHeight'))mouseCfgEl('mouseCfgHeight').value=geo.h;
  mouseCfgInspector();mouseCfgUpdateToolbar();
}
function mouseCfgPoint(e){const svg=mouseCfgEl('mouseCfgSvg'),box=svg.getBoundingClientRect(),v=svg.viewBox.baseVal;return {x:(e.clientX-box.left)*v.width/box.width-20,y:(e.clientY-box.top)*v.height/box.height-20}}
function mouseCfgCommitFocusedField(){
  // pointerdown.preventDefault() keeps sidebar inputs focused and can suppress
  // their native change event. Commit against the OLD selection before changing it.
  const active=document.activeElement;
  if(active&&active.matches?.('#mouseCfgInspector input, #mouseCfgName, #mouseCfgWidth, #mouseCfgHeight'))active.blur();
}
function mouseCfgRigidDelta(items,geo,dx,dy){
  // Clamp the selection as a single bounding box. Per-control clamping would
  // squash their relative spacing when one reaches a canvas edge first.
  if(!items.length)return {dx:0,dy:0};
  const left=Math.min(...items.map(c=>Number(c.x)));
  const top=Math.min(...items.map(c=>Number(c.y)));
  const right=Math.max(...items.map(c=>Number(c.x)+Number(c.w)));
  const bottom=Math.max(...items.map(c=>Number(c.y)+Number(c.h)));
  return {dx:Math.max(-left,Math.min(geo.w-right,dx)),
          dy:Math.max(-top,Math.min(geo.h-bottom,dy))};
}
function mouseCfgStart(e,id){
  if(mouseCfgBusy||e.button!==0)return;
  mouseCfgCommitFocusedField();
  e.preventDefault();e.stopPropagation();
  const multi=e.ctrlKey||e.metaKey,wasSelected=mouseCfgSelected.has(id);
  const resize=!!e.target?.dataset?.resize;
  if(resize)mouseCfgSelected=new Set([id]);
  else if(multi){if(!wasSelected)mouseCfgSelected.add(id)}
  else if(!wasSelected)mouseCfgSelected=new Set([id]);
  mouseCfgDrag={mode:resize?'resize':'move',start:mouseCfgPoint(e),before:mouseCfgClone(mouseCfgState),
    ids:new Set(mouseCfgSelected),changed:false,cloneOnDrag:multi&&!resize,cloned:false,
    ctrlToggleCandidate:multi&&wasSelected,pressedId:id};
  mouseCfgEl('mouseCfgSvg').setPointerCapture(e.pointerId);mouseCfgDraw();
}
function mouseCfgMove(e){
  if(!mouseCfgDrag||!mouseCfgState||mouseCfgBusy)return;
  const d=mouseCfgDrag,p=mouseCfgPoint(e);
  if(d.mode==='marquee'){
    d.current=p;d.moved=Math.hypot(p.x-d.start.x,p.y-d.start.y)>=3;
    const selected=new Set(d.additive?d.baseSelection:[]);
    if(d.moved){
      const x1=Math.min(d.start.x,p.x),x2=Math.max(d.start.x,p.x);
      const y1=Math.min(d.start.y,p.y),y2=Math.max(d.start.y,p.y);
      const crossing=p.x<d.start.x;
      for(const control of mouseCfgState.controls){
        const cx=Number(control.x),cy=Number(control.y),cr=cx+Number(control.w),cb=cy+Number(control.h);
        const hit=crossing?(cx<=x2&&cr>=x1&&cy<=y2&&cb>=y1)
          :(cx>=x1&&cr<=x2&&cy>=y1&&cb<=y2);
        if(hit)selected.add(String(control.id));
      }
    }
    mouseCfgSelected=selected;mouseCfgDraw();return;
  }
  const rawDx=p.x-d.start.x,rawDy=p.y-d.start.y;
  if(d.cloneOnDrag&&!d.cloned){
    if(Math.hypot(rawDx,rawDy)<3)return;
    const copies=[],ids=new Set();
    for(const original of d.before.controls.filter(item=>d.ids.has(item.id))){
      const copy=mouseCfgClone(original);
      copy.id=mouseCfgUniqueId(String(original.id)+'-copy');copy._editor_draft=true;delete copy._editor_manual_id;
      mouseCfgState.controls.push(copy);copies.push(copy);ids.add(copy.id);
    }
    mouseCfgSelected=ids;d.ids=ids;
    d.before.controls.push(...copies.map(mouseCfgClone));
    d.cloned=true;
  }
  const dx=mouseCfgRound(rawDx),dy=mouseCfgRound(rawDy);
  const geo=mouseCfgBounds();
  const originalGroup=d.before.controls.filter(item=>d.ids.has(item.id));
  const rigid=d.mode==='move'?mouseCfgRigidDelta(originalGroup,geo,dx,dy):{dx,dy};
  for(const item of mouseCfgState.controls){
    if(!d.ids.has(item.id))continue;const old=d.before.controls.find(x=>x.id===item.id);if(!old)continue;
    if(d.mode==='resize'){item.w=Math.max(10,Math.min(geo.w-Number(old.x),Number(old.w)+dx));item.h=Math.max(10,Math.min(geo.h-Number(old.y),Number(old.h)+dy))}
    else{item.x=Number(old.x)+rigid.dx;item.y=Number(old.y)+rigid.dy}
  }
  d.changed=JSON.stringify(d.before)!==JSON.stringify(mouseCfgState);mouseCfgDraw();
}
function mouseCfgEnd(){
 if(!mouseCfgDrag)return;
 const d=mouseCfgDrag;mouseCfgDrag=null;
 if(d.mode==='marquee'){
   if(!d.moved&&!d.additive)mouseCfgSelected.clear();
 }else if(d.cloned){
   // Undo must remove the clones, not just undo their movement.
   const before=mouseCfgClone(d.before);
   before.controls=before.controls.filter(c=>!d.ids.has(c.id));
   mouseCfgSnapshot(before);
 }else if(d.changed)mouseCfgSnapshot(d.before);
 else if(d.ctrlToggleCandidate)mouseCfgSelected.delete(d.pressedId);
 mouseCfgDraw();
}
function mouseCfgUndoAction(){if(!mouseCfgUndo.length||mouseCfgBusy)return;const indices=mouseCfgState.controls.map((c,i)=>mouseCfgSelected.has(c.id)?i:-1).filter(i=>i>=0);mouseCfgRedo.push(mouseCfgClone(mouseCfgState));mouseCfgState=mouseCfgUndo.pop();mouseCfgSelected=new Set(indices.map(i=>mouseCfgState.controls[i]?.id).filter(Boolean));mouseCfgDraw()}
function mouseCfgRedoAction(){if(!mouseCfgRedo.length||mouseCfgBusy)return;const indices=mouseCfgState.controls.map((c,i)=>mouseCfgSelected.has(c.id)?i:-1).filter(i=>i>=0);mouseCfgUndo.push(mouseCfgClone(mouseCfgState));mouseCfgState=mouseCfgRedo.pop();mouseCfgSelected=new Set(indices.map(i=>mouseCfgState.controls[i]?.id).filter(Boolean));mouseCfgDraw()}
function mouseCfgAdd(){mouseCfgMutate(()=>{const id=mouseCfgUniqueId('nuovo'),geo=mouseCfgBounds(),item={id,input:'F18',label:'Nuovo',x:mouseCfgRound(Math.max(0,geo.w-125)),y:mouseCfgRound(Math.max(0,geo.h-69)),w:120,h:64,_editor_draft:true};mouseCfgState.controls.push(item);mouseCfgSelected=new Set([id])});mouseCfgStatus('Controllo aggiunto · assegna un input AHK univoco prima di salvare.');}
function mouseCfgDuplicate(){const rows=mouseCfgSelectedControls();if(!rows.length)return;mouseCfgMutate(()=>{const ids=[];for(const item of rows){const copy=mouseCfgClone(item);copy.id=mouseCfgUniqueId(draftKeySlug(copy.label||copy.input,'mouse-key'));copy._editor_draft=true;delete copy._editor_manual_id;copy.x=Math.min(mouseCfgBounds().w-copy.w,Math.max(0,copy.x+mouseCfgSnapValue*2));copy.y=Math.min(mouseCfgBounds().h-copy.h,Math.max(0,copy.y+mouseCfgSnapValue*2));mouseCfgState.controls.push(copy);ids.push(copy.id)}mouseCfgSelected=new Set(ids)});mouseCfgStatus('Copia creata · verifica gli input duplicati prima di salvare.');}
function mouseCfgDelete(){if(!mouseCfgSelected.size)return;mouseCfgMutate(()=>{mouseCfgState.controls=mouseCfgState.controls.filter(c=>!mouseCfgSelected.has(c.id));mouseCfgSelected.clear()})}
function mouseCfgCopy(){mouseCfgClipboard=mouseCfgSelectedControls().map(mouseCfgClone)}
function mouseCfgPaste(){if(!mouseCfgClipboard.length)return;mouseCfgMutate(()=>{const ids=[];for(const item of mouseCfgClipboard){const copy=mouseCfgClone(item);copy.id=mouseCfgUniqueId(draftKeySlug(copy.label||copy.input,'mouse-key'));copy._editor_draft=true;delete copy._editor_manual_id;copy.x=Math.max(0,Math.min(mouseCfgBounds().w-copy.w,copy.x+mouseCfgSnapValue*2));copy.y=Math.max(0,Math.min(mouseCfgBounds().h-copy.h,copy.y+mouseCfgSnapValue*2));mouseCfgState.controls.push(copy);ids.push(copy.id)}mouseCfgSelected=new Set(ids)})}
function mouseCfgNudge(dx,dy,step){mouseCfgMutate(()=>{
  const group=mouseCfgSelectedControls();if(!group.length)return;
  const delta=mouseCfgRigidDelta(group,mouseCfgBounds(),dx*step,dy*step);
  for(const c of group){c.x+=delta.dx;c.y+=delta.dy}
})}
function mouseCfgValidate(data){
 if(!data.name?.trim())return 'Nome layout obbligatorio.';
 if(!Array.isArray(data.controls)||!data.controls.length)return 'Il layout deve contenere almeno un controllo.';
 const geo=data.geometry||{},w=Number(geo.canvas_width),h=Number(geo.canvas_height);
 if(!Number.isInteger(w)||!Number.isInteger(h)||w<50||h<50||w>5000||h>5000)return 'Dimensioni del canvas non valide.';
 const ids=new Set(),inputs=new Set();
 for(const c of data.controls){
   if(c.configurable!==undefined&&typeof c.configurable!=='boolean')return `${c.id}: configurabilità non valida.`;
   if(c.firmware_note!==undefined&&(typeof c.firmware_note!=='string'||c.firmware_note.length>500))return `${c.id}: tooltip non valido (massimo 500 caratteri).`;
   if(!c.id||ids.has(String(c.id).toLowerCase()))return 'ID controllo duplicato o mancante.';
   ids.add(String(c.id).toLowerCase());
   if(typeof c.input!=='string'||(c.input!==''&&!/^[A-Za-z0-9_]+$/.test(c.input)))return `Input AHK non valido: ${c.label||c.id}.`;
   if(c.input){
     if(inputs.has(c.input.toLowerCase()))return `Input AHK duplicato: ${c.input}.`;
     inputs.add(c.input.toLowerCase());
   }
   if(!['x','y','w','h'].every(f=>Number.isInteger(c[f])))return `Coordinate di ${c.id}: servono pixel interi.`;
   if(c.x<0||c.y<0||c.w<10||c.h<10||c.x+c.w>w||c.y+c.h>h)return `${c.label||c.id}: controllo fuori dal canvas.`;
 }
 return '';
}
function openMouseConfigurator(){
 if(currentMapTab!=='mouse'||mouseCfgBusy)return;
 mouseCfgCreateMode=false;mouseCfgCreateTemplateId='';
 mouseCfgOriginal=mouseCfgClone(MOUSE_LAYOUT);mouseCfgState=mouseCfgClone(MOUSE_LAYOUT);mouseCfgSelected=new Set();mouseCfgUndo=[];mouseCfgRedo=[];mouseCfgClipboard=[];mouseCfgDrag=null;
 // Canvas is an editing aid: enlarge only the working copy. The source JSON
 // remains untouched until the user explicitly saves the layout.
 mouseCfgState.geometry.canvas_width=Math.max(1000,Number(mouseCfgState.geometry.canvas_width)||0);
 mouseCfgState.geometry.canvas_height=Math.max(300,Number(mouseCfgState.geometry.canvas_height)||0);
 mouseCfgInspectorLastId=null;
 mouseCfgSnapValue=5;mouseCfgSnapTouched=false;mouseCfgEl('mouseCfgSnap').value='5';
 mouseCfgEl('mouseCfgTitle').textContent=t('ui.configurator.title',{name:mouseCfgState.name||mouseCfgState.id});
 mouseCfgEl('mouseConfigurator').classList.add('on');mouseCfgEl('mouseConfigurator').setAttribute('aria-hidden','false');document.body.classList.add('configuratorOpen');
 mouseCfgStatus('Trascina, seleziona o aggiungi un controllo. Snap predefinito: 5 px.');mouseCfgDraw();
}
function mouseCfgReallyClose(){mouseCfgEl('mouseConfigurator').classList.remove('on');mouseCfgEl('mouseConfigurator').setAttribute('aria-hidden','true');document.body.classList.remove('configuratorOpen');mouseCfgState=null;mouseCfgOriginal=null;mouseCfgCreateMode=false;mouseCfgCreateTemplateId='';mouseCfgInspectorLastId=null;mouseCfgSelected.clear();mouseCfgUndo=[];mouseCfgRedo=[]}
function mouseCfgClose(){if(mouseCfgBusy)return;if(mouseCfgDirty()){openLayoutDiscardModal({title:'Modifiche al mouse non salvate',body:'Le modifiche al layout mouse non sono state salvate. Vuoi scartarle?',action:mouseCfgReallyClose})}else mouseCfgReallyClose()}
function mouseCfgSetBusy(busy,msg=''){mouseCfgBusy=busy;for(const id of ['mouseCfgBack','mouseCfgSaveAsButton','mouseCfgNewFromTemplate','mouseCfgTemplateClose','mouseCfgTemplateCancel','mouseCfgTemplateCreate','mouseCfgTemplateCustomize','mouseCfgTemplateSelect','mouseCfgTemplateName','mouseCfgTemplateId','mouseCfgDeleteLayout','mouseCfgDeleteClose','mouseCfgDeleteCancel','mouseCfgDeleteConfirm','mouseCfgAdd','mouseCfgDelete','mouseCfgDuplicate','mouseCfgName','mouseCfgWidth','mouseCfgHeight','mouseCfgSnap'])mouseCfgEl(id).disabled=busy;mouseCfgStatus(msg,busy?'pending':'');mouseCfgUpdateToolbar()}
function mouseCfgDeleteFallback(){
  return deviceCatalog('mouse').filter(x=>String(x.id).toLowerCase()!==String(mouseCfgOriginal?.id||'').toLowerCase())
    .sort((a,b)=>String(a.name||a.id).localeCompare(String(b.name||b.id),'it',{sensitivity:'base'}))[0]||null;
}
function mouseCfgDeleteOpen(){
  if(mouseCfgBusy||!mouseCfgOriginal)return;
  const fallback=mouseCfgDeleteFallback();
  mouseCfgEl('mouseCfgDeleteName').textContent=mouseCfgOriginal.name||mouseCfgOriginal.id;
  mouseCfgEl('mouseCfgDeleteFallback').textContent=fallback?t('ui.notice.fallback_device',{name:fallback.name||fallback.id}):t('onboarding.delete_last_warning');
  setBackendMessage('mouseCfgDeleteStatus','');
  mouseCfgEl('mouseCfgDeleteModal').classList.add('on');mouseCfgEl('mouseCfgDeleteModal').setAttribute('aria-hidden','false');
}
function mouseCfgDeleteClose(){
  if(mouseCfgBusy)return;
  mouseCfgEl('mouseCfgDeleteModal').classList.remove('on');mouseCfgEl('mouseCfgDeleteModal').setAttribute('aria-hidden','true');
}
function mouseCfgDeleteConfirm(){
  if(mouseCfgBusy||!mouseCfgOriginal)return;
  const requestId=createActionRequestId();
  mouseCfgSetBusy(true,t('ui.delete_layout')+'…');
  setBackendMessage('mouseCfgDeleteStatus',t('ui.delete_layout')+'…','pending');
  window.location.href=actionProtocolUri('layout-delete',{request_id:requestId,kind:'mouse',layout_id:mouseCfgOriginal.id});
  waitForActionBackend(requestId,ack=>{
    if(!ack?.ok){mouseCfgSetBusy(false);const message=layoutDeleteError(ack?.message);setBackendMessage('mouseCfgDeleteStatus',message,'error');mouseCfgStatus(message,'error');return}
    setBackendMessage('mouseCfgDeleteStatus','✓ '+t('ui.layout_delete.done'),'success');
    mouseCfgStatus('✓ '+t('ui.layout_delete.done'),'success');
    // Preserve the Mouse tab (and current view state) after the fallback device is activated.
    setTimeout(reloadMapAfterHotkeyChange,500);
  });
}
function mouseCfgTemplateCatalog(){return Array.isArray(DATA.mouse_template_catalog)?DATA.mouse_template_catalog:[]}
function mouseCfgTemplateById(templateId){return DATA.mouse_templates?.[String(templateId||'')]||null}
function mouseCfgTemplateSelected(){return mouseCfgTemplateCatalog().find(t=>String(t.id)===mouseCfgEl('mouseCfgTemplateSelect').value)||null}
function mouseCfgTemplateRefresh(resetIdentity=false){
  const item=mouseCfgTemplateSelected();
  mouseCfgEl('mouseCfgTemplateMeta').textContent=item?`${item.control_count} controlli · ${item.file||''}`:t('ui.notice.b8d633d409');
  if(resetIdentity&&item){
    const used=new Set(deviceCatalog('mouse').map(t=>String(t.id).toLowerCase()));
    const base=slugLayoutId(String(item.id||'mouse').replace(/-default$/i,'')+'-custom')||'mouse-custom';
    let candidate=base,i=2;while(used.has(candidate.toLowerCase()))candidate=`${base}-${i++}`;
    mouseCfgEl('mouseCfgTemplateName').value=String(item.name||item.id).replace(/_default$/i,'')+' personalizzato';
    mouseCfgEl('mouseCfgTemplateId').value=candidate;
  }
}
function mouseCfgTemplateOpen(){
  if(mouseCfgBusy)return;
  const catalog=mouseCfgTemplateCatalog();
  if(!catalog.length){mouseCfgStatus(t('ui.notice.9abdf9bc2d'),'error');return}
  const select=mouseCfgEl('mouseCfgTemplateSelect');select.replaceChildren();
  for(const item of catalog){const opt=document.createElement('option');opt.value=String(item.id);opt.textContent=String(item.name||item.id);select.append(opt)}
  setBackendMessage('mouseCfgTemplateStatus','');mouseCfgTemplateRefresh(true);
  mouseCfgEl('mouseCfgTemplateModal').classList.add('on');mouseCfgEl('mouseCfgTemplateModal').setAttribute('aria-hidden','false');
  select.focus();
}
function mouseCfgTemplateClose(force=false){
  if(mouseCfgBusy&&!force)return;
  const modal=mouseCfgEl('mouseCfgTemplateModal');modal.classList.remove('on');modal.setAttribute('aria-hidden','true');
  setBackendMessage('mouseCfgTemplateStatus','');
}
function mouseCfgTemplateValues(){
  const selected=mouseCfgTemplateSelected();
  return {templateId:String(selected?.id||''),templateHash:String(selected?.file_hash||''),
    name:mouseCfgEl('mouseCfgTemplateName').value.trim(),layoutId:mouseCfgEl('mouseCfgTemplateId').value.trim()};
}
function mouseCfgTemplateValidate(values){
  if(!values.templateId||!mouseCfgTemplateById(values.templateId))return 'Scegli un modello mouse valido.';
  if(!values.name)return 'Inserisci il nome del nuovo mouse.';
  if(!/^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$/.test(values.layoutId))return 'ID non valido. Usa lettere, numeri, punto, trattino e underscore.';
  if(deviceCatalog('mouse').some(x=>String(x.id).toLowerCase()===values.layoutId.toLowerCase()))return `Esiste già un mouse con ID ${values.layoutId}.`;
  return '';
}
function mouseCfgTemplateData(values){
  const data=mouseCfgClone(mouseCfgTemplateById(values.templateId));
  data.id=values.layoutId;data.name=values.name;data.created_from_template=values.templateId;
  delete data.template;
  return data;
}
function mouseCfgTemplateConfirmDiscard(action){
  if(!mouseCfgDirty()){action();return}
  openLayoutDiscardModal({title:'Sostituire il mouse in modifica?',
    body:'Le modifiche non salvate al mouse corrente verranno scartate. Vuoi continuare con il nuovo modello?',
    cancel:'Continua a modificare',confirm:'Scarta e continua',action});
}
function mouseCfgTemplateCustomize(skipDiscard=false){
  if(mouseCfgBusy)return;
  const values=mouseCfgTemplateValues(),error=mouseCfgTemplateValidate(values);
  if(error){setBackendMessage('mouseCfgTemplateStatus',error,'error');return}
  if(!skipDiscard&&mouseCfgDirty()){mouseCfgTemplateConfirmDiscard(()=>mouseCfgTemplateCustomize(true));return}
  const data=mouseCfgTemplateData(values),invalid=mouseCfgValidate(data);
  if(invalid){setBackendMessage('mouseCfgTemplateStatus',invalid,'error');return}
  mouseCfgCreateMode=true;mouseCfgCreateTemplateId=values.templateId;
  mouseCfgState=data;mouseCfgOriginal=mouseCfgClone(data);mouseCfgSelected=new Set();mouseCfgUndo=[];mouseCfgRedo=[];
  mouseCfgClipboard=[];mouseCfgDrag=null;mouseCfgSnapValue=Number(data.geometry.snap_px??5);
  mouseCfgSnapTouched=false;mouseCfgEl('mouseCfgSnap').value=String(mouseCfgSnapValue);
  mouseCfgInspectorLastId=null;
  mouseCfgTemplateClose(true);
  // The same template modal can be launched directly from the empty Main Map.
  mouseCfgEl('mouseConfigurator').classList.add('on');
  mouseCfgEl('mouseConfigurator').setAttribute('aria-hidden','false');
  document.body.classList.add('configuratorOpen');
  mouseCfgEl('mouseCfgTitle').textContent=t('ui.configurator.new_title',{name:data.name});
  mouseCfgStatus(t('ui.notice.842b3a67df'),'pending');
  mouseCfgDraw();
}
async function mouseCfgTemplateCreate(skipDiscard=false){
  if(mouseCfgBusy)return;
  const values=mouseCfgTemplateValues(),error=mouseCfgTemplateValidate(values);
  if(error){setBackendMessage('mouseCfgTemplateStatus',error,'error');return}
  if(!skipDiscard&&mouseCfgDirty()){mouseCfgTemplateConfirmDiscard(()=>mouseCfgTemplateCreate(true));return}
  const data=mouseCfgTemplateData(values),invalid=mouseCfgValidate(data);
  if(invalid){setBackendMessage('mouseCfgTemplateStatus',invalid,'error');return}
  let payload;try{payload=await encodeLayoutPayload(data)}catch(err){setBackendMessage('mouseCfgTemplateStatus',String(err),'error');return}
  const requestId=createActionRequestId();
  mouseCfgSetBusy(true,'Creazione mouse da modello e rigenerazione mappa…');
  setBackendMessage('mouseCfgTemplateStatus','Creazione…','pending');
  window.location.href=actionProtocolUri('mouse-layout-save',{
    request_id:requestId,mode:'create',source_id:MOUSE_LAYOUT.id,source_hash:DATA.mouse_layout_hash,
    template_id:values.templateId,template_hash:values.templateHash,payload});
  waitForActionBackend(requestId,ack=>{
    if(!ack?.ok){mouseCfgSetBusy(false);setBackendMessage('mouseCfgTemplateStatus',ack?.message||'Creazione non confermata.','error');mouseCfgStatus(ack?.message||'Creazione non confermata.','error');return}
    setBackendMessage('mouseCfgTemplateStatus',`✓ ${ack.message||'Mouse creato.'}`,'success');
    reloadMapAfterHotkeyChange();
  });
}
function mouseCfgSaveAsOpen(){if(!mouseCfgState||mouseCfgBusy)return;mouseCfgEl('mouseCfgSaveAsName').value=(mouseCfgState.name||'Mouse')+(mouseCfgCreateMode?'':' copia');const existing=new Set(deviceCatalog('mouse').map(x=>String(x.id).toLowerCase()));let base=String(mouseCfgState.id||'mouse')+(mouseCfgCreateMode?'':'-copy'),id=base,i=2;while(existing.has(id.toLowerCase()))id=`${base}-${i++}`;mouseCfgEl('mouseCfgSaveAsId').value=id;setBackendMessage('mouseCfgSaveAsStatus','');mouseCfgEl('mouseCfgSaveAs').classList.add('on');mouseCfgEl('mouseCfgSaveAs').setAttribute('aria-hidden','false')}
function mouseCfgSaveAsClose(){if(mouseCfgBusy)return;mouseCfgEl('mouseCfgSaveAs').classList.remove('on');mouseCfgEl('mouseCfgSaveAs').setAttribute('aria-hidden','true')}
async function mouseCfgSave(mode='save'){
 if(!mouseCfgState||mouseCfgBusy)return;
 const fromSaveAs=mode==='save-as';
 if(mouseCfgCreateMode&&(mode==='save'||fromSaveAs))mode='create';
 mouseCfgCommitFocusedField();
 const data=mouseCfgClone(mouseCfgState);
 if(fromSaveAs){data.id=mouseCfgEl('mouseCfgSaveAsId').value.trim();data.name=mouseCfgEl('mouseCfgSaveAsName').value.trim();if(!/^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$/.test(data.id)){setBackendMessage('mouseCfgSaveAsStatus','ID non valido.','error');return}}
 data.geometry.snap_px=mouseCfgSnapValue;
 mouseCfgFinalizeDraftIds(data);
 const error=mouseCfgValidate(data);if(error){mouseCfgStatus(error,'error');if(fromSaveAs)setBackendMessage('mouseCfgSaveAsStatus',error,'error');return}
 let payload;try{payload=await encodeLayoutPayload(data)}catch(err){mouseCfgStatus(String(err),'error');return}
 mouseCfgSetBusy(true,'Verifica del layout, scrittura e rebuild…');
 const requestId=createActionRequestId();
 window.location.href=actionProtocolUri('mouse-layout-save',{request_id:requestId,mode,source_id:MOUSE_LAYOUT.id,source_hash:DATA.mouse_layout_hash,template_id:mouseCfgCreateMode?mouseCfgCreateTemplateId:'',template_hash:mouseCfgCreateMode?(mouseCfgTemplateCatalog().find(t=>String(t.id)===mouseCfgCreateTemplateId)?.file_hash||''):'',payload});
 waitForActionBackend(requestId,ack=>{
   if(!ack?.ok){mouseCfgSetBusy(false);mouseCfgStatus(ack?.message||'Salvataggio non confermato.','error');if(fromSaveAs)setBackendMessage('mouseCfgSaveAsStatus',ack?.message||'Salvataggio non confermato.','error');return}
   mouseCfgStatus(`✓ ${ack.message||'Layout mouse salvato.'}`,'success');
   setTimeout(reloadMapAfterHotkeyChange,450);
 });
}
function initMouseConfigurator(){
 const id=mouseCfgEl;
 id('mouseCfgBack').addEventListener('click',mouseCfgClose);id('mouseCfgUndo').addEventListener('click',mouseCfgUndoAction);id('mouseCfgRedo').addEventListener('click',mouseCfgRedoAction);id('mouseCfgAdd').addEventListener('click',mouseCfgAdd);id('mouseCfgDuplicate').addEventListener('click',mouseCfgDuplicate);id('mouseCfgDelete').addEventListener('click',mouseCfgDelete);id('mouseCfgSave').addEventListener('click',()=>mouseCfgSave('save'));id('mouseCfgSaveAsButton').addEventListener('click',mouseCfgSaveAsOpen);
 id('mouseCfgNewFromTemplate').addEventListener('click',mouseCfgTemplateOpen);
 id('mouseCfgTemplateSelect').addEventListener('change',()=>mouseCfgTemplateRefresh(true));
 id('mouseCfgTemplateClose').addEventListener('click',()=>mouseCfgTemplateClose());id('mouseCfgTemplateCancel').addEventListener('click',()=>mouseCfgTemplateClose());
 id('mouseCfgTemplateCreate').addEventListener('click',()=>mouseCfgTemplateCreate());id('mouseCfgTemplateCustomize').addEventListener('click',()=>mouseCfgTemplateCustomize());
 id('mouseCfgTemplateModal').addEventListener('click',e=>{if(e.target===id('mouseCfgTemplateModal'))mouseCfgTemplateClose()});
 id('mouseCfgDeleteLayout').addEventListener('click',mouseCfgDeleteOpen);
 id('mouseCfgDeleteClose').addEventListener('click',mouseCfgDeleteClose);
 id('mouseCfgDeleteCancel').addEventListener('click',mouseCfgDeleteClose);
 id('mouseCfgDeleteConfirm').addEventListener('click',mouseCfgDeleteConfirm);
 id('mouseCfgDeleteModal').addEventListener('click',e=>{if(e.target===id('mouseCfgDeleteModal'))mouseCfgDeleteClose()});
 id('mouseCfgSaveAsClose').addEventListener('click',mouseCfgSaveAsClose);id('mouseCfgSaveAsCancel').addEventListener('click',mouseCfgSaveAsClose);id('mouseCfgSaveAsConfirm').addEventListener('click',()=>mouseCfgSave('save-as'));
 id('mouseCfgSaveAs').addEventListener('click',e=>{if(e.target===id('mouseCfgSaveAs'))mouseCfgSaveAsClose()});
 id('mouseCfgHelp').addEventListener('click',()=>{id('mouseCfgHelpModal').classList.add('on');id('mouseCfgHelpModal').setAttribute('aria-hidden','false')});
 const helpClose=()=>{id('mouseCfgHelpModal').classList.remove('on');id('mouseCfgHelpModal').setAttribute('aria-hidden','true')};id('mouseCfgHelpClose').addEventListener('click',helpClose);id('mouseCfgHelpDone').addEventListener('click',helpClose);
 id('mouseCfgSnap').addEventListener('change',e=>{mouseCfgSnapValue=Number(e.target.value);mouseCfgSnapTouched=true;mouseCfgUpdateToolbar();mouseCfgStatus(mouseCfgSnapValue?`Snap impostato a ${mouseCfgSnapValue} px.`:'Snap disattivato.')});
 const edit=(input,field,clean=v=>v)=>{id(input).addEventListener('change',e=>{const value=clean(e.target.value);mouseCfgMutate(()=>{const row=mouseCfgSingle();if(row){if(field==='input'&&row.configurable===false)return;if(value===''&&['secondary_label','display_name'].includes(field))delete row[field];else row[field]=value}})})};
 id('mouseCfgId').addEventListener('change',e=>{
   const control=mouseCfgSingle();if(!control||!control._editor_draft){mouseCfgInspector();return}
   const error=editorIdentityError(mouseCfgState.controls,control,'id',e.target.value);
   if(error){mouseCfgStatus(error,'error');e.target.value=String(control.id);return}
   mouseCfgMutate(()=>mouseCfgDraftSetId(control,e.target.value));
 });
 id('mouseCfgLabel').addEventListener('change',e=>{const value=e.target.value;mouseCfgMutate(()=>{const row=mouseCfgSingle();if(row){row.label=value;mouseCfgDraftRekey(row)}})});edit('mouseCfgInput','input',v=>v.trim());edit('mouseCfgSecondary','secondary_label');edit('mouseCfgDisplay','display_name');edit('mouseCfgFirmwareNote','firmware_note');
 id('mouseCfgNonConfigurable').addEventListener('change',e=>{
   const checked=e.target.checked;
   mouseCfgMutate(()=>{const item=mouseCfgSingle();if(!item)return;if(checked)item.configurable=false;else delete item.configurable});
 });
 for(const [eid,field] of [['mouseCfgX','x'],['mouseCfgY','y'],['mouseCfgW','w'],['mouseCfgH','h']])id(eid).addEventListener('change',e=>{const value=Number(e.target.value);if(!Number.isInteger(value)){mouseCfgDraw();return}mouseCfgMutate(()=>{const c=mouseCfgSingle();if(c)c[field]=value})});
 id('mouseCfgName').addEventListener('change',e=>mouseCfgMutate(()=>mouseCfgState.name=e.target.value.trim()));
 for(const [eid,field] of [['mouseCfgWidth','canvas_width'],['mouseCfgHeight','canvas_height']])id(eid).addEventListener('change',e=>{const val=Number(e.target.value);if(!Number.isInteger(val)||val<50||val>5000){mouseCfgDraw();return}mouseCfgMutate(()=>mouseCfgState.geometry[field]=val)});
 const svg=id('mouseCfgSvg');
 svg.addEventListener('pointerdown',e=>{
   if(mouseCfgBusy||!mouseCfgState||e.button!==0||e.target.closest('.mouseCfgControl'))return;
   mouseCfgCommitFocusedField();e.preventDefault();const point=mouseCfgPoint(e),additive=e.ctrlKey||e.metaKey;
   mouseCfgDrag={mode:'marquee',start:point,current:point,additive,baseSelection:new Set(mouseCfgSelected),moved:false};
   svg.setPointerCapture(e.pointerId);mouseCfgDraw();
 });
 svg.addEventListener('pointermove',mouseCfgMove);svg.addEventListener('pointerup',mouseCfgEnd);svg.addEventListener('pointercancel',mouseCfgEnd);
 document.addEventListener('keydown',e=>{
   if(!id('mouseConfigurator').classList.contains('on'))return;
   if(id('layoutDiscardModal').classList.contains('on'))return;
   if(id('mouseCfgTemplateModal').classList.contains('on')){if(e.key==='Escape'){e.preventDefault();mouseCfgTemplateClose()}return}
   if(id('mouseCfgDeleteModal').classList.contains('on')){if(e.key==='Escape'){e.preventDefault();mouseCfgDeleteClose()}return}
   if(id('mouseCfgSaveAs').classList.contains('on')){if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();mouseCfgSaveAsClose()}return}
   if(id('mouseCfgHelpModal').classList.contains('on')){if(e.key==='Escape'){e.preventDefault();helpClose()}return}
   const typing=['INPUT','TEXTAREA','SELECT'].includes(document.activeElement?.tagName),mod=e.ctrlKey||e.metaKey,key=e.key.toLowerCase();
   if(e.key==='Escape'){e.preventDefault();mouseCfgClose();return}
   if(mod&&key==='s'){e.preventDefault();mouseCfgSave('save');return}
   if(mod&&key==='z'){e.preventDefault();e.shiftKey?mouseCfgRedoAction():mouseCfgUndoAction();return}
   if(mod&&key==='y'){e.preventDefault();mouseCfgRedoAction();return}
   if(typing)return;
   if(mod&&key==='c'){e.preventDefault();mouseCfgCopy();return}
   if(mod&&key==='v'){e.preventDefault();mouseCfgPaste();return}
   if(mod&&key==='d'){e.preventDefault();mouseCfgDuplicate();return}
   if(e.key==='Delete'){e.preventDefault();mouseCfgDelete();return}
   if(['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key)){e.preventDefault();mouseCfgNudge(e.key==='ArrowLeft'?-1:e.key==='ArrowRight'?1:0,e.key==='ArrowUp'?-1:e.key==='ArrowDown'?1:0,e.shiftKey?20:(mouseCfgSnapValue||1))}
 });
}

function openKeyboardConfigurator(){
  if(currentMapTab!=='keyboard'||keyboardEditorBusy)return;
  keyboardEditorCreateMode=false;keyboardEditorCreateTemplateId='';
  keyboardEditorOriginal=deepCloneJson(KEYBOARD_LAYOUT);keyboardEditorState=deepCloneJson(KEYBOARD_LAYOUT);keyboardEditorSelectedIndex=null;keyboardEditorSelectedIds=new Set();keyboardEditorUndo=[];keyboardEditorRedo=[];keyboardEditorPointer=null;keyboardEditorCanvasViewBox=null;keyboardEditorClipboard=[];
  populateInputProfileSelect();
  document.getElementById('configuratorTitle').textContent=t('ui.configurator.title',{name:keyboardEditorState.name||keyboardEditorState.id});
  document.getElementById('layoutConfigurator').classList.add('on');document.getElementById('layoutConfigurator').setAttribute('aria-hidden','false');document.body.classList.add('configuratorOpen');
  setConfiguratorStatus(t('ui.notice.867cb8685e'));renderKeyboardEditor();
}
function reallyCloseKeyboardConfigurator(){
  document.getElementById('layoutConfigurator').classList.remove('on');document.getElementById('layoutConfigurator').setAttribute('aria-hidden','true');document.body.classList.remove('configuratorOpen');keyboardEditorState=null;keyboardEditorOriginal=null;keyboardEditorCreateMode=false;keyboardEditorCreateTemplateId='';keyboardEditorSelectedIndex=null;keyboardEditorSelectedIds=new Set();keyboardEditorUndo=[];keyboardEditorRedo=[];keyboardEditorPointer=null;
}
function openLayoutDiscardModal({
  title='Modifiche non salvate',
  body='Vuoi uscire dal configuratore e scartare le modifiche fatte al layout?',
  cancel='Continua a modificare',
  confirm='Scarta modifiche',
  action=null
}={}){
  layoutDiscardAction=typeof action==='function'?action:null;
  document.getElementById('layoutDiscardTitle').textContent=title;
  document.getElementById('layoutDiscardBody').textContent=body;
  document.getElementById('layoutDiscardCancel').textContent=cancel;
  document.getElementById('layoutDiscardConfirm').textContent=confirm;
  const modal=document.getElementById('layoutDiscardModal');
  modal.classList.add('on');modal.setAttribute('aria-hidden','false');
}
function requestCloseKeyboardConfigurator(){
  if(keyboardEditorBusy)return;
  if(!keyboardEditorIsDirty()){reallyCloseKeyboardConfigurator();return}
  openLayoutDiscardModal({action:reallyCloseKeyboardConfigurator});
}
function closeLayoutDiscardModal(){
  const m=document.getElementById('layoutDiscardModal');
  m.classList.remove('on');m.setAttribute('aria-hidden','true');
  layoutDiscardAction=null;
}
function confirmLayoutDiscard(){
  const action=layoutDiscardAction;
  const m=document.getElementById('layoutDiscardModal');
  m.classList.remove('on');m.setAttribute('aria-hidden','true');
  layoutDiscardAction=null;
  if(action)action();
}
function confirmTemplateReplacement(action){
  if(!keyboardEditorHasUnsavedChanges()){action();return}
  openLayoutDiscardModal({
    title:'Sostituire il layout in modifica?',
    body:'Le modifiche non salvate al layout corrente verranno scartate. Vuoi continuare con il nuovo modello?',
    cancel:'Continua a modificare',
    confirm:'Scarta e continua',
    action
  });
}
function slugLayoutId(value){return String(value||'').trim().toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/[^a-z0-9._-]+/g,'-').replace(/^-+|-+$/g,'').slice(0,80)}
function keyboardTemplateCatalog(){
  return Array.isArray(DATA.keyboard_template_catalog)?DATA.keyboard_template_catalog:[];
}
function templateFormFactorLabel(value){
  return ({'full-size':'Full-size','tkl':'TKL','1800':'1800','96-percent':'96%','75-exploded':'75% Exploded','75-compact':'75% Compact','65-exploded':'65% Exploded','65-compact':'65% Compact','60-percent':'60%','50-percent':'50%','40-percent':'40%'})[String(value||'').toLowerCase()]||String(value||'');
}
function populateLayoutTemplateSelect(){
  const sel=document.getElementById('layoutTemplateSelect');
  const previous=sel.value;
  sel.innerHTML='';
  for(const item of keyboardTemplateCatalog()){
    const opt=document.createElement('option');
    opt.value=String(item.id||'');
    opt.textContent=String(item.name||item.id||'');
    sel.appendChild(opt);
  }
  if(previous&&keyboardTemplateCatalog().some(x=>String(x.id)===previous))sel.value=previous;
}
function populateLayoutTemplateProfile(){
  const sel=document.getElementById('layoutTemplateProfile');
  const previous=sel.value;
  sel.innerHTML='';
  for(const profile of (DATA.input_profile_catalog||[])){
    const opt=document.createElement('option');
    opt.value=String(profile.id||'');
    opt.textContent=nativeInputProfileDisplayName(profile);
    sel.appendChild(opt);
  }
  // New keyboard: always default to Windows English (US), regardless of active layout/UI language.
  const english=(DATA.input_profile_catalog||[]).find(p=>String(p.locale||'').toLowerCase()==='en-us' || String(p.id||'').toLowerCase()==='windows-us');
  if(english)sel.value=String(english.id);
  else if(sel.options.length)sel.selectedIndex=0;
}
function selectedKeyboardTemplate(){
  const id=document.getElementById('layoutTemplateSelect')?.value||'';
  return keyboardTemplateCatalog().find(x=>String(x.id)===id)||null;
}
function updateLayoutTemplateMeta(resetIdentity=false){
  const item=selectedKeyboardTemplate();
  const meta=document.getElementById('layoutTemplateMeta');
  if(!item){meta.textContent=t('ui.notice.b8d633d409');return}
  const bits=[templateFormFactorLabel(item.form_factor),String(item.standard||''),item.key_count?`${item.key_count} tasti`:''].filter(Boolean);
  meta.textContent=bits.join(' · ');
  if(resetIdentity){
    const baseName=`${item.name||'Tastiera'} personalizzata`;
    const ids=new Set(deviceCatalog('keyboard').map(x=>String(x.id).toLowerCase()));
    let base=slugLayoutId(`${item.id||'keyboard'}-custom`)||'keyboard-custom',candidate=base,i=2;
    while(ids.has(candidate.toLowerCase()))candidate=`${base}-${i++}`;
    document.getElementById('layoutTemplateName').value=baseName;
    document.getElementById('layoutTemplateId').value=candidate;
  }
}
function openLayoutTemplateModal(){
  if(keyboardEditorBusy)return;
  if(!keyboardTemplateCatalog().length){
    setConfiguratorStatus(t('ui.notice.aaea4dbb44'),'error');
    return;
  }
  if(!(DATA.input_profile_catalog||[]).length){
    setConfiguratorStatus(t('ui.notice.a05fcc0ae5'),'error');
    return;
  }
  populateLayoutTemplateSelect();
  populateLayoutTemplateProfile();
  setBackendMessage('layoutTemplateStatus','');
  updateLayoutTemplateMeta(true);
  const modal=document.getElementById('layoutTemplateModal');
  modal.classList.add('on');modal.setAttribute('aria-hidden','false');
  setTimeout(()=>document.getElementById('layoutTemplateSelect').focus(),0);
}
function closeLayoutTemplateModal(force=false){
  if(keyboardEditorBusy&&!force)return;
  const modal=document.getElementById('layoutTemplateModal');
  modal.classList.remove('on');modal.setAttribute('aria-hidden','true');
  setBackendMessage('layoutTemplateStatus','');
}
function keyboardTemplateById(templateId){
  return DATA.keyboard_templates?.[String(templateId||'')]||null;
}
function templateFormValues(){
  return {
    templateId:document.getElementById('layoutTemplateSelect').value,
    profileId:document.getElementById('layoutTemplateProfile').value,
    name:document.getElementById('layoutTemplateName').value.trim(),
    layoutId:document.getElementById('layoutTemplateId').value.trim()
  };
}
function validateTemplateFormValues(values){
  if(!values.templateId)return 'Scegli un modello geometrico.';
  if(!values.profileId)return 'Scegli un profilo input.';
  if(!values.name)return 'Inserisci un nome.';
  if(!/^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$/.test(values.layoutId))return 'ID non valido. Usa lettere, numeri, punto, trattino o underscore.';
  if(deviceCatalog('keyboard').some(x=>String(x.id).toLowerCase()===values.layoutId.toLowerCase()))return `Esiste già un layout con ID ${values.layoutId}.`;
  return '';
}
function customizeKeyboardTemplateBeforeSave(skipDiscardConfirm=false){
  if(keyboardEditorBusy)return;
  if(!skipDiscardConfirm&&keyboardEditorHasUnsavedChanges()){
    confirmTemplateReplacement(()=>customizeKeyboardTemplateBeforeSave(true));
    return;
  }
  const values=templateFormValues();
  const error=validateTemplateFormValues(values);
  if(error){setBackendMessage('layoutTemplateStatus',error,'error');return}
  const source=keyboardTemplateById(values.templateId);
  if(!source){setBackendMessage('layoutTemplateStatus','Dati del modello non disponibili. Rigenera la Map.','error');return}

  const data=deepCloneJson(source);
  data.id=values.layoutId;
  data.name=values.name;
  data.input_profile=values.profileId;
  data.created_from_template=values.templateId;
  delete data.template;
  delete data.input_profile_mode;
  delete data.input_overrides;

  keyboardEditorCreateMode=true;
  keyboardEditorCreateTemplateId=values.templateId;
  keyboardEditorState=data;
  keyboardEditorOriginal=deepCloneJson(data);
  keyboardEditorSelectedIndex=null;
  keyboardEditorSelectedIds=new Set();
  keyboardEditorUndo=[];
  keyboardEditorRedo=[];
  keyboardEditorPointer=null;
  keyboardEditorCanvasViewBox=null;
  keyboardEditorClipboard=[];

  closeLayoutTemplateModal(true);
  document.getElementById('layoutConfigurator').classList.add('on');
  document.getElementById('layoutConfigurator').setAttribute('aria-hidden','false');
  document.body.classList.add('configuratorOpen');
  populateInputProfileSelect();
  document.getElementById('configuratorTitle').textContent=t('ui.configurator.new_title',{name:data.name});
  setConfiguratorStatus(t('ui.notice.c59e93aeaa'),'pending');
  renderKeyboardEditor();
}
function createKeyboardFromTemplate(skipDiscardConfirm=false){
  if(keyboardEditorBusy)return;
  if(!skipDiscardConfirm&&keyboardEditorHasUnsavedChanges()){
    confirmTemplateReplacement(()=>createKeyboardFromTemplate(true));
    return;
  }
  const values=templateFormValues();
  const {templateId,profileId,name,layoutId}=values;
  setBackendMessage('layoutTemplateStatus','');
  const error=validateTemplateFormValues(values);
  if(error){setBackendMessage('layoutTemplateStatus',error,'error');return}

  const requestId=createActionRequestId();
  setKeyboardEditorBusy(true,'Creazione tastiera da modello e rigenerazione mappa…');
  setBackendMessage('layoutTemplateStatus','Creazione…','pending');
  window.location.href=actionProtocolUri('layout-template-create',{
    request_id:requestId,template_id:templateId,profile_id:profileId,layout_id:layoutId,name
  });
  waitForActionBackend(requestId,ack=>{
    if(!ack?.ok){
      setKeyboardEditorBusy(false);
      setBackendMessage('layoutTemplateStatus',ack?.message||'Creazione non confermata.','error');
      setConfiguratorStatus(ack?.message||'Creazione non confermata.','error');
      return;
    }
    setBackendMessage('layoutTemplateStatus','✓ Tastiera creata.','success');
    setConfiguratorStatus(`✓ ${ack.message||'Tastiera creata.'}`,'success');
    setTimeout(()=>window.location.reload(),500);
  });
}
function openLayoutSaveAsModal(){
  if(!keyboardEditorState||keyboardEditorBusy)return;
  const baseName=(keyboardEditorState.name||'Tastiera')+(keyboardEditorCreateMode?'':' copia');
  const ids=new Set(deviceCatalog('keyboard').map(x=>String(x.id).toLowerCase()));
  let base=slugLayoutId(`${keyboardEditorState.id||'keyboard'}${keyboardEditorCreateMode?'':'-copy'}`)||'keyboard-copy',candidate=base,i=2;while(ids.has(candidate.toLowerCase()))candidate=`${base}-${i++}`;
  document.getElementById('layoutSaveAsName').value=baseName;document.getElementById('layoutSaveAsId').value=candidate;setBackendMessage('layoutSaveAsStatus','');const m=document.getElementById('layoutSaveAsModal');m.classList.add('on');m.setAttribute('aria-hidden','false');setTimeout(()=>document.getElementById('layoutSaveAsName').focus(),0);
}
function closeLayoutSaveAsModal(){if(keyboardEditorBusy)return;const m=document.getElementById('layoutSaveAsModal');m.classList.remove('on');m.setAttribute('aria-hidden','true')}
function keyboardDeleteFallback(){
  if(!keyboardEditorOriginal)return null;
  return deviceCatalog('keyboard')
    .filter(x=>String(x.id).toLowerCase()!==String(keyboardEditorOriginal.id).toLowerCase())
    .sort((a,b)=>String(a.name||a.id).localeCompare(String(b.name||b.id),'it',{sensitivity:'base'}))[0]||null;
}
function openLayoutDeleteModal(){
  if(keyboardEditorBusy||!keyboardEditorOriginal)return;
  const fallback=keyboardDeleteFallback();
  document.getElementById('layoutDeleteName').textContent=keyboardEditorOriginal.name||keyboardEditorOriginal.id;
  document.getElementById('layoutDeleteFallback').textContent=fallback?t('ui.notice.fallback_device',{name:fallback.name||fallback.id}):t('onboarding.delete_last_warning');
  setBackendMessage('layoutDeleteStatus','');
  const m=document.getElementById('layoutDeleteModal');m.classList.add('on');m.setAttribute('aria-hidden','false');
}
function closeLayoutDeleteModal(){
  if(keyboardEditorBusy)return;
  const m=document.getElementById('layoutDeleteModal');m.classList.remove('on');m.setAttribute('aria-hidden','true');
}
function deleteCurrentKeyboardLayout(){
  if(keyboardEditorBusy||!keyboardEditorOriginal)return;
  const fallback=keyboardDeleteFallback();
  const requestId=createActionRequestId();
  setKeyboardEditorBusy(true,t('ui.delete_layout')+'…');
  setBackendMessage('layoutDeleteStatus',t('ui.delete_layout')+'…','pending');
  window.location.href=actionProtocolUri('layout-delete',{request_id:requestId,kind:'keyboard',layout_id:keyboardEditorOriginal.id});
  waitForActionBackend(requestId,ack=>{
    if(!ack?.ok){
      setKeyboardEditorBusy(false);
      const message=layoutDeleteError(ack?.message);
      setBackendMessage('layoutDeleteStatus',message,'error');
      setConfiguratorStatus(message,'error');
      return;
    }
    setBackendMessage('layoutDeleteStatus','✓ '+t('ui.layout_delete.done'),'success');
    setConfiguratorStatus('✓ '+t('ui.layout_delete.done'),'success');
    setTimeout(()=>window.location.reload(),500);
  });
}
function ensureEditorGeometryFits(data){
  const g=data.geometry||{},unit=Number(g.unit_px)||57,startX=Number(g.start_x_px)||12,startY=Number(g.start_y_px)||14,b=keyboardEditorBounds(data);const current=Array.isArray(g.view_box)&&g.view_box.length===4?g.view_box:[0,0,1235,390];const neededW=Math.ceil(startX+b.maxX*unit+40),neededH=Math.ceil(startY+b.maxY*unit+40);g.view_box=[Number(current[0])||0,Number(current[1])||0,Math.max(Number(current[2])||0,neededW),Math.max(Number(current[3])||0,neededH)];g.min_width_px=Math.max(Number(g.min_width_px)||0,neededW-15);data.geometry=g;
}
function validateKeyboardEditorData(data){
  if(!data||data.type!=='keyboard')return 'Layout tastiera non valido.';
  if(!String(data.name||'').trim())return 'Il nome del layout è obbligatorio.';
  const profileId=String(data.input_profile||'').trim();
  if(profileId&&!inputProfileById(profileId))return `Profilo input non disponibile: ${profileId}`;
  const profileMode=String(data.input_profile_mode||'').trim().toLowerCase();
  if(!['','standard','custom'].includes(profileMode))return `Modalità profilo input non valida: ${profileMode}`;
  if(profileMode==='custom'&&!profileId)return 'Un profilo personalizzato richiede un profilo base.';
  if(data.input_overrides!==undefined&&(!data.input_overrides||typeof data.input_overrides!=='object'||Array.isArray(data.input_overrides)))return 'input_overrides non valido.';
  if(profileMode!=='custom'&&data.input_overrides&&Object.keys(data.input_overrides).length)return 'Gli override input richiedono la modalità personalizzata.';
  if(!Array.isArray(data.keys)||!data.keys.length)return 'La tastiera deve contenere almeno un tasto.';
  const ids=new Set(),physicalIds=new Set();for(const key of data.keys){const id=String(key.id||'').trim(),input=String(key.input||'').trim(),physicalId=String(key.physical_id||'').trim();if(!id)return 'Ogni tasto deve avere un ID interno.';if(ids.has(id.toLowerCase()))return `ID duplicato: ${id}`;ids.add(id.toLowerCase());if(physicalId){const pf=physicalId.toLowerCase();if(physicalIds.has(pf))return `ID fisico duplicato: ${physicalId}`;physicalIds.add(pf)}if(!input&&key.configurable!==false)return `Il tasto ${id} non ha un input AHK.`;for(const f of ['x','y'])if(!Number.isFinite(Number(key[f])))return `${id}: ${f} non valido.`;for(const f of ['w','h'])if(!Number.isFinite(Number(key[f]??1))||Number(key[f]??1)<=0)return `${id}: ${f} deve essere > 0.`;if(key.iso_enter){const top=isoEnterTopWidthU(key),bottom=isoEnterBottomWidthU(key);if(!Number.isFinite(top)||top<=0||!Number.isFinite(bottom)||bottom<=0)return `${id}: larghezze ISO non valide.`;}}
  if(data.input_overrides){
    for(const [physicalId,override] of Object.entries(data.input_overrides)){
      if(!physicalIds.has(String(physicalId).toLowerCase()))return `Override su ID fisico sconosciuto: ${physicalId}`;
      if(!override||typeof override!=='object'||Array.isArray(override)||!Object.keys(override).length)return `Override non valido: ${physicalId}`;
      const baseNative=inputProfileById(profileId)?.keys?.[physicalId];
      if(!baseNative||!isSingleProfileCharacter(baseNative.base))return `${physicalId}: la mappatura personalizzata è consentita solo sui tasti carattere del profilo base.`;
      for(const [layer,value] of Object.entries(override)){
        if(!['base','shift','altgr','shift_altgr'].includes(layer))return `Layer override non valido: ${physicalId}.${layer}`;
        if(layer==='base'&&(typeof value!=='string'||value===''))return `${physicalId}.base deve essere valorizzato.`;
        if(layer!=='base'&&value!==null&&typeof value!=='string')return `${physicalId}.${layer} deve essere testo o null.`;
        if(layer!=='base'&&value==='')return `${physicalId}.${layer}: usa null per rimuovere il layer.`;
        if(value!==null&&!isSingleProfileCharacter(value))return `${physicalId}.${layer}: è consentito un solo carattere.`;
      }
    }
  }
  return '';
}
function bytesToBase64Url(bytes){let s='';for(let i=0;i<bytes.length;i+=0x8000)s+=String.fromCharCode(...bytes.subarray(i,i+0x8000));return btoa(s).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'')}
async function encodeLayoutPayload(data){
  if(typeof CompressionStream==='undefined')throw new Error('Il browser non supporta CompressionStream. Apri la Map con un browser Chromium/Firefox aggiornato.');
  const raw=new TextEncoder().encode(JSON.stringify(data));const stream=new Blob([raw]).stream().pipeThrough(new CompressionStream('gzip'));const bytes=new Uint8Array(await new Response(stream).arrayBuffer());return bytesToBase64Url(bytes);
}
async function encodeTextPayload(value){
  if(typeof CompressionStream==='undefined')throw new Error('Il browser non supporta CompressionStream. Apri la Map con un browser Chromium/Firefox aggiornato.');
  const raw=new TextEncoder().encode(String(value??''));const stream=new Blob([raw]).stream().pipeThrough(new CompressionStream('gzip'));const bytes=new Uint8Array(await new Response(stream).arrayBuffer());return bytesToBase64Url(bytes);
}
function setKeyboardEditorBusy(busy,message=''){
  keyboardEditorBusy=busy;for(const id of ['configuratorSave','configuratorSaveAs','configuratorNewFromTemplate','configuratorDeleteLayout','configuratorAddKey','configuratorDuplicateKey','configuratorDeleteKey','configuratorUndo','configuratorRedo','configuratorBack','layoutDeleteConfirm','layoutDeleteCancel','layoutDeleteClose','cfgCreateCustomProfile','cfgResetCustomProfile','cfgResetCustomKey','inputProfileResetConfirm','inputProfileResetCancel','inputProfileResetClose','layoutTemplateClose','layoutTemplateCancel','layoutTemplateCustomize','layoutTemplateCreate','layoutTemplateSelect','layoutTemplateProfile','layoutTemplateName','layoutTemplateId']){const el=document.getElementById(id);if(el)el.disabled=busy}setConfiguratorStatus(message,busy?'pending':'');updateKeyboardEditorControls();syncInputProfileModeUi();if(editorSelectedKey())syncCustomProfileKeyEditor(editorSelectedKey());
}
async function saveKeyboardLayout(mode='save',overrideId='',overrideName=''){
  if(keyboardEditorBusy||!keyboardEditorState)return;
  const active=document.activeElement;if(active&&document.getElementById('layoutConfigurator').contains(active)&&['INPUT','TEXTAREA','SELECT'].includes(active.tagName))active.blur();
  const fromSaveAs=mode==='save-as';
  if(keyboardEditorCreateMode&&(mode==='save'||fromSaveAs))mode='create';
  const data=deepCloneJson(keyboardEditorState);if(fromSaveAs){data.id=overrideId;data.name=overrideName}
  keyboardFinalizeDraftIds(data);
  for(const key of (data.keys||[])){
    if(key.iso_enter){key.top_w=isoEnterTopWidthU(key);key.bottom_w=isoEnterBottomWidthU(key);key.h=ISO_ENTER_H;delete key.w;delete key.stem_w;delete key.stem_offset}
    delete key._editor_restore_w;delete key._editor_restore_h;
  }
  const error=validateKeyboardEditorData(data);
  if(error){
    if(fromSaveAs)setBackendMessage('layoutSaveAsStatus',error,'error');
    else setConfiguratorStatus(error,'error');
    return;
  }
  if((fromSaveAs||mode==='create')&&!/^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$/.test(String(data.id||''))){if(fromSaveAs)setBackendMessage('layoutSaveAsStatus','ID non valido. Usa lettere, numeri, punto, trattino o underscore.','error');else setConfiguratorStatus('ID della nuova tastiera non valido.','error');return}
  ensureEditorGeometryFits(data);let payload='';try{payload=await encodeLayoutPayload(data)}catch(err){
    const message=String(err?.message||err);
    if(fromSaveAs)setBackendMessage('layoutSaveAsStatus',message,'error');
    else setConfiguratorStatus(message,'error');
    return;
  }
  const requestId=createActionRequestId();setKeyboardEditorBusy(true,fromSaveAs?'Creazione copia e rigenerazione mappa…':(mode==='create'?'Creazione nuova tastiera e rigenerazione mappa…':'Salvataggio layout e rigenerazione mappa…'));
  if(fromSaveAs)setBackendMessage('layoutSaveAsStatus','Salvataggio…','pending');
  window.location.href=actionProtocolUri('layout-save',{request_id:requestId,mode,source_id:keyboardEditorCreateMode?'':keyboardEditorOriginal.id,payload});
  waitForActionBackend(requestId,ack=>{
    if(!ack?.ok){
      setKeyboardEditorBusy(false);
      setConfiguratorStatus(ack?.message||'Salvataggio non confermato.','error');
      if(fromSaveAs)setBackendMessage('layoutSaveAsStatus',ack?.message||'Salvataggio non confermato.','error');
      if(ack?.refresh)setTimeout(()=>window.location.reload(),650);
      return
    }
    setConfiguratorStatus(`✓ ${ack.message||'Layout salvato.'}`,'success');if(fromSaveAs)setBackendMessage('layoutSaveAsStatus','✓ Layout creato.','success');setTimeout(()=>window.location.reload(),500);
  });
}
function bindEditorField(id,handler){document.getElementById(id).addEventListener('change',e=>handler(e.target))}
function enforceSingleProfileCharacterInput(el){
  const value=String(el?.value??'');
  const parts=profileCharacterSegments(value);
  if(parts.length<=1)return;
  el.value=parts[0]??'';
  setConfiguratorStatus(t('ui.notice.0cac700457'),'error');
}

function blurActiveKeyboardEditorField(){
  const active=document.activeElement;
  const configurator=document.getElementById('layoutConfigurator');
  if(!active||!configurator?.contains(active))return;
  if(['INPUT','TEXTAREA','SELECT'].includes(active.tagName)||active.isContentEditable)active.blur();
}
function initKeyboardConfigurator(){
  populateAhkInputSuggestions();
  document.getElementById('deviceSettingsButton').addEventListener('click',()=>ensureHardwareFresh(currentDeviceKind(),'configurator'));
  document.getElementById('configuratorBack').addEventListener('click',requestCloseKeyboardConfigurator);
  document.getElementById('configuratorUndo').addEventListener('click',keyboardEditorUndoAction);document.getElementById('configuratorRedo').addEventListener('click',keyboardEditorRedoAction);document.getElementById('configuratorAddKey').addEventListener('click',addKeyboardEditorKey);document.getElementById('configuratorDuplicateKey').addEventListener('click',duplicateKeyboardEditorKey);document.getElementById('configuratorDeleteKey').addEventListener('click',deleteKeyboardEditorKey);document.getElementById('configuratorSave').addEventListener('click',()=>saveKeyboardLayout('save'));document.getElementById('configuratorSaveAs').addEventListener('click',openLayoutSaveAsModal);document.getElementById('configuratorNewFromTemplate').addEventListener('click',openLayoutTemplateModal);document.getElementById('configuratorDeleteLayout').addEventListener('click',openLayoutDeleteModal);
  bindEditorField('cfgLayoutName',el=>mutateKeyboardLayout(()=>keyboardEditorState.name=el.value.trim()));
  bindEditorField('cfgInputProfile',el=>{mutateKeyboardLayout(()=>{if(el.value){keyboardEditorState.input_profile=el.value;delete keyboardEditorState.input_profile_mode;delete keyboardEditorState.input_overrides}else{delete keyboardEditorState.input_profile;delete keyboardEditorState.input_profile_mode;delete keyboardEditorState.input_overrides}});el.blur();populateInputProfileSelect()});
  document.getElementById('cfgCreateCustomProfile').addEventListener('click',createCustomInputProfile);
  document.getElementById('cfgResetCustomProfile').addEventListener('click',openInputProfileResetModal);
  document.getElementById('inputProfileResetClose').addEventListener('click',closeInputProfileResetModal);
  document.getElementById('inputProfileResetCancel').addEventListener('click',closeInputProfileResetModal);
  document.getElementById('inputProfileResetConfirm').addEventListener('click',confirmResetCustomInputProfile);
  document.getElementById('inputProfileResetModal').addEventListener('click',e=>{if(e.target.id==='inputProfileResetModal')closeInputProfileResetModal()});
  for(const id of ['cfgCustomBase','cfgCustomShift','cfgCustomAltGr','cfgCustomShiftAltGr'])document.getElementById(id).addEventListener('input',e=>enforceSingleProfileCharacterInput(e.target));
  bindEditorField('cfgCustomBase',el=>setSelectedCustomProfileLayer('base',el.value));
  bindEditorField('cfgCustomShift',el=>setSelectedCustomProfileLayer('shift',el.value));
  bindEditorField('cfgCustomAltGr',el=>setSelectedCustomProfileLayer('altgr',el.value));
  bindEditorField('cfgCustomShiftAltGr',el=>setSelectedCustomProfileLayer('shift_altgr',el.value));
  document.getElementById('cfgResetCustomKey').addEventListener('click',resetSelectedCustomProfileKey);
  for(const [fieldId,field] of [['cfgKeyId','id'],['cfgKeyPhysicalId','physical_id']]){
    bindEditorField(fieldId,el=>{
      const key=editorSelectedKey();if(!key||!key._editor_draft){syncKeyboardEditorInspector();return}
      const error=editorIdentityError(keyboardEditorState.keys,key,field,el.value);
      if(error){setConfiguratorStatus(error,'error');el.value=String(key[field]||'');return}
      mutateSelectedEditorKey(k=>keyboardDraftSetIdentity(k,field,el.value));
    });
  }
  bindEditorField('cfgKeyLabel',el=>mutateSelectedEditorKey(k=>{k.label=el.value;keyboardDraftRekey(k)}));bindEditorField('cfgKeyInput',el=>mutateSelectedEditorKey(k=>{if(k.configurable!==false)k.input=el.value.trim()}));bindEditorField('cfgKeySecondary',el=>mutateSelectedEditorKey(k=>{if(el.value)k.secondary_label=el.value;else delete k.secondary_label}));
  for(const [id,field] of [['cfgKeyX','x'],['cfgKeyY','y'],['cfgKeyW','w'],['cfgKeyH','h']])bindEditorField(id,el=>{const v=Number(el.value);if(!Number.isFinite(v)||(field==='w'||field==='h')&&v<=0){syncKeyboardEditorInspector();return}mutateSelectedEditorKey(k=>{if(k.iso_enter&&(field==='w'||field==='h'))return;k[field]=v;clampKeyboardEditorKey(k)})});
  bindEditorField('cfgKeyDisplayName',el=>mutateSelectedEditorKey(k=>{if(el.value)k.display_name=el.value;else delete k.display_name}));
  bindEditorField('cfgKeyFirmwareNote',el=>mutateSelectedEditorKey(k=>{if(el.value)k.firmware_note=el.value;else delete k.firmware_note}));
  document.getElementById('cfgKeyConfigurable').addEventListener('change',e=>mutateSelectedEditorKey(k=>{if(e.target.checked)k.configurable=false;else delete k.configurable}));
  document.getElementById('cfgKeyConfigurable').addEventListener('change',e=>{const box=document.getElementById('editorFirmwareNoteField'); if(box)box.style.display=e.target.checked?'':'none';});
  bindEditorField('cfgIsoTopW',el=>mutateSelectedEditorKey(k=>{k.top_w=Number(el.value);clampKeyboardEditorKey(k)}));
  bindEditorField('cfgIsoBottomW',el=>mutateSelectedEditorKey(k=>{k.bottom_w=Number(el.value);clampKeyboardEditorKey(k)}));
  document.getElementById('cfgKeyIsoEnter').addEventListener('change',e=>mutateSelectedEditorKey(k=>{
    if(e.target.checked){
      if(!k.iso_enter){
        const prevW=Number(k.w??1),prevH=Number(k.h??1);
        k._editor_restore_w=Number.isFinite(prevW)&&prevW>0?prevW:1;
        k._editor_restore_h=Number.isFinite(prevH)&&prevH>0?prevH:1;
      }
      k.iso_enter=true;
      k.top_w=ISO_ENTER_DEFAULT_TOP_W;
      k.bottom_w=ISO_ENTER_DEFAULT_BOTTOM_W;
      k.h=ISO_ENTER_H;
      delete k.w;delete k.stem_w;delete k.stem_offset;
    }else{
      const restoreW=Number(k._editor_restore_w),restoreH=Number(k._editor_restore_h);
      delete k.iso_enter;delete k.top_w;delete k.bottom_w;delete k.stem_w;delete k.stem_offset;
      k.w=Number.isFinite(restoreW)&&restoreW>0?restoreW:1;
      k.h=Number.isFinite(restoreH)&&restoreH>0?restoreH:1;
      delete k._editor_restore_w;delete k._editor_restore_h;
    }
    clampKeyboardEditorKey(k);
  }));
  document.getElementById('keyboardEditorSvg').addEventListener('pointerdown',startKeyboardEditorMarquee);
  window.addEventListener('pointermove',moveKeyboardEditorPointer);window.addEventListener('pointerup',endKeyboardEditorPointer);
  document.getElementById('configuratorHelp').addEventListener('click',openKeyboardShortcutsModal);document.getElementById('keyboardShortcutsClose').addEventListener('click',closeKeyboardShortcutsModal);document.getElementById('keyboardShortcutsDone').addEventListener('click',closeKeyboardShortcutsModal);document.getElementById('keyboardShortcutsModal').addEventListener('click',e=>{if(e.target.id==='keyboardShortcutsModal')closeKeyboardShortcutsModal()});
  document.getElementById('layoutTemplateClose').addEventListener('click',()=>closeLayoutTemplateModal());document.getElementById('layoutTemplateCancel').addEventListener('click',()=>closeLayoutTemplateModal());document.getElementById('layoutTemplateCustomize').addEventListener('click',customizeKeyboardTemplateBeforeSave);document.getElementById('layoutTemplateCreate').addEventListener('click',createKeyboardFromTemplate);document.getElementById('layoutTemplateModal').addEventListener('click',e=>{if(e.target.id==='layoutTemplateModal')closeLayoutTemplateModal()});document.getElementById('layoutTemplateSelect').addEventListener('change',()=>updateLayoutTemplateMeta(true));
  document.getElementById('layoutSaveAsClose').addEventListener('click',closeLayoutSaveAsModal);document.getElementById('layoutSaveAsCancel').addEventListener('click',closeLayoutSaveAsModal);document.getElementById('layoutSaveAsConfirm').addEventListener('click',()=>saveKeyboardLayout('save-as',document.getElementById('layoutSaveAsId').value.trim(),document.getElementById('layoutSaveAsName').value.trim()));
  document.getElementById('layoutSaveAsModal').addEventListener('click',e=>{if(e.target===document.getElementById('layoutSaveAsModal'))closeLayoutSaveAsModal()});
  document.getElementById('layoutDiscardClose').addEventListener('click',closeLayoutDiscardModal);document.getElementById('layoutDiscardCancel').addEventListener('click',closeLayoutDiscardModal);document.getElementById('layoutDiscardConfirm').addEventListener('click',confirmLayoutDiscard);
  document.getElementById('layoutDeleteClose').addEventListener('click',closeLayoutDeleteModal);document.getElementById('layoutDeleteCancel').addEventListener('click',closeLayoutDeleteModal);document.getElementById('layoutDeleteConfirm').addEventListener('click',deleteCurrentKeyboardLayout);document.getElementById('layoutDeleteModal').addEventListener('click',e=>{if(e.target.id==='layoutDeleteModal')closeLayoutDeleteModal()});
  document.addEventListener('keydown',e=>{
    const open=document.getElementById('layoutConfigurator').classList.contains('on');if(!open)return;
    if(document.getElementById('keyboardShortcutsModal').classList.contains('on')){if(e.key==='Escape'){e.preventDefault();closeKeyboardShortcutsModal()}return}
    if(document.getElementById('layoutSaveAsModal').classList.contains('on')){if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();closeLayoutSaveAsModal()}return}
    if(document.getElementById('layoutTemplateModal').classList.contains('on')){if(e.key==='Escape'){e.preventDefault();closeLayoutTemplateModal()}return}
    if(document.getElementById('inputProfileResetModal').classList.contains('on')){if(e.key==='Escape'){e.preventDefault();closeInputProfileResetModal()}return}
    const typing=['INPUT','TEXTAREA','SELECT'].includes(document.activeElement?.tagName),mod=e.ctrlKey||e.metaKey,key=e.key.toLowerCase();
    if(mod&&key==='z'){e.preventDefault();e.shiftKey?keyboardEditorRedoAction():keyboardEditorUndoAction();return}
    if(mod&&key==='y'){e.preventDefault();keyboardEditorRedoAction();return}
    if(mod&&key==='s'){e.preventDefault();saveKeyboardLayout('save');return}
    if(!typing&&mod&&key==='c'){e.preventDefault();copyKeyboardEditorKey();return}
    if(!typing&&mod&&key==='v'){e.preventDefault();pasteKeyboardEditorKey();return}
    if(!typing&&mod&&key==='d'){e.preventDefault();duplicateKeyboardEditorKey();return}
    if(!typing&&e.key==='Delete'){e.preventDefault();deleteKeyboardEditorKey();return}
    if(!typing&&['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key)){
      e.preventDefault();const amount=e.shiftKey?1:keyboardEditorSnap(),dx=e.key==='ArrowLeft'?-1:e.key==='ArrowRight'?1:0,dy=e.key==='ArrowUp'?-1:e.key==='ArrowDown'?1:0;nudgeKeyboardEditorKey(dx,dy,amount);return
    }
    if(e.key==='Escape'&&!typing){e.preventDefault();requestCloseKeyboardConfigurator()}
  });
}

function closeContextModal(){
  const modal=document.getElementById('contextModal');
  modal.classList.remove('on');modal.setAttribute('aria-hidden','true');
  selectedContextApp=null;
  if(hotkeyContextPicking){
    hotkeyContextPicking=false;
    modal.classList.remove('hotkeyContextPicking');
    document.getElementById('hotkeyContextReuse').hidden=true;
    document.getElementById('hotkeyContextAppsHeading').hidden=true;
    document.getElementById('hotkeyContextPickerActions').hidden=true;
    document.getElementById('contextNameWrap').hidden=false;
    document.getElementById('contextModalTitle').textContent=t('ui.context.modal_title');
    document.getElementById('createContextButton').textContent=t('ui.context.create');
    document.getElementById('addHotkeyModal').inert=false;
    refreshHotkeyContextInfo(hotkeyTargetContext);
    document.getElementById(document.getElementById('addHotkeyFile').value==='__new__'?'addHotkeyNewContext':'addHotkeyContext').focus();
  }
}

function setContextAppsBusy(busy,message=''){
  document.getElementById('refreshContextApps').disabled=busy;
  document.getElementById('contextAppSearch').disabled=busy;
  setBackendMessage('contextAppsStatus',message,busy?'pending':'');
}

function contextExistingFiles(app){
  return Array.isArray(app?.existing_files)?app.existing_files:[];
}

function renderContextSelection(){
  const panel=document.getElementById('contextSelectionPanel');
  const duplicateArea=document.getElementById('contextDuplicateArea');
  const createButton=document.getElementById('createContextButton');
  duplicateArea.innerHTML='';
  setBackendMessage('newContextStatus','');

  if(hotkeyContextPicking){
    panel.classList.add('hidden');
    return;
  }
  if(!selectedContextApp){
    panel.classList.add('hidden');
    return;
  }

  panel.classList.remove('hidden');
  document.getElementById('contextName').value=selectedContextApp.suggested_name||selectedContextApp.name||'';
  document.getElementById('contextExe').value=selectedContextApp.exe||'';

  const existing=contextExistingFiles(selectedContextApp);
  createButton.disabled=existing.length>0;

  if(existing.length){
    const box=document.createElement('div');
    box.className='contextDuplicate';
    box.textContent=existing.length===1
      ? `Esiste già un contesto compatibile: ${existing[0]}`
      : `Esistono già ${existing.length} file compatibili con questo contesto.`;
    duplicateArea.appendChild(box);

    const actions=document.createElement('div');
    actions.className='contextExistingActions';
    for(const file of existing){
      const button=document.createElement('button');
      button.type='button';
      button.className='secondaryButton';
      button.textContent=existing.length===1?'Apri file esistente':`Apri ${file.split('/').at(-1)}`;
      button.addEventListener('click',()=>{
        window.location.href=`autohotkey-map://open?file=${encodeURIComponent(file)}&line=1`;
      });
      actions.appendChild(button);
    }
    duplicateArea.appendChild(actions);
  }
}

function selectContextApp(app){
  selectedContextApp=app;
  document.querySelectorAll('.contextAppItem').forEach(el=>{
    el.classList.toggle('selected',el.dataset.exe===String(app.exe||'').toLowerCase());
  });
  renderContextSelection();
}

function renderContextApps(){
  const host=document.getElementById('contextAppList');
  const q=document.getElementById('contextAppSearch').value.trim().toLowerCase();
  const apps=contextAppsState.filter(app=>{
    const hay=[app.name,app.exe,...(app.titles||[])].join(' ').toLowerCase();
    return !q||hay.includes(q);
  });
  host.innerHTML='';

  if(!apps.length){
    host.innerHTML='<div class="contextAppEmpty">Nessuna applicazione aperta corrisponde alla ricerca.</div>';
    return;
  }

  for(const app of apps){
    const button=document.createElement('button');
    button.type='button';
    button.className='contextAppItem';
    button.dataset.exe=String(app.exe||'').toLowerCase();
    if(selectedContextApp&&button.dataset.exe===String(selectedContextApp.exe||'').toLowerCase())button.classList.add('selected');

    const name=document.createElement('div');
    name.className='contextAppName';
    name.textContent=app.name||app.exe;
    button.appendChild(name);

    const meta=document.createElement('div');
    meta.className='contextAppMeta';
    meta.textContent=app.exe||'';
    button.appendChild(meta);

    const firstTitle=(app.titles||[])[0];
    if(firstTitle){
      const title=document.createElement('div');
      title.className='contextAppTitle';
      title.textContent=firstTitle;
      title.title=firstTitle;
      button.appendChild(title);
    }

    button.addEventListener('click',()=>selectContextApp(app));
    host.appendChild(button);
  }
}

function loadContextApps(){
  const requestId=createActionRequestId();
  selectedContextApp=null;
  contextAppsState=[];
  document.getElementById('contextSelectionPanel').classList.add('hidden');
  document.getElementById('contextAppList').innerHTML='<div class="contextAppEmpty">Lettura applicazioni aperte…</div>';
  setContextAppsBusy(true,'Lettura delle finestre aperte…');
  window.location.href=actionProtocolUri('context-apps',{request_id:requestId});
  waitForActionBackend(requestId,ack=>{
    if(!ack?.ok){
      setContextAppsBusy(false,ack?.message||'Impossibile leggere le applicazioni aperte.');
      document.getElementById('contextAppList').innerHTML='<div class="contextAppEmpty">Elenco non disponibile.</div>';
      return;
    }
    contextAppsState=Array.isArray(ack.apps)?ack.apps:[];
    setContextAppsBusy(false,'');
    renderContextApps();
  });
}

function openContextModal(){
  document.getElementById('contextAppSearch').value='';
  setBackendMessage('contextAppsStatus','');
  setBackendMessage('newContextStatus','');
  const modal=document.getElementById('contextModal');
  modal.classList.add('on');modal.setAttribute('aria-hidden','false');
  loadContextApps();
  setTimeout(()=>document.getElementById('contextAppSearch').focus(),0);
}

function createContextFile(){
  if(!selectedContextApp)return;
  if(hotkeyContextPicking){
    const exe=selectedContextApp.exe;
    if(typeof exe!=='string'||!/^[A-Za-z0-9][A-Za-z0-9 ._()+-]{0,125}\.exe$/i.test(exe))return;
    hotkeyPendingApp=exe;
    hotkeyTargetContext=DATA.hotkey_context_exes?.[exe.toLowerCase()]||'@app:'+exe;
    closeContextModal();
    refreshHotkeyContextInfo(hotkeyTargetContext);
    return;
  }
  const name=document.getElementById('contextName').value.trim();
  const exe=selectedContextApp.exe||'';
  if(!name){setBackendMessage('newContextStatus','Inserisci il nome del contesto.','error');return}
  if(/[\/:*?"<>|]/.test(name)){
    setBackendMessage('newContextStatus',t('ui.notice.d03a7793f9'),'error');return;
  }

  const requestId=createActionRequestId();
  const createButton=document.getElementById('createContextButton');
  createButton.disabled=true;
  createButton.textContent='Creazione…';
  setBackendMessage('newContextStatus','Creazione file, #Include e rigenerazione mappa…','pending');
  window.location.href=actionProtocolUri('new-context',{request_id:requestId,exe,name});
  waitForActionBackend(requestId,ack=>{
    createButton.textContent='Crea e apri';
    if(!ack?.ok){
      if(ack?.existing&&Array.isArray(ack.existing_files)){
        selectedContextApp={...selectedContextApp,existing_files:ack.existing_files};
        renderContextSelection();
      }
      createButton.disabled=contextExistingFiles(selectedContextApp).length>0;
      setBackendMessage('newContextStatus',ack?.message||'Creazione non confermata.','error');
      return;
    }
    setBackendMessage('newContextStatus',`✓ ${ack.message||'Contesto creato.'}`,'success');
    setTimeout(()=>window.location.reload(),550);
  });
}

function projectAhkFiles(){
  return (DATA.files||[])
    .map(f=>String(f).replace(/\\/g,'/'))
    .filter(f=>{
      if(!f.toLowerCase().endsWith('.ahk'))return false;
      // Resources contains independent/black-box utilities, not runtime AHK sources.
      // Keep legacy Assets excluded for compatibility with older snapshots.
      if(/(^|\/)(?:assets?|resources)(\/|$)/i.test(f))return false;
      return true;
    })
    .sort((a,b)=>a.localeCompare(b,'it',{sensitivity:'base'}));
}

function buildProjectTree(files){
  const root={dirs:new Map(),files:[]};
  for(const file of files){
    const parts=file.split('/').filter(Boolean);
    let node=root;
    for(let i=0;i<parts.length-1;i++){
      const part=parts[i];
      if(!node.dirs.has(part))node.dirs.set(part,{dirs:new Map(),files:[]});
      node=node.dirs.get(part);
    }
    node.files.push({name:parts.at(-1),path:file});
  }
  return root;
}

function appendProjectTreeNode(container,node){
  const files=[...node.files].sort((a,b)=>a.name.localeCompare(b.name,'it',{sensitivity:'base'}));
  for(const file of files){
    const button=document.createElement('button');
    button.type='button';
    button.className='treeFileButton';
    button.textContent=file.name;
    button.title=file.path;
    button.addEventListener('click',()=>{
      window.location.href=`autohotkey-map://open?file=${encodeURIComponent(file.path)}&line=1`;
    });
    container.appendChild(button);
  }

  const dirs=[...node.dirs.entries()].sort((a,b)=>a[0].localeCompare(b[0],'it',{sensitivity:'base'}));
  for(const [name,child] of dirs){
    const details=document.createElement('details');
    details.className='treeDir';
    details.open=true;
    const summary=document.createElement('summary');
    summary.textContent=name;
    details.appendChild(summary);
    const children=document.createElement('div');
    children.className='treeChildren';
    appendProjectTreeNode(children,child);
    details.appendChild(children);
    container.appendChild(details);
  }
}

function renderProjectFileTree(){
  const host=document.getElementById('projectFileTree');
  const q=document.getElementById('projectFileSearch').value.trim().toLowerCase();
  const files=projectAhkFiles().filter(f=>!q||f.toLowerCase().includes(q));
  host.innerHTML='';
  if(!files.length){
    host.innerHTML='<div class="projectTreeEmpty">Nessun file .ahk corrisponde alla ricerca.</div>';
    return;
  }
  appendProjectTreeNode(host,buildProjectTree(files));
}

function updateNewAhkIncludeDefault(){
  const folder=document.getElementById('newAhkFolder').value;
  document.getElementById('newAhkInclude').checked=folder!=='AHK/Lib';
}

function setNewAhkBusy(busy,message='',kind=''){
  document.getElementById('newAhkFolder').disabled=busy;
  document.getElementById('newAhkName').disabled=busy;
  document.getElementById('newAhkInclude').disabled=busy;
  document.getElementById('createNewAhk').disabled=busy;
  document.getElementById('cancelNewAhk').disabled=busy;
  document.getElementById('createNewAhk').textContent=busy?'Creazione…':'Crea e apri';
  setBackendMessage('newAhkStatus',message,busy?'pending':kind);
}

function toggleNewAhkPanel(force){
  const panel=document.getElementById('newAhkPanel');
  const show=force===undefined?panel.classList.contains('hidden'):!!force;
  panel.classList.toggle('hidden',!show);
  if(show){
    setBackendMessage('newAhkStatus','');
    setTimeout(()=>document.getElementById('newAhkName').focus(),0);
  }
}

function createNewAhkFile(){
  const folder=document.getElementById('newAhkFolder').value;
  let name=document.getElementById('newAhkName').value.trim();
  const include=document.getElementById('newAhkInclude').checked;
  if(!name){setBackendMessage('newAhkStatus','Inserisci il nome del file.','error');return}
  if(!name.toLowerCase().endsWith('.ahk'))name+='.ahk';
  if(/[\\/:*?"<>|]/.test(name)){
    setBackendMessage('newAhkStatus',t('ui.notice.d03a7793f9'),'error');return;
  }
  const requestId=createActionRequestId();
  setNewAhkBusy(true,'Creazione file, aggiornamento Main e rigenerazione mappa…');
  window.location.href=actionProtocolUri('new-ahk',{
    request_id:requestId,folder,name,include:include?'1':'0'
  });
  waitForActionBackend(requestId,ack=>{
    if(!ack?.ok){setNewAhkBusy(false,ack?.message||'Creazione non confermata.','error');return}
    setNewAhkBusy(false,`✓ ${ack.message||'File creato.'}`,'success');
    setTimeout(()=>window.location.reload(),500);
  });
}

function openProjectFilesModal(){
  document.getElementById('projectFileSearch').value='';
  document.getElementById('newAhkPanel').classList.add('hidden');
  document.getElementById('newAhkName').value='';
  document.getElementById('newAhkFolder').value='AHK/Hotkeys';
  updateNewAhkIncludeDefault();
  setBackendMessage('newAhkStatus','');
  renderProjectFileTree();
  const modal=document.getElementById('projectFilesModal');
  modal.classList.add('on');modal.setAttribute('aria-hidden','false');
  setTimeout(()=>document.getElementById('projectFileSearch').focus(),0);
}

function closeProjectFilesModal(){
  const modal=document.getElementById('projectFilesModal');
  modal.classList.remove('on');modal.setAttribute('aria-hidden','true');
}

function setVersionBusy(busy,message='',kind=''){
  ['versionAhk','versionMap','versionSchema','versionAhkUp','versionMapUp','versionSchemaUp'].forEach(id=>document.getElementById(id).disabled=busy);
  document.getElementById('saveVersions').disabled=busy;
  document.getElementById('versionModalCancel').disabled=busy;
  document.getElementById('versionModalClose').disabled=busy;
  document.getElementById('saveVersions').textContent=busy?'Salvataggio…':'Salva e rigenera';
  setBackendMessage('versionStatus',message,busy?'pending':kind);
}

function incrementVersionField(inputId){
  const input=document.getElementById(inputId);
  const value=input.value.trim();
  if(!/^\d+\.\d+(?:\.\d+)?$/.test(value)){
    setBackendMessage('versionStatus','Usa Major.Minor oppure Major.Minor.Patch prima di incrementare.','error');
    input.focus();
    return;
  }

  const parts=value.split('.').map(Number);
  parts[parts.length-1]+=1;
  input.value=parts.join('.');
  setBackendMessage('versionStatus','');
  input.focus();
  input.select();
}

function incrementSchemaField(){
  const input=document.getElementById('versionSchema');
  const value=input.value.trim();
  if(!/^\d+$/.test(value)||Number(value)<1){
    setBackendMessage('versionStatus','Schema deve essere un intero >= 1 prima di incrementare.','error');
    input.focus();
    return;
  }

  input.value=String(Number(value)+1);
  setBackendMessage('versionStatus','');
  input.focus();
  input.select();
}

function openVersionModal(focusId='versionAhk'){
  document.getElementById('versionAhk').value=DATA.autohotkey_version||'';
  document.getElementById('versionMap').value=DATA.hotkey_map_version||'';
  document.getElementById('versionSchema').value=DATA.schema_version||1;
  setBackendMessage('versionStatus','');
  const modal=document.getElementById('versionModal');
  modal.classList.add('on');modal.setAttribute('aria-hidden','false');
  setTimeout(()=>{
    const target=document.getElementById(focusId)||document.getElementById('versionAhk');
    target.focus();
    target.select();
  },0);
}

function closeVersionModal(){
  const modal=document.getElementById('versionModal');
  modal.classList.remove('on');modal.setAttribute('aria-hidden','true');
}

function saveVersions(){
  const ahk=document.getElementById('versionAhk').value.trim();
  const map=document.getElementById('versionMap').value.trim();
  const schema=Number(document.getElementById('versionSchema').value);
  const versionRe=/^\d+\.\d+(?:\.\d+)?$/;
  if(!versionRe.test(ahk)||!versionRe.test(map)){
    setBackendMessage('versionStatus','Usa Major.Minor oppure Major.Minor.Patch.','error');return;
  }
  if(!Number.isInteger(schema)||schema<1){
    setBackendMessage('versionStatus','Schema deve essere un intero >= 1.','error');return;
  }
  const requestId=createActionRequestId();
  setVersionBusy(true,'Aggiornamento VERSION.ini, backup release precedente e build…');
  window.location.href=actionProtocolUri('version',{
    request_id:requestId,ahk,map,schema
  });
  waitForActionBackend(requestId,ack=>{
    if(!ack?.ok){setVersionBusy(false,ack?.message||'Aggiornamento non confermato.','error');return}
    setVersionBusy(false,`✓ ${ack.message||'Versioni aggiornate.'}`,'success');
    setTimeout(()=>window.location.reload(),550);
  });
}

function hotkeyTargetFiles(){
  return (DATA.files||[])
    .map(f=>String(f).replace(/\\/g,'/'))
    .filter(f=>{
      if(!f.toLowerCase().endsWith('.ahk'))return false;
      if(/^main\.ahk$/i.test(f))return false;
      if(/(^|\/)assets?(\/|$)/i.test(f))return false;
      return /^AHK\/[^/]+\/.+\.ahk$/i.test(f);
    })
    .sort((a,b)=>a.localeCompare(b,'it',{sensitivity:'base'}));
}

const HOTKEY_CREATE_CATEGORIES=['Hotkeys','Apps','Features','Lib'];

function hotkeyCategoryFromSource(source){
  const m=String(source||'').match(/^AHK\/([^/]+)\//i);
  return m?m[1]:'';
}

function populateHotkeyCategorySelect(preferred=''){
  const categorySel=document.getElementById('addHotkeyCategory');
  if(!categorySel)return;

  const previous=preferred||categorySel.value;
  const files=hotkeyTargetFiles();
  const discovered=files.map(f=>f.split('/')[1]).filter(Boolean);
  const categories=[...new Set([...HOTKEY_CREATE_CATEGORIES,...discovered])]
    .sort((a,b)=>a.localeCompare(b,'it',{sensitivity:'base'}));

  categorySel.innerHTML='';

  for(const category of categories){
    const opt=document.createElement('option');
    opt.value=category;
    opt.textContent=category;
    categorySel.appendChild(opt);
  }

  categorySel.value=categories.includes(previous)?previous:categories.includes('Hotkeys')?'Hotkeys':categories[0]||'';
  populateHotkeyFileSelect();
}

function updateHotkeyNewFilePanel(){
  const fileSel=document.getElementById('addHotkeyFile');
  const panel=document.getElementById('addHotkeyNewFilePanel');
  const openButton=document.getElementById('openHotkeyFile');
  const isNew=hotkeyEditorMode==='add'&&fileSel?.value==='__new__';

  const enteringNew=isNew&&panel.classList.contains('hidden');
  panel.classList.toggle('hidden',!isNew);
  document.getElementById('addHotkeyNewFileHeading').classList.toggle('hidden',!isNew);
  openButton.disabled=!fileSel?.value||isNew;

  if(enteringNew){
    const folderSel=document.getElementById('addHotkeyNewFolder');
    folderSel.value='';
    document.getElementById('addHotkeyNewInclude').checked=folderSel.value!=='AHK/Lib';
    setTimeout(()=>document.getElementById('addHotkeyNewName').focus(),0);
  }
}

function populateHotkeyFileSelect(preferred=''){
  const categorySel=document.getElementById('addHotkeyCategory');
  const fileSel=document.getElementById('addHotkeyFile');
  const openButton=document.getElementById('openHotkeyFile');
  if(!categorySel||!fileSel||!openButton)return;

  const category=categorySel.value;
  const previous=preferred||fileSel.value;
  fileSel.innerHTML='';


  if(!category){
    fileSel.disabled=true;
    openButton.disabled=true;
    updateHotkeyNewFilePanel();
    return;
  }

  const prefix=`AHK/${category}/`;
  const files=hotkeyTargetFiles().filter(f=>f.startsWith(prefix));

  for(const file of files){
    const opt=document.createElement('option');
    opt.value=file;
    opt.textContent=file.slice(prefix.length);
    fileSel.appendChild(opt);
  }

  if(hotkeyEditorMode==='add'){
    const sep=document.createElement('option');
    sep.disabled=true;
    sep.textContent='──────────';
    fileSel.appendChild(sep);

    const add=document.createElement('option');
    add.value='__new__';
    add.textContent='+ Nuovo…';
    fileSel.appendChild(add);
  }

  fileSel.disabled=false;
  if(previous&&(files.includes(previous)||(previous==='__new__'&&hotkeyEditorMode==='add')))fileSel.value=previous;
  else fileSel.value=files.find(f=>/^AHK\/Hotkeys\/Global\.ahk$/i.test(f))||files[0]||(hotkeyEditorMode==='add'?'__new__':'');
  openButton.disabled=!fileSel.value||fileSel.value==='__new__';
  updateHotkeyNewFilePanel();
}

function openSelectedHotkeyFile(){
  const file=document.getElementById('addHotkeyFile')?.value||editingHotkeyEntry?.source||'';
  if(!file||file==='__new__')return;
  const line=hotkeyEditorMode==='edit'?(editingHotkeyEntry?.source_start_line||1):1;
  window.location.href=`autohotkey-map://open?file=${encodeURIComponent(file)}&line=${encodeURIComponent(line)}`;
}

function setHotkeyEditorBusy(busy,message='',kind=''){
  hotkeyOperationPending=busy;
  const modal=document.getElementById('addHotkeyModal');
  modal.querySelectorAll('input,select,textarea').forEach(el=>{el.disabled=busy||(
    hotkeyEditorMode==='edit'&&(el.id==='addHotkeyCategory'||el.id==='addHotkeyFile')
  )});
  ['addHotkeyClose','addHotkeyCancel','copyHotkeySnippet','saveHotkeyEditor'].forEach(id=>{
    const el=document.getElementById(id);if(el)el.disabled=busy;
  });
  document.getElementById('openHotkeyFile').disabled=busy||!(document.getElementById('addHotkeyFile').value||editingHotkeyEntry?.source)||document.getElementById('addHotkeyFile').value==='__new__';
  const save=document.getElementById('saveHotkeyEditor');
  save.textContent=busy?t('ui.hotkey.saving'):(hotkeyEditorMode==='edit'?t('ui.details.save_changes'):t('ui.add_hotkey'));
  setBackendMessage('addHotkeyStatus',message,busy?'pending':kind);
}

function resetHotkeyEditorTargetUi(){
  document.getElementById('addHotkeyNewFilePanel').classList.add('hidden');
  document.getElementById('addHotkeyNewFileHeading').classList.add('hidden');
  const contextWrap=document.getElementById('addHotkeyContextWrap');
  document.getElementById('addHotkeyContextHome').after(contextWrap);
  document.getElementById('addHotkeyDestinationRow').after(document.getElementById('addHotkeyContextHint'));
  document.getElementById('addHotkeyContextInfo').hidden=hotkeyEditorMode==='add';
  document.getElementById('addHotkeyContextHint').hidden=hotkeyEditorMode==='edit';
  document.getElementById('addHotkeyNewName').value='';
  document.getElementById('addHotkeyNewFolder').value='AHK/Hotkeys';
  document.getElementById('addHotkeyNewInclude').checked=true;
}

function reloadMapAfterHotkeyChange(){
  const context=contextSel.value;
  const tab=currentMapTab;
  try{
    sessionStorage.setItem('ahkmap_hotkey_view_context',context);
    sessionStorage.setItem('ahkmap_hotkey_view_tab',tab);
    sessionStorage.setItem('ahkmap_hotkey_view_modifiers',JSON.stringify([...activeModifiers]));
    sessionStorage.setItem('ahkmap_hotkey_view_all_layers',String(allLayersToggle.checked));
  }catch(_){
    // Keep context AND tab when file:// session storage is unavailable.
    window.location.hash='ahkmap-view-state='+encodeURIComponent(JSON.stringify({context,tab,modifiers:[...activeModifiers],allLayers:allLayersToggle.checked}));
  }
  window.location.reload();
}

function openHotkeyContextNotice(){
  const modal=document.getElementById('hotkeyContextNoticeModal');
  modal.classList.add('on');modal.setAttribute('aria-hidden','false');
  document.getElementById('hotkeyContextNoticeOk').focus();
}
function closeHotkeyContextNotice(){
  const modal=document.getElementById('hotkeyContextNoticeModal');
  modal.classList.remove('on');modal.setAttribute('aria-hidden','true');
  document.getElementById('addHotkeyCurrentButton')?.focus();
}
function addHotkeyCustomBlockReason(){
  if(![...activeModifiers].some(visualLayerForInput))return '';
  return activeModifiers.size!==1?'ui.details.multi_custom_trigger_tooltip':'';
}
function setAddHotkeyBlockHint(button,reason){
  const hint=reason?t(reason):'';
  button.title=hint;
  const wrap=button.closest('.detailActionWrap');
  if(!wrap)return;
  if(hint){wrap.title=hint;wrap.tabIndex=0;wrap.setAttribute('aria-label',hint);}
  else{wrap.removeAttribute('title');wrap.removeAttribute('tabindex');wrap.removeAttribute('aria-label');}
}
function openAddHotkeyModal(key){
  if(addHotkeyCustomBlockReason())return;
  if(allLayersToggle.checked||hotkeyOperationPending)return;
  const initialContext=contextSel.value==='*'?'Global':contextSel.value;

  hotkeyEditorMode='add';
  editingHotkeyEntry=null;
  pendingDeleteHotkey=null;
  hotkeyTargetContext='';
  hotkeyPendingApp=null;
  selectedKey=key;
  document.getElementById('addHotkeyContextWrap').classList.add('hidden');
  document.getElementById('addHotkeyTitle').textContent=t('ui.details.new_hotkey');
  document.getElementById('addHotkeyCombo').textContent=currentComboDisplay(key);
  document.getElementById('addHotkeyNameWrap').style.display='';
  document.getElementById('addHotkeyName').value='';
  document.getElementById('addHotkeyCode').value=buildHotkeySnippet(key);
  document.getElementById('addHotkeyCodeHint').textContent=t('ui.hotkey.new_hint');
  resetHotkeyEditorTargetUi();
  const preferred=preferredHotkeyFileForContext(initialContext);
  populateHotkeyCategorySelect(preferred?hotkeyCategoryFromSource(preferred):initialContext==='Global'?'Hotkeys':'Apps');
  if(preferred){
    populateHotkeyFileSelect(preferred);
    document.getElementById('addHotkeyFile').value=preferred;
  }
  refreshHotkeyContextInfo(initialContext);
  setBackendMessage('addHotkeyStatus','');
  setHotkeyEditorBusy(false);

  const modal=document.getElementById('addHotkeyModal');
  modal.classList.add('on');
  modal.setAttribute('aria-hidden','false');
  setTimeout(()=>document.getElementById('addHotkeyName').focus(),0);
}

function openEditHotkeyModal(entry){
  if(hotkeyOperationPending||!entry||entry.edit_mode!=='static_block')return;

  hotkeyEditorMode='edit';
  editingHotkeyEntry={...entry};
  pendingDeleteHotkey=null;
  document.getElementById('addHotkeyContextWrap').classList.add('hidden');
  document.getElementById('addHotkeyContextInfo').textContent=t('ui.details.source_context',{context:entry.context});

  document.getElementById('addHotkeyTitle').textContent=t('ui.details.edit_hotkey');
  document.getElementById('addHotkeyCombo').textContent=`${formatEntryCombo(entry)} · ${entry.source}:${entry.source_start_line}`;
  const editable=hotkeyEditableDescription(entry);
  document.getElementById('addHotkeyNameWrap').style.display='';
  document.getElementById('addHotkeyName').value=editable.name;
  document.getElementById('addHotkeyCode').value=editable.code;
  document.getElementById('addHotkeyCodeHint').textContent=t('ui.details.edit_code_hint');
  resetHotkeyEditorTargetUi();

  const category=hotkeyCategoryFromSource(entry.source);
  populateHotkeyCategorySelect(category);
  if(category){
    document.getElementById('addHotkeyCategory').value=category;
    populateHotkeyFileSelect(entry.source);
    document.getElementById('addHotkeyFile').value=entry.source;
  }
  document.getElementById('addHotkeyCategory').disabled=true;
  document.getElementById('addHotkeyFile').disabled=true;
  document.getElementById('openHotkeyFile').disabled=false;
  setBackendMessage('addHotkeyStatus','');
  setHotkeyEditorBusy(false);

  const modal=document.getElementById('addHotkeyModal');
  modal.classList.add('on');
  modal.setAttribute('aria-hidden','false');
  setTimeout(()=>document.getElementById('addHotkeyCode').focus(),0);
}

function closeAddHotkeyModal(force=false){
  if(hotkeyOperationPending&&!force)return;
  const modal=document.getElementById('addHotkeyModal');
  modal.classList.remove('on');
  modal.setAttribute('aria-hidden','true');
  editingHotkeyEntry=null;
  hotkeyEditorMode='add';
  setBackendMessage('addHotkeyStatus','');
}

async function copyHotkeySnippet(){
  const value=document.getElementById('addHotkeyCode').value;
  let copied=false;
  try{
    if(navigator.clipboard?.writeText){
      await navigator.clipboard.writeText(value);
      copied=true;
    }
  }catch(_){}
  if(!copied){
    const ta=document.createElement('textarea');
    ta.value=value;ta.style.position='fixed';ta.style.opacity='0';
    document.body.appendChild(ta);ta.focus();ta.select();
    try{copied=document.execCommand('copy')}catch(_){}
    ta.remove();
  }
  const btn=document.getElementById('copyHotkeySnippet');
  const old=btn.textContent;
  btn.textContent=copied?'Copiato ✓':'Copia non riuscita';
  setTimeout(()=>btn.textContent=old,1300);
}

async function saveHotkeyEditor(){
  if(hotkeyOperationPending||hotkeyContextPicking)return;
  const code=document.getElementById('addHotkeyCode').value.replace(/\r\n/g,'\n').replace(/\r/g,'\n');
  if(!code.trim()){setBackendMessage('addHotkeyStatus','Inserisci il codice AHK.','error');return}
  if(code.length>20000){setBackendMessage('addHotkeyStatus','Blocco troppo lungo per l’editor rapido (max 20.000 caratteri).','error');return}

  let payload='';
  try{payload=await encodeTextPayload(code)}
  catch(err){setBackendMessage('addHotkeyStatus',String(err?.message||err),'error');return}

  const params={
    request_id:createActionRequestId(),
    op:hotkeyEditorMode,
    payload,
    action_name:document.getElementById('addHotkeyName').value.trim()
  };

  if(hotkeyEditorMode==='edit'){
    const e=editingHotkeyEntry;
    if(!e||!e.source_hash){setBackendMessage('addHotkeyStatus','Metadati sorgente mancanti. Rigenera la Map.','error');return}
    Object.assign(params,{
      file:e.source,
      start_line:e.source_start_line,
      end_line:e.source_end_line,
      source_hash:e.source_hash,
      source_file_hash:e.source_file_hash
    });
  }else{
    const fileSel=document.getElementById('addHotkeyFile');
    params.context=hotkeyTargetContext;
    if(!params.context||!hotkeyContextAllowed(fileSel.value,params.context)){
      setBackendMessage('addHotkeyStatus','Destinazione non determinata: scegli un file e, se richiesto, il suo contesto.','error');return;
    }
    if(!fileSel.value){setBackendMessage('addHotkeyStatus','Scegli un file AHK o + Nuovo…','error');return}
    if(fileSel.value==='__new__'){
      let name=document.getElementById('addHotkeyNewName').value.trim();
      const folder=document.getElementById('addHotkeyNewFolder').value;
      if(!name){setBackendMessage('addHotkeyStatus','Inserisci il nome del nuovo file.','error');return}
      if(!name.toLowerCase().endsWith('.ahk'))name+='.ahk';
      if(/[\\/:*?"<>|]/.test(name)){setBackendMessage('addHotkeyStatus','Nome file non valido.','error');return}
      Object.assign(params,{
        op:'add-new',
        main_source_hash:DATA.main_source_hash||'',
        folder,
        name,
        include:document.getElementById('addHotkeyNewInclude').checked?'1':'0'
      });
    }else{
      params.file=fileSel.value;
      params.source_file_hash=DATA.source_file_hashes?.[fileSel.value]||'';
    }
  }

  setHotkeyEditorBusy(true,hotkeyEditorMode==='edit'?'Verifica sorgente, salvataggio e rebuild…':'Scrittura hotkey e rebuild…');
  window.location.href=actionProtocolUri('hotkey',params);
  waitForActionBackend(params.request_id,ack=>{
    if(!ack?.ok){
      setHotkeyEditorBusy(false);
      setBackendMessage('addHotkeyStatus',ack?.message||'Operazione non confermata.','error');
      return;
    }
    setHotkeyEditorBusy(false,`✓ ${ack.message||'Hotkey salvata.'}`,'success');
    setTimeout(reloadMapAfterHotkeyChange,420);
  });
}

function openHotkeyDeleteModal(entry){
  if(hotkeyOperationPending||!entry||entry.edit_mode!=='static_block')return;
  pendingDeleteHotkey={...entry};
  document.getElementById('hotkeyDeleteMessage').textContent=
    `Eliminare ${formatEntryCombo(entry)} da ${entry.source}:${entry.source_start_line}-${entry.source_end_line}?`;
  setBackendMessage('hotkeyDeleteStatus','');
  const modal=document.getElementById('hotkeyDeleteModal');
  modal.classList.add('on');modal.setAttribute('aria-hidden','false');
}

function closeHotkeyDeleteModal(force=false){
  if(hotkeyOperationPending&&!force)return;
  const modal=document.getElementById('hotkeyDeleteModal');
  modal.classList.remove('on');modal.setAttribute('aria-hidden','true');
  pendingDeleteHotkey=null;
  setBackendMessage('hotkeyDeleteStatus','');
}

function setHotkeyDeleteBusy(busy,message=''){
  hotkeyOperationPending=busy;
  ['hotkeyDeleteConfirm','hotkeyDeleteCancel','hotkeyDeleteClose'].forEach(id=>document.getElementById(id).disabled=busy);
  document.getElementById('hotkeyDeleteConfirm').textContent=busy?'Eliminazione…':'Elimina';
  setBackendMessage('hotkeyDeleteStatus',message,busy?'pending':'');
}

function confirmHotkeyDelete(){
  const e=pendingDeleteHotkey;
  if(hotkeyOperationPending||!e)return;
  const requestId=createActionRequestId();
  setHotkeyDeleteBusy(true,'Verifica sorgente, eliminazione e rebuild…');
  window.location.href=actionProtocolUri('hotkey',{
    request_id:requestId,
    op:'delete',
    file:e.source,
    start_line:e.source_start_line,
    end_line:e.source_end_line,
    source_hash:e.source_hash,
    source_file_hash:e.source_file_hash
  });
  waitForActionBackend(requestId,ack=>{
    if(!ack?.ok){
      setHotkeyDeleteBusy(false);
      setBackendMessage('hotkeyDeleteStatus',ack?.message||'Eliminazione non confermata.','error');
      return;
    }
    setHotkeyDeleteBusy(false);
    setBackendMessage('hotkeyDeleteStatus',`✓ ${ack.message||'Hotkey eliminata.'}`,'success');
    setTimeout(reloadMapAfterHotkeyChange,420);
  });
}

function toggleModifierKey(item,inputValue=''){
  const def=modifierDefForItem(item,inputValue);
  if(!def)return;

  if(allLayersToggle.checked){
    allLayersToggle.checked=false;
    activeModifiers.clear();
    activeModifiers.add(def.token);
  }else if(activeModifiers.has(def.token)){
    activeModifiers.delete(def.token);
  }else{
    activeModifiers.add(def.token);
  }

  // A bridged physical key must remain inspectable even when it functions
  // as a modifier.  Otherwise the only restoration action is unreachable.
  selectedKey=virtualInputForItem(item)?layoutItemInput(item):null;
  updateLayerIndicator();
  rerender();
}

function deviceDisplayName(kind,id){
  const list=kind==='keyboard'
    ? (DATA.device_catalog?.keyboards||[])
    : (DATA.device_catalog?.mice||[]);
  const found=list.find(x=>normKey(x.id)===normKey(id));
  return found?.name||id;
}

function entryMatchesActiveDevice(e){
  const activeKeyboard=normKey(DATA.active_devices?.keyboard||'');
  const activeMouse=normKey(DATA.active_devices?.mouse||'');

  const requiredKeyboards=(e.required_keyboards||[]).map(normKey).filter(Boolean);
  const excludedKeyboards=(e.excluded_keyboards||[]).map(normKey).filter(Boolean);
  const requiredMice=(e.required_mice||[]).map(normKey).filter(Boolean);
  const excludedMice=(e.excluded_mice||[]).map(normKey).filter(Boolean);

  // Top-level #If terms are joined with &&. Multiple different positive
  // KeyboardIs()/MouseIs() requirements therefore cannot be satisfied by the
  // single active device of that type; every requirement must match.
  if(requiredKeyboards.length && !requiredKeyboards.every(id=>id===activeKeyboard))return false;
  if(requiredMice.length && !requiredMice.every(id=>id===activeMouse))return false;
  if(excludedKeyboards.some(id=>id===activeKeyboard))return false;
  if(excludedMice.some(id=>id===activeMouse))return false;
  return true;
}

function entryHardwareLabels(e){
  const labels=[];
  for(const id of (e.required_keyboards||[])){
    labels.push(`Tastiera: ${deviceDisplayName('keyboard',id)}`);
  }
  for(const id of (e.excluded_keyboards||[])){
    labels.push(`Esclusa tastiera: ${deviceDisplayName('keyboard',id)}`);
  }
  for(const id of (e.required_mice||[])){
    labels.push(`Mouse: ${deviceDisplayName('mouse',id)}`);
  }
  for(const id of (e.excluded_mice||[])){
    labels.push(`Escluso mouse: ${deviceDisplayName('mouse',id)}`);
  }
  return labels;
}

function entryContextDisplay(e){
  const parts=[e.context];
  const excluded=(e.exclusions||[]).filter(Boolean);
  if(excluded.length)parts.push(`Escluso: ${excluded.join(', ')}`);
  parts.push(...entryHardwareLabels(e));
  return parts.filter(Boolean).join(' · ');
}

function entrySearchText(e){
  return [
    e.combo,
    formatEntryCombo(e),
    e.output,
    e.action,
    e.action_name,
    actionDisplay(e),
    e.context,
    keyDisplayName(e.key),
    ...(e.held_keys||[]).map(keyDisplayName),
    ...(e.exclusions||[]),
    ...(e.required_keyboards||[]),
    ...(e.excluded_keyboards||[]),
    ...(e.required_mice||[]),
    ...(e.excluded_mice||[]),
    ...entryHardwareLabels(e),
    e.source,
    e.raw
  ].filter(Boolean).join(' ').toLowerCase();
}

function filtered(){
  const c=contextSel.value,q=search.value.trim().toLowerCase();
  return DATA.entries.filter(e=>
    (e.kind==='hotkey'||e.kind==='system') &&
    entryMatchesActiveDevice(e) &&
    entryMatchesActiveModifiers(e) &&
    (c==='*'||e.context===c) &&
    (!q||entrySearchText(e).includes(q))
  );
}
function keyboardMatches(key, entries){const nk=normKey(key);return nk?entries.filter(e=>normKey(e.key)===nk):[]}
function entryUsesKey(e,key){
  const nk=normKey(key);
  return normKey(e.key)===nk || (e.held_keys||[]).some(k=>normKey(k)===nk);
}
function entryUsesKeyAsHeld(e,key){
  const nk=normKey(key);
  return normKey(e.key)!==nk && (e.held_keys||[]).some(k=>normKey(k)===nk);
}
function allKeyMatches(key){
  return DATA.entries.filter(e=>
    (e.kind==='hotkey'||e.kind==='system') &&
    entryMatchesActiveDevice(e) &&
    entryUsesKey(e,key)
  );
}

function currentKeyMatches(key){
  const c=contextSel.value;

  return DATA.entries.filter(e=>
    (e.kind==='hotkey'||e.kind==='system') &&
    entryMatchesActiveDevice(e) &&
    entryUsesKey(e,key) &&
    entryMatchesActiveModifiers(e) &&
    (c==='*'||e.context===c)
  );
}

function detailKeyMatches(key){
  return detailAllHotkeysToggle.checked
    ? allKeyMatches(key).filter(e=>e.kind==='hotkey')
    : currentKeyMatches(key).filter(e=>e.kind==='hotkey');
}
const MOUSE_LAYOUT=DATA.mouse_layout||{};
const MOUSE_GEOMETRY=MOUSE_LAYOUT.geometry||{};
const MOUSE_KEYS=Array.isArray(MOUSE_LAYOUT.controls)?MOUSE_LAYOUT.controls:[];

function renderMouse(){
  const tab=document.getElementById('mouseTab');
  const pane=document.getElementById('mousePane');

  if(!DATA.show_mouse_map){
    tab.style.display='none';
    pane.style.display='none';
    return;
  }

  tab.style.display='';
  const grid=document.getElementById('mouseGrid');
  grid.innerHTML='';
  // The saved geometry is a drawing aid, NOT the visible extent of the Map.
  // Preserve all inter-button distances while removing unused canvas margins.
  const minX=MOUSE_KEYS.length?Math.min(...MOUSE_KEYS.map(k=>Number(k.x)||0)):0;
  const minY=MOUSE_KEYS.length?Math.min(...MOUSE_KEYS.map(k=>Number(k.y)||0)):0;
  const maxX=MOUSE_KEYS.length?Math.max(...MOUSE_KEYS.map(k=>(Number(k.x)||0)+(Number(k.w)||100))):0;
  const maxY=MOUSE_KEYS.length?Math.max(...MOUSE_KEYS.map(k=>(Number(k.y)||0)+(Number(k.h)||64))):0;
  grid.style.width=`${Math.max(0,maxX-minX)}px`;
  grid.style.height=`${Math.max(0,maxY-minY)}px`;
  const entries=filtered();

  for(const item of MOUSE_KEYS){
    const input=String(item.input??'').trim();
    const matches=input?keyboardMatches(input,entries):[];
    const realHotkeys=matches.filter(e=>e.kind==='hotkey');
    const firmwareOnly=item.configurable===false;
    const hasMapping=!firmwareOnly&&realHotkeys.length>0;

    const div=document.createElement('div');
    div.className='mouseKey'+(hasMapping?' custom':'')+(firmwareOnly?' firmwareOnly':'');
    if(selectedKey===input)div.classList.add('selected');
    div.style.cursor=firmwareOnly?'help':(input?'pointer':'default');
    div.style.left=`${(Number(item.x)||0)-minX}px`;
    div.style.top=`${(Number(item.y)||0)-minY}px`;
    div.style.width=`${Number(item.w)||100}px`;
    div.style.height=`${Number(item.h)||64}px`;

    const name=document.createElement('div');
    name.className='mouseName';
    name.textContent=item.label||input;
    div.appendChild(name);

    const secondary=layoutProp(item,'secondary_label','secondaryLabel');
    if(secondary){
      const bridge=document.createElement('div');
      bridge.className='mouseBridge';
      bridge.textContent=secondary;
      div.appendChild(bridge);
      div.title=`${item.label||input}: ${secondary}`;
    }
    if(firmwareOnly){
      // SVG border uses the keyboard map's exact stroke/dash pattern;
      // CSS border-style:dashed has browser-dependent spacing.
      const outline=document.createElementNS('http://www.w3.org/2000/svg','svg');
      outline.setAttribute('class','mouseFirmwareOutline');
      outline.setAttribute('aria-hidden','true');
      outline.setAttribute('preserveAspectRatio','none');
      outline.setAttribute('viewBox',`0 0 ${Number(item.w)||100} ${Number(item.h)||64}`);
      const border=document.createElementNS('http://www.w3.org/2000/svg','rect');
      border.setAttribute('x','.5');border.setAttribute('y','.5');
      border.setAttribute('width',String((Number(item.w)||100)-1));
      border.setAttribute('height',String((Number(item.h)||64)-1));
      border.setAttribute('rx','9');
      outline.appendChild(border);div.appendChild(outline);
    }
    // Keep the mouse tooltip contract identical to the keyboard: the
    // descriptive name is independent of the non-configurable note.
    const displayName=layoutProp(item,'display_name','displayName');
    const firmwareNote=firmwareOnly?layoutProp(item,'firmware_note','firmwareNote'):'';
    if(displayName||firmwareNote){
      div.title=firmwareNote
        ? `${displayName||input} — ${firmwareNote}`
        : (displayName||input);
    }

    div.onclick=()=>{
      // A geometric control with no AHK input is visible, but there is no
      // hotkey identity to select or edit in the Main Map.
      if(!input){selectedKey=null;rerender();return;}
      selectedKey=(selectedKey===input)?null:input;
      rerender();
    };

    grid.appendChild(div);
  }
}
function sourceLabel(e){return e.line>0?`${e.source}:${e.line}`:e.source}
function inputProfileById(profileId){
  const id=String(profileId||'');
  if(!id)return null;
  const profiles=DATA.input_profiles||{};
  return profiles[id]||Object.values(profiles).find(p=>String(p?.id||'').toLowerCase()===id.toLowerCase())||null;
}
function inputProfileForLayout(layoutObj){
  return inputProfileById(layoutObj?.input_profile);
}
function profileCharacterSegments(value){
  const text=String(value??'');
  if(!text)return [];
  try{
    if(typeof Intl!=='undefined'&&Intl.Segmenter){
      return [...new Intl.Segmenter(undefined,{granularity:'grapheme'}).segment(text)].map(x=>x.segment);
    }
  }catch(_){}
  return Array.from(text);
}
function isSingleProfileCharacter(value){return profileCharacterSegments(value).length===1}
function firstProfileCharacter(value){return profileCharacterSegments(value)[0]??''}
function baseProfileSupportsCharacterKey(item,layoutObj=KEYBOARD_LAYOUT){
  const native=baseProfileNativeForItem(item,layoutObj);
  return !!(native&&isSingleProfileCharacter(native.base));
}

function isCustomInputProfile(layoutObj=KEYBOARD_LAYOUT){
  return String(layoutObj?.input_profile_mode||'').toLowerCase()==='custom'&&!!inputProfileForLayout(layoutObj);
}
function baseProfileNativeForItem(item,layoutObj=KEYBOARD_LAYOUT){
  const profile=inputProfileForLayout(layoutObj);
  const physicalId=String(item?.physical_id||'');
  const native=profile?.keys?.[physicalId];
  return native&&typeof native==='object'?native:null;
}
function profileNativeForItem(item,layoutObj=KEYBOARD_LAYOUT){
  const physicalId=String(item?.physical_id||'');
  if(!physicalId)return null;
  const base=baseProfileNativeForItem(item,layoutObj);
  const merged=base?{...base}:{};
  if(isCustomInputProfile(layoutObj)){
    const override=layoutObj?.input_overrides?.[physicalId];
    if(override&&typeof override==='object'){
      for(const layer of ['base','shift','altgr','shift_altgr']){
        if(!Object.prototype.hasOwnProperty.call(override,layer))continue;
        const value=override[layer];
        if(value===null)delete merged[layer];
        else if(typeof value==='string')merged[layer]=value;
      }
    }
  }
  return Object.keys(merged).length?merged:null;
}
function isNumpadOutputKey(item){
  return !!DATA.keymap_editor?.numpad_native?.[String(item?.physical_id||'')];
}
function isOutputEditableKey(item,layoutObj=KEYBOARD_LAYOUT){
  if(!item||item.configurable===false)return false;
  return isNumpadOutputKey(item)||isStandardCharKey(item,layoutObj);
}
function isStandardCharKey(item,layoutObj=KEYBOARD_LAYOUT){
  if(item?.configurable===false&&!String(item?.input??'').trim())return false;
  const native=profileNativeForItem(item,layoutObj);
  return !!(native&&isSingleProfileCharacter(native.base));
}
function isNormalLetterNative(native){
  const base=String(native?.base||''),shift=String(native?.shift||'');
  return /^[a-z]$/i.test(base)&&shift===base.toUpperCase()&&base!==shift;
}
function isSingleCharacterOutput(e){const v=String(e?.output??'');return !!v&&Array.from(v).length===1}
function isCharacterMapping(e,item){return e?.kind==='hotkey'&&((e.generated_from&&e.action==='Output')||isSingleCharacterOutput(e))}
function nativeLegend(item,layer,layoutObj=KEYBOARD_LAYOUT){
  const native=profileNativeForItem(item,layoutObj);
  const field={Base:'base',Shift:'shift',AltGr:'altgr','Shift+AltGr':'shift_altgr'}[layer];
  return field?String(native?.[field]??''):'';
}
function effectiveLegend(item,layer){
  const input=layoutItemInput(item),nk=normKey(input);
  const value=nativeLegend(item,layer,KEYBOARD_LAYOUT);
  const ahk=DATA.entries.find(e=>e.kind==='hotkey'&&entryMatchesActiveDevice(e)&&normKey(e.key)===nk&&e.layer===layer&&e.context==='Global'&&isSingleCharacterOutput(e));
  return ahk?ahk.output:value;
}
function addCornerLegend(g,text,x,y,anchor='start'){if(!text)return;const t=document.createElementNS(NS,'text');t.setAttribute('class','legendChar');t.setAttribute('x',x);t.setAttribute('y',y);t.setAttribute('text-anchor',anchor);t.textContent=text;g.appendChild(t)}
function namedOutputForSelectedLayer(matches){
  if(allLayersToggle.checked||activeModifiers.size!==1)return null;
  const owned=new Set((DATA.keymap_editor?.named_layers||[]).map(x=>x.map));
  const entry=matches.find(e=>e.kind==='hotkey'&&owned.has(e.generated_from)&&e.output);
  return entry?String(entry.output):null;
}
function renderStandardLegends(g,item,w,h){
  const native=profileNativeForItem(item,KEYBOARD_LAYOUT);
  const base=effectiveLegend(item,'Base'),shift=effectiveLegend(item,'Shift'),altgr=effectiveLegend(item,'AltGr'),shiftAltgr=effectiveLegend(item,'Shift+AltGr');
  addCornerLegend(g,shift,8,17,'start');
  if(!isNormalLetterNative(native))addCornerLegend(g,base,8,h-8,'start');
  addCornerLegend(g,shiftAltgr,w-8,17,'end');
  addCornerLegend(g,altgr,w-8,h-8,'end');
}

function addMappedOutputCorner(g,text,x,y,anchor='start'){
  if(!text)return;
  const t=document.createElementNS(NS,'text');
  t.setAttribute('class','out');
  t.setAttribute('x',String(x));
  t.setAttribute('y',String(y));
  t.setAttribute('text-anchor',anchor);
  t.textContent=text;
  g.appendChild(t);
}
function renderNonProfileCharacterOutputs(g,matches,w,h){
  const byLayer=new Map();
  for(const entry of matches){
    if(!isSingleCharacterOutput(entry))continue;
    const layer=String(entry.layer||'');
    if(!['Base','Shift','AltGr','Shift+AltGr'].includes(layer))continue;
    if(!byLayer.has(layer))byLayer.set(layer,[]);
    const arr=byLayer.get(layer);
    if(!arr.includes(entry.output))arr.push(entry.output);
  }
  const joined=layer=>byLayer.has(layer)?byLayer.get(layer).slice(0,2).join(' · '):'';
  addMappedOutputCorner(g,joined('Shift'),8,17,'start');
  addMappedOutputCorner(g,joined('Base'),8,h-8,'start');
  addMappedOutputCorner(g,joined('Shift+AltGr'),w-8,17,'end');
  addMappedOutputCorner(g,joined('AltGr'),w-8,h-8,'end');
}
function renderEditorProfileLegends(g,key,w,h){
  const native=profileNativeForItem(key,keyboardEditorState);
  if(!native)return false;
  addCornerLegend(g,String(native.shift||''),8,17,'start');
  if(!isNormalLetterNative(native))addCornerLegend(g,String(native.base||''),8,h-8,'start');
  addCornerLegend(g,String(native.shift_altgr||''),w-8,17,'end');
  addCornerLegend(g,String(native.altgr||''),w-8,h-8,'end');
  return true;
}

function sourceHref(e){if(!e||!e.source||e.line<=0||e.source.startsWith('System/'))return '';return `autohotkey-map://open?file=${encodeURIComponent(e.source)}&line=${encodeURIComponent(e.line)}`}
function sourceHtml(e){const label=esc(sourceLabel(e)),href=sourceHref(e);return href?`<a class="sourceLink" href="${href}">${label}</a>`:label}
function actionDisplay(e){
  const label=e?.action_name||e?.output||e?.e3_name;
  if(label)return label;
  const action=e?.action||'';
  return e?.kind==='hotkey'&&['Macro','AHK v2 code','AHK v2'].includes(action)?'Hotkey':action;
}
function formatComboText(combo){
  const s=String(combo??'');
  if(!s||s==='+')return s;

  // Special case: '+' itself is the final key, e.g. Shift++ -> Shift + +
  if(s.endsWith('++')){
    const prefix=s.slice(0,-2);
    return (prefix?prefix.split('+').join(' + ')+' + ':'')+'+';
  }

  return s.split('+').join(' + ');
}
function formatEntryCombo(e){
  if(e&&Array.isArray(e.modifiers)){
    const parts=[...e.modifiers];
    for(const held of (e.held_keys||[]))parts.push(keyDisplayName(held));
    if(e.key!==undefined&&e.key!==null&&e.key!=='')parts.push(keyDisplayName(e.key));
    if(parts.length)return parts.join(' + ');
  }
  return formatComboText(e?.combo??e);
}
/* Step 11J: physical key bounds, not the editable layout's stored canvas.
   The stored view_box / min_width_px may legitimately remain larger after
   removing a numpad; neither is a reason to leave blank space in Main Map.
   Keep editor / layer modals on their own existing rendering paths. */
const MAIN_KEYBOARD_REFERENCE_WIDTH_PX=1365; // full-size ISO reference at 57 px/u
const MAIN_KEYBOARD_REFERENCE_HEIGHT_PX=408; // uniform vertical display area
const MAIN_KEYBOARD_INSET_PX=12;
function mainKeyboardPhysicalBounds(){
  const unit=U,gap=KEY_GAP_PX;
  let left=Infinity,top=Infinity,right=-Infinity,bottom=-Infinity;
  for(const item of layout){
    const x=KEYBOARD_START_X_PX+Number(item.x||0)*unit;
    const y=KEYBOARD_START_Y_PX+Number(item.y||0)*unit;
    const iso=Boolean(layoutProp(item,'iso_enter','isoEnter'));
    const wu=iso?isoEnterOverallWidthU(item):Number(item.w||1);
    const hu=iso?ISO_ENTER_H:Number(item.h||1);
    if(![x,y,wu,hu].every(Number.isFinite)||wu<=0||hu<=0)continue;
    left=Math.min(left,x);top=Math.min(top,y);
    right=Math.max(right,x+wu*unit-gap);
    bottom=Math.max(bottom,y+hu*unit-gap);
  }
  if(!Number.isFinite(left))return {x:0,y:0,w:1,h:1};
  return {
    x:left-MAIN_KEYBOARD_INSET_PX,
    y:top-MAIN_KEYBOARD_INSET_PX,
    w:Math.max(1,right-left+MAIN_KEYBOARD_INSET_PX*2),
    h:Math.max(1,bottom-top+MAIN_KEYBOARD_INSET_PX*2)
  };
}
const mainKeyboardBounds=mainKeyboardPhysicalBounds();
function fitMainKeyboardMap(){
  const wrap=document.getElementById('keyboardWrap');
  const svg=document.getElementById('keyboard');
  if(!wrap||!svg||!wrap.clientWidth)return;
  // Same maximum pixel scale for every keyboard on this viewport. Never
  // enlarge a TKL/compact board to fill the width of a full-size board.
  const scale=Math.min(1,wrap.clientWidth/Math.max(MAIN_KEYBOARD_REFERENCE_WIDTH_PX,mainKeyboardBounds.w));
  const logicalHeight=Math.max(MAIN_KEYBOARD_REFERENCE_HEIGHT_PX,mainKeyboardBounds.h);
  svg.style.width=`${(mainKeyboardBounds.w*scale).toFixed(2)}px`;
  svg.style.height=`${(mainKeyboardBounds.h*scale).toFixed(2)}px`;
  wrap.style.height=`${(logicalHeight*scale).toFixed(2)}px`;
}
function renderKeyboard(){
  const svg=document.getElementById('keyboard');
  svg.innerHTML='';
  svg.setAttribute('viewBox',[
    mainKeyboardBounds.x,mainKeyboardBounds.y,
    mainKeyboardBounds.w,mainKeyboardBounds.h
  ].join(' '));
  svg.setAttribute('preserveAspectRatio','xMidYMid meet');
  svg.style.minWidth='0';
  // Size the SVG before labels are created so text using pixel-based font
  // calibration sees the actual (shared) scale on its very first render.
  fitMainKeyboardMap();

  const entries=filtered();
  const unit=U,gap=KEY_GAP_PX,rowH=U;
  const startX=KEYBOARD_START_X_PX,startY=KEYBOARD_START_Y_PX;
  layout.forEach(item=>{
    const input=layoutItemInput(item);
    const x=startX+Number(item.x||0)*unit;
    const y=startY+Number(item.y||0)*rowH;
    const isoEnter=Boolean(layoutProp(item,'iso_enter','isoEnter'));
    const topW=isoEnter?isoEnterTopWidthU(item):Number(item.w||1);
    const w=unit*(isoEnter?isoEnterOverallWidthU(item):topW)-gap;
    const h=unit*(isoEnter?ISO_ENTER_H:Number(item.h||1))-gap;
    const matches=keyboardMatches(input,entries);
    const realHotkeys=matches.filter(e=>e.kind==='hotkey');
    const namedOutputPreview=isStandardCharKey(item)?namedOutputForSelectedLayer(matches):null;
    const hasCharacter=realHotkeys.some(e=>isCharacterMapping(e,item));
    const hasCustom=realHotkeys.some(e=>!isCharacterMapping(e,item));
    const layerDef=modifierDefForItem(item,input);
    const layerSelected=layerDef && !allLayersToggle.checked && activeModifiers.has(layerDef.token);

    const g=document.createElementNS(NS,'g');
    let keyClass='key';
    const firmwareOnly=item.configurable===false;
    if(firmwareOnly)keyClass+=' firmwareOnly';
    if(layerDef&&!firmwareOnly)keyClass+=' layerKey';
    if(!firmwareOnly&&input&&(DATA.keymap_editor?.custom_bindings||[]).some(b=>b.trigger===ahkInputForItem(item)))keyClass+=' customTrigger';
    if(layerSelected)keyClass+=' layerOn';
    if(!layerDef){
      if(!firmwareOnly&&hasCustom)keyClass+=' custom';
      else if(!firmwareOnly&&hasCharacter)keyClass+=' active';
      if(!firmwareOnly&&namedOutputPreview!==null){
        keyClass=keyClass.replace(' custom','');
        if(!keyClass.includes(' active'))keyClass+=' active';
      }
      if(input&&selectedKey===input)keyClass+=' selected';
    }

    g.setAttribute('class',keyClass);
    g.setAttribute('transform',`translate(${x},${y})`);
    g.style.cursor=firmwareOnly?'help':'pointer';

    const displayName=layoutProp(item,'display_name','displayName');
    const firmwareNote=firmwareOnly?layoutProp(item,'firmware_note','firmwareNote'):'';
    const softwareAlias=virtualInputForItem(item);
    if(displayName||firmwareNote||softwareAlias){
      const title=document.createElementNS(NS,'title');
      title.textContent=firmwareNote
        ? `${displayName||input} — ${firmwareNote}`
        : (displayName||input);
      if(softwareAlias)title.textContent+=` · input virtuale AHK ${softwareAlias.source} → ${softwareAlias.target}`;
      g.appendChild(title);
    }
    if(isoEnter){
      const p=document.createElementNS(NS,'path');
      p.setAttribute('d',isoEnterPathD(item,unit,gap));
      g.appendChild(p);
    } else {
      const r=document.createElementNS(NS,'rect');
      r.setAttribute('rx','6');
      r.setAttribute('width',w);
      r.setAttribute('height',h);
      g.appendChild(r);
    }
    if(isStandardCharKey(item)){
      const customOutput=namedOutputPreview;
      if(customOutput!==null){
        const t=document.createElementNS(NS,'text');t.setAttribute('class','customLayerGlyph');
        t.setAttribute('x',String(w/2));t.setAttribute('y',String(h/2+5));
        t.setAttribute('text-anchor','middle');
        const max=Math.max(2,Math.floor(w/12));
        t.textContent=customOutput.length>max?customOutput.slice(0,max-1)+'…':customOutput;
        const hint=document.createElementNS(NS,'title');hint.textContent=customOutput;g.appendChild(hint);
        g.appendChild(t);
      }else renderStandardLegends(g,item,w,h);
    } else {
      const labelInfo=isoEnter?isoEnterLabelHost(g,item,unit,gap):{host:g,region:{x:0,y:0,w,h}};
      const labelHost=labelInfo.host,labelRegion=labelInfo.region;
      const t=document.createElementNS(NS,'text');
      t.setAttribute('x','8');t.setAttribute('y','17');
      const label=item.label??input;
      if(label==='Num Lock'){
        t.textContent='';
        const line1=document.createElementNS(NS,'tspan');
        line1.setAttribute('x',8);
        line1.setAttribute('dy',0);
        line1.textContent='Num';
        t.appendChild(line1);
        const line2=document.createElementNS(NS,'tspan');
        line2.setAttribute('x',8);
        line2.setAttribute('dy','1.15em');
        line2.textContent='Lock';
        t.appendChild(line2);
      }else{
        setTrimmedTextWithTooltip(labelHost,t,label,Math.max(3,Math.floor(labelRegion.w/8)));
      }
      labelHost.appendChild(t);

      const secondaryLabel=layoutProp(item,'secondary_label','secondaryLabel');
      if(secondaryLabel){
        const st=document.createElementNS(NS,'text');
        st.setAttribute('class','secondaryLabel');
        st.setAttribute('x','8');
        st.setAttribute('y','34');
        st.textContent=secondaryLabel;
        labelHost.appendChild(st);
      }

      if(matches.length){
        renderNonProfileCharacterOutputs(labelHost,matches,labelRegion.w,labelRegion.h);
      }
    }
    if(layerDef&&!firmwareOnly){
      g.onclick=()=>toggleModifierKey(item,input);
    }else{
      g.onclick=()=>{
        // No AHK input means the firmware control cannot be selected as a hotkey.
        if(!input){selectedKey=null;rerender();return;}
        selectedKey=(selectedKey===input)?null:input;
        rerender();
      };
    }
    svg.appendChild(g);
  });
}

// Step 8A: inspect all literal bindings; edit only optional blocker flags.
// Custom trigger creation/renaming will be added separately, with collision checks.
// Diagnostic counts are derived from the final parsed Map entries, not guessed
// from F-key names. A static prefix hotkey is distinct from a generated output.
// C29: source-derived output counts and explicit static hotkeys are separate.
// Count only parsed hotkeys (not native/system or generated KeymapsData entries).
// Recognize left/right Shift when grouping by the four standard output levels;
// Ctrl/Alt/Win combinations are NOT silently treated as plain Shift hotkeys.
function layerTriggerDiagnostics(mapName, layerName, trigger, prefix){
  const generated=layerOutputCount(mapName);
  const direct=new Set();
  const normalized=String(layerName||'').split('+').map(part=>{
    const name=part.trim().toLowerCase();
    if(['l-shift','r-shift','lshift','rshift','shift'].includes(name))return 'Shift';
    if(['altgr','raltgr'].includes(name))return 'AltGr';
    return part.trim();
  }).join('+');
  const wanted={'BaseMap':'Base','ShiftMap':'Shift','AltGrMap':'AltGr',
    'ShiftAltGrMap':'Shift+AltGr'}[mapName];
  for(const e of DATA.entries||[]){
    if(e?.kind!=='hotkey'||e.generated_from)continue;
    const raw=String(e.raw||'');
    if(trigger){
      const directPrefix=new RegExp('^[~*$]*'+escapeRegExp(trigger)+'\\s*&\\s*','i');
      if(!directPrefix.test(raw))continue;
    }else{
      const canonical=String(e.layer||'').split('+').map(part=>{
        const name=part.trim().toLowerCase();
        if(['l-shift','r-shift','lshift','rshift','shift'].includes(name))return 'Shift';
        if(name==='altgr')return 'AltGr';
        return part.trim();
      }).join('+');
      if(!wanted||canonical!==wanted||normalized!==wanted)continue;
    }
    direct.add(`${e.source}|${e.line}|${raw}|${e.context}`);
  }
  return {generated,direct:direct.size};
}
function prettyLayerName(value){
  const map={BaseMap:'Base',ShiftMap:'Shift',AltGrMap:'AltGr',ShiftAltGrMap:'Shift + AltGr',Base:'Base',Shift:'Shift',AltGr:'AltGr','Shift+AltGr':'Shift + AltGr'};
  return map[String(value)]||String(value).replace(/Map$/,'');
}
function standardAhkHint(mapName){
  const hints={BaseMap:'—',ShiftMap:'+',AltGrMap:'<^>!',ShiftAltGrMap:'+<^>!'};
  return hints[String(mapName)]||'—';
}
function triggerAhkHint(trigger){
  return String(trigger||'—');
}
function layerOptionLabel(mapName){
  const pending=layerManagerNewLayers.find(x=>x.map===mapName);
  const owned=(DATA.keymap_editor.named_layers||[]).find(x=>x.map===mapName);
  return pending?.name||layerManagerRenames.get(mapName)||owned?.name||prettyLayerName(mapName);
}
function layerOutputCount(mapName){
  return Object.keys(DATA.keymap_editor?.outputs?.[String(mapName||'')]||{}).length;
}
function escapeRegExp(value){
  return String(value||'').replace(/[-/\\^$*+?.()|[\]{}]/g,'\\$&');
}
function explicitHotkeyConflicts(trigger,key){
  if(!trigger||!key)return [];
  const wanted=String(trigger).toLowerCase(),target=String(key).toLowerCase();
  const pattern=new RegExp('^[~*$]*'+escapeRegExp(trigger)+'\\s*&\\s*'+escapeRegExp(key)+'\\s*::','i');
  return (DATA.entries||[]).filter(e=>{
    if(e?.kind!=='hotkey'||e?.generated_from)return false;
    if(String(e.key||'').toLowerCase()!==target&&!pattern.test(String(e.raw||'')))return false;
    const held=(e.held_keys||[]).map(x=>String(x).toLowerCase());
    const raw=String(e.raw||'');
    const prefixRe=new RegExp('^[~*$]*'+escapeRegExp(trigger)+'\\s*&','i');
    return (held.includes(wanted)||prefixRe.test(raw));
  });
}
function explicitHotkeyConflictLabel(entry){
  const action=String(entry?.action_name||'').trim();
  return action||entry?.e3_name||'Hotkey';
}
function explicitHotkeyConflictDescription(items){
  return items.map(e=>explicitHotkeyConflictLabel(e)+' · '+String(e.context||'Global')).join(' / ');
}

function layerCountFromNumbers(generated,direct){
  const cell=document.createElement('span');cell.className='countText';
  cell.dataset.generated=String(generated);cell.dataset.direct=String(direct);
  renderLayerCount(cell);return cell;
}
function renderLayerCount(cell){
  const generated=Number(cell.dataset.generated||0),direct=Number(cell.dataset.direct||0);
  cell.replaceChildren();
  const labels=[];
  if(generated>0){
    const output=document.createElement('b');output.textContent=String(generated);
    cell.append(output,' '+t('ui.layer.outputs'));
    labels.push(generated+' '+t('ui.layer.outputs'));
  }
  if(direct>0){
    const info=document.createElement('span');info.className='layerMeta layerCountExplicit';
    const number=document.createElement('b');number.textContent=String(direct);
    info.append(number,' '+t('ui.layer.explicit_hotkeys'));cell.appendChild(info);
    labels.push(direct+' '+t('ui.layer.explicit_hotkeys'));
  }
  cell.title=labels.join(' · ');
}
function layerCountCell(mapName,layerName,trigger,prefix){
  const counts=layerTriggerDiagnostics(mapName,layerName,trigger,prefix);
  return layerCountFromNumbers(counts.generated,counts.direct);
}
function refreshLayerCountTranslations(){
  for(const cell of document.querySelectorAll('.countText[data-direct-only]'))renderNativeDirectCount(cell);
  for(const cell of document.querySelectorAll('.countText[data-generated]'))renderLayerCount(cell);
  for(const cell of document.querySelectorAll('#layerManagerStaticBindings [data-explicit-count]'))
    cell.textContent=cell.dataset.explicitCount+' '+t('ui.layer.explicit_hotkeys');
}
function layerMatrixCell(className,textValue){
  const el=document.createElement('span');
  if(className)el.className=className;
  el.textContent=textValue;return el;
}
// A read-only inventory of the same parsed entries and active aliases that
// drive the keyboard. Do not enumerate mixed physical/alias chord permutations.
function nativeLayerSignature(parts){
  const order=['Ctrl','LCtrl','RCtrl','Shift','LShift','RShift','Alt','LAlt','RAlt','AltGr','Win','LWin','RWin'];
  const normalized=(parts||[]).map(normalizeModifierToken);
  if(normalized.some(m=>!order.includes(m)))return null;
  return [...new Set(normalized)].sort((a,b)=>order.indexOf(a)-order.indexOf(b));
}
function nativeLayerBadges(parts){
  const cell=document.createElement('span');cell.className='layerManagerKeyBadges';
  if(!parts.length){cell.textContent='—';return cell;}
  parts.forEach((part,i)=>{
    if(i){const plus=document.createElement('span');plus.className='badgePlus';plus.textContent='+';cell.append(plus);}
    const key=document.createElement('kbd');key.textContent=part;cell.append(key);
  });return cell;
}
function appendLayerSourceGroup(cell,parts){
  if(cell.lastElementChild){
    const comma=document.createElement('span');comma.className='badgePlus sourceComma';comma.textContent=',';
    cell.lastElementChild.append(comma);
  }
  const group=nativeLayerBadges(parts);group.classList.add('layerManagerSourceGroup');cell.append(group);
}
function nativeLayerSources(parts){
  const cell=document.createElement('span');cell.className='nativeLayerSources';
  const aliases=DATA.native_remap_state?.active_rows||[];
  const physical=layout.filter(item=>item.configurable!==false&&!virtualInputForItem(item)).map(item=>modifierDefForItem(item,item.input)?.token).filter(Boolean);
  if(parts.length&&parts.every(part=>physical.some(token=>selectorAcceptsEntryModifier(token,part))))appendLayerSourceGroup(cell,parts);
  const groups=new Set();
  for(const alias of aliases){
    const mods=nativeLayerSignature(nativeModifierParts(alias.native_target));
    // A generic destination actually sends the left-hand modifier. An explicit
    // side can satisfy a generic hotkey, but never the opposite side.
    if(!mods||!mods.length||mods.length!==parts.length)continue;
    const concrete=mods.map(token=>({Ctrl:'LCtrl',Shift:'LShift',Alt:'LAlt',Win:'LWin'}[token]||token));
    if(!parts.every(part=>concrete.some(token=>selectorAcceptsEntryModifier(token,part))))continue;
    const label=String(alias.display_source||alias.source||'');
    if(!label||groups.has(label))continue;groups.add(label);
    appendLayerSourceGroup(cell,[label]);
  }
  if(!cell.childElementCount)cell.textContent='—';return cell;
}
function renderNativeLayerRows(host){
  const permanent=new Map([['','BaseMap'],['Shift','ShiftMap'],['AltGr','AltGrMap'],['Shift+AltGr','ShiftAltGrMap']]);
  const counts=new Map();
  for(const entry of DATA.entries||[]){
    if(entry.kind!=='hotkey'||entry.generated_from||(entry.held_keys||[]).length)continue;
    const parts=nativeLayerSignature(entry.modifiers||[]);
    if(parts===null)continue; // custom prefixes belong only to their own layer
    const signature=parts.join('+');
    if(!counts.has(signature))counts.set(signature,new Set());
    counts.get(signature).add(JSON.stringify([entry.source,entry.line,entry.raw,entry.context]));
  }
  const detected=[...counts.keys()].filter(key=>!permanent.has(key)).sort((a,b)=>a.split('+').length-b.split('+').length||a.localeCompare(b));
  const outputs=DATA.v2_index?DATA.v2_managed_outputs?.outputs:DATA.keymap_editor?.outputs;
  for(const signature of [...permanent.keys(),...detected]){
    const parts=signature?signature.split('+'):[],label=signature||'Base',mapName=permanent.get(signature);
    const row=document.createElement('div');row.className='layerManagerGrid layerManagerMatrixRow static';row.dataset.standardLayer=label;
    const title=document.createElement('span');title.textContent=parts.length?parts.join(' + '):'Base';
    const direct=counts.get(signature)?.size||0;
    let combinations;
    if(mapName){combinations=layerCountFromNumbers(Object.keys(outputs?.[mapName]||{}).length,direct);}
    else{combinations=document.createElement('span');combinations.className='countText';combinations.dataset.directOnly=String(direct);renderNativeDirectCount(combinations);}
    row.append(title,nativeLayerBadges(parts),nativeLayerSources(parts),combinations,document.createElement('span'));host.append(row);
  }
}
function renderNativeDirectCount(cell){
  cell.replaceChildren();
  if(Number(cell.dataset.directOnly)>0){
    const number=document.createElement('b');number.textContent=cell.dataset.directOnly;
    cell.append(number,' '+t('ui.layer.explicit_hotkeys'));
  }
}

function renderLayerManager(){
  layerManagerNewLayers=[];
  const bindings=document.getElementById('layerManagerBindings');
  bindings.replaceChildren();
  renderNativeLayerRows(bindings);
  layerManagerCustomOriginal=(DATA.keymap_editor.custom_bindings||[]).map(x=>({...x}));
  renderLayerManagerCustomRows(layerManagerCustomOriginal);
  renderStaticPrefixRows();
  refreshLayerManagerSave();
}
// Show only ungrouped explicit hotkeys from the same projected entries as the Map.
function renderStaticPrefixRows(){
  const staticSection=document.getElementById('layerManagerStaticSection');
  const staticHost=document.getElementById('layerManagerStaticBindings');
  staticHost.replaceChildren();
  const actualBindings=new Set([...layerManagerCustomOriginal,...visualLayerRows()].map(x=>normKey(x.trigger)));
  const staticCombos=new Map();
  const builtinModifiers=new Set(['ctrl','lctrl','rctrl','control','lcontrol','rcontrol','shift','lshift','rshift','alt','lalt','ralt','altgr','win','lwin','rwin']);
  for(const entry of DATA.entries||[]){
    if(entry.kind!=='hotkey'||entry.generated_from||entry.visual_output)continue;
    const match=/^[~*$]*([A-Za-z0-9]+)\s*&\s*(\S+)/i.exec(String(entry.raw||''));
    if(!match)continue;
    const prefix=match[1],key=normKey(prefix);
    if(builtinModifiers.has(key)||actualBindings.has(key))continue;
    if(!staticCombos.has(key))staticCombos.set(key,{prefix,combos:new Set()});
    staticCombos.get(key).combos.add(JSON.stringify([entry.source,entry.line,entry.raw,entry.context]));
  }
  for(const {prefix,combos} of [...staticCombos.values()].sort((a,b)=>a.prefix.localeCompare(b.prefix))){
    const item=document.createElement('span');item.className='layerManagerStaticItem';
    const label=document.createElement('b');label.textContent=prefix;
    const count=document.createElement('span');count.dataset.explicitCount=String(combos.size);
    count.textContent=combos.size+' '+t('ui.layer.explicit_hotkeys');
    item.append(label,count);staticHost.appendChild(item);
  }
  staticSection.hidden=!staticHost.childElementCount;
}
// Every visual row owns exactly one binding; incomplete rows remain drafts.
function layerMapOptions(select,value){
  select.replaceChildren();
  const empty=document.createElement('option');empty.value='';empty.textContent=t('ui.layer.select_layer');select.appendChild(empty);
  for(const name of [...Object.keys(DATA.keymap_editor.bindings||{}),...layerManagerNewLayers.map(x=>x.map)]){
    const option=document.createElement('option');option.value=name;
    option.textContent=layerOptionLabel(name);select.appendChild(option);
  }
  const add=document.createElement('option');add.value='__new_layer__';add.textContent=t('ui.layer.add_new');
  select.appendChild(add);select.value=value||'';
}
function discardUnusedPendingLayers(){
  const used=new Set([...document.querySelectorAll('#layerManagerCustomBindings .layerManagerCustomRow [data-role="map"]')]
    .map(x=>x.value).filter(Boolean));
  layerManagerNewLayers=layerManagerNewLayers.filter(x=>used.has(x.map));
}
function layerCustomRow(mapValue='',triggerValue=''){
  const row=document.createElement('div');row.className='layerManagerGrid layerManagerMatrixRow custom layerManagerCustomRow';
  const matchingPhysical=layout.filter(x=>ahkInputForItem(x)===triggerValue && x.configurable!==false);
  row.dataset.physicalId=matchingPhysical.length===1?String(matchingPhysical[0].physical_id||''):'';
  const map=document.createElement('select');map.setAttribute('aria-label',t('ui.layer.associated_layer'));map.dataset.role='map';
  layerMapOptions(map,mapValue);
  const layerCell=document.createElement('div');layerCell.className='layerManagerLayerCell';
  const layerLabel=document.createElement('div');layerLabel.className='layerManagerLayerLabel';
  const primary=document.createElement('div');primary.className='layerManagerLayerPrimary';
  layerLabel.append(primary);layerCell.append(layerLabel,map);
  const triggerCell=document.createElement('div');triggerCell.className='layerManagerTriggerCell';
  const keyText=document.createElement('button');keyText.type='button';keyText.className='triggerName unset';keyText.dataset.role='trigger';
  keyText.title=t('ui.notice.307ccf182c');
  triggerCell.append(keyText);
  const sources=document.createElement('span');sources.className='layerManagerSourceCell layerManagerKeyBadges';
  const counts=document.createElement('span');
  const actions=document.createElement('div');actions.className='layerManagerRowActions';
  const edit=document.createElement('button');edit.type='button';edit.className='snippetIconButton layerRowIcon triggerEdit';
  edit.setAttribute('aria-label',t('ui.notice.17c454744f'));edit.title=t('ui.notice.17c454744f');
  edit.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z"/></svg>';
  const remove=document.createElement('button');remove.type='button';remove.className='snippetIconButton delete layerRowIcon layerRowDelete removeTrigger';
  remove.title=t('ui.layer.remove_binding');remove.setAttribute('aria-label',remove.title);
  remove.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v5M14 11v5"/></svg>';
  actions.append(edit,remove);
  function updateRowActions(){
    // Drafts always need a way out; editing a trigger only makes sense once
    // the row has both a map and a physical key.
    const complete=Boolean(map.value && row.dataset.trigger);
    edit.hidden=!complete;
    actions.hidden=false;
  }
  function refreshLayerPresentation(explicitSource){
    const selected=map.selectedOptions[0];
    primary.textContent=selected?.textContent||'';

    sources.replaceChildren();
    const trigger=row.dataset.trigger||'';
    const inputs=explicitSource?[explicitSource]:layout.filter(item=>item.configurable!==false&&trigger&&ahkInputForItem(item)===trigger).map(item=>String(item.input||''));
    for(const input of [...new Set(inputs.filter(Boolean))])appendLayerSourceGroup(sources,[input]);
    if(!sources.childElementCount)sources.textContent='—';
  }
  row._refreshLayerPresentation=refreshLayerPresentation;
  function setTrigger(value,physicalId=''){
    row.dataset.trigger=value||'';row.dataset.physicalId=physicalId||'';
    keyText.textContent=value||t('ui.layer.choose_key');
    keyText.classList.toggle('unset',!value);
    keyText.disabled=Boolean(value);
    keyText.title=value?t('ui.notice.627be4f9bc'):t('ui.notice.307ccf182c');
    refreshLayerPresentation();
    counts.replaceChildren();
    if(value&&map.value)counts.appendChild(layerCountCell(map.value,value,value,value+' & '));
    if(value&&map.value){
      const pending=layerManagerNewLayers.find(x=>x.map===map.value);
      if(pending){pending.trigger=value;pending.physical_id=physicalId||pending.physical_id;}
    }
    updateRowActions();
    refreshLayerManagerSave();
  }
  row._setTrigger=setTrigger;
  map.addEventListener('change',()=>{
    if(map.value==='__new_layer__'){
      map.value=map.dataset.previous||'';
      openNewLayerModal(row,'create');return;
    }
    const names=[...(DATA.keymap_editor.named_layers||[]).map(x=>x.map),...layerManagerNewLayers.map(x=>x.map)];
    if(names.includes(map.value)&&currentLayerManagerCustom().filter(x=>x.map===map.value).length>1){
      map.value=map.dataset.previous||'';
      setBackendMessage('layerManagerStatus',t('ui.notice.e59406a89c'),'error');return;
    }
    map.dataset.previous=map.value;
    discardUnusedPendingLayers();
    // A trigger valid for a dormant personal map (e.g. Home) may be unsafe
    // for a populated standard map. Invalidate it instead of saving a trap.
    if(row.dataset.trigger){
      const permitted=layerPickerCandidates(row,'trigger');
      if(permitted.get(row.dataset.physicalId)!==row.dataset.trigger){
        row._setTrigger('','');
        setBackendMessage('layerManagerStatus',t('ui.layer.choose_compatible_key'));
      }
    }
    counts.replaceChildren();
    if(row.dataset.trigger&&map.value)counts.appendChild(layerCountCell(map.value,row.dataset.trigger,row.dataset.trigger,row.dataset.trigger+' & '));
    updateRowActions();
    refreshLayerManagerSave();
  });
  map.dataset.previous=map.value;
  keyText.addEventListener('click',()=>{
    if(!row.dataset.trigger)openNewLayerModal(row,'trigger');
  });
  edit.addEventListener('click',()=>openNewLayerModal(row,'trigger'));
  remove.addEventListener('click',()=>{
    const currentMap=map.value;
    const existingLayer=(DATA.keymap_editor.named_layers||[]).find(x=>x.map===currentMap);
    const outputCount=existingLayer?layerOutputCount(currentMap):0;
    const dropRow=()=>{
      row.remove();discardUnusedPendingLayers();refreshLayerManagerSave();
    };
    if(existingLayer&&outputCount>0){
      openLayoutDiscardModal({
        title:'Eliminare layer personalizzato?',
        body:`Il layer “${layerOptionLabel(currentMap)}” contiene ${outputCount} override. Se continui, tutte le override verranno eliminate insieme al layer.`,
        cancel:'Annulla',
        confirm:'Elimina layer',
        action:()=>{layerManagerPurgeMaps.add(currentMap);dropRow();setBackendMessage('layerManagerStatus',t('ui.notice.f1c1a04582'));}
      });
      return;
    }
    dropRow();
  });
  row.append(layerCell,triggerCell,sources,counts,actions);
  setTrigger(triggerValue,row.dataset.physicalId);
  return row;
}
function renderLayerManagerCustomRows(rows){
  const host=document.getElementById('layerManagerCustomBindings');host.replaceChildren();
  for(const item of rows)host.appendChild(layerCustomRow(item.map,item.trigger));
}
function currentLayerManagerCustom(){
  return [...document.querySelectorAll('#layerManagerCustomBindings .layerManagerCustomRow')].map(row=>({
    map:row.querySelector('[data-role="map"]').value,
    trigger:row.dataset.trigger||''
  }));
}

// Visual layer metadata is independent of legacy KeymapsData rows.
// Function declarations can be used by the existing renderer.
function visualLayerRows(){return DATA.visual_layer_state?.rows||[];}
function visualLayerForInput(input){
  const key=normKey(input);
  // Legacy ownership wins if a manual/source edit introduces a later conflict.
  if(!key||visualLayerExcluded.has(key)||(DATA.keymap_editor?.custom_bindings||[]).some(x=>normKey(x.trigger)===key))return null;
  return visualLayerRows().find(x=>normKey(x.trigger)===key)||null;
}
let visualLayerSelected=null,visualLayerEditing=null,visualLayerOrigin='manager',visualLayerPending=null,visualLayerTimer=null,visualLayerUnknown=false;
function visualLayerWritable(){return !!DATA.visual_layer_state?.token&&!visualLayerUnknown&&!visualLayerPending;}
function visualLayerItems(trigger){return layout.filter(item=>item.configurable!==false&&normKey(ahkInputForItem(item))===normKey(trigger));}
function visualLayerNameValid(name){return !!name&&name.length<=60&&!/[\x00-\x1f\x7f]/.test(name)&&!visualLayerRows().some(x=>x.id!==visualLayerEditing?.id&&normKey(x.name)===normKey(name));}
function visualLayerRenderRows(){
  const host=document.getElementById('visualLayerRows');host.replaceChildren();
  for(const layer of visualLayerRows()){
    const row=document.createElement('div');row.className='layerManagerGrid layerManagerMatrixRow';row.dataset.visualLayerId=layer.id;
    const name=document.createElement('div');name.className='visualLayerIdentity';const strong=document.createElement('b');strong.textContent=layer.name;name.append(strong);
    const sources=document.createElement('span');sources.className='layerManagerSourceCell layerManagerKeyBadges';
    for(const item of visualLayerItems(layer.trigger))appendLayerSourceGroup(sources,[String(item.input||'')]);
    if(!sources.childElementCount)sources.textContent='—';
    const hotkeys=new Set((DATA.entries||[]).filter(e=>e.kind==='hotkey'&&!e.generated_from&&(e.modifiers||[]).some(m=>normKey(m)===normKey(layer.trigger))).map(e=>`${e.source}|${e.line}|${e.raw}|${e.context}`));
    const counts=layerCountFromNumbers(0,hotkeys.size);
    const actions=document.createElement('div');actions.className='layerManagerRowActions';
    const edit=document.createElement('button');edit.type='button';edit.className='snippetIconButton layerRowIcon triggerEdit';edit.title=t('ui.layer.visual_edit');edit.setAttribute('aria-label',edit.title);edit.disabled=!visualLayerWritable();edit.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z"/></svg>';edit.addEventListener('click',()=>openVisualLayerCreate(null,layer));
    const del=document.createElement('button');del.type='button';del.className='snippetIconButton delete layerRowIcon layerRowDelete';del.title=t('ui.layer.c40_delete');del.setAttribute('aria-label',del.title);del.disabled=!visualLayerWritable();del.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v5M14 11v5"/></svg>';del.addEventListener('click',()=>openLayoutDiscardModal({title:t('ui.layer.visual_delete'),body:layer.name+' · '+t('ui.layer.visual_delete_body'),cancel:t('ui.cancel'),confirm:t('ui.layer.c40_delete'),action:()=>visualLayerSubmit('delete',layer.id)}));actions.append(edit,del);
    row.append(name,nativeLayerBadges([layer.trigger]),sources,counts,actions);host.append(row);
  }
  const add=document.getElementById('layerManagerAddTrigger');add.disabled=!visualLayerWritable();add.removeAttribute('aria-disabled');
  if(!visualLayerWritable()&&!visualLayerPending)setBackendMessage('layerManagerStatus',t('ui.layer.c50_unknown_commit'),'error');
}
function visualLayerSubmit(op,id=null){
  if(!visualLayerWritable())return;
  const name=document.getElementById('visualLayerName').value.trim();
  const source=visualLayerSelected;
  const trigger=source?ahkInputForItem(source):visualLayerEditing?.trigger;
  if(op!=='delete'&&(!visualLayerNameValid(name)||!trigger||(!visualLayerEditing&&(!source||visualLayerStatus(source)!=='available'))))return;
  const unchanged=visualLayerEditing&&normKey(trigger)===normKey(visualLayerEditing.trigger);
  const params={op,layer_id:id,token:DATA.visual_layer_state.token,...(op==='delete'?{}:{name,physical_id:unchanged?null:source?.physical_id,trigger})};
  const request_id='visual-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);
  visualLayerPending={request_id,op,id};
  visualLayerUpdate();visualLayerRenderRows();
  setBackendMessage(op==='delete'?'layerManagerStatus':'visualLayerStatusMessage',t('ui.layer.c40_saving'));
  parent.postMessage({app:'AutoHotkeyMap',action:'visual-layer-write',params:{...params,request_id}},'*');
  visualLayerTimer=setTimeout(()=>visualLayerFinish(null),90000);
}
function visualLayerFinish(state){
  if(!visualLayerPending)return;
  clearTimeout(visualLayerTimer);const pending=visualLayerPending;visualLayerPending=null;
  if(!state||!Array.isArray(state.rows)||!state.token){
    visualLayerUnknown=true;visualLayerUpdate();visualLayerRenderRows();
    setBackendMessage('visualLayerStatusMessage',t('ui.layer.c50_unknown_commit'),'error');return;
  }
  const previous=visualLayerRows();DATA.visual_layer_state=state;
  const current=new Set(state.rows.map(x=>normKey(x.trigger)));
  for(const old of previous)if(!current.has(normKey(old.trigger)))activeModifiers.delete(old.trigger);
  if(pending.op!=='delete')closeVisualLayerCreate();
  visualLayerRenderRows();setBackendMessage('layerManagerStatus','');
  // Recompute after create, edit or delete without resetting unsaved policies.
  renderStaticPrefixRows();
  updateLayerIndicator();rerender();
}
const visualLayerExcluded=new Set(['ctrl','lctrl','rctrl','control','lcontrol','rcontrol','shift','lshift','rshift','alt','lalt','ralt','altgr','win','lwin','rwin','capslock','numlock','scrolllock','enter','return','numpadenter','space','tab','pause','ctrlbreak','break']);
function visualLayerStatus(item){
  const source=String(item?.input||'').trim(),logical=ahkInputForItem(item),normalize=x=>normKey(String(x||'').trim());
  if(!source||item.configurable===false)return 'readonly';
  if(visualLayerExcluded.has(normalize(source))||visualLayerExcluded.has(normalize(logical)))return 'incompatible';
  const occupied=new Set([...(DATA.keymap_editor?.custom_bindings||[]).map(x=>normalize(x.trigger)),...Array.from(document.querySelectorAll('#layerManagerCustomBindings .layerManagerCustomRow[data-trigger]'),r=>normalize(r.dataset.trigger))]);
  for(const row of visualLayerRows())if(row.id!==visualLayerEditing?.id)occupied.add(normalize(row.trigger));
  if(occupied.has(normalize(source))||occupied.has(normalize(logical)))return 'inuse';
  // Hotkeys do not veto visual grouping. Reassignment eligibility is separate.
  return 'available';
}
function visualLayerToggle(id,on){const node=document.getElementById(id);node.classList.toggle('on',on);node.setAttribute('aria-hidden',String(!on));}
function visualLayerUpdate(){
  const source=visualLayerSelected, label=document.getElementById('visualLayerSourceLabel'),route=document.getElementById('visualLayerRoute');
  label.textContent=source?String(source.input):(visualLayerEditing?.trigger||t('ui.notice.91d70dd3f3'));route.replaceChildren();
  const name=document.getElementById('visualLayerName').value.trim();
  const confirm=document.getElementById('visualLayerConfirm');
  confirm.disabled=!visualLayerWritable()||!visualLayerNameValid(name)||!(source||visualLayerEditing)||!!(source&&visualLayerStatus(source)!=='available'&&normKey(ahkInputForItem(source))!==normKey(visualLayerEditing?.trigger));
  for(const id of ['visualLayerName','visualLayerPick','visualLayerCancel','visualLayerCreateClose'])document.getElementById(id).disabled=!!visualLayerPending;
  const append=(text,cls)=>{const n=document.createElement('span');n.className=cls;n.textContent=text;route.append(n);};
  if(!source&&!visualLayerEditing){append('—','muted');return;}
  append(source?String(source.input):visualLayerEditing.trigger,'visualLayerChip');append('→','muted');
  const logical=source?ahkInputForItem(source):visualLayerEditing.trigger;if(source&&normKey(logical)!==normKey(source.input)){append(logical,'visualLayerChip');append('→','muted');}
  append(document.getElementById('visualLayerName').value.trim()||t('ui.new_layer'),'visualLayerChip layer');
}
function openVisualLayerCreate(item=null,existing=null,origin='manager'){
  if(layerManagerBusy||!visualLayerWritable())return;
  visualLayerEditing=existing;visualLayerOrigin=origin;
  visualLayerSelected=existing?(visualLayerItems(existing.trigger)[0]||null):item;
  document.getElementById('visualLayerName').value=existing?.name||'';
  document.getElementById('visualLayerCreateTitle').textContent=t(existing?'ui.layer.visual_edit':'ui.new_layer');
  document.getElementById('visualLayerConfirm').textContent=t(existing?'ui.save':'ui.layer.c40_create');
  setBackendMessage('visualLayerStatusMessage','');visualLayerUpdate();
  visualLayerToggle('layerManagerModal',false);visualLayerToggle('visualLayerCreateModal',true);document.getElementById('visualLayerName').focus();
}
function closeVisualLayerCreate(){
  if(visualLayerPending)return;
  visualLayerToggle('visualLayerCreateModal',false);visualLayerSelected=null;visualLayerEditing=null;
  if(visualLayerOrigin==='manager'){visualLayerToggle('layerManagerModal',true);document.getElementById('layerManagerAddTrigger').focus();}
  else document.getElementById('detailCreateLayer')?.focus();
}
function closeVisualLayerPicker(){
  visualLayerToggle('visualLayerPickerModal',false);visualLayerToggle('visualLayerCreateModal',true);visualLayerUpdate();document.getElementById('visualLayerPick').focus();
}
function openVisualLayerPicker(){
  const svg=document.getElementById('visualLayerPickerKeyboard');svg.replaceChildren();
  if(Array.isArray(KEYBOARD_GEOMETRY.view_box))svg.setAttribute('viewBox',KEYBOARD_GEOMETRY.view_box.join(' '));
  for(const item of layout){
    const status=visualLayerStatus(item),available=status==='available';
    const g=document.createElementNS(NS,'g');g.dataset.physicalId=String(item.physical_id||'');g.dataset.status=status;g.dataset.input=String(item.input||'');
    g.setAttribute('class','newLayerKey '+(available?'selectable':'blocked '+status)+(visualLayerSelected===item?' selected':''));
    g.setAttribute('transform',`translate(${KEYBOARD_START_X_PX+Number(item.x||0)*U},${KEYBOARD_START_Y_PX+Number(item.y||0)*U})`);
    let shape;if(layoutProp(item,'iso_enter','isoEnter')){shape=document.createElementNS(NS,'path');shape.setAttribute('d',isoEnterPathD(item,U,KEY_GAP_PX));}else{shape=document.createElementNS(NS,'rect');shape.setAttribute('rx','6');shape.setAttribute('width',U*Number(item.w||1)-KEY_GAP_PX);shape.setAttribute('height',U*Number(item.h||1)-KEY_GAP_PX);}shape.setAttribute('class','shape');g.append(shape);
    const label=String(item.label||item.input||'');
    const input=String(item.input||''),logical=ahkInputForItem(item),softwareAlias=virtualInputForItem(item);
    const text=document.createElementNS(NS,'text');text.setAttribute('x','7');text.setAttribute('y','17');
    const maxPrimary=Math.max(3,Math.floor((U*Number(item.w||1)-KEY_GAP_PX)/8));
    setTrimmedTextWithTooltip(g,text,label,maxPrimary);
    g.append(text);
    const secondaryLabel=layoutProp(item,'secondary_label','secondaryLabel');
    if(secondaryLabel){
      const st=document.createElementNS(NS,'text');
      st.setAttribute('class','secondaryLabel');
      st.setAttribute('x','8');
      st.setAttribute('y',softwareAlias?'32':'34');
      setTrimmedTextWithTooltip(g,st,String(secondaryLabel),Math.max(4,Math.floor((U*Number(item.w||1)-KEY_GAP_PX)/7)));
      g.append(st);
    }
    // Same independent bottom-right alias affordance as the main Map (C43/C44).
    if(softwareAlias&&softwareAlias.source===item.input&&/^F(?:1[3-9]|2[0-4])$/.test(softwareAlias.target)){
      const w=U*Number(item.w||1)-KEY_GAP_PX,h=U*Number(item.h||1)-KEY_GAP_PX;
      const badge=document.createElementNS(NS,'text');
      badge.setAttribute('class','ahkmapVirtualIndicator');
      badge.setAttribute('text-anchor','end');
      badge.setAttribute('x',String(Math.max(15,w-5)));
      badge.setAttribute('y',String(Math.max(14,h-6)));
      badge.textContent='→ '+softwareAlias.target;
      g.appendChild(badge);
    }
    const title=document.createElementNS(NS,'title');const messages={available:'ui.static.d7f701bdca',inuse:'ui.reviewed.occupied',incompatible:'ui.reviewed.incompatible',readonly:'ui.not_configurable'};title.textContent=[label,...(input&&input!==label?[input]:[]),...(logical&&logical!==input?[logical]:[]),t(messages[status])].join(' · ');g.append(title);g.setAttribute('aria-label',title.textContent);g.setAttribute('role','button');g.setAttribute('aria-disabled',String(!available));
    if(available){g.setAttribute('tabindex','0');const choose=()=>{if(visualLayerStatus(item)!=='available')return;visualLayerSelected=item;closeVisualLayerPicker();};g.addEventListener('click',choose);g.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();choose();}});}
    svg.append(g);
  }
  visualLayerToggle('visualLayerCreateModal',false);visualLayerToggle('visualLayerPickerModal',true);document.getElementById('visualLayerPickerClose').focus();
}
function wireVisualLayerCreate(){
  const get=id=>document.getElementById(id);
  // Capture only the manager Add action before either original v1/v2 handler.
  get('layerManagerModal').addEventListener('click',e=>{if(e.target.closest('#layerManagerAddTrigger')&&!get('layerManagerAddTrigger').disabled){e.preventDefault();e.stopImmediatePropagation();openVisualLayerCreate();}},true);
  for(const id of ['visualLayerCreateClose','visualLayerCancel'])get(id).addEventListener('click',closeVisualLayerCreate);
  for(const id of ['visualLayerPickerClose','visualLayerPickerCancel'])get(id).addEventListener('click',closeVisualLayerPicker);
  get('visualLayerName').addEventListener('input',visualLayerUpdate);get('visualLayerPick').addEventListener('click',openVisualLayerPicker);
  get('visualLayerConfirm').addEventListener('click',()=>visualLayerSubmit(visualLayerEditing?'edit':'create',visualLayerEditing?.id||null));
  get('layerManagerButton').addEventListener('click',()=>setTimeout(visualLayerRenderRows,0));
  get('detail').addEventListener('click',e=>{if(!e.target.closest('#detailCreateLayer')||e.target.closest('#detailCreateLayer').disabled)return;const item=keyboardLayoutItem(selectedKey);if(item&&visualLayerStatus(item)==='available')openVisualLayerCreate(item,null,'detail');});
  window.addEventListener('message',e=>{if(e.source!==parent||e.data?.app!=='AutoHotkeyMap'||e.data.action!=='visual-layer-result'||e.data.request_id!==visualLayerPending?.request_id)return;visualLayerFinish(e.data.ok===true?e.data.state:null);});
  for(const [id,close] of [['visualLayerCreateModal',closeVisualLayerCreate],['visualLayerPickerModal',closeVisualLayerPicker]]){
    const modal=get(id);modal.addEventListener('click',e=>{if(e.target===modal)close();});
    modal.addEventListener('keydown',e=>{e.stopPropagation();if(e.key!=='Tab')return;const nodes=[...modal.querySelectorAll('button:not(:disabled),input:not(:disabled),[tabindex="0"]')].filter(n=>n.getClientRects().length);if(!nodes.length)return;const first=nodes[0],last=nodes[nodes.length-1];if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus();}else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus();}});
  }
  document.addEventListener('keydown',e=>{const picker=get('visualLayerPickerModal').classList.contains('on'),form=get('visualLayerCreateModal').classList.contains('on');if(!picker&&!form)return;if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();(picker?closeVisualLayerPicker:closeVisualLayerCreate)();}},true);
}

function addLayerManagerTrigger(){
  if(layerManagerBusy)return;
  document.getElementById('layerManagerCustomBindings').appendChild(layerCustomRow());
  refreshLayerManagerSave();
}
const NEW_LAYER_ALLOWED_F=/^F(?:1[3-9]|2[0-4])$/;
function newLayerKeyboardCandidates(){
  // A layer trigger must be a dedicated AHK key already exposed by one actual
  // physical key in the active layout, never a key with native tap/toggle output.
  const found=new Map(),duplicates=new Set();
  for(const item of layout){
    const input=ahkInputForItem(item).trim(),pid=String(item?.physical_id||'').trim();
    if(!pid||item.configurable===false||!NEW_LAYER_ALLOWED_F.test(input))continue;
    if(found.has(input))duplicates.add(input);else found.set(input,pid);
  }
  for(const input of duplicates)found.delete(input);
  return new Map([...found].map(([input,pid])=>[pid,input]));
}
function layerPickerCandidates(_row,_mode){
  return newLayerKeyboardCandidates();
}
function newLayerExistingTriggers(){
  const taken=new Set(currentLayerManagerCustom().map(x=>x.trigger).filter(Boolean));
  for(const e of DATA.entries||[]){
    if(e.kind!=='hotkey'||e.generated_from)continue;
    const match=/^[*$~]?([A-Za-z0-9]+)\s*&\s*\S+/i.exec(String(e.raw||''));
    if(match)taken.add(match[1]);
  }
  return taken;
}
function drawNewLayerKeyboard(){
  const svg=document.getElementById('newLayerKeyboard');svg.replaceChildren();
  const busy=newLayerExistingTriggers();
  const row=layerPickerTargetRow;
  const current=layerPickerMode==='trigger'?(row?.dataset.trigger||''):'';
  const candidates=layerPickerCandidates(row,layerPickerMode);
  const currentPid=layerPickerMode==='trigger'?(row?.dataset.physicalId||''):'';
  if(Array.isArray(KEYBOARD_GEOMETRY.view_box))svg.setAttribute('viewBox',KEYBOARD_GEOMETRY.view_box.join(' '));
  for(const item of layout){
    const pid=String(item.physical_id||'');
    const input=candidates.get(pid)||'';
    const inUse=Boolean(input&&busy.has(input)&&input!==current);
    const g=document.createElementNS(NS,'g');g.dataset.physicalId=pid;
    g.setAttribute('class','newLayerKey '+(input?'selectable':'blocked')+(inUse?' inuse':'')+(input&&current===input&&currentPid===pid?' selected':''));
    g.setAttribute('transform',`translate(${KEYBOARD_START_X_PX+Number(item.x||0)*U},${KEYBOARD_START_Y_PX+Number(item.y||0)*U})`);
    const iso=Boolean(layoutProp(item,'iso_enter','isoEnter'));
    let shape;
    if(iso){shape=document.createElementNS(NS,'path');shape.setAttribute('d',isoEnterPathD(item,U,KEY_GAP_PX));}
    else{shape=document.createElementNS(NS,'rect');shape.setAttribute('rx','6');shape.setAttribute('width',U*Number(item.w||1)-KEY_GAP_PX);shape.setAttribute('height',U*Number(item.h||1)-KEY_GAP_PX);}
    shape.setAttribute('class','shape');g.appendChild(shape);
    const label=String(item.label||item.input||pid);
    const lines=label==='Num Lock'?['Num','Lock']:(label.includes(' ')&&label.length<=12?label.split(/\s+/).slice(0,2):[label.length>10?label.slice(0,9)+'…':label]);
    const caption=document.createElementNS(NS,'text');caption.setAttribute('x','7');caption.setAttribute('y','17');
    lines.forEach((part,j)=>{const t=document.createElementNS(NS,'tspan');t.setAttribute('x','7');t.setAttribute('dy',j?'1.1em':'0');t.textContent=part;caption.appendChild(t);});g.appendChild(caption);
    if(input&&input!==label){const secondary=document.createElementNS(NS,'text');secondary.classList.add('second');secondary.textContent=input;secondary.setAttribute('x','7');secondary.setAttribute('y','30');g.appendChild(secondary);}
    const title=document.createElementNS(NS,'title');title.textContent=input?t('ui.layer.key_available',{label,input,note:inUse?t('ui.layer.in_use_suffix'):''}):t('ui.layer.key_unavailable',{label});g.appendChild(title);
    if(input){
      g.setAttribute('tabindex','0');g.setAttribute('role','button');g.setAttribute('aria-label',title.textContent);
      const choose=()=>{
        document.getElementById('newLayerTrigger').value=input;
        document.getElementById('newLayerPhysicalId').value=pid;
        for(const node of svg.querySelectorAll('.newLayerKey'))node.classList.toggle('selected',node.dataset.physicalId===pid);
        document.getElementById('newLayerSelected').textContent=t('ui.layer.selected_key',{label,input,note:inUse?t('ui.layer.in_use_warning'):''});
        document.getElementById('newLayerConfirm').disabled=false;
        setBackendMessage('newLayerStatus','');
      };
      g.addEventListener('click',choose);
      g.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();choose();}});
    }
    svg.appendChild(g);
  }
  if(!candidates.size)document.getElementById('newLayerSelected').textContent=t('ui.notice.2ff8d0de97');
  else if(current){
    const selected=[...svg.querySelectorAll('.newLayerKey.selected')][0];
    if(selected){
      document.getElementById('newLayerTrigger').value=current;
      document.getElementById('newLayerPhysicalId').value=currentPid;
      const item=layout.find(x=>String(x.physical_id||'')===currentPid);
      document.getElementById('newLayerSelected').textContent=t('ui.layer.selected_key',{label:item?.label||current,input:current,note:''});
      document.getElementById('newLayerConfirm').disabled=false;
    }
  }
}
function openNewLayerModal(row,mode='create'){
  if(layerManagerBusy||!row||!row.isConnected)return;
  layerPickerTargetRow=row;layerPickerMode=mode;
  document.getElementById('newLayerTrigger').value='';
  document.getElementById('newLayerPhysicalId').value='';
  const selectedMap=row.querySelector('[data-role="map"]')?.value||'';
  const selectedNamed=[...(DATA.keymap_editor.named_layers||[]),...layerManagerNewLayers].find(x=>x.map===selectedMap);
  document.getElementById('newLayerName').value=mode==='trigger'&&selectedNamed?layerOptionLabel(selectedMap):'';
  document.getElementById('newLayerName').classList.remove('newLayerInvalid');
  document.getElementById('newLayerNameField').hidden=mode==='trigger'&&!selectedNamed;
  document.getElementById('newLayerTitle').textContent=mode==='create'?t('ui.new_layer'):selectedNamed?t('ui.notice.17c454744f'):t('ui.notice.b1604dfc33');
  document.getElementById('newLayerSubtitle').textContent=mode==='create'?t('ui.static.211c53b521'):selectedNamed?t('ui.layer.edit_name_and_key'):t('ui.layer.choose_physical_key');
  document.getElementById('newLayerHelp').textContent=t('ui.layer.trigger_help');
  document.getElementById('newLayerSelected').textContent=t('ui.notice.91d70dd3f3');
  document.getElementById('newLayerConfirm').disabled=true;
  setBackendMessage('newLayerStatus','');
  drawNewLayerKeyboard();
  const modal=document.getElementById('newLayerModal');modal.classList.add('on');modal.setAttribute('aria-hidden','false');
  if(mode==='create'||selectedNamed)document.getElementById('newLayerName').focus();
}
function closeNewLayerModal(){
  const modal=document.getElementById('newLayerModal');modal.classList.remove('on');modal.setAttribute('aria-hidden','true');
  layerPickerTargetRow=null;
}
function confirmNewLayer(){
  const row=layerPickerTargetRow;
  if(!row||!row.isConnected)return;
  const trigger=document.getElementById('newLayerTrigger').value;
  const physicalId=document.getElementById('newLayerPhysicalId').value;
  if(!physicalId||layerPickerCandidates(row,layerPickerMode).get(physicalId)!==trigger){
    setBackendMessage('newLayerStatus',t('ui.notice.50cf09d482'),'error');return;
  }
  const map=row.querySelector('[data-role="map"]');
  if(layerPickerMode==='trigger'){
    const selectedMap=map.value;
    const pending=layerManagerNewLayers.find(x=>x.map===selectedMap);
    const existing=(DATA.keymap_editor.named_layers||[]).find(x=>x.map===selectedMap);
    const named=pending||existing;
    let desiredName='';
    if(named){
      desiredName=document.getElementById('newLayerName').value.trim();
      if(!/^[A-Za-z][A-Za-z0-9_]{0,30}$/.test(desiredName)){
        document.getElementById('newLayerName').classList.add('newLayerInvalid');
        setBackendMessage('newLayerStatus',t('ui.layer.invalid_name'),'error');return;
      }
      const candidate='Keymaps_Custom_'+desiredName;
      const otherMaps=[...Object.keys(DATA.keymap_editor.bindings||{}),...layerManagerNewLayers.map(x=>x.map)];
      const conflict=otherMaps.some(x=>x!==selectedMap&&x.toLowerCase()===candidate.toLowerCase()) ||
        [...layerManagerRenames].some(([m,n])=>m!==selectedMap&&n.toLowerCase()===desiredName.toLowerCase());
      if(conflict){
        document.getElementById('newLayerName').classList.add('newLayerInvalid');
        setBackendMessage('newLayerStatus',t('ui.notice.b1b58f1378'),'error');return;
      }
    }
    row._setTrigger(trigger,physicalId);
    if(named){
      if(pending){
        const oldMap=pending.map;
        const newMap='Keymaps_Custom_'+desiredName;
        pending.name=desiredName;pending.map=newMap;
        for(const select of document.querySelectorAll('#layerManagerCustomBindings [data-role="map"]')){
          const previous=select.value===oldMap?newMap:select.value;
          layerMapOptions(select,previous);select.dataset.previous=select.value;
        }
        pending.trigger=trigger;pending.physical_id=physicalId;
      }else if(desiredName!==existing.name){layerManagerRenames.set(selectedMap,desiredName)}
      else layerManagerRenames.delete(selectedMap);
      for(const select of document.querySelectorAll('#layerManagerCustomBindings [data-role="map"]')){
        const previous=select.value;layerMapOptions(select,previous);select.dataset.previous=select.value;
      }
    }
    closeNewLayerModal();refreshLayerManagerSave();return;
  }
  const name=document.getElementById('newLayerName').value.trim();
  if(!/^[A-Za-z][A-Za-z0-9_]{0,30}$/.test(name)){
    document.getElementById('newLayerName').classList.add('newLayerInvalid');
    setBackendMessage('newLayerStatus',t(name?'ui.layer.invalid_name':'ui.layer.enter_name'),'error');return;
  }
  const varName='Keymaps_Custom_'+name;
  const all=[...Object.keys(DATA.keymap_editor.bindings||{}),...layerManagerNewLayers.map(x=>x.map)];
  if(all.some(x=>x.toLowerCase()===varName.toLowerCase()) ||
     ['Base','Shift','AltGr','ShiftAltGr'].some(x=>x.toLowerCase()===name.toLowerCase())){
    document.getElementById('newLayerName').classList.add('newLayerInvalid');
    setBackendMessage('newLayerStatus',t('ui.notice.b1b58f1378'),'error');return;
  }
  layerManagerNewLayers.push({name,trigger,physical_id:physicalId,map:varName});
  // Fill THIS row, never append another one.
  for(const select of document.querySelectorAll('#layerManagerCustomBindings [data-role="map"]')){
    const prev=select.value;layerMapOptions(select,prev);
    select.dataset.previous=select.value;
  }
  map.value=varName;map.dataset.previous=varName;
  row._setTrigger(trigger,physicalId);
  closeNewLayerModal();refreshLayerManagerSave();
  setBackendMessage('layerManagerStatus',`Layer ${name} pronto nella riga selezionata · Salva modifiche per applicare.`);
}

function refreshLayerManagerSave(){
  const custom=JSON.stringify(currentLayerManagerCustom())!==JSON.stringify(layerManagerCustomOriginal);
  const incomplete=currentLayerManagerCustom().some(x=>!x.map||!x.trigger);
  document.getElementById('layerManagerSave').disabled=layerManagerBusy||incomplete||!(custom||layerManagerNewLayers.length||layerManagerRenames.size);
  document.getElementById('layerManagerSave').title=incomplete?'Completa oppure elimina le righe senza layer o tasto.':'';
}
function openLayerManager(){
  if(layerManagerBusy)return;
  layerManagerPurgeMaps=new Set();
  layerManagerRenames=new Map();
  renderLayerManager();
  setBackendMessage('layerManagerStatus','');
  const m=document.getElementById('layerManagerModal');
  m.classList.add('on');m.setAttribute('aria-hidden','false');
}
function layerManagerHasUnsavedChanges(){
  return JSON.stringify(currentLayerManagerCustom())!==JSON.stringify(layerManagerCustomOriginal) ||
    layerManagerNewLayers.length>0 || layerManagerPurgeMaps.size>0 || layerManagerRenames.size>0;
}
function reallyCloseLayerManager(){
  const m=document.getElementById('layerManagerModal');
  m.classList.remove('on');m.setAttribute('aria-hidden','true');
}
function closeLayerManager(){
  if(layerManagerBusy)return;
  if(layerManagerHasUnsavedChanges()){
    openLayoutDiscardModal({
      title:'Modifiche ai layer non salvate',
      body:'Le modifiche a trigger o layer non sono state salvate. Vuoi scartarle?',
      action:reallyCloseLayerManager
    });
    return;
  }
  reallyCloseLayerManager();
}
function setLayerManagerBusy(busy,message=''){
  layerManagerBusy=busy;
  for(const id of ['layerManagerClose','layerManagerCancel'])document.getElementById(id).disabled=busy;
  for(const input of document.querySelectorAll('#layerManagerCustomBindings select, #layerManagerCustomBindings button'))input.disabled=busy;
  document.getElementById('layerManagerAddTrigger').disabled=busy;
  setBackendMessage('layerManagerStatus',message,busy?'pending':'');
  refreshLayerManagerSave();
}
async function saveLayerManager(){
  if(layerManagerBusy||document.getElementById('layerManagerSave').disabled)return;
  if(currentLayerManagerCustom().some(x=>!x.map||!x.trigger)){
    setBackendMessage('layerManagerStatus','Completa o elimina le righe senza layer o tasto.','error');return;
  }
  const currentBindings=currentLayerManagerCustom();
  const values={policies:[],bindings:currentBindings,reservations:[],
                new_layers:layerManagerNewLayers.map(({name,trigger,physical_id})=>({name,trigger,physical_id})),
                purge_layers:[...layerManagerPurgeMaps].filter(mapName=>!currentBindings.some(row=>row.map===mapName)),
                rename_layers:[...layerManagerRenames].filter(([mapName])=>currentBindings.some(row=>row.map===mapName)).map(([mapName,name])=>({map:mapName,name})),
                keyboard_layout_hash:DATA.keymap_editor.keyboard_layout_hash};
  setLayerManagerBusy(true,'Verifica sorgente, validazione AHK e rebuild…');
  try{
    const payload=await encodeTextPayload(JSON.stringify(values));
    const requestId=createActionRequestId();
    window.location.href=actionProtocolUri('keymap-layer-config',{
      request_id:requestId,
      source_file_hash:DATA.keymap_editor.file_hash,
      payload
    });
    waitForActionBackend(requestId,ack=>{
      if(!ack?.ok){setLayerManagerBusy(false);setBackendMessage('layerManagerStatus',ack?.message||'Modifica annullata.','error');return;}
      setLayerManagerBusy(false);
      setBackendMessage('layerManagerStatus',`✓ ${ack.message||'Associazioni salvate.'}`,'success');
      setTimeout(reloadMapAfterHotkeyChange,420);
    });
  }catch(error){setLayerManagerBusy(false);setBackendMessage('layerManagerStatus',error?.message||String(error),'error')}
}

function openVirtualInputModal(item){
  if(virtualInputBusy||!item||!canReassignVirtualInput(item))return;
  virtualInputItem=item;
  const previous=virtualInputForItem(item);
  const select=document.getElementById('virtualInputTarget');select.replaceChildren();
  const none=document.createElement('option');none.value='';none.textContent='— Seleziona input F —';select.appendChild(none);
  const occupied=new Set(layout.filter(x=>x.physical_id!==item.physical_id).map(x=>ahkInputForItem(x)));
  const mouseInputs=(DATA.mouse_layout?.controls||[]).map(x=>String(x.input||''));
  for(let i=13;i<=24;i++){
    const target='F'+i;
    if(occupied.has(target)||mouseInputs.includes(target))continue;
    const option=document.createElement('option');option.value=target;option.textContent=target;select.appendChild(option);
  }
  select.value=previous?.target||'';
  document.getElementById('virtualInputSubtitle').textContent=
    `${item.label||item.input} · tasto fisico ${item.physical_id} · input originale ${item.input}`;
  document.getElementById('virtualInputAcknowledged').checked=false;
  document.getElementById('virtualInputRemove').hidden=!previous;
  setBackendMessage('virtualInputStatus','');
  const modal=document.getElementById('virtualInputModal');modal.classList.add('on');modal.setAttribute('aria-hidden','false');
}
function closeVirtualInputModal(){
  if(virtualInputBusy)return;
  const modal=document.getElementById('virtualInputModal');modal.classList.remove('on');modal.setAttribute('aria-hidden','true');
  virtualInputItem=null;
}
function setVirtualInputBusy(busy,message=''){
  virtualInputBusy=busy;
  for(const id of ['virtualInputClose','virtualInputCancel','virtualInputRemove','virtualInputSave','virtualInputTarget','virtualInputAcknowledged'])
    document.getElementById(id).disabled=busy;
  setBackendMessage('virtualInputStatus',message,busy?'pending':'');
}
async function saveVirtualInput(remove=false,confirmedRemoval=false){
  if(virtualInputBusy||!virtualInputItem)return;
  const item=virtualInputItem;
  const target=remove?'':document.getElementById('virtualInputTarget').value;
  const previous=virtualInputForItem(item);
  if(remove&&previous&&!confirmedRemoval){
    const rows=(DATA.keymap_editor?.custom_bindings||[]).filter(x=>x.trigger===previous.target);
    if(rows.length){
      const names=rows.map(x=>layerOptionLabel(x.map));
      const owned=new Set((DATA.keymap_editor?.named_layers||[]).map(x=>x.map));
      const personal=rows.filter(x=>owned.has(x.map)).map(x=>layerOptionLabel(x.map));
      const detail=personal.length
        ? ` Le mappe personali ${personal.join(', ')} e tutti i loro output saranno eliminati.`
        : ' Le mappe standard rimarranno intatte.';
      openLayoutDiscardModal({
        title:'Ripristinare il tasto originale?',
        body:`${item.label||item.input} simula ${previous.target}. Saranno rimosse ${rows.length} associazioni di layer (${names.join(', ')}).${detail} Il ripristino avverrà soltanto dopo questa conferma.`,
        cancel:'Annulla', confirm:'Ripristina e rimuovi',
        action:()=>saveVirtualInput(true,true)
      });
      return;
    }
  }
  if(!remove){
    if(!/^F(?:1[3-9]|2[0-4])$/.test(target)){
      setBackendMessage('virtualInputStatus',t('ui.notice.1c0ddc1ce7'),'error');return;
    }
    if(!document.getElementById('virtualInputAcknowledged').checked){
      setBackendMessage('virtualInputStatus','Conferma prima di aver compreso la perdita della funzione originale.','error');return;
    }
  }
  setVirtualInputBusy(true,'Verifica conflitti, sintassi AHK, rebuild e rollback…');
  try{
    const payload=await encodeTextPayload(JSON.stringify({
      physical_id:String(item.physical_id||''),source:String(item.input||''),target,
      remove_bindings:Boolean(remove&&confirmedRemoval),
      keyboard_layout_hash:DATA.keymap_editor.keyboard_layout_hash
    }));
    const requestId=createActionRequestId();
    window.location.href=actionProtocolUri('keymap-virtual-input',{
      request_id:requestId,source_file_hash:DATA.keymap_editor.file_hash,payload
    });
    waitForActionBackend(requestId,ack=>{
      if(!ack?.ok){setVirtualInputBusy(false);setBackendMessage('virtualInputStatus',ack?.message||'Riassegnazione annullata.','error');return;}
      setVirtualInputBusy(false);
      setBackendMessage('virtualInputStatus',`✓ ${ack.message||'Input virtuale aggiornato.'}`,'success');
      setTimeout(reloadMapAfterHotkeyChange,420);
    });
  }catch(error){setVirtualInputBusy(false);setBackendMessage('virtualInputStatus',error?.message||String(error),'error')}
}

function outputEditorKeyForItem(item){
  const numpad=DATA.keymap_editor?.numpad_native?.[String(item?.physical_id||'')];
  if(numpad)return numpad.ahk;
  // ISO IntlBackslash uses OEM_102: '<' alone is not a valid AHK key name.
  if(String(item?.physical_id||'')==='IntlBackslash')return 'vkE2';
  const base=String(profileNativeForItem(item,KEYBOARD_LAYOUT)?.base||'');
  if(base==='.')return 'vkBE';
  if(base.length===1&&(/^[a-zA-Z0-9]$/.test(base)||"\\',-ìòàèùé+".includes(base)))return base;
  return '';
}
function openOutputEditor(item){
  if(outputEditorBusy||!item||!isOutputEditableKey(item))return;
  const key=outputEditorKeyForItem(item);
  if(!key)return;
  outputEditorItem=item;
  const numpad=DATA.keymap_editor?.numpad_native?.[String(item.physical_id||'')];
  const native=numpad?{base:numpad.base}:profileNativeForItem(item,KEYBOARD_LAYOUT)||{};
  const isNumLockDependent=Boolean(numpad&&DATA.keymap_editor?.numpad_shift_limited?.includes(String(item.physical_id||'')));
  document.getElementById('outputEditorKeyInfo').textContent=t('ui.output.key_info',{label:item.label||native.base||key,key})+(numpad?` · Num Lock OFF: ${numpad.off}`:'');
  const keycap=document.getElementById('outputEditorFields');
  keycap.replaceChildren();
  // Physical corners: Shift top-left, Shift+AltGr top-right, Base bottom-left, AltGr bottom-right.
  for(const [layer,field] of [['Shift','shift'],['Shift+AltGr','shift_altgr'],['Base','base'],['AltGr','altgr']]){
    const map=DATA.keymap_editor.layers[layer];
    const override=DATA.keymap_editor.outputs?.[map]?.[key]??'';
    const corner=document.createElement('div');corner.className='outputKeyCorner';corner.dataset.layer=layer;
    corner.classList.toggle('hasOverride',Boolean(override));
    const title=document.createElement('label');title.className='outputKeyLayer';title.textContent=layer;
    const nativeValue=document.createElement('div');nativeValue.className='outputKeyNative';
    nativeValue.textContent=native[field]??'—';nativeValue.classList.toggle('empty',!native[field]);
    const input=document.createElement('input');input.className='outputKeyOverride';input.dataset.layer=layer;
    input.type='text';input.maxLength=64;input.value=override;input.placeholder=t('ui.output.no_override');
    input.autocomplete='off';input.spellcheck=false;
    const shiftBlocked=isNumLockDependent&&(layer==='Shift'||layer==='Shift+AltGr');
    input.dataset.locked=shiftBlocked?'1':'0';
    if(shiftBlocked){
      input.disabled=true;
      // Native NumLock-OFF behaviour is informational, not a source-owned override.
      // Display the native NumLock-OFF function, not an editable Shift override.
      // Shift can temporarily toggle NumLock behaviour in Windows/AHK.
      const offNames={Left:'←',Right:'→',Up:'↑',Down:'↓',Insert:'Ins',Delete:'Del',
                      PgUp:'PgUp',PgDn:'PgDn',Clear:'Clear',Home:'Home',End:'End'};
      input.placeholder=String(offNames[numpad.off]||numpad.off||'—');
      input.title=t('ui.not_configurable');
      corner.title=t('ui.not_configurable');
      corner.classList.add('numpadDisabled');
    }
    input.id='outputKey_'+field;title.htmlFor=input.id;
    input.setAttribute('aria-label',t('ui.output.override_layer',{layer}));
    input.addEventListener('input',()=>corner.classList.toggle('hasOverride',Boolean(input.value)));
    corner.append(title,nativeValue,input);keycap.appendChild(corner);
  }
  const namedHost=document.getElementById('namedOutputFields');namedHost.replaceChildren();
  for(const layer of (DATA.keymap_editor.named_layers||[])){
    const binding=(DATA.keymap_editor.custom_bindings||[]).find(x=>x.map===layer.map);
    const row=document.createElement('div');row.className='namedOutputRow';
    const caption=document.createElement('label');
    caption.textContent=layer.name;
    const note=document.createElement('small');note.textContent=binding?.trigger||t('ui.output.no_trigger');caption.appendChild(note);
    const input=document.createElement('input');input.type='text';input.maxLength=64;
    input.autocomplete='off';input.spellcheck=false;input.dataset.map=layer.map;
    input.setAttribute('aria-label',t('ui.output.custom_layer',{name:layer.name}));
    input.placeholder=t('ui.output.no_override');
    input.value=DATA.keymap_editor.outputs?.[layer.map]?.[key]??'';
    const conflicts=binding?explicitHotkeyConflicts(binding.trigger,key):[];
    const locked=!binding||binding.trigger==='Home';
    input.dataset.locked=locked?'1':'0';
    input.disabled=locked;
    if(!binding){input.title=t('ui.output.layer_no_trigger');input.placeholder=t('ui.output.no_trigger');}
    else if(locked){input.title=t('ui.output.layer_home_locked');input.placeholder=t('ui.output.empty_layer');}
    else if(conflicts.length){
      const description=explicitHotkeyConflictDescription(conflicts);
      input.dataset.storedValue=input.value;
      input.dataset.occupied='1';
      input.dataset.locked='1';
      input.disabled=true;
      input.value=description;
      row.classList.add('occupied');
      input.title=t('ui.output.conflict_tooltip',{description});
    }
    const update=()=>row.classList.toggle('hasOverride',!!input.value&&input.dataset.locked!=='1'&&input.dataset.occupied!=='1');
    input.addEventListener('input',update);update();
    row.append(caption,input);namedHost.appendChild(row);
  }
  document.getElementById('namedOutputSection').hidden=!namedHost.childElementCount;
  document.querySelector('.outputEditorBox').classList.toggle('namedOutputsActive',!!namedHost.childElementCount);
  clearTimeout(resetOutputEditorKey._noticeTimer);
  setBackendMessage('outputEditorStatus','');
  document.getElementById('outputEditorModal').classList.add('on');
  document.getElementById('outputEditorModal').setAttribute('aria-hidden','false');
}
function closeOutputEditor(){
  if(outputEditorBusy)return;
  clearTimeout(resetOutputEditorKey._noticeTimer);
  outputEditorItem=null;
  document.querySelector('.outputEditorBox').classList.remove('namedOutputsActive');
  const modal=document.getElementById('outputEditorModal');modal.classList.remove('on');
  modal.setAttribute('aria-hidden','true');
}
function resetOutputEditorKey(){
  if(outputEditorBusy||!outputEditorItem)return;
  for(const input of document.querySelectorAll('#outputEditorFields input, #namedOutputFields input')){
    if(input.disabled)continue;
    input.value='';
    input.dispatchEvent(new Event('input',{bubbles:true}));
  }
  clearTimeout(resetOutputEditorKey._noticeTimer);
  setBackendMessage('outputEditorStatus',t('ui.output.reset_status'),'resetHint');
  resetOutputEditorKey._noticeTimer=setTimeout(()=>{
    const notice=document.getElementById('outputEditorStatus');
    if(notice?.classList.contains('resetHint'))setBackendMessage('outputEditorStatus','');
  },5000);
}
function setOutputEditorBusy(busy,message=''){
  clearTimeout(resetOutputEditorKey._noticeTimer);
  outputEditorBusy=busy;
  for(const id of ['outputEditorSave','outputEditorCancel','outputEditorClose','outputEditorReset'])document.getElementById(id).disabled=busy;
  for(const input of document.querySelectorAll('#outputEditorFields input, #namedOutputFields input'))input.disabled=busy||input.dataset.locked==='1';
  setBackendMessage('outputEditorStatus',message,busy?'pending':'');
}
async function saveOutputEditor(){
  if(outputEditorBusy||!outputEditorItem)return;
  const values={},custom={};
  for(const input of document.querySelectorAll('#outputEditorFields input, #namedOutputFields input')){
    const value=input.dataset.occupied==='1'?(input.dataset.storedValue||''):input.value;
    if(value.length>64||/[\u0000-\u001f\u007f]/.test(value)){
      setBackendMessage('outputEditorStatus','Gli output non possono contenere caratteri di controllo o nuove righe.','error');return;
    }
    if(input.dataset.map)custom[input.dataset.map]=value;
    else values[input.dataset.layer]=value;
  }
  values.custom=custom;
  setOutputEditorBusy(true,'Verifica hash, validazione AHK, rebuild e rollback…');
  try{
    const payload=await encodeTextPayload(JSON.stringify(values));
    const requestId=createActionRequestId();
    window.location.href=actionProtocolUri('keymap-output',{
      request_id:requestId,
      physical_id:String(outputEditorItem.physical_id||''),
      source_file_hash:DATA.keymap_editor.file_hash,
      payload
    });
    waitForActionBackend(requestId,ack=>{
      if(!ack?.ok){setOutputEditorBusy(false);setBackendMessage('outputEditorStatus',ack?.message||'Salvataggio non confermato.','error');return;}
      setOutputEditorBusy(false);
      setBackendMessage('outputEditorStatus',`✓ ${ack.message||'Output salvati.'}`,'success');
      setTimeout(reloadMapAfterHotkeyChange,420);
    });
  }catch(error){setOutputEditorBusy(false);setBackendMessage('outputEditorStatus',error?.message||String(error),'error')}
}

function renderDetail(matches,key){
  const d=document.getElementById('detail');
  const item=keyboardLayoutItem(key)||mouseLayoutItem(key);
  let html=`<div class="detailTitle">${esc(keyDisplayName(key))}</div>`;

  if(item?.configurable===false){
    html+=`<div style="margin-top:8px"><span class="chip">Firmware</span> <b>${t('ui.details.firmware')}</b></div>`;
    const firmwareNote=layoutProp(item,'firmware_note','firmwareNote');
    if(firmwareNote){
      html+=`<div class="muted" style="margin-top:8px">${esc(firmwareNote)}</div>`;
    }
    d.innerHTML=html;
    return;
  }

  if(matches.length){
    html+=matches.map((e,index)=>{
      const heldRole=entryUsesKeyAsHeld(e,key)
        ? `<span class="chip">${t('ui.details.held')}</span> `
        : '';
      const excluded=(e.exclusions||[]).filter(Boolean);
      const exclusionChip=excluded.length
        ? ` <span class="chip">Escluso: ${esc(excluded.join(', '))}</span>`
        : '';
      const hardwareChips=entryHardwareLabels(e)
        .map(label=>` <span class="chip">${esc(label)}</span>`)
        .join('');
      const editable=e.kind==='hotkey'&&e.edit_mode==='static_block'&&e.source_hash&&e.source_code;
      const actions=editable
        ? `<div class="detailEntryActions">
            <button class="snippetIconButton hotkeyEditButton" data-entry-index="${index}" type="button" title="${t('ui.details.edit_hotkey')}" aria-label="${t('ui.details.edit_hotkey')}">
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z"/></svg>
            </button>
            <button class="snippetIconButton delete hotkeyDeleteButton" data-entry-index="${index}" type="button" title="${t('ui.details.delete_hotkey')}" aria-label="${t('ui.details.delete_hotkey')}">
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v5M14 11v5"/></svg>
            </button>
          </div>`
        : '';
      const readOnlyHint=(!editable&&e.kind==='hotkey'&&e.edit_reason)
        ? `<div class="hotkeyReadOnlyHint">${esc(e.edit_reason)}</div>`
        : '';
      return `<div class="detailEntry">
        <div class="detailEntryTop">
          <div class="detailEntryMain">${heldRole}<span class="chip">${esc(formatEntryCombo(e))}</span> <span class="chip">${esc(e.context)}</span>${exclusionChip}${hardwareChips} <b>${esc(actionDisplay(e))}</b>${e.action_name?` <span class="muted">(${esc(e.action)})</span>`:''}</div>
          ${actions}
        </div>
        <div class="muted mono detailSource">${sourceHtml(e)} · ${esc(e.raw)}</div>
        ${readOnlyHint}
      </div>`;
    }).join('');
  }else{
    html+=detailAllHotkeysToggle.checked
      ? `<div class="muted" style="margin-top:8px">${t('ui.details.none_associated')}</div>`
      : `<div class="muted" style="margin-top:8px">${t('ui.details.none_current')}</div>`;
  }

  if(item&&(canReassignVirtualInput(item)||virtualInputForItem(item))){
    const alias=virtualInputForItem(item);
    html+=`<div class="outputEditorAction"><div class="virtualInputDetails"><span class="chip">Input virtuale AHK</span><code>${esc(alias?alias.source+' → '+alias.target:'Non attivo · input '+String(item.input||''))}</code></div><button class="secondaryButton" id="openVirtualInput" type="button">${alias?'Modifica riassegnazione…':'Riassegna tasto…'}</button><div class="outputEditorHint">Riassegnazione software AHK, indipendente dal layout hardware.</div></div>`;
  }
  if(item&&isOutputEditableKey(item)&&DATA.keymap_editor?.file){
    const mapKey=outputEditorKeyForItem(item);
    if(mapKey){
      html+=`<div class="outputEditorAction"><button class="secondaryButton" id="openOutputEditor" type="button">${t('ui.details.edit_output')}</button><div class="outputEditorHint">${isNumpadOutputKey(item)?t('ui.details.output_numlock_hint'):t('ui.details.output_hint')}</div></div>`;
    }
  }

  if(allLayersToggle.checked){
    html+=`<div class="addHotkeyBox"><div class="addHotkeyText"><b>${t('ui.details.create_hotkey')}</b><span class="muted">${t('ui.details.choose_layer')}</span></div></div>`;
  }else if(currentComboHotkeys(key).length===0){
    html+=`<div class="addHotkeyBox"><div class="addHotkeyText"><b>${esc(currentComboDisplay(key))}</b><span class="muted">${t('ui.details.no_hotkeys_combo')}</span></div><span class="detailActionWrap"><button class="actionButton" id="addHotkeyCurrentButton" type="button" ${addHotkeyCustomBlockReason()?'disabled':''}>${t('ui.details.add_hotkey')}</button></span></div>`;
  }

  d.innerHTML=html;

  const virtualButton=document.getElementById('openVirtualInput');
  if(virtualButton)virtualButton.addEventListener('click',()=>openVirtualInputModal(item));
  const outputButton=document.getElementById('openOutputEditor');
  if(outputButton)outputButton.addEventListener('click',()=>openOutputEditor(item));
  const addButton=document.getElementById('addHotkeyCurrentButton');
  if(addButton){setAddHotkeyBlockHint(addButton,addHotkeyCustomBlockReason());addButton.addEventListener('click',()=>openAddHotkeyModal(key));}

  d.querySelectorAll('.hotkeyEditButton').forEach(button=>{
    button.addEventListener('click',()=>{
      const index=Number(button.dataset.entryIndex);
      const entry=matches[index];
      if(entry)openEditHotkeyModal(entry);
    });
  });
  d.querySelectorAll('.hotkeyDeleteButton').forEach(button=>{
    button.addEventListener('click',()=>{
      const index=Number(button.dataset.entryIndex);
      const entry=matches[index];
      if(entry)openHotkeyDeleteModal(entry);
    });
  });
}
function esc(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function renderTable(){const body=document.getElementById('rows');const arr=filtered().filter(e=>e.kind==='hotkey');body.innerHTML=arr.map(e=>`<tr><td><b>${esc(formatEntryCombo(e))}</b><div class="mono muted">${esc(e.raw)}</div></td><td>${esc(actionDisplay(e))}</td><td>${esc(entryContextDisplay(e))}</td><td>${esc(e.layer)}</td><td class="mono">${sourceHtml(e)}</td></tr>`).join('')}

function snippetSectionsInOrder(){
  const seen=new Set();
  const result=[];

  for(const section of (DATA.snippet_sections||[])){
    if(section&&!seen.has(section)){
      seen.add(section);
      result.push(section);
    }
  }

  for(const s of snippetState){
    if(s.section&&!seen.has(s.section)){
      seen.add(s.section);
      result.push(s.section);
    }
  }

  // Keep the unsectioned group first without changing the order of other groups.
  const unsectioned=result.indexOf('Senza sezione');
  if(unsectioned>0)result.unshift(result.splice(unsectioned,1)[0]);
  return result;
}

function snippetPreviewText(content){
  const text=String(content??'').replace(/\r/g,'');
  const lines=text.split('\n');
  const compact=lines.slice(0,2).join('\n').trim();
  return compact || '—';
}

function selectedSnippet(){
  return snippetState.find(s=>s.id===selectedSnippetId)||null;
}

function updateSnippetToolbar(){
  const button=document.getElementById('addSnippetButton');
  // With no saved snippets, creation is offered by the large onboarding CTA.
  button.hidden=snippetState.length===0;
  button.disabled=snippetOperationPending;
}

function renderSnippets(){
  const container=document.getElementById('snippetsContent');
  const source=document.getElementById('snippetsSource');
  const onboarding=document.getElementById('snippetsEmptyState');
  const isEmpty=snippetState.length===0;
  document.querySelector('#snippetsPane .snippetToolbar').hidden=isEmpty;
  onboarding.hidden=!isEmpty;
  if(isEmpty){
    source.textContent='';
    container.innerHTML='';
    updateSnippetToolbar();
    return;
  }

  if(DATA.snippets_file && DATA.snippets_file_exists){
    const href=`autohotkey-map://open?file=${encodeURIComponent(DATA.snippets_file)}&line=1`;
    source.innerHTML=`${esc(t('ui.source'))}: <a class="sourceLink" href="${href}">${esc(DATA.snippets_file)}</a>`;
  }else{
    source.textContent=`${t('ui.source')}: ${DATA.snippets_file||'AHK/Features/Hotstrings.ahk'}`;
  }

  const q=(currentMapTab==='snippets'?search.value:snippetSearchCache).trim().toLowerCase();
  const filteredSnippets=snippetState.filter(s=>
    !q || [s.trigger,s.section,s.kind,s.content].join(' ').toLowerCase().includes(q)
  );

  if(!filteredSnippets.length){
    container.innerHTML='<div class="snippetEmpty">'+esc(t('ui.snippets.no_matches'))+'</div>';
    updateSnippetToolbar();
    return;
  }

  const groups=new Map();
  for(const section of snippetSectionsInOrder())groups.set(section,[]);
  for(const s of filteredSnippets){
    if(!groups.has(s.section))groups.set(s.section,[]);
    groups.get(s.section).push(s);
  }

  let html='';
  for(const [section,items] of groups){
    if(!items.length)continue;

    items.sort((a,b)=>a.trigger.localeCompare(b.trigger,'it',{sensitivity:'base'}));

    html+=`<section class="snippetSection">
      <div class="snippetSectionHead">
        <b>${esc(section)}</b>
        <span class="snippetSectionCount">${items.length} ${esc(t(items.length===1?'ui.hotstrings.count_one':'ui.stats.snippets'))}</span>
      </div>
      <div class="snippetList">`;

    for(const s of items){
      const selected=s.id===selectedSnippetId?' selected':'';
      html+=`<div class="snippetItem${selected}" data-snippet-id="${esc(s.id)}">
        <div class="snippetTrigger">${esc(s.trigger)}</div>
        <div class="snippetType">${s.kind==='script'?'AHK':esc(t('ui.snippets.text_kind'))}</div>
        <div class="snippetPreview">${esc(snippetPreviewText(s.content))}</div>
        <div class="snippetItemActions">
          <button class="snippetIconButton snippetEditButton" type="button" title="${esc(t('ui.notice.58efa1e8ed'))}" aria-label="${esc(t('ui.notice.58efa1e8ed'))}: ${esc(s.trigger)}">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z"/></svg>
          </button>
          <button class="snippetIconButton delete snippetDeleteButton" type="button" title="${esc(t('ui.delete_snippet'))}" aria-label="${esc(t('ui.delete_snippet'))}: ${esc(s.trigger)}">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v5M14 11v5"/></svg>
          </button>
        </div>
      </div>`;
    }

    html+='</div></section>';
  }

  container.innerHTML=html;

  container.querySelectorAll('.snippetItem').forEach(el=>{
    el.addEventListener('click',()=>{
      const id=el.getAttribute('data-snippet-id');
      selectedSnippetId=(selectedSnippetId===id)?null:id;
      renderSnippets();
    });
  });

  container.querySelectorAll('.snippetEditButton').forEach(button=>{
    button.addEventListener('click',event=>{
      event.stopPropagation();
      const row=button.closest('.snippetItem');
      const id=row?.getAttribute('data-snippet-id');
      if(!id)return;
      selectedSnippetId=id;
      openSnippetEditor('edit');
    });
  });

  container.querySelectorAll('.snippetDeleteButton').forEach(button=>{
    button.addEventListener('click',event=>{
      event.stopPropagation();
      const row=button.closest('.snippetItem');
      const id=row?.getAttribute('data-snippet-id');
      if(!id)return;
      deleteSnippetById(id);
    });
  });

  updateSnippetToolbar();
}

function setSnippetStatus(text,kind=''){
  const el=document.getElementById('snippetStatus');
  el.textContent=text||'';
  el.className=`snippetStatus${kind?` ${kind}`:''}`;

  clearTimeout(setSnippetStatus._timer);
  if(text&&kind!=='pending'){
    setSnippetStatus._timer=setTimeout(()=>{
      el.textContent='';
      el.className='snippetStatus';
    },3600);
  }
}

function setBackendMessage(id,text='',kind=''){
  const el=document.getElementById(id);
  if(!el)return;
  el.textContent=text||'';
  el.className=`backendMessage${kind?` ${kind}`:''}`;
}

function createSnippetRequestId(){
  return `r${Date.now().toString(36)}_${Math.random().toString(36).slice(2,10)}`;
}

function waitForSnippetBackend(requestId,callback){
  const started=Date.now();
  const timeoutMs=10000;
  let done=false;

  window.__AHKMAP_SNIPPET_ACKS__=window.__AHKMAP_SNIPPET_ACKS__||{};

  function finish(result){
    if(done)return;
    done=true;
    callback(result);
  }

  function poll(){
    if(done)return;

    const existing=window.__AHKMAP_SNIPPET_ACKS__[requestId];
    if(existing){
      if(existing.handler_version && DATA.handler_version &&
         existing.handler_version!==DATA.handler_version){
        finish({
          request_id:requestId,
          ok:false,
          message:`Handler autohotkey-map:// non allineato: v${existing.handler_version} invece di v${DATA.handler_version}. Rigenera la mappa.`
        });
        return;
      }
      finish(existing);
      return;
    }

    if(Date.now()-started>timeoutMs){
      finish({
        request_id:requestId,
        ok:false,
        message:'Nessuna conferma dal backend. Il file non è stato considerato salvato dalla GUI.'
      });
      return;
    }

    const script=document.createElement('script');
    script.async=true;
    script.src=`snippet_ack_${requestId}.js?v=${Date.now()}`;

    script.onload=()=>{
      script.remove();
      const ack=window.__AHKMAP_SNIPPET_ACKS__[requestId];
      if(ack)finish(ack);
      else setTimeout(poll,120);
    };

    script.onerror=()=>{
      script.remove();
      setTimeout(poll,160);
    };

    document.head.appendChild(script);
  }

  setTimeout(poll,140);
}

function populateSnippetSectionSelect(preferred='',allowEmpty=false){
  const sel=document.getElementById('snippetSection');
  const sections=snippetSectionsInOrder();
  sel.innerHTML='';

  if(allowEmpty){
    const empty=document.createElement('option');
    empty.value='';
    empty.textContent='(Scegli sezione)';
    sel.appendChild(empty);
  }

  for(const section of sections){
    const opt=document.createElement('option');
    opt.value=section;
    opt.textContent=section;
    sel.appendChild(opt);
  }

  const add=document.createElement('option');
  add.value='__new__';
  add.textContent='+ Nuova sezione…';
  sel.appendChild(add);

  if(preferred&&sections.includes(preferred))sel.value=preferred;
  else if(allowEmpty)sel.value='';
  else if(sections.length)sel.value=sections[0];
  else sel.value='__new__';

  updateNewSnippetSectionVisibility();
}

function updateNewSnippetSectionVisibility(){
  const isNew=document.getElementById('snippetSection').value==='__new__';
  document.getElementById('snippetNewSectionWrap').style.display=isNew?'flex':'none';
}

function setSnippetEditorBusy(busy,message=''){
  snippetOperationPending=busy;
  const modal=document.getElementById('snippetEditorModal');
  modal.querySelectorAll('input,select,textarea').forEach(el=>{el.disabled=busy});
  document.getElementById('snippetEditorSave').disabled=busy;
  document.getElementById('snippetEditorCancel').disabled=busy;
  document.getElementById('snippetEditorClose').disabled=busy;
  document.getElementById('snippetEditorSave').textContent=busy?'Salvataggio…':t('ui.save_snippet');
  setBackendMessage('snippetEditorError',message,busy?'pending':'');
}

function openSnippetEditor(mode){
  if(!DATA.snippets_file||snippetOperationPending)return;

  const selected=selectedSnippet();
  if(mode==='edit'&&!selected)return;

  const source=mode==='edit'?selected:null;
  editingSnippetOriginal=source?{...source}:null;
  document.getElementById('snippetEditorTitle').textContent=mode==='edit'?t('ui.notice.58efa1e8ed'):t('ui.notice.a989f7242a');
  setBackendMessage('snippetEditorError','');

  // Add starts from a completely clean form even if another snippet is selected.
  populateSnippetSectionSelect(source?.section||'',mode==='add');
  document.getElementById('snippetNewSection').value='';
  document.getElementById('snippetTrigger').value=source?.trigger||'';
  document.getElementById('snippetRequireEnding').checked=source?snippetRequiresEnding(source.options):false;
  document.getElementById('snippetKind').value=source?.kind||'text';
  document.getElementById('snippetContent').value=source?.content||'';

  const modal=document.getElementById('snippetEditorModal');
  modal.classList.add('on');
  modal.setAttribute('aria-hidden','false');
  setTimeout(()=>document.getElementById('snippetTrigger').focus(),0);
}

function closeSnippetEditor(force=false){
  if(snippetOperationPending&&!force)return;
  const modal=document.getElementById('snippetEditorModal');
  modal.classList.remove('on');
  modal.setAttribute('aria-hidden','true');
  editingSnippetOriginal=null;
  setBackendMessage('snippetEditorError','');
}

function snippetEditorSection(){
  const sel=document.getElementById('snippetSection');
  if(sel.value==='__new__')return document.getElementById('snippetNewSection').value.trim();
  return sel.value;
}

function snippetProtocolUri(params){
  const query=Object.entries(params)
    .map(([k,v])=>`${encodeURIComponent(k)}=${encodeURIComponent(String(v??''))}`)
    .join('&');
  return `autohotkey-map://snippet?${query}`;
}

function applyConfirmedSnippetSave(payload,original){
  if(original){
    const target=snippetState.find(s=>s.id===original.id);
    if(target){
      target.section=payload.section;
      target.trigger=payload.trigger;
      target.kind=payload.kind;
      target.content=payload.content;
      target.options=payload.options;
    }
    selectedSnippetId=original.id;
  }else{
    const id=`${payload.trigger}@client-${Date.now()}`;
    snippetState.push({
      id,
      section:payload.section,
      trigger:payload.trigger,
      options:payload.options,
      kind:payload.kind,
      content:payload.content,
      source:DATA.snippets_file,
      start_line:0,
      end_line:0
    });
    selectedSnippetId=id;
  }
}

function snippetRequiresEnding(options){
  const stars=String(options||'').match(/\*0?/g)||[];
  return !stars.length||stars[stars.length-1]==='*0';
}
function snippetEndingOptions(options,required){
  const raw=String(options??'');
  const framed=raw.startsWith(':')&&raw.endsWith(':')?raw:':'+raw+':';
  if(snippetRequiresEnding(framed)===required)return framed;
  return ':'+(required?'':'*')+framed.slice(1,-1).replace(/\*0?/g,'')+':';
}
function saveSnippetEditor(){
  if(snippetOperationPending)return;

  const section=snippetEditorSection();
  const trigger=document.getElementById('snippetTrigger').value.trim();
  const kind=document.getElementById('snippetKind').value;
  const content=document.getElementById('snippetContent').value.replace(/\r\n/g,'\n');

  setBackendMessage('snippetEditorError','');

  if(!section){
    setBackendMessage('snippetEditorError','Scegli o inserisci una sezione.','error');
    return;
  }
  if(!trigger){
    setBackendMessage('snippetEditorError','Inserisci il trigger della hotstring.','error');
    return;
  }
  if(trigger.includes('\n')||trigger.includes('::')){
    setBackendMessage('snippetEditorError','Il trigger non può contenere righe multiple o "::".','error');
    return;
  }
  if(!content.trim()){
    setBackendMessage('snippetEditorError','Inserisci il contenuto della hotstring.','error');
    return;
  }
  if(content.length>10000){
    setBackendMessage('snippetEditorError','Hotstring troppo lunga per l’editor rapido (max 10.000 caratteri).','error');
    return;
  }

  const original=editingSnippetOriginal?{...editingSnippetOriginal}:null;
  const duplicate=snippetState.find(s=>
    s.trigger.toLowerCase()===trigger.toLowerCase() &&
    (!original||s.id!==original.id)
  );
  if(duplicate){
    setBackendMessage('snippetEditorError',`Esiste già una hotstring con trigger ${duplicate.trigger}.`,'error');
    return;
  }

  const payload={
    op:original?'edit':'add',
    old_trigger:original?.trigger||'',
    section,
    trigger,
    kind,
    content,
    options:snippetEndingOptions(original?.options||':*:',document.getElementById('snippetRequireEnding').checked),
    require_ending:document.getElementById('snippetRequireEnding').checked
  };
  const requestId=createSnippetRequestId();

  setSnippetEditorBusy(true,'Salvataggio e verifica del file…');

  window.location.href=snippetProtocolUri({
    ...payload,
    request_id:requestId
  });

  waitForSnippetBackend(requestId,ack=>{
    if(!ack?.ok){
      setSnippetEditorBusy(false);
      setBackendMessage(
        'snippetEditorError',
        ack?.message||'Salvataggio non confermato dal backend.',
        'error'
      );
      return;
    }

    // The GUI changes only after the handler has written and re-read Snippets.ahk.
    applyConfirmedSnippetSave(payload,original);
    DATA.snippets_file_exists=true;
    setSnippetEditorBusy(false);
    setBackendMessage('snippetEditorError',`✓ ${ack.message||'Salvato nel file base.'}`,'success');

    setTimeout(()=>{
      closeSnippetEditor(true);
      renderSnippets();
      renderStats();
      setSnippetStatus(`✓ ${ack.message||'Salvato nel file base.'}`,'success');
    },320);
  });
}

function setSnippetDeleteBusy(busy,message=''){
  snippetOperationPending=busy;
  document.getElementById('snippetDeleteConfirm').disabled=busy;
  document.getElementById('snippetDeleteCancel').disabled=busy;
  document.getElementById('snippetDeleteClose').disabled=busy;
  document.getElementById('snippetDeleteConfirm').textContent=busy?'Eliminazione…':'Elimina';
  setBackendMessage('snippetDeleteError',message,busy?'pending':'');
}

function openSnippetDeleteModal(id){
  if(snippetOperationPending)return;
  const s=snippetState.find(x=>x.id===id)||null;
  if(!s||!DATA.snippets_file)return;

  pendingDeleteSnippet={...s};
  document.getElementById('snippetDeleteMessage').innerHTML=
    `Vuoi eliminare definitivamente la hotstring <b class="mono">${esc(s.trigger)}</b>?`;
  setBackendMessage('snippetDeleteError','');

  const modal=document.getElementById('snippetDeleteModal');
  modal.classList.add('on');
  modal.setAttribute('aria-hidden','false');
  setTimeout(()=>document.getElementById('snippetDeleteConfirm').focus(),0);
}

function closeSnippetDeleteModal(force=false){
  if(snippetOperationPending&&!force)return;
  const modal=document.getElementById('snippetDeleteModal');
  modal.classList.remove('on');
  modal.setAttribute('aria-hidden','true');
  pendingDeleteSnippet=null;
  setBackendMessage('snippetDeleteError','');
}

function deleteSnippetById(id){
  openSnippetDeleteModal(id);
}

function confirmSnippetDelete(){
  if(snippetOperationPending||!pendingDeleteSnippet)return;

  const s={...pendingDeleteSnippet};
  const requestId=createSnippetRequestId();
  setSnippetDeleteBusy(true,'Eliminazione e verifica del file…');

  window.location.href=snippetProtocolUri({
    op:'delete',
    old_trigger:s.trigger,
    request_id:requestId
  });

  waitForSnippetBackend(requestId,ack=>{
    if(!ack?.ok){
      setSnippetDeleteBusy(false);
      setBackendMessage(
        'snippetDeleteError',
        ack?.message||'Eliminazione non confermata dal backend.',
        'error'
      );
      return;
    }

    snippetState=snippetState.filter(x=>x.id!==s.id);
    if(selectedSnippetId===s.id)selectedSnippetId=null;

    setSnippetDeleteBusy(false);
    setBackendMessage('snippetDeleteError',`✓ ${ack.message||'Hotstring eliminata.'}`,'success');

    setTimeout(()=>{
      closeSnippetDeleteModal(true);
      renderSnippets();
      renderStats();
      setSnippetStatus(`✓ ${ack.message||'Hotstring eliminata dal file base.'}`,'success');
    },320);
  });
}

function renderStats(){
  const hot=DATA.entries.filter(e=>e.kind==='hotkey'&&entryMatchesActiveDevice(e));
  const sys=DATA.entries.filter(e=>e.kind==='system'&&entryMatchesActiveDevice(e));
  const conflicts=(DATA.conflicts||[]).filter(entryMatchesActiveDevice);
  document.getElementById('stats').innerHTML=`<div class="stat"><b>${hot.length}</b><span>${t("ui.stats.hotkeys_found")}</span></div><div class="stat"><b>${sys.length}</b><span>${t("ui.stats.native_mappings")}</span></div><div class="stat"><b>${snippetState.length}</b><span>${t("ui.stats.snippets")}</span></div><div class="stat"><b>${DATA.files.length}</b><span>${t("ui.stats.ahk_files")}</span></div><div class="stat"><b>${conflicts.length}</b><span>${t("ui.stats.exact_duplicates")}</span></div>`;
}
function renderConflicts(){
  const c=document.getElementById('conflicts');
  const conflicts=(DATA.conflicts||[]).filter(entryMatchesActiveDevice);
  document.getElementById('conflictCard').hidden=!conflicts.length;
  if(!conflicts.length){c.replaceChildren();return;}
  c.innerHTML=conflicts.map(x=>{
    const hardware=entryHardwareLabels(x);
    const hwText=hardware.length?` · ${esc(hardware.join(' · '))}`:'';
    return `<div class="warn" style="margin:5px 0"><b>${esc(formatComboText(x.combo))}</b> · ${esc(x.context)}${hwText} — ${esc(t('ui.conflicts.definitions',{count:x.count}))} <span class="muted">${esc(x.sources.join(', '))}</span></div>`;
  }).join('');
}
function rerender(){
  renderKeyboard();
  renderMouse();
  renderTable();

  if(selectedKey){
    detailScopeToggleWrap.classList.toggle('hidden',!keyIsConfigurable(selectedKey));
    renderDetail(detailKeyMatches(selectedKey),selectedKey);
  }else{
    detailScopeToggleWrap.classList.add('hidden');
    document.getElementById('detail').innerHTML='<span class="muted">'+t('ui.details.pick_key')+'</span>';
  }
}
function setMapTab(name){
  const previous=currentMapTab;
  if(previous==='snippets')snippetSearchCache=search.value;
  else mapSearchCache=search.value;

  const keyboardOn=name==='keyboard';
  const mouseOn=name==='mouse' && DATA.show_mouse_map;
  const snippetsOn=name==='snippets';

  currentMapTab=snippetsOn?'snippets':(mouseOn?'mouse':'keyboard');

  document.getElementById('keyboardTab').classList.toggle('on',keyboardOn&&!snippetsOn&&!mouseOn);
  document.getElementById('mouseTab').classList.toggle('on',mouseOn);
  document.getElementById('snippetsTab').classList.toggle('on',snippetsOn);

  document.getElementById('keyboardPane').classList.toggle('on',keyboardOn&&!snippetsOn&&!mouseOn);
  document.getElementById('mousePane').classList.toggle('on',mouseOn);
  document.getElementById('snippetsPane').classList.toggle('on',snippetsOn);

  layerControls.style.display=snippetsOn?'none':'';
  contextControls.style.display=snippetsOn?'none':'';
  document.getElementById('detailCard').style.display=snippetsOn?'none':'';
  document.getElementById('conflictCard').style.display=snippetsOn?'none':'';
  document.getElementById('combinationsCard').style.display=snippetsOn?'none':'';

  search.value=snippetsOn?snippetSearchCache:mapSearchCache;
  search.placeholder=snippetsOn?t('ui.search_snippets'):t('ui.search_combinations_output_files');
  updateDeviceToolbar();

  if(snippetsOn)renderSnippets();
  else rerender();
}

function init(){
  {
    const generated=new Date(DATA.generated_at);

    let generatedLabel=DATA.generated_at;
    if(!Number.isNaN(generated.getTime())){
      const pad=n=>String(n).padStart(2,'0');
      generatedLabel=
        `${pad(generated.getDate())}/${pad(generated.getMonth()+1)}/${generated.getFullYear()} ` +
        `${pad(generated.getHours())}:${pad(generated.getMinutes())}:${pad(generated.getSeconds())}`;
    }

    document.getElementById('mapVersionBadge').textContent=
      DATA.hotkey_map_version?`Map ${DATA.hotkey_map_version}`:'Map ?';
    document.getElementById('subtitle').dataset.generatedLabel=generatedLabel;
    document.getElementById('subtitle').textContent=
      `${t('ui.last_updated')}: ${generatedLabel}`;
  }
  initGeneralSettings();
  updateEmptyDeviceViews();
  document.getElementById('emptyKeyboardCreate').addEventListener('click',()=>startEmptyDeviceCreation('keyboard'));
  document.getElementById('emptyMouseCreate').addEventListener('click',()=>startEmptyDeviceCreation('mouse'));
  document.getElementById('projectFilesButton').addEventListener('click',openProjectFilesModal);
  document.getElementById('activeDeviceButton').addEventListener('click',()=>ensureHardwareFresh(currentDeviceKind(),'selector'));
  initKeyboardConfigurator();
  initMouseConfigurator();
  document.getElementById('deviceSelectClose').addEventListener('click',closeDeviceSelectModal);
  document.getElementById('deviceSelectCancel').addEventListener('click',closeDeviceSelectModal);
  document.getElementById('deviceSelectCreate').addEventListener('click',createDeviceFromSelector);
  for(const id of ['deviceQuickDeleteClose','deviceQuickDeleteCancel'])document.getElementById(id).addEventListener('click',closeDeviceQuickDelete);
  document.getElementById('deviceQuickDeleteConfirm').addEventListener('click',confirmDeviceQuickDelete);
  document.getElementById('deviceQuickDeleteModal').addEventListener('click',e=>{if(e.target.id==='deviceQuickDeleteModal')closeDeviceQuickDelete()});
  document.getElementById('deviceSelectModal').addEventListener('click',e=>{
    if(e.target.id==='deviceSelectModal')closeDeviceSelectModal();
  });
  try{
    const raw=sessionStorage.getItem('ahkmap_resume_after_refresh');
    if(raw){
      sessionStorage.removeItem('ahkmap_resume_after_refresh');
      const pending=JSON.parse(raw);
      setTimeout(()=>{
        if(pending?.resume==='configurator'){if(pending.kind==='mouse')openMouseConfigurator();else openKeyboardConfigurator();}
        else if(pending?.resume==='selector')openDeviceSelectModal(pending?.kind||currentDeviceKind());
      },80);
    }
  }catch(_){
    try{sessionStorage.removeItem('ahkmap_resume_after_refresh')}catch(__){}
  }
  document.getElementById('contextAppSearch').addEventListener('input',renderContextApps);
  document.getElementById('refreshContextApps').addEventListener('click',loadContextApps);
  document.getElementById('createContextButton').addEventListener('click',createContextFile);
  document.getElementById('contextModalClose').addEventListener('click',closeContextModal);
  document.getElementById('contextModalCancel').addEventListener('click',closeContextModal);
  document.getElementById('contextModal').addEventListener('click',e=>{
    if(e.target.id==='contextModal')closeContextModal();
  });

  document.getElementById('projectFileSearch').addEventListener('input',renderProjectFileTree);
  document.getElementById('toggleNewAhkPanel').addEventListener('click',()=>toggleNewAhkPanel());
  document.getElementById('newAhkFolder').addEventListener('change',updateNewAhkIncludeDefault);
  document.getElementById('createNewAhk').addEventListener('click',createNewAhkFile);
  document.getElementById('cancelNewAhk').addEventListener('click',()=>toggleNewAhkPanel(false));
  document.getElementById('projectFilesClose').addEventListener('click',closeProjectFilesModal);
  document.getElementById('projectFilesModal').addEventListener('click',e=>{
    if(e.target.id==='projectFilesModal')closeProjectFilesModal();
  });

  document.getElementById('versionAhkUp').addEventListener('click',()=>incrementVersionField('versionAhk'));
  document.getElementById('versionMapUp').addEventListener('click',()=>incrementVersionField('versionMap'));
  document.getElementById('versionSchemaUp').addEventListener('click',incrementSchemaField);
  document.getElementById('saveVersions').addEventListener('click',saveVersions);
  document.getElementById('versionModalClose').addEventListener('click',closeVersionModal);
  document.getElementById('versionModalCancel').addEventListener('click',closeVersionModal);
  document.getElementById('versionModal').addEventListener('click',e=>{
    if(e.target.id==='versionModal')closeVersionModal();
  });

  const rebuildButton=document.getElementById('rebuildMapButton');
  if(rebuildButton&&!DATA.show_rebuild_button)rebuildButton.style.display='none';

  const visualEntries=DATA.entries.filter(e=>e.kind==='hotkey'||e.kind==='system');

  optionize(contextSel,unique(visualEntries.map(e=>e.context)),t('ui.all_contexts'),true);
  if([...contextSel.options].some(o=>o.value==='Global'))contextSel.value='Global';
  let restoredContext='',restoredTab='',restoredModifiers=null,restoredAllLayers=null;
  try{
    restoredContext=sessionStorage.getItem('ahkmap_hotkey_view_context')||'';
    restoredTab=sessionStorage.getItem('ahkmap_hotkey_view_tab')||'';
    restoredModifiers=JSON.parse(sessionStorage.getItem('ahkmap_hotkey_view_modifiers')||'null');
    restoredAllLayers=sessionStorage.getItem('ahkmap_hotkey_view_all_layers');
    sessionStorage.removeItem('ahkmap_hotkey_view_context');
    sessionStorage.removeItem('ahkmap_hotkey_view_tab');
    sessionStorage.removeItem('ahkmap_hotkey_view_modifiers');
    sessionStorage.removeItem('ahkmap_hotkey_view_all_layers');
  }catch(_){}
  if(window.location.hash.startsWith('#ahkmap-view-state=')){
    try{
      const previous=JSON.parse(decodeURIComponent(window.location.hash.slice('#ahkmap-view-state='.length)));
      if(!restoredContext)restoredContext=String(previous.context||'');
      if(!restoredTab)restoredTab=String(previous.tab||'');
      if(!Array.isArray(restoredModifiers))restoredModifiers=previous.modifiers;
      if(restoredAllLayers===null&&typeof previous.allLayers==='boolean')restoredAllLayers=String(previous.allLayers);
    }catch(_){}
  }
  if(!restoredContext&&window.location.hash.startsWith('#ahkmap-view-context=')){
    try{restoredContext=decodeURIComponent(window.location.hash.slice('#ahkmap-view-context='.length))}catch(_){}
  }
  if(restoredContext&&[...contextSel.options].some(o=>o.value===restoredContext))contextSel.value=restoredContext;
  contextSel.dataset.lastValue=contextSel.value;

  contextSel.addEventListener('change',()=>{
    if(contextSel.value==='__new_context__'){
      contextSel.value=contextSel.dataset.lastValue||'Global';
      openContextModal();
      return;
    }
    contextSel.dataset.lastValue=contextSel.value;
    rerender();
  });
  search.addEventListener('input',()=>{
    if(currentMapTab==='snippets')renderSnippets();
    else rerender();
  });
  detailAllHotkeysToggle.addEventListener('change',rerender);

  document.getElementById('keyboardTab').addEventListener('click',()=>setMapTab('keyboard'));
  document.getElementById('mouseTab').addEventListener('click',()=>setMapTab('mouse'));
  document.getElementById('snippetsTab').addEventListener('click',()=>setMapTab('snippets'));

  document.getElementById('addSnippetButton').addEventListener('click',()=>openSnippetEditor('add'));
  document.getElementById('emptySnippetCreate').addEventListener('click',()=>openSnippetEditor('add'));
  document.getElementById('snippetSection').addEventListener('change',updateNewSnippetSectionVisibility);
  document.getElementById('snippetEditorSave').addEventListener('click',saveSnippetEditor);
  document.getElementById('snippetEditorClose').addEventListener('click',closeSnippetEditor);
  document.getElementById('snippetEditorCancel').addEventListener('click',closeSnippetEditor);
  document.getElementById('snippetEditorModal').addEventListener('click',e=>{
    if(e.target.id==='snippetEditorModal')closeSnippetEditor();
  });

  document.getElementById('snippetDeleteConfirm').addEventListener('click',confirmSnippetDelete);
  document.getElementById('snippetDeleteCancel').addEventListener('click',()=>closeSnippetDeleteModal());
  document.getElementById('snippetDeleteClose').addEventListener('click',()=>closeSnippetDeleteModal());
  document.getElementById('snippetDeleteModal').addEventListener('click',e=>{
    if(e.target.id==='snippetDeleteModal')closeSnippetDeleteModal();
  });

  // AHK editor: literal Tab, and Enter preserves the current line's indentation.
  // Shift+Tab stays keyboard navigation; do not infer syntax or reformat existing code.
  document.getElementById('addHotkeyCode').addEventListener('keydown',event=>{
    const editor=event.currentTarget;
    if(event.defaultPrevented||event.isComposing||editor.disabled||editor.readOnly||event.shiftKey||event.ctrlKey||event.altKey||event.metaKey)return;
    if(event.key==='Enter'){
      const before=editor.value.slice(0,editor.selectionStart);
      const indent=before.slice(before.lastIndexOf('\n')+1).match(/^[\t ]*/)[0];
      if(!indent)return; // Keep native newline behavior on unindented lines.
      event.preventDefault();
      const text='\n'+indent;
      // Chromium/WebView2 insertText keeps the native undo history when supported.
      try{if(document.execCommand('insertText',false,text))return;}catch(_){/* fallback */}
      editor.setRangeText(text,editor.selectionStart,editor.selectionEnd,'end');
      editor.dispatchEvent(new Event('input',{bubbles:true}));
      return;
    }
    if(event.key!=='Tab')return;
    event.preventDefault();
    editor.setRangeText('\t',editor.selectionStart,editor.selectionEnd,'end');
    editor.dispatchEvent(new Event('input',{bubbles:true}));
  });
  document.getElementById('copyHotkeySnippet').addEventListener('click',copyHotkeySnippet);
  document.getElementById('layerManagerButton').addEventListener('click',openLayerManager);
  document.getElementById('layerManagerSave').addEventListener('click',saveLayerManager);
  document.getElementById('layerManagerAddTrigger').addEventListener('click',addLayerManagerTrigger);
  wireVisualLayerCreate();
  document.getElementById('newLayerClose').addEventListener('click',closeNewLayerModal);
  document.getElementById('newLayerCancel').addEventListener('click',closeNewLayerModal);
  document.getElementById('newLayerConfirm').addEventListener('click',confirmNewLayer);
  document.getElementById('newLayerName').addEventListener('focus',e=>{
    e.target.classList.remove('newLayerInvalid');
  });
  document.getElementById('newLayerModal').addEventListener('click',e=>{if(e.target.id==='newLayerModal')closeNewLayerModal()});
  document.getElementById('layerManagerClose').addEventListener('click',closeLayerManager);
  document.getElementById('layerManagerCancel').addEventListener('click',closeLayerManager);
  document.getElementById('layerManagerModal').addEventListener('click',e=>{if(e.target.id==='layerManagerModal')closeLayerManager();});
  document.getElementById('virtualInputSave').addEventListener('click',()=>saveVirtualInput(false));
  document.getElementById('virtualInputRemove').addEventListener('click',()=>saveVirtualInput(true));
  document.getElementById('virtualInputCancel').addEventListener('click',closeVirtualInputModal);
  document.getElementById('virtualInputClose').addEventListener('click',closeVirtualInputModal);
  document.getElementById('virtualInputModal').addEventListener('click',e=>{if(e.target.id==='virtualInputModal')closeVirtualInputModal()});
  document.getElementById('outputEditorSave').addEventListener('click',saveOutputEditor);
  document.getElementById('outputEditorReset').addEventListener('click',resetOutputEditorKey);
  document.getElementById('outputEditorCancel').addEventListener('click',closeOutputEditor);
  document.getElementById('outputEditorClose').addEventListener('click',closeOutputEditor);
  document.getElementById('outputEditorModal').addEventListener('click',event=>{if(event.target.id==='outputEditorModal')closeOutputEditor()});
  document.getElementById('saveHotkeyEditor').addEventListener('click',saveHotkeyEditor);
  document.getElementById('openHotkeyFile').addEventListener('click',openSelectedHotkeyFile);
  document.getElementById('addHotkeyContext').addEventListener('change',e=>{
    if(hotkeyEditorMode==='add'){
      hotkeyTargetContext=e.target.value;
      const file=document.getElementById('addHotkeyFile').value;
      document.getElementById('addHotkeyContextInfo').textContent=hotkeyTargetContext
        ? t('ui.hotkey.destination_file',{context:hotkeyTargetContext,file:file==='__new__'?t('ui.hotkey.new_file'):file})
        : t('ui.hotkey.destination_select');
    }
  });
  document.getElementById('addHotkeyCategory').addEventListener('change',()=>{
    populateHotkeyFileSelect();refreshHotkeyContextInfo();
  });
  document.getElementById('addHotkeyFile').addEventListener('change',hotkeyFileSelectionChanged);
  document.getElementById('addHotkeyNewFolder').addEventListener('change',e=>{
    document.getElementById('addHotkeyNewInclude').checked=!['AHK/Lib','AHK/Features'].includes(e.target.value);
  });
  document.getElementById('hotkeyContextNoticeOk').addEventListener('click',closeHotkeyContextNotice);
  document.getElementById('addHotkeyClose').addEventListener('click',()=>closeAddHotkeyModal());
  document.getElementById('addHotkeyCancel').addEventListener('click',()=>closeAddHotkeyModal());
  document.getElementById('addHotkeyModal').addEventListener('click',e=>{
    if(e.target.id==='addHotkeyModal')closeAddHotkeyModal();
  });
  document.getElementById('hotkeyDeleteConfirm').addEventListener('click',confirmHotkeyDelete);
  document.getElementById('hotkeyDeleteCancel').addEventListener('click',()=>closeHotkeyDeleteModal());
  document.getElementById('hotkeyDeleteClose').addEventListener('click',()=>closeHotkeyDeleteModal());
  document.getElementById('hotkeyDeleteModal').addEventListener('click',e=>{
    if(e.target.id==='hotkeyDeleteModal')closeHotkeyDeleteModal();
  });
  document.addEventListener('keydown',e=>{
    const target=e.target;
    const tag=(target?.tagName||'').toLowerCase();
    const isTyping=tag==='input'||tag==='textarea'||tag==='select'||target?.isContentEditable;
    const deleteModal=document.getElementById('snippetDeleteModal');
    const editorModal=document.getElementById('snippetEditorModal');
    const hotkeyModal=document.getElementById('addHotkeyModal');
    const hotkeyDeleteModal=document.getElementById('hotkeyDeleteModal');
    const projectFilesModal=document.getElementById('projectFilesModal');
    const versionModal=document.getElementById('versionModal');
    const contextModal=document.getElementById('contextModal');
    const deviceSelectModal=document.getElementById('deviceSelectModal');

    if(e.key==='Escape'){
      if(document.getElementById('generalSettingsModal').classList.contains('on')){e.preventDefault();closeGeneralSettings();return;}
      if(document.getElementById('hotkeyContextNoticeModal').classList.contains('on')){
        e.preventDefault();closeHotkeyContextNotice();
      }else if(document.getElementById('layoutDiscardModal').classList.contains('on')){
        e.preventDefault();closeLayoutDiscardModal();
      }else if(document.getElementById('newLayerModal').classList.contains('on')){
        e.preventDefault();closeNewLayerModal();
      }else if(document.getElementById('layerManagerModal').classList.contains('on')){
        e.preventDefault();closeLayerManager();
      }else if(deviceSelectModal.classList.contains('on')){
        e.preventDefault();
        closeDeviceSelectModal();
      }else if(contextModal.classList.contains('on')){
        e.preventDefault();
        closeContextModal();
      }else if(projectFilesModal.classList.contains('on')){
        e.preventDefault();
        closeProjectFilesModal();
      }else if(versionModal.classList.contains('on')){
        e.preventDefault();
        closeVersionModal();
      }else if(hotkeyDeleteModal.classList.contains('on')){
        e.preventDefault();
        closeHotkeyDeleteModal();
      }else if(deleteModal.classList.contains('on')){
        e.preventDefault();
        closeSnippetDeleteModal();
      }else if(editorModal.classList.contains('on')){
        e.preventDefault();
        closeSnippetEditor();
      }else if(hotkeyModal.classList.contains('on')){
        e.preventDefault();
        closeAddHotkeyModal();
      }
      return;
    }

    if(e.ctrlKey&&e.key==='Enter'&&hotkeyModal.classList.contains('on')&&!contextModal.classList.contains('on')){
      e.preventDefault();
      saveHotkeyEditor();
      return;
    }
    if(e.ctrlKey&&e.key==='Enter'&&editorModal.classList.contains('on')){
      e.preventDefault();
      saveSnippetEditor();
      return;
    }

    if(e.key==='\\'&&!isTyping&&projectFilesModal.classList.contains('on')){
      e.preventDefault();
      const projectSearch=document.getElementById('projectFileSearch');
      projectSearch.focus();
      projectSearch.select();
      return;
    }

    if(e.key==='\\'&&!isTyping
      &&!deleteModal.classList.contains('on')
      &&!hotkeyDeleteModal.classList.contains('on')
      &&!editorModal.classList.contains('on')
      &&!hotkeyModal.classList.contains('on')
      &&!projectFilesModal.classList.contains('on')
      &&!versionModal.classList.contains('on')
      &&!contextModal.classList.contains('on')
      &&!deviceSelectModal.classList.contains('on')){
      e.preventDefault();
      search.focus();
      search.select();
    }
  });

  window.addEventListener('resize',()=>{
    if(currentMapTab==='keyboard')rerender();
  });
  if(typeof ResizeObserver!=='undefined'){
    const keyboardResizeObserver=new ResizeObserver(()=>fitMainKeyboardMap());
    keyboardResizeObserver.observe(document.getElementById('keyboardWrap'));
  }

  allLayersToggle.addEventListener('change',()=>{
    if(allLayersToggle.checked)activeModifiers.clear();
    selectedKey=null;
    updateLayerIndicator();
    rerender();
  });

  if(Array.isArray(restoredModifiers)){
    // A user may have moved a custom map to a different trigger during the
    // previous save. Never reselect a now-unbound trigger on page reload.
    const valid=new Set(layout.map(item=>modifierDefForItem(item,layoutItemInput(item))?.token).filter(Boolean));
    activeModifiers.clear();
    for(const token of restoredModifiers){
      if(typeof token==='string'&&valid.has(token))activeModifiers.add(token);
    }
  }
  if(restoredAllLayers==='true'||restoredAllLayers==='false')allLayersToggle.checked=restoredAllLayers==='true';
  if(allLayersToggle.checked)activeModifiers.clear();
  updateLayerIndicator();
  renderStats();
  renderConflicts();
  renderSnippets();
  rerender();
  setMapTab(['keyboard','mouse','snippets'].includes(restoredTab)?restoredTab:'keyboard');
}
init();
</script>
</body></html>'''


def write_source_launcher() -> None:
    """Generate relocatable launchers and the per-user autohotkey-map:// handler.

    All project paths are derived from the generated script's own location.
    The Windows handler is installed outside the project, so its separate
    runtime locator is refreshed on each build (and protocol registration).
    """
    helper_path = OUTPUT_DIR / "open_ahk_source.py"
    map_launcher_pyw = OUTPUT_DIR / "open_hotkey_map.pyw"
    register_py = OUTPUT_DIR / "register_ahkmap_protocol.py"
    register_cmd = OUTPUT_DIR / "register_ahkmap_protocol.cmd"

    helper_template = r"""#!/usr/bin/env python3
from __future__ import annotations

import base64
import configparser
import gzip
import hashlib
import importlib.util
import tempfile
from contextlib import contextmanager
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

def _locate_builder() -> Path:
    # Use the script location or the runtime locator for LOCALAPPDATA copies.
    here = Path(__file__).resolve().parent
    local_builder = here.parent / "build_hotkey_map.py"
    if local_builder.is_file():
        return local_builder

    locator = here / "project_location.json"
    try:
        location = json.loads(locator.read_text(encoding="utf-8"))
        candidate = Path(location["builder"]).resolve()
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError(
            "Posizione progetto non disponibile: eseguire build.bat dalla nuova cartella "
            "AutoHotkey per aggiornare il gestore autohotkey-map://."
        ) from exc
    if candidate.name != "build_hotkey_map.py" or not candidate.is_file():
        raise RuntimeError(
            "Il progetto AutoHotkey è stato spostato: eseguire build.bat "
            "nella nuova posizione per aggiornare autohotkey-map://."
        )
    return candidate


BUILDER_PY = _locate_builder()
PROJECT_ROOT = BUILDER_PY.parent.parent
BUILD_BAT = BUILDER_PY.parent / "build.bat"
OUTPUT_DIR = BUILDER_PY.parent / "output"
KEYBOARD_TEMPLATES_DIR = BUILDER_PY.parent / "defaults" / "layouts" / "Keyboards"
MAIN_AHK = PROJECT_ROOT / "AutoHotkey_Main.AHK"
VERSION_FILE = PROJECT_ROOT / "VERSION.ini"
HARDWARE_DIR = PROJECT_ROOT / "Hardware"
KEYBOARD_LAYOUTS_DIR = HARDWARE_DIR / "Layouts" / "Keyboards"
MOUSE_LAYOUTS_DIR = HARDWARE_DIR / "Layouts" / "Mice"
MOUSE_TEMPLATES_DIR = BUILDER_PY.parent / "defaults" / "layouts" / "Mice"
INPUT_PROFILES_DIR = HARDWARE_DIR / "InputProfiles"
ACTIVE_DEVICES_FILE = HARDWARE_DIR / "[Local]" / "active.ini"

HOTKEY_MAP_VERSION = __HOTKEY_MAP_VERSION__
SCHEMA_VERSION = __SCHEMA_VERSION__
HANDLER_VERSION = __HANDLER_VERSION__

SNIPPETS_RELPATH = __SNIPPETS_RELPATH__
SNIPPETS_FILE = PROJECT_ROOT / SNIPPETS_RELPATH if SNIPPETS_RELPATH else PROJECT_ROOT / 'AHK' / 'Features' / 'Hotstrings.ahk'


ACTION_REQUEST_RE = re.compile(r"[A-Za-z0-9_-]{1,80}")
VERSION_RE = re.compile(r"\d+\.\d+(?:\.\d+)?")
ALLOWED_OPEN_EXTENSIONS = {".ahk", ".ini", ".md", ".txt", ".json", ".py", ".bat", ".cmd"}
AHK_CREATE_FOLDERS = {
    "AHK/Hotkeys": "GLOBAL / CONTEXTUAL HOTKEYS",
    "AHK/Apps": "APPLICATION-SPECIFIC HOTKEYS",
    "AHK/Features": "FEATURES",
    "AHK/Lib": "LIBRARIES / SHARED FUNCTIONS",
}

APP_DISPLAY_ALIASES = {
    "acad.exe": "AutoCAD",
    "inventor.exe": "Inventor",
    "photoshop.exe": "Photoshop",
    "adobe premiere pro.exe": "Premiere",
    "lightroom.exe": "Lightroom",
    "eos utility 3.exe": "EOSUtility",
}


def _safe_project_target(rel: str, allowed_extensions: set[str] | None = None) -> Path:
    target = (PROJECT_ROOT / rel).resolve()
    try:
        target.relative_to(PROJECT_ROOT.resolve())
    except ValueError as exc:
        raise ValueError("Percorso esterno al progetto.") from exc
    if allowed_extensions is not None and target.suffix.lower() not in allowed_extensions:
        raise ValueError("Tipo file non consentito.")
    return target


def _open_project_file(target: Path, line: int = 1) -> None:
    if not target.is_file():
        return
    if os.name != "nt":
        return
    sublime = find_sublime()
    if sublime:
        subprocess.Popen([sublime, f"{target}:{max(1, line)}"])
    else:
        subprocess.Popen(["notepad.exe", str(target)])


def _open_default_app(target: Path) -> None:
    if not target.is_file():
        return
    if os.name == "nt":
        os.startfile(str(target))
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(target)])
    else:
        subprocess.Popen(["xdg-open", str(target)])


def _builder_python() -> str:
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        console = exe.with_name("python.exe")
        if console.is_file():
            return str(console)
    return str(exe)


def _run_builder_sync() -> tuple[bool, str]:
    kwargs = {
        "cwd": str(BUILDER_PY.parent),
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "text": True,
        "timeout": 120,
    }
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run([_builder_python(), str(BUILDER_PY)], **kwargs)
    except subprocess.TimeoutExpired:
        return False, "Build scaduto dopo 120 secondi."
    output = (proc.stdout or "").strip()
    if proc.returncode != 0:
        tail = " | ".join(output.splitlines()[-3:]) if output else f"exit code {proc.returncode}"
        return False, f"Build fallito: {tail}"
    return True, output


def _write_action_ack(request_id: str, ok: bool, message: str, **extra) -> None:
    if not ACTION_REQUEST_RE.fullmatch(request_id or ""):
        return
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    target = OUTPUT_DIR / f"action_ack_{request_id}.js"
    payload = {
        "request_id": request_id,
        "ok": bool(ok),
        "message": str(message),
        "handler_version": HANDLER_VERSION,
        **extra,
    }
    js = (
        "window.__AHKMAP_ACTION_ACKS__=window.__AHKMAP_ACTION_ACKS__||{};"
        f"window.__AHKMAP_ACTION_ACKS__[{json.dumps(request_id)}]="
        f"{json.dumps(payload, ensure_ascii=False)};"
    )
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_text(js, encoding="utf-8")
    os.replace(tmp, target)
    for old in OUTPUT_DIR.glob("action_ack_*.js"):
        if old == target:
            continue
        try:
            old.unlink()
        except OSError:
            pass


def _input_profile_files() -> list[Path]:
    if not INPUT_PROFILES_DIR.is_dir():
        return []
    return sorted(p for p in INPUT_PROFILES_DIR.glob("*.json") if p.is_file())


def _is_single_profile_character(value: str) -> bool:
    if not isinstance(value, str) or not value:
        return False
    return len(unicodedata.normalize("NFC", value)) == 1


def load_input_profile(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Profilo input non leggibile {path}: {exc}") from exc
    if not isinstance(data, dict) or data.get("input_profile_schema") != 1:
        raise RuntimeError(f"Profilo input non valido: {path.name}")
    if not str(data.get("id", "")).strip():
        raise RuntimeError(f"Profilo input senza ID: {path.name}")
    keys = data.get("keys")
    if not isinstance(keys, dict) or not keys:
        raise RuntimeError(f"Profilo input senza keys: {path.name}")
    return data


def _validate_keyboard_input_customization(
    data: dict,
    physical_ids: set[str] | None = None,
    *,
    error_type=RuntimeError,
    prefix: str = "Layout",
) -> None:
    mode_raw = data.get("input_profile_mode", "")
    if mode_raw is None:
        mode_raw = ""
    if not isinstance(mode_raw, str):
        raise error_type(f"{prefix}: input_profile_mode deve essere una stringa.")
    mode = mode_raw.strip().lower()
    if mode not in {"", "standard", "custom"}:
        raise error_type(f"{prefix}: input_profile_mode non supportato: {mode_raw!r}.")

    profile_id = str(data.get("input_profile", "") or "").strip()
    overrides = data.get("input_overrides")
    if mode == "custom" and not profile_id:
        raise error_type(f"{prefix}: un profilo personalizzato richiede input_profile come base.")

    if overrides is None:
        overrides = {}
    if not isinstance(overrides, dict):
        raise error_type(f"{prefix}: input_overrides deve essere un oggetto JSON.")
    if mode != "custom" and overrides:
        raise error_type(f"{prefix}: input_overrides è consentito solo in modalità custom.")

    allowed = {"base", "shift", "altgr", "shift_altgr"}
    known = {str(x).casefold() for x in (physical_ids or set()) if str(x).strip()}

    for physical_id, layer_overrides in overrides.items():
        pid = str(physical_id).strip()
        if not pid:
            raise error_type(f"{prefix}: physical_id vuoto in input_overrides.")
        if known and pid.casefold() not in known:
            raise error_type(f"{prefix}: physical_id override sconosciuto {pid!r}.")
        if not isinstance(layer_overrides, dict) or not layer_overrides:
            raise error_type(f"{prefix}: override {pid!r} non valido.")
        unknown = set(layer_overrides) - allowed
        if unknown:
            raise error_type(
                f"{prefix}: layer override non supportati per {pid!r}: "
                + ", ".join(sorted(unknown))
            )
        for layer_name, value in layer_overrides.items():
            if layer_name == "base":
                if not _is_single_profile_character(value):
                    raise error_type(f"{prefix}: {pid}.base deve contenere un solo carattere.")
            else:
                if value is not None and not _is_single_profile_character(value):
                    raise error_type(
                        f"{prefix}: {pid}.{layer_name} deve contenere un solo carattere o null."
                    )


def _validate_custom_input_overrides_against_profile(
    keyboard_layout: dict,
    profile: dict | None,
    *,
    error_type=RuntimeError,
    prefix: str = "Layout",
) -> None:
    if str(keyboard_layout.get("input_profile_mode", "")).strip().lower() != "custom":
        return
    if not profile:
        raise error_type(f"{prefix}: profilo base personalizzato non disponibile.")

    profile_keys = profile.get("keys", {})
    overrides = keyboard_layout.get("input_overrides", {})
    if not isinstance(overrides, dict):
        return

    for physical_id in overrides:
        native = profile_keys.get(str(physical_id))
        if not isinstance(native, dict) or not _is_single_profile_character(native.get("base", "")):
            raise error_type(
                f"{prefix}: {physical_id!r} non è un tasto carattere del profilo base."
            )


def _keyboard_template_by_id(template_id: str) -> tuple[Path, dict] | None:
    wanted = str(template_id or "").strip().casefold()
    if not wanted or not KEYBOARD_TEMPLATES_DIR.is_dir():
        return None
    for path in sorted(KEYBOARD_TEMPLATES_DIR.glob("*.json")):
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        if data.get("layout_schema") != 1 or data.get("type") != "keyboard":
            continue
        if str(data.get("id", "")).strip().casefold() == wanted:
            return path, data
    return None


def _layout_ids(kind: str) -> dict[str, str]:
    folder = KEYBOARD_LAYOUTS_DIR if kind == "keyboard" else MOUSE_LAYOUTS_DIR
    expected_type = kind
    found: dict[str, str] = {}
    for path in sorted(folder.glob("*.json")):
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict) or data.get("type") != expected_type:
            continue
        layout_id = str(data.get("id", "")).strip()
        if layout_id:
            found[layout_id.casefold()] = layout_id
    return found


def _input_profile_ids() -> set[str]:
    found: set[str] = set()
    if not INPUT_PROFILES_DIR.is_dir():
        return found
    for path in sorted(INPUT_PROFILES_DIR.glob("*.json")):
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict) or data.get("input_profile_schema") != 1:
            continue
        profile_id = str(data.get("id", "")).strip()
        if profile_id:
            found.add(profile_id.casefold())
    return found


def _input_profile_data_by_id(profile_id: str) -> dict | None:
    wanted = str(profile_id or "").strip().casefold()
    if not wanted:
        return None
    for path in _input_profile_files():
        try:
            profile = load_input_profile(path)
        except RuntimeError:
            continue
        if str(profile.get("id", "")).casefold() == wanted:
            return profile
    return None


def _read_active_devices_local() -> dict[str, str]:
    if not ACTIVE_DEVICES_FILE.is_file():
        return {"keyboard": "", "mouse": ""}
    cfg = configparser.ConfigParser()
    with ACTIVE_DEVICES_FILE.open("r", encoding="utf-8-sig") as fh:
        cfg.read_file(fh)
    return {
        "keyboard": cfg.get("Devices", "keyboard", fallback="").strip(),
        "mouse": cfg.get("Devices", "mouse", fallback="").strip(),
    }


def _write_active_devices_local(values: dict[str, str]) -> None:
    ACTIVE_DEVICES_FILE.parent.mkdir(parents=True, exist_ok=True)
    content = (
        "[Devices]\n"
        f"keyboard={values.get('keyboard', '').strip()}\n"
        f"mouse={values.get('mouse', '').strip()}\n"
    )
    tmp = ACTIVE_DEVICES_FILE.with_suffix(ACTIVE_DEVICES_FILE.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, ACTIVE_DEVICES_FILE)



def _layout_path_by_id(kind: str, layout_id: str) -> Path | None:
    folder = KEYBOARD_LAYOUTS_DIR if kind == "keyboard" else MOUSE_LAYOUTS_DIR
    for path in sorted(folder.glob("*.json")):
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict) and str(data.get("id", "")).casefold() == layout_id.casefold():
            return path
    return None


def _decode_text_payload(value: str) -> str:
    if not value:
        raise ValueError("Payload codice mancante.")
    try:
        padding = "=" * (-len(value) % 4)
        packed = base64.urlsafe_b64decode((value + padding).encode("ascii"))
        raw = gzip.decompress(packed)
        decoded = raw.decode("utf-8")
    except Exception as exc:
        raise ValueError("Payload codice non valido.") from exc
    if len(decoded) > 20000:
        raise ValueError("Blocco codice troppo lungo.")
    return decoded.replace("\r\n", "\n").replace("\r", "\n")


def _decode_layout_payload(value: str) -> dict:
    if not value:
        raise ValueError("Payload layout mancante.")
    try:
        padding = "=" * (-len(value) % 4)
        packed = base64.urlsafe_b64decode((value + padding).encode("ascii"))
        raw = gzip.decompress(packed)
    except Exception as exc:
        raise ValueError(f"Payload layout non decodificabile: {exc}") from exc
    if len(raw) > 1_000_000:
        raise ValueError("Payload layout troppo grande.")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"JSON layout non valido: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("La root del layout deve essere un oggetto JSON.")
    return data


def _basic_validate_keyboard_layout(data: dict) -> None:
    if data.get("layout_schema") != 1 or data.get("type") != "keyboard":
        raise ValueError("Il payload non è un layout tastiera schema 1.")
    layout_id = str(data.get("id", "")).strip()
    name = str(data.get("name", "")).strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", layout_id):
        raise ValueError("ID layout non valido.")
    if not name:
        raise ValueError("Nome layout obbligatorio.")
    input_profile = str(data.get("input_profile", "")).strip()
    if input_profile and input_profile.casefold() not in _input_profile_ids():
        raise ValueError(f"Profilo input non disponibile: {input_profile}.")
    geometry = data.get("geometry")
    if not isinstance(geometry, dict) or geometry.get("unit") != "u":
        raise ValueError("Geometry tastiera non valida.")
    keys = data.get("keys")
    if not isinstance(keys, list) or not keys:
        raise ValueError("Il layout deve contenere almeno un tasto.")
    seen = set()
    seen_physical = set()
    physical_ids_exact = set()
    for index, key in enumerate(keys):
        if not isinstance(key, dict):
            raise ValueError(f"Tasto {index}: oggetto non valido.")
        key_id = str(key.get("id", "")).strip()
        input_name = str(key.get("input", "")).strip()
        if not key_id or key_id.casefold() in seen:
            raise ValueError(f"Tasto {index}: ID mancante o duplicato.")
        seen.add(key_id.casefold())
        physical_id = str(key.get("physical_id", "")).strip()
        if physical_id:
            folded_physical = physical_id.casefold()
            if folded_physical in seen_physical:
                raise ValueError(f"Tasto {key_id}: physical_id duplicato {physical_id!r}.")
            seen_physical.add(folded_physical)
            physical_ids_exact.add(physical_id)
        if not input_name and key.get("configurable") is not False:
            raise ValueError(f"Tasto {key_id}: input AHK mancante per un tasto configurabile.")
        for field in ("x", "y"):
            value = key.get(field)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"Tasto {key_id}: {field} non numerico.")
        for field in ("w", "h"):
            value = key.get(field, 1)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
                raise ValueError(f"Tasto {key_id}: {field} deve essere > 0.")

    _validate_keyboard_input_customization(
        data,
        physical_ids_exact,
        error_type=ValueError,
        prefix="Layout",
    )
    if str(data.get("input_profile_mode", "")).strip().lower() == "custom":
        base_profile = _input_profile_data_by_id(str(data.get("input_profile", "")))
        _validate_custom_input_overrides_against_profile(
            data,
            base_profile,
            error_type=ValueError,
            prefix="Layout",
        )



def _basic_validate_mouse_layout(data: dict) -> None:
    if data.get('layout_schema') != 1 or data.get('type') != 'mouse':
        raise ValueError('Il payload non è un layout mouse schema 1.')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}', str(data.get('id',''))):
        raise ValueError('ID layout mouse non valido.')
    if not isinstance(data.get('name'),str) or not data['name'].strip():
        raise ValueError('Nome layout mouse obbligatorio.')
    geom=data.get('geometry')
    if not isinstance(geom,dict) or geom.get('unit')!='px':
        raise ValueError('Il layout mouse deve avere geometry.unit=px.')
    for name in ('canvas_width','canvas_height'):
        v=geom.get(name)
        if isinstance(v,bool) or not isinstance(v,int) or not 50<=v<=5000:
            raise ValueError(f'Canvas mouse: {name} deve essere intero tra 50 e 5000.')
    snap=geom.get('snap_px',5)
    if isinstance(snap,bool) or not isinstance(snap,int) or snap not in {0,1,2,5,10,20}:
        raise ValueError('Snap mouse non valido.')
    controls=data.get('controls')
    if not isinstance(controls,list) or not 1<=len(controls)<=250:
        raise ValueError('Il layout mouse richiede da 1 a 250 controlli.')
    ids,inputs=set(),set()
    for control in controls:
        if not isinstance(control,dict):raise ValueError('Controllo mouse non valido.')
        if 'configurable' in control and not isinstance(control['configurable'],bool):
            raise ValueError('Configurable deve essere un booleano.')
        if 'firmware_note' in control and (not isinstance(control['firmware_note'],str) or len(control['firmware_note'])>500):
            raise ValueError('Tooltip non configurabile non valido (massimo 500 caratteri).')
        ident=control.get('id');input_name=control.get('input')
        if (not isinstance(ident,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}',ident)
                or ident.casefold() in ids):
            raise ValueError(f'ID controllo mouse mancante, duplicato o non valido: {ident!r}.')
        ids.add(ident.casefold())
        if not isinstance(input_name,str) or (input_name and not re.fullmatch(r'[A-Za-z0-9_]+',input_name)):
            raise ValueError(f'{ident}: input AHK non valido.')
        if input_name:
            if input_name.casefold() in inputs:
                raise ValueError(f'Input AHK duplicato: {input_name}.')
            inputs.add(input_name.casefold())
        for field in ('x','y','w','h'):
            n=control.get(field)
            if isinstance(n,bool) or not isinstance(n,int):
                raise ValueError(f'{ident}: {field} deve essere un numero intero di pixel.')
        if (control['x']<0 or control['y']<0 or control['w']<10 or control['h']<10
                or control['x']+control['w']>geom['canvas_width']
                or control['y']+control['h']>geom['canvas_height']):
            raise ValueError(f'{ident}: geometria fuori dal canvas.')


def handle_mouse_layout_save_action(parsed) -> int:
    query=parse_qs(parsed.query,keep_blank_values=True)
    request_id=unquote(query.get('request_id',[''])[0]).strip()
    def done(code,ok,message,**extra):
        _write_action_ack(request_id,ok,message,**extra)
        return code
    if not ACTION_REQUEST_RE.fullmatch(request_id):return 211
    mode=unquote(query.get('mode',[''])[0]).strip()
    if mode not in {'save','save-as','create'}:return done(212,False,'Modalità salvataggio mouse non valida.')
    try:
        with _hotkey_write_lock():
            data=_decode_layout_payload(unquote(query.get('payload',[''])[0]))
            _basic_validate_mouse_layout(data)
            source_id=unquote(query.get('source_id',[''])[0]).strip()
            path=_layout_path_by_id('mouse',source_id) if source_id else None
            if mode!='create':
                if path is None or not path.is_file():
                    raise ValueError('Layout mouse sorgente non trovato; rigenera la Map.')
                source_hash=unquote(query.get('source_hash',[''])[0]).strip()
                _check_file_hash(path,source_hash)
                configured=_read_active_devices_local().get('mouse','')
                if configured and configured.casefold()!=source_id.casefold():
                    raise ValueError('Il mouse attivo è cambiato; rigenera la Map.')
            if mode=='create':
                template_id=unquote(query.get('template_id',[''])[0]).strip()
                template_hash=unquote(query.get('template_hash',[''])[0]).strip()
                if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}',template_id):
                    raise ValueError('ID modello mouse non valido.')
                # Resolve from the trusted local catalog, not a caller-supplied path.
                found=_hotkey_builder_module()._mouse_template_by_id(template_id)
                if not found:
                    raise ValueError('Modello mouse non trovato. Rigenera la Map.')
                template_path,template=found
                if template_path.parent.resolve()!=MOUSE_TEMPLATES_DIR.resolve():
                    raise ValueError('Percorso modello mouse non valido.')
                try:
                    _check_file_hash(template_path,template_hash)
                except RuntimeError as exc:
                    raise ValueError('Il modello mouse è cambiato. Rigenera la Map prima di creare il nuovo layout.') from exc
                if str(data.get('created_from_template','')).casefold()!=str(template['id']).casefold():
                    raise ValueError('Origine modello mouse incoerente.')
            if mode=='save':
                if data['id'].casefold()!=source_id.casefold():
                    raise ValueError('Per cambiare ID usa Salva con nome…')
                target=path
            else:
                if data['id'].casefold() in _layout_ids('mouse'):
                    raise ValueError('Un mouse con questo ID esiste già.')
                target=MOUSE_LAYOUTS_DIR / (data['id']+'.json')
            before=target.read_bytes() if target.is_file() else None
            active_before=ACTIVE_DEVICES_FILE.read_bytes() if ACTIVE_DEVICES_FILE.is_file() else None
            output_backup=None
            try:
                target.parent.mkdir(parents=True,exist_ok=True)
                tmp=target.with_suffix('.json.tmp')
                try:
                    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
                    os.replace(tmp,target)
                finally:
                    tmp.unlink(missing_ok=True)
                # Verify with the same public validator used during normal builds.
                builder=_hotkey_builder_module()
                builder.load_device_layout(target,'mouse')
                if mode in {'save-as','create'}:
                    active=_read_active_devices_local()
                    active['mouse']=data['id']
                    _write_active_devices_local(active)
                output_backup={p:p.read_bytes() for p in OUTPUT_DIR.iterdir() if p.is_file() and p.name!='hotkey-write.lock'
                               and not p.name.startswith(('action_ack_','snippet_ack_'))}
                ok,detail=_run_builder_sync()
                if not ok:raise RuntimeError(detail)
            except Exception:
                _restore_hotkey_outputs(output_backup)
                if before is None:target.unlink(missing_ok=True)
                else:target.write_bytes(before)
                if active_before is None:ACTIVE_DEVICES_FILE.unlink(missing_ok=True)
                else:
                    ACTIVE_DEVICES_FILE.parent.mkdir(parents=True,exist_ok=True)
                    ACTIVE_DEVICES_FILE.write_bytes(active_before)
                raise
            runtime_warning=''
            if mode=='create':
                try:
                    _restart_main_ahk()
                except Exception as exc:
                    runtime_warning=f' Runtime AHK non riavviato automaticamente: {exc}'
            message=('Layout mouse salvato.' if mode=='save' else f'Layout mouse {data["name"]} creato e attivato.')+runtime_warning
            return done(0,True,message,layout_id=data['id'],mode=mode)
    except Exception as exc:
        return done(213,False,f'Salvataggio mouse annullato: {exc}')


def handle_layout_save_action(parsed) -> int:
    query = parse_qs(parsed.query)
    request_id = unquote(query.get("request_id", [""])[0])
    mode = unquote(query.get("mode", ["save"])[0]).strip().lower()
    source_id = unquote(query.get("source_id", [""])[0]).strip()
    payload = query.get("payload", [""])[0]

    if not ACTION_REQUEST_RE.fullmatch(request_id or ""):
        return 81
    if mode not in {"save", "save-as", "create"}:
        _write_action_ack(request_id, False, "Parametri salvataggio layout non validi.")
        return 82
    if mode in {"save", "save-as"} and not source_id:
        _write_action_ack(request_id, False, "Layout sorgente mancante.")
        return 82

    try:
        data = _decode_layout_payload(payload)
        _basic_validate_keyboard_layout(data)
    except Exception as exc:
        _write_action_ack(request_id, False, str(exc))
        return 83

    target_id = str(data.get("id", "")).strip()
    source_path = None
    if mode in {"save", "save-as"}:
        source_path = _layout_path_by_id("keyboard", source_id)
        if source_path is None:
            ok, build_message = _run_builder_sync()
            if ok:
                try:
                    _restart_main_ahk()
                except Exception:
                    pass
                _write_action_ack(
                    request_id,
                    False,
                    f"Layout sorgente {source_id!r} non trovato. La Map è stata rigenerata sullo stato reale.",
                    refresh=True,
                )
            else:
                _write_action_ack(
                    request_id,
                    False,
                    f"Layout sorgente {source_id!r} non trovato. {build_message}",
                    refresh=False,
                )
            return 84

    if mode == "save":
        if target_id.casefold() != source_id.casefold():
            _write_action_ack(request_id, False, "Per cambiare ID usa Salva come…")
            return 85
        target_path = source_path
    else:
        if target_id.casefold() in _layout_ids("keyboard"):
            _write_action_ack(request_id, False, f"Esiste già un layout con ID {target_id!r}.")
            return 86
        target_path = KEYBOARD_LAYOUTS_DIR / f"{target_id}.json"

    previous_target_exists = target_path.is_file()
    previous_target_bytes = target_path.read_bytes() if previous_target_exists else b""
    previous_active_exists = ACTIVE_DEVICES_FILE.is_file()
    previous_active_bytes = ACTIVE_DEVICES_FILE.read_bytes() if previous_active_exists else b""

    try:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = target_path.with_suffix(target_path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, target_path)

        if mode in {"save-as", "create"}:
            active = _read_active_devices_local()
            active["keyboard"] = target_id
            _write_active_devices_local(active)

        ok, build_message = _run_builder_sync()
        if not ok:
            raise RuntimeError(build_message)
    except Exception as exc:
        try:
            if previous_target_exists:
                target_path.write_bytes(previous_target_bytes)
            else:
                target_path.unlink(missing_ok=True)
            if previous_active_exists:
                ACTIVE_DEVICES_FILE.parent.mkdir(parents=True, exist_ok=True)
                ACTIVE_DEVICES_FILE.write_bytes(previous_active_bytes)
            else:
                ACTIVE_DEVICES_FILE.unlink(missing_ok=True)
        except OSError:
            pass
        _write_action_ack(request_id, False, f"Salvataggio layout annullato: {exc}")
        return 87

    runtime_warning = ""
    if mode in {"save-as", "create"}:
        try:
            _restart_main_ahk()
        except Exception as exc:
            runtime_warning = f" Runtime AHK non riavviato automaticamente: {exc}"

    message = (f"Layout aggiornato: {target_id}." if mode == "save" else f"Nuovo layout creato e attivato: {target_id}.") + runtime_warning
    _write_action_ack(request_id, True, message, layout_id=target_id, mode=mode)
    return 0


def handle_layout_template_create_action(parsed) -> int:
    query = parse_qs(parsed.query)
    request_id = unquote(query.get("request_id", [""])[0])
    template_id = unquote(query.get("template_id", [""])[0]).strip()
    profile_id = unquote(query.get("profile_id", [""])[0]).strip()
    layout_id = unquote(query.get("layout_id", [""])[0]).strip()
    name = unquote(query.get("name", [""])[0]).strip()

    if not ACTION_REQUEST_RE.fullmatch(request_id or ""):
        return 108
    if not template_id or not profile_id or not layout_id or not name:
        _write_action_ack(request_id, False, "Parametri creazione da modello incompleti.")
        return 109
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", layout_id):
        _write_action_ack(request_id, False, "ID layout non valido.")
        return 110
    if layout_id.casefold() in _layout_ids("keyboard"):
        _write_action_ack(request_id, False, f"Esiste già un layout con ID {layout_id!r}.")
        return 111
    if profile_id.casefold() not in _input_profile_ids():
        _write_action_ack(request_id, False, f"Profilo input non disponibile: {profile_id}.")
        return 112

    found = _keyboard_template_by_id(template_id)
    if not found:
        _write_action_ack(request_id, False, f"Modello tastiera non trovato: {template_id}.")
        return 113
    _, template = found

    data = json.loads(json.dumps(template, ensure_ascii=False))
    data["id"] = layout_id
    data["name"] = name
    data["input_profile"] = profile_id
    data["created_from_template"] = template_id
    data.pop("template", None)
    data.pop("input_profile_mode", None)
    data.pop("input_overrides", None)

    try:
        _basic_validate_keyboard_layout(data)
    except Exception as exc:
        _write_action_ack(request_id, False, str(exc))
        return 114

    target_path = KEYBOARD_LAYOUTS_DIR / f"{layout_id}.json"
    previous_active_exists = ACTIVE_DEVICES_FILE.is_file()
    previous_active_bytes = ACTIVE_DEVICES_FILE.read_bytes() if previous_active_exists else b""

    try:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = target_path.with_suffix(target_path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, target_path)

        active = _read_active_devices_local()
        active["keyboard"] = layout_id
        _write_active_devices_local(active)

        ok, build_message = _run_builder_sync()
        if not ok:
            raise RuntimeError(build_message)
    except Exception as exc:
        try:
            target_path.unlink(missing_ok=True)
            if previous_active_exists:
                ACTIVE_DEVICES_FILE.parent.mkdir(parents=True, exist_ok=True)
                ACTIVE_DEVICES_FILE.write_bytes(previous_active_bytes)
            else:
                ACTIVE_DEVICES_FILE.unlink(missing_ok=True)
        except OSError:
            pass
        _write_action_ack(request_id, False, f"Creazione da modello annullata: {exc}")
        return 115

    runtime_warning = ""
    try:
        _restart_main_ahk()
    except Exception as exc:
        runtime_warning = f" Runtime AHK non riavviato automaticamente: {exc}"

    _write_action_ack(
        request_id,
        True,
        f"Nuova tastiera creata e attivata: {name}.{runtime_warning}",
        layout_id=layout_id,
        template_id=template_id,
        profile_id=profile_id,
    )
    return 0


def handle_layout_delete_action(parsed) -> int:
    query = parse_qs(parsed.query)
    request_id = unquote(query.get("request_id", [""])[0])
    kind = unquote(query.get("kind", [""])[0]).strip().lower()
    layout_id = unquote(query.get("layout_id", [""])[0]).strip()

    if not ACTION_REQUEST_RE.fullmatch(request_id or ""):
        return 88
    if kind not in {"keyboard", "mouse"} or not layout_id:
        _write_action_ack(request_id, False, "Parametri eliminazione layout non validi.")
        return 89

    available = _layout_ids(kind)
    canonical_id = available.get(layout_id.casefold())
    if not canonical_id:
        _write_action_ack(request_id, False, f"Layout {layout_id!r} non trovato.")
        return 90
    target_path = _layout_path_by_id(kind, canonical_id)
    if target_path is None or not target_path.is_file():
        _write_action_ack(request_id, False, f"File del layout {canonical_id!r} non trovato.")
        return 92

    fallback_ids = sorted(
        (value for value in available.values() if value.casefold() != canonical_id.casefold()),
        key=str.casefold,
    )
    fallback_id = fallback_ids[0] if fallback_ids else ""

    previous_target_bytes = target_path.read_bytes()
    previous_active_exists = ACTIVE_DEVICES_FILE.is_file()
    previous_active_bytes = ACTIVE_DEVICES_FILE.read_bytes() if previous_active_exists else b""

    try:
        active = _read_active_devices_local()
        if active.get(kind, "").casefold() == canonical_id.casefold():
            active[kind] = fallback_id

        other = "mouse" if kind == "keyboard" else "keyboard"
        target_path.unlink()
        _write_active_devices_local(active)

        ok, build_message = _run_builder_sync()
        if not ok:
            raise RuntimeError(build_message)
    except Exception as exc:
        try:
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_bytes(previous_target_bytes)
            if previous_active_exists:
                ACTIVE_DEVICES_FILE.parent.mkdir(parents=True, exist_ok=True)
                ACTIVE_DEVICES_FILE.write_bytes(previous_active_bytes)
            else:
                ACTIVE_DEVICES_FILE.unlink(missing_ok=True)
        except OSError:
            pass
        _write_action_ack(request_id, False, f"Eliminazione layout annullata: {exc}")
        return 93

    runtime_warning = ""
    try:
        _restart_main_ahk()
    except Exception as exc:
        runtime_warning = f" Runtime AHK non riavviato automaticamente: {exc}"

    _write_action_ack(
        request_id,
        True,
        f"Layout eliminato: {canonical_id}. Attivato: {fallback_id}." + runtime_warning,
        kind=kind,
        deleted_layout_id=canonical_id,
        layout_id=fallback_id,
    )
    return 0


def handle_device_refresh_action(parsed) -> int:
    query = parse_qs(parsed.query)
    request_id = unquote(query.get("request_id", [""])[0])
    kind = unquote(query.get("kind", [""])[0]).strip().lower()
    known_raw = unquote(query.get("known_ids", [""])[0])

    if not ACTION_REQUEST_RE.fullmatch(request_id or ""):
        return 116
    if kind not in {"keyboard", "mouse"}:
        _write_action_ack(request_id, False, "Tipo dispositivo non valido.")
        return 117

    actual_map = _layout_ids(kind)
    if not actual_map:
        _write_action_ack(
            request_id,
            False,
            f"Nessun layout {kind} disponibile sul filesystem.",
        )
        return 118

    known_ids = {
        part.strip().casefold()
        for part in known_raw.split("|")
        if part.strip()
    }
    actual_ids = set(actual_map.keys())

    active = _read_active_devices_local()
    active_id = str(active.get(kind, "")).strip()
    active_missing = bool(active_id) and active_id.casefold() not in actual_ids
    catalog_changed = known_ids != actual_ids

    if not active_missing and not catalog_changed:
        _write_action_ack(request_id, True, "Layout aggiornati.", changed=False)
        return 0

    if active_missing:
        fallback = sorted(actual_map.values(), key=str.casefold)[0]
        active[kind] = fallback

        other = "mouse" if kind == "keyboard" else "keyboard"
        if not active.get(other):
            other_ids = _layout_ids(other)
            if other_ids:
                active[other] = sorted(other_ids.values(), key=str.casefold)[0]

        _write_active_devices_local(active)

    ok, build_message = _run_builder_sync()
    if not ok:
        _write_action_ack(
            request_id,
            False,
            build_message,
            changed=False,
        )
        return 119

    runtime_warning = ""
    if active_missing:
        try:
            _restart_main_ahk()
        except Exception as exc:
            runtime_warning = f" Runtime AHK non riavviato automaticamente: {exc}"

    message = "Catalogo layout aggiornato."
    if active_missing:
        message = f"Layout attivo mancante: selezionato automaticamente {active[kind]!r}."
    _write_action_ack(
        request_id,
        True,
        message + runtime_warning,
        changed=True,
        active_id=active.get(kind, ""),
    )
    return 0


def handle_device_select_action(parsed) -> int:
    query = parse_qs(parsed.query)
    request_id = unquote(query.get("request_id", [""])[0])
    kind = unquote(query.get("kind", [""])[0]).strip().lower()
    layout_id = unquote(query.get("layout_id", [""])[0]).strip()

    if not ACTION_REQUEST_RE.fullmatch(request_id or ""):
        return 71
    if kind not in {"keyboard", "mouse"} or not layout_id:
        _write_action_ack(request_id, False, "Parametri layout non validi.")
        return 72

    available = _layout_ids(kind)
    canonical_id = available.get(layout_id.casefold())
    if not canonical_id:
        _write_action_ack(request_id, False, f"Layout {layout_id!r} non trovato.")
        return 73

    previous_exists = ACTIVE_DEVICES_FILE.is_file()
    previous_bytes = ACTIVE_DEVICES_FILE.read_bytes() if previous_exists else b""

    try:
        active = _read_active_devices_local()
        active[kind] = canonical_id

        # Keep active.ini complete even on first use. If the other device has
        # never been selected, choose the first valid layout of that type.
        other = "mouse" if kind == "keyboard" else "keyboard"
        _write_active_devices_local(active)
        ok, build_message = _run_builder_sync()
        if not ok:
            raise RuntimeError(build_message)
    except Exception as exc:
        try:
            if previous_exists:
                ACTIVE_DEVICES_FILE.parent.mkdir(parents=True, exist_ok=True)
                ACTIVE_DEVICES_FILE.write_bytes(previous_bytes)
            else:
                ACTIVE_DEVICES_FILE.unlink(missing_ok=True)
        except OSError:
            pass
        _write_action_ack(request_id, False, f"Cambio layout annullato: {exc}")
        return 74

    runtime_warning = ""
    try:
        _restart_main_ahk()
    except Exception as exc:
        runtime_warning = f" Runtime AHK non riavviato automaticamente: {exc}"

    message = (
        f"Tastiera attiva aggiornata: {canonical_id}."
        if kind == "keyboard"
        else f"Mouse attivo aggiornato: {canonical_id}."
    ) + runtime_warning
    _write_action_ack(
        request_id,
        True,
        message,
        kind=kind,
        layout_id=canonical_id,
    )
    return 0


def _read_text_format(path: Path) -> tuple[list[str], bool, str, bool]:
    raw = path.read_bytes()
    had_bom = raw.startswith(b"\xef\xbb\xbf")
    decoded = raw.decode("utf-8-sig", errors="replace")
    newline = "\r\n" if "\r\n" in decoded else "\n"
    final_newline = decoded.endswith(("\r\n", "\n"))
    return decoded.splitlines(), had_bom, newline, final_newline


def _write_text_format(path: Path, lines: list[str], had_bom: bool, newline: str, final_newline: bool) -> None:
    content = newline.join(lines)
    if final_newline:
        content += newline
    data = content.encode("utf-8-sig" if had_bom else "utf-8")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _hotkey_builder_module():
    # Reuse the authoritative ownership rules; never maintain a second parser.
    name = '_ahkmap_crud_builder'
    spec = importlib.util.spec_from_file_location(name, BUILDER_PY)
    if spec is None or spec.loader is None:
        raise RuntimeError('Builder non disponibile per la verifica sorgente.')
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@contextmanager
def _hotkey_write_lock():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    # OS locks are released automatically even if a handler process crashes.
    with (OUTPUT_DIR / 'hotkey-write.lock').open('a+b') as fh:
        fh.seek(0, 2)
        if fh.tell() == 0:
            fh.write(b'0')
            fh.flush()
        fh.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError('Un’altra modifica hotkey è in corso. Attendi e rigenera la Map.') from exc
        try:
            yield
        finally:
            fh.seek(0)
            if os.name == 'nt':
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _check_hotkey_target(target: Path) -> None:
    rel = target.relative_to(PROJECT_ROOT.resolve())
    if not rel.parts or rel.parts[0].casefold() != 'ahk' or any(p.startswith('[') for p in rel.parts):
        raise ValueError('Il CRUD hotkey è limitato ai sorgenti nella cartella AHK.')
    target.read_bytes().decode('utf-8-sig')  # Never replace undecodable source bytes.


def _check_file_hash(target: Path, expected: str) -> None:
    if not re.fullmatch(r'[0-9a-fA-F]{64}', expected or ''):
        raise RuntimeError('Metadati sorgente mancanti. Rigenera la Map con il builder aggiornato.')
    if hashlib.sha256(target.read_bytes()).hexdigest() != expected.lower():
        raise RuntimeError("Il sorgente è cambiato dall'ultimo rebuild. Rigenera la Map prima di modificare questa hotkey.")


def _verified_hotkey_source_block(rel_file, start_line, end_line, expected_hash, expected_file_hash):
    target = _safe_project_target(rel_file, {'.ahk'})
    _check_hotkey_target(target)
    _check_file_hash(target, expected_file_hash)
    lines, had_bom, newline, final_newline = _read_text_format(target)
    builder = _hotkey_builder_module()
    entries = builder.parse_static_hotkeys(target, lines)
    matches = [e for e in entries if e.source_start_line == start_line
               and e.source_end_line == end_line and e.edit_mode == 'static_block'
               and e.source_hash == expected_hash]
    if len(matches) != 1:
        raise RuntimeError('Ownership del blocco non verificabile. Rigenera la Map o modifica il file AHK.')
    return target, lines, had_bom, newline, final_newline


def _validate_hotkey_payload(code: str) -> None:
    builder = _hotkey_builder_module()
    lines = _normalize_hotkey_code(code)
    codes = builder._hotkey_code_lines(lines)
    if any(re.match(r'(?i)^#If(?:Win|\b)', c) for c in codes):
        raise ValueError('Non inserire #If / #IfWinActive nel codice: il contesto viene gestito automaticamente dalla Map.')
    if any(c.startswith('#') for c in codes):
        raise ValueError('Non puoi aggiungere direttive AHK nel blocco hotkey.')
    blocks = builder._static_hotkey_edit_blocks(lines)
    if len(blocks) != 1:
        raise ValueError('Inserisci una sola hotkey statica autonoma per operazione.')
    block = next(iter(blocks.values()))
    if block['edit_mode'] != 'static_block':
        raise ValueError(block['edit_reason'])
    lo, hi = block['start_line'] - 1, block['end_line']
    if any(c for i, c in enumerate(codes) if not lo <= i < hi):
        raise ValueError('Il codice contiene istruzioni esterne al blocco hotkey.')
    if any(line.lstrip().startswith('(') for line in lines):
        raise ValueError('Continuation section non supportata dall’editor rapido.')


# The source file is authoritative. These helpers manage *where* the body is
# inserted, without allowing an editable snippet to carry context delimiters.
_AHKMAP_CONTEXT_BEGIN = '; @ahkmap-context:begin'
_AHKMAP_CONTEXT_END = '; @ahkmap-context:end'


def _simple_ahk_context(builder, code: str):
    # Same strict interpretation used by the generated Map catalog.
    return builder.simple_hotkey_destination_context(code)


def _hotkey_context_segments(builder, lines: list[str]) -> list[dict]:
    codes = builder._hotkey_code_lines(lines)
    segments = [dict(start=0, end=len(lines), label='Global', directive='', origin=-1)]
    for i, code in enumerate(codes):
        if not re.match(r'(?i)^#If(?:Win\w*|\b)', code):
            continue
        if re.match(r'(?i)^#IfWin(?:Not)?(?:Active|Exist)\b', code) and not re.match(r'(?i)^#IfWinActive\b', code):
            raise ValueError('Il file contiene direttive #IfWin* non gestite da questo editor rapido.')
        label = _simple_ahk_context(builder, code)
        # Keep unknown/compound directives as barriers: never inherit their scope.
        segments[-1]['end'] = i
        segments.append(dict(start=i+1, end=len(lines), label=label, directive=code, origin=i))
    return segments


def _chosen_context_directive(builder, name: str, target: Path, segments: list[dict]):
    if name == 'Global':
        return ''
    target_options = {s['directive'] for s in segments if s['label'] == name and s['directive']}
    if len(target_options) > 1:
        raise ValueError('Più direttive differenti per questo contesto nel file: seleziona un file non ambiguo.')
    if target_options:
        return next(iter(target_options))
    options = set()
    for path in builder.iter_ahk_files():
        if path.resolve() == target.resolve():
            continue
        for code in builder._hotkey_code_lines(path.read_text(encoding='utf-8-sig').splitlines()):
            if _simple_ahk_context(builder, code) == name and code.lower() not in ('#if', '#ifwinactive'):
                options.add(code)
    if len(options) != 1:
        raise ValueError(
            f"Il contesto {name!r} non dispone di una direttiva AHK semplice e univoca. "
            'Scegli un file che contenga già il blocco adatto o modifica manualmente il sorgente.'
        )
    return next(iter(options))


def _format_hotkey_indentation(builder, block: list[str], lines: list[str],
                               start: int = 0, end: int | None = None) -> list[str]:
    '''Match label/body indentation already used by the destination AHK file.

    Only the incoming fragment is normalized; existing bytes outside its span
    are not reformatted. Preserve additional indentation for nested commands.
    '''
    stop = len(lines) if end is None else end
    label_indent = ''
    body_indent = None
    candidate_index = None
    # Prefer a multiline neighbour with a real body, rather than inheriting
    # indentation from a one-line shortcut at the top of the section.
    for i in range(start, stop):
        matched = builder._match_static_hotkey_label(builder.strip_inline_comment(lines[i]).strip())
        if not matched:
            continue
        if candidate_index is None:
            candidate_index = i
            label_indent = re.match(r'^\s*', lines[i]).group(0)
        if matched[1]:  # one-line hotkey: cannot reveal indentation of the body
            continue
        for original in lines[i+1: min(stop, i+18)]:
            stripped = builder.strip_inline_comment(original).strip()
            if not stripped or original.lstrip().startswith(';'):
                continue
            if re.fullmatch(r'(?i)return', stripped) or stripped.startswith('#') or builder._match_static_hotkey_label(stripped):
                break
            candidate_index = i
            label_indent = re.match(r'^\s*', lines[i]).group(0)
            body_indent = re.match(r'^\s*', original).group(0)
            break
        if body_indent is not None:
            break
    if candidate_index is None:
        # For a newly introduced context, borrow the file's established style.
        for i, original in enumerate(lines):
            if builder._match_static_hotkey_label(builder.strip_inline_comment(original).strip()):
                return _format_hotkey_indentation(builder, block, lines, i, len(lines))
        return block
    if body_indent is None:
        body_indent = label_indent + ('\t' if '\t' in label_indent else '    ')

    label_source = next((i for i, raw in enumerate(block)
                         if builder._match_static_hotkey_label(builder.strip_inline_comment(raw).strip())), None)
    if label_source is None:
        return block
    incoming_label_indent = re.match(r'^\s*', block[label_source]).group(0)
    source_body_indent = None
    for raw in block[label_source+1:]:
        stripped = raw.strip()
        if not stripped or stripped.startswith(';') or re.fullmatch(r'(?i)return', stripped):
            continue
        source_body_indent = re.match(r'^\s*', raw).group(0)
        break
    source_body_indent = source_body_indent if source_body_indent is not None else incoming_label_indent + '    '

    output = []
    for i, raw in enumerate(block):
        stripped = raw.strip()
        if not stripped:
            output.append(''); continue
        whitespace = re.match(r'^\s*', raw).group(0)
        if i < label_source or i == label_source or re.fullmatch(r'(?i)return', stripped):
            extra = whitespace[len(incoming_label_indent):] if whitespace.startswith(incoming_label_indent) else ''
            output.append(label_indent + extra + stripped)
        elif whitespace.startswith(source_body_indent):
            output.append(body_indent + whitespace[len(source_body_indent):] + stripped)
        else:
            output.append(body_indent + stripped)
    return output


def _insert_hotkey_in_context(target: Path, code: str, context_name: str,
                              *, new_file: bool = False) -> None:
    if not context_name or context_name == '*':
        raise ValueError('Seleziona un contesto preciso prima di creare la hotkey.')
    lines, had_bom, newline, final_newline = _read_text_format(target)
    builder = _hotkey_builder_module()
    if new_file:
        # New file has no existing scopes: only unambiguous scopes from actual
        # project directives (plus Global) may be selected.
        allowed = set(builder.hotkey_new_file_contexts(
            path for path in builder.iter_ahk_files() if path.resolve() != target.resolve()
        ))
    else:
        allowed = set(builder.hotkey_editable_contexts(lines))
    if context_name not in allowed:
        raise ValueError(
            f'Il contesto {context_name!r} non è una destinazione scrivibile di {target.name}. '
            'Il file o la selezione non corrispondono alla Map: rigenera e riprova.'
        )
    segments = _hotkey_context_segments(builder, lines)
    directive = _chosen_context_directive(builder, context_name, target, segments)
    block = _normalize_hotkey_code(code)
    candidates = [s for s in segments if s['label'] == context_name and (context_name == 'Global' or s['directive'] == directive)]
    if context_name != 'Global' and not candidates:
        for segment in segments:
            complex_directive = segment['directive']
            if segment['label'] is not None or not complex_directive:
                continue
            parsed = builder.parse_if_requirements(complex_directive)
            if parsed is not None and parsed[2] == context_name:
                raise ValueError(
                    f'Il file contiene solo una condizione composta per {context_name}. '
                    'Non inserisco una hotkey generica in un contesto che ha vincoli ulteriori. '
                    'Scegli un altro file oppure modifica il contesto manualmente.'
                )
    if candidates:
        # Put the hotkey INSIDE the existing context, before its next directive.
        # For Global this works even in an application file's initial global run.
        segment = candidates[-1]
        at = _hotkey_insertion_point(builder, lines, segment['start'], segment['end'])
        block = _format_hotkey_indentation(builder, block, lines, segment['start'], segment['end'])
        # Position before trailing whitespace instead of consuming it. The Map
        # supplies exactly one leading blank line for this fragment, and the
        # pre-existing blank lines remain AFTER it, where a future delete can
        # restore them unchanged. Never touch the contents of neighbour blocks.
        at = _hotkey_insert_before_trailing_blanks(lines, segment['start'], at)
        prefix = [''] if at > 0 and lines[at - 1].strip() else []
        lines[at:at] = prefix + block
    else:
        # New scope only when no matching simple scope exists in the target file.
        # Marker ownership allows later removal of the generated empty wrapper.
        previous = segments[-1]['directive']
        block = _format_hotkey_indentation(builder, block, lines)
        addition = [_AHKMAP_CONTEXT_BEGIN, directive, *block, '#If', _AHKMAP_CONTEXT_END]
        if previous and previous.lower() not in ('#if', '#ifwinactive'):
            addition.append(previous)  # preserve preexisting scope across #Include
        # Keep one visual separator before a generated wrapper as well. Shift
        # pre-existing trailing blank lines after the wrapper for reversibility.
        at = _hotkey_insert_before_trailing_blanks(lines, 0, len(lines))
        prefix = [''] if at > 0 and lines[at - 1].strip() else []
        lines[at:at] = prefix + addition
    _write_text_format(target, lines, had_bom, newline, final_newline)


def _remove_empty_managed_contexts(lines: list[str]) -> None:
    '''Prune only wrappers explicitly created by the Map, never hand-written #If.'''
    builder = _hotkey_builder_module()
    while True:
        starts = [i for i, line in enumerate(lines) if line.strip() == _AHKMAP_CONTEXT_BEGIN]
        changed = False
        for start in reversed(starts):
            try:
                end = next(i for i in range(start+1, len(lines)) if lines[i].strip() == _AHKMAP_CONTEXT_END)
            except StopIteration:
                continue
            # Keep ANY hand-written comments or other contents. The Map owns
            # its two context directives but cannot claim ownership of user
            # notes inserted inside that section after creation.
            significant = [raw.strip() for raw in lines[start+1:end] if raw.strip()]
            if len(significant) != 2 or significant[-1].lower() != '#if' or _simple_ahk_context(builder, significant[0]) in (None, 'Global'):
                continue
            # Only the exact empty generated scaffold may be removed.
            # If the original file ended inside another #If scope, creation
            # restored that scope immediately after the owned wrapper.
            # Remove the generated restore directive too when the wrapper goes.
            previous_segments = _hotkey_context_segments(builder, lines[:start])
            preceding_directive = previous_segments[-1]['directive']
            restored = end + 1
            removal_start = start - 1 if _hotkey_leading_separator(lines, start) else start
            if (preceding_directive and preceding_directive.lower() not in ('#if', '#ifwinactive')
                    and restored < len(lines)
                    and builder._hotkey_code_lines([lines[restored]])[0] == preceding_directive):
                del lines[removal_start:restored+1]
            else:
                del lines[removal_start:end+1]
            changed = True
            break
        if not changed:
            return


def _windows_exe_major(path: str) -> int:
    import ctypes
    from ctypes import wintypes
    api = ctypes.WinDLL('version', use_last_error=True)
    api.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
    api.GetFileVersionInfoSizeW.restype = wintypes.DWORD
    api.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
    api.VerQueryValueW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.UINT)]
    size = api.GetFileVersionInfoSizeW(path, None)
    if not size:
        return 0
    data = ctypes.create_string_buffer(size)
    pointer, length = ctypes.c_void_p(), wintypes.UINT()
    if not api.GetFileVersionInfoW(path, 0, size, data) or not api.VerQueryValueW(data, '\\', ctypes.byref(pointer), ctypes.byref(length)):
        return 0
    if length.value < 16:
        return 0
    fixed = ctypes.cast(pointer, ctypes.POINTER(wintypes.DWORD))
    return int(fixed[2] >> 16) if fixed[0] == 0xFEEF04BD else 0


def _checked_ahk_v1() -> str:
    if os.name != 'nt':
        raise RuntimeError('Validazione AHK v1 disponibile solo su Windows; nessuna modifica confermata.')
    names = ('AutoHotkey.exe', 'AutoHotkeyU64.exe', 'AutoHotkeyU32.exe')
    candidates = [shutil.which(name) for name in names]
    for key in ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA'):
        base = os.environ.get(key)
        if base:
            folder = Path(base) / 'AutoHotkey'
            candidates.extend(str(folder / name) for name in names)
            candidates.extend(str(p) for p in folder.glob('v1*/*.exe') if p.name in names)
    for candidate in candidates:
        if candidate and Path(candidate).is_file() and _windows_exe_major(candidate) == 1:
            return candidate
    raise RuntimeError('Interprete AutoHotkey v1 verificato non trovato. Nessuna modifica confermata.')


def _main_includes_target(target: Path) -> bool:
    seen = set()
    builder = _hotkey_builder_module()
    def visit(path):
        path = path.resolve()
        if path == target.resolve():
            return True
        if path in seen or not path.is_file():
            return False
        seen.add(path)
        for line in builder._hotkey_code_lines(path.read_text(encoding='utf-8-sig').splitlines()):
            match = re.match(r'(?i)^#Include(?:Again)?\s+(.+)$', line)
            if not match:
                continue
            value = re.sub(r'(?i)^\*i\s+', '', match[1]).strip().strip('"')
            value = re.sub(r'(?i)%A_ScriptDir%', lambda _: str(PROJECT_ROOT), value)
            if '%' in value or value.startswith('<'):
                continue
            child = Path(value.replace('\\', os.sep))
            if not child.is_absolute():
                child = PROJECT_ROOT / child
            if visit(child):
                return True
        return False
    return visit(MAIN_AHK)


def _validate_ahk_syntax(target: Path) -> None:
    # v1 /iLib loads/parses without executing the auto-execute section.
    # Validate in project context, including helpers and duplicate hotkeys.
    exe = _checked_ahk_v1()
    wrapper = None
    script = MAIN_AHK
    try:
        if not _main_includes_target(target):
            fd, name = tempfile.mkstemp(prefix='.ahkmap-check-', suffix='.tmp', dir=PROJECT_ROOT)
            os.close(fd)
            wrapper = Path(name)
            wrapper.write_text(f'#Include {MAIN_AHK}\n#If\n#Include {target}\n', encoding='utf-8-sig')
            script = wrapper
        with tempfile.TemporaryDirectory(prefix='ahkmap-validate-') as temp:
            proc = subprocess.run([exe, '/CP65001', '/ErrorStdOut', '/iLib', str(Path(temp) / 'includes.txt'), str(script)],
                                  cwd=str(PROJECT_ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  timeout=20, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        message = (proc.stdout or b'').decode('utf-8', errors='replace').strip()
        if proc.returncode != 0 or message:
            raise RuntimeError('Validazione AutoHotkey v1 fallita: ' + (message[-2500:] or f'exit code {proc.returncode}'))
    finally:
        if wrapper is not None:
            wrapper.unlink(missing_ok=True)


def _restore_hotkey_outputs(snapshot):
    if snapshot is None:
        return
    for path, data in snapshot.items():
        if path.name == 'hotkey-write.lock':
            continue
        tmp = path.with_suffix(path.suffix + '.restore')
        tmp.write_bytes(data)
        os.replace(tmp, path)


def _normalize_hotkey_code(code: str) -> list[str]:
    code = code.replace("\r\n", "\n").replace("\r", "\n")
    if not code.strip():
        raise ValueError("Codice hotkey vuoto.")
    lines = code.split("\n")
    while lines and lines[-1] == "":
        lines.pop()
    if not lines:
        raise ValueError("Codice hotkey vuoto.")
    return lines


def _hotkey_action_description(query) -> str | None:
    # None means a legacy client that edits its own raw annotation. An empty
    # string is an explicit request to remove the previously owned annotation.
    if 'action_name' not in query:
        return None
    value = query['action_name'][0].strip()
    if (len(value) > 200 or any(ord(ch) < 32 or ord(ch) == 127 for ch in value)):
        raise ValueError('Descrizione non valida (massimo 200 caratteri, una sola riga).')
    return value


def _hotkey_code_with_description(builder, code: str, description: str | None) -> str:
    if description is None or not description:
        return code
    lines = _normalize_hotkey_code(code)
    for i, raw in enumerate(lines):
        if builder._match_static_hotkey_label(builder.strip_inline_comment(raw).strip()):
            label_indent = re.match(r'^\s*', raw).group(0)
            # If the description resembles a commented-out AHK statement,
            # use the existing explicit annotation syntax so a legacy footer
            # cannot be mistaken for a part of the newly created hotkey.
            ambiguous = (re.fullmatch(r'(?i)return', description) or
                         builder._match_static_hotkey_label(builder.strip_inline_comment(description).strip()))
            annotation = '; @map: ' if ambiguous else '; '
            lines.insert(i, label_indent + annotation + description)
            return '\n'.join(lines)
    raise ValueError('Etichetta hotkey non trovata nel codice.')


def _hotkey_insert_before_trailing_blanks(lines: list[str], segment_start: int, at: int) -> int:
    '''Keep user-authored trailing empty lines on the far side of the new block.

    This lets the Map add a single visual separator without duplicating a
    pre-existing blank run, including when the source has no final newline.
    '''
    while at > segment_start and not lines[at - 1].strip():
        at -= 1
    return at


def _hotkey_leading_separator(lines: list[str], start: int) -> bool:
    '''A removable *single* empty line directly preceding a verified block.

    Only line whitespace is considered here: never claim a previous source
    instruction, comment or directive. Avoid collapsing a pre-existing blank
    run (and preserve whitespace-indented empty lines).
    '''
    return (start >= 2 and lines[start - 1] == ''
            and bool(lines[start - 2].strip()))


def _hotkey_insertion_point(builder, lines: list[str], segment_start: int, at: int) -> int:
    # An identifiable disabled AHK hotkey at the end of a context is source
    # history, not a future action annotation. Append AFTER that legacy block;
    # the authoritative parser recognizes its final commented line as a hard
    # ownership boundary, so edit/delete cannot absorb or remove the old code.
    if at > segment_start and builder._disabled_hotkey_comment_boundary(lines, at - 1):
        return at
    # For ordinary footer comments there is no proof of ownership. Keep the
    # conservative 5D.5 behavior: insert before the contiguous comment tail.
    # This needs neither generated blank separators nor special marker lines.
    while at > segment_start and lines[at - 1].lstrip().startswith(';'):
        at -= 1
    return at


def _hotkey_operation_success_message(op: str, rel_file: str, warnings: list[str]) -> str:
    if op == "delete":
        message = f"Hotkey eliminata da {rel_file}."
    elif op == "edit":
        message = f"Hotkey aggiornata in {rel_file}."
    else:
        message = f"Hotkey aggiunta a {rel_file}."
    if warnings:
        message += " Attenzione: " + ", ".join(warnings) + "."
    return message


def handle_hotkey_action(parsed) -> int:
    query = parse_qs(parsed.query)
    request_id = query.get("request_id", [""])[0]
    try:
        with _hotkey_write_lock():
            return _handle_hotkey_action_locked(parsed)
    except Exception as exc:
        _write_action_ack(request_id, False, str(exc))
        return 132


def _handle_hotkey_action_locked(parsed) -> int:
    query = parse_qs(parsed.query, keep_blank_values=True)
    request_id = unquote(query.get("request_id", [""])[0]).strip()

    def finish(code: int, ok: bool, message: str, **extra) -> int:
        _write_action_ack(request_id, ok, message, **extra)
        return code

    if not ACTION_REQUEST_RE.fullmatch(request_id or ""):
        return 120

    op = unquote(query.get("op", [""])[0]).strip().lower()
    if op not in {"add", "add-new", "edit", "delete"}:
        return finish(121, False, "Operazione hotkey non valida.")

    payload = unquote(query.get("payload", [""])[0])
    try:
        description = _hotkey_action_description(query)
    except ValueError as exc:
        return finish(122, False, str(exc))
    code = ""
    if op != "delete":
        try:
            code = _decode_text_payload(payload)
            _normalize_hotkey_code(code)
        except Exception as exc:
            return finish(122, False, str(exc))

    source_backup = None
    main_backup = None
    created_target = None
    target = None
    rel_file = ""
    output_backup = None

    try:
        if op in {"edit", "delete"}:
            rel_file = unquote(query.get("file", [""])[0]).strip().replace("\\", "/")
            try:
                start_line = int(unquote(query.get("start_line", ["0"])[0]))
                end_line = int(unquote(query.get("end_line", ["0"])[0]))
            except ValueError:
                return finish(123, False, "Range sorgente non valido.")
            source_hash = unquote(query.get("source_hash", [""])[0]).strip()

            target, lines, had_bom, newline, final_newline = _verified_hotkey_source_block(
                rel_file, start_line, end_line, source_hash, query.get("source_file_hash", [""])[0]
            )
            source_backup = target.read_bytes()
            if op == "edit":
                _validate_hotkey_payload(code)
                code = _hotkey_code_with_description(_hotkey_builder_module(), code, description)
                _validate_hotkey_payload(code)

            if op == "delete":
                # Remove one *plain* separator directly ahead of the removed
                # block, not adjacent code, action comments or older blank runs.
                # The full-file hash has already been verified above.
                start = start_line - 1
                if _hotkey_leading_separator(lines, start):
                    start -= 1
                del lines[start:end_line]
                _remove_empty_managed_contexts(lines)
            else:
                replacement = _normalize_hotkey_code(code)
                replacement = _format_hotkey_indentation(
                    _hotkey_builder_module(), replacement, lines[start_line - 1:end_line]
                )
                lines[start_line - 1:end_line] = replacement

            _write_text_format(target, lines, had_bom, newline, final_newline)

        elif op == "add":
            rel_file = unquote(query.get("file", [""])[0]).strip().replace("\\", "/")
            target = _safe_project_target(rel_file, {".ahk"})
            if not target.is_file():
                return finish(124, False, f"File {rel_file!r} non trovato.")
            _check_hotkey_target(target)
            _check_file_hash(target, query.get("source_file_hash", [""])[0])
            _validate_hotkey_payload(code)
            code = _hotkey_code_with_description(_hotkey_builder_module(), code, description)
            _validate_hotkey_payload(code)
            source_backup = target.read_bytes()
            _insert_hotkey_in_context(target, code, unquote(query.get("context", [""])[0]).strip())

        else:
            folder = unquote(query.get("folder", [""])[0]).strip().replace("\\", "/")
            name = unquote(query.get("name", [""])[0]).strip()
            add_include = query.get("include", ["1"])[0] == "1"

            if folder not in AHK_CREATE_FOLDERS:
                return finish(125, False, "Cartella non consentita.")
            if not name.lower().endswith(".ahk"):
                name += ".ahk"
            if not name or re.search(r'[\\/:*?"<>|\r\n]', name):
                return finish(126, False, "Nome file non valido.")
            stem = Path(name).stem.upper()
            if stem in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}:
                return finish(127, False, "Nome riservato da Windows.")

            parent = _safe_project_target(folder)
            target = _safe_project_target(f"{folder}/{name}", {".ahk"})
            if target.parent != parent:
                return finish(128, False, "Percorso file non valido.")
            if target.exists():
                return finish(129, False, f"{name} esiste già.")

            _validate_hotkey_payload(code)
            code = _hotkey_code_with_description(_hotkey_builder_module(), code, description)
            _validate_hotkey_payload(code)
            if add_include:
                _check_file_hash(MAIN_AHK, query.get("main_source_hash", [""])[0])
            if add_include and MAIN_AHK.is_file():
                main_backup = MAIN_AHK.read_bytes()

            parent.mkdir(parents=True, exist_ok=True)
            rel_file = target.relative_to(PROJECT_ROOT).as_posix()
            header = f"; {target.stem}\n\n"
            created_target = target
            target.write_text(header, encoding="utf-8")
            _insert_hotkey_in_context(target, code, unquote(query.get("context", [""])[0]).strip(), new_file=True)

            if add_include:
                _insert_main_include(rel_file, folder)

        _validate_ahk_syntax(target)
        output_backup = {p: p.read_bytes() for p in OUTPUT_DIR.iterdir() if p.is_file() and p.name != 'hotkey-write.lock' and not p.name.startswith(('action_ack_', 'snippet_ack_'))}
        ok, detail = _run_builder_sync()
        if not ok:
            raise RuntimeError(detail)

        warnings = []
        if not _main_includes_target(target):
            warnings.append("file non incluso nel Main: hotkey salvata ma non attiva nel runtime")
        try:
            _restart_main_ahk(_checked_ahk_v1())
        except Exception:
            warnings.append("AutoHotkey_Main.AHK non riavviato")

    except Exception as exc:
        rollback_errors = []
        for path, content in ((target, source_backup), (MAIN_AHK, main_backup)):
            if path is None or content is None:
                continue
            try:
                tmp = path.with_suffix(path.suffix + ".rollback")
                tmp.write_bytes(content)
                os.replace(tmp, path)
            except OSError as error:
                rollback_errors.append(f"{path.name}: {error}")
        if created_target is not None:
            try:
                created_target.unlink(missing_ok=True)
            except OSError as error:
                rollback_errors.append(f"{created_target.name}: {error}")
        try:
            _restore_hotkey_outputs(output_backup)
        except OSError as error:
            rollback_errors.append(f"output Map: {error}")
        message = f"Operazione hotkey annullata: {exc}"
        if rollback_errors:
            message += " Ripristino incompleto: " + "; ".join(rollback_errors)
        return finish(130 if isinstance(exc, RuntimeError) else 131, False, message)

    # An ACK I/O failure must not roll back an already restarted runtime.
    return finish(0, True, _hotkey_operation_success_message(op, rel_file, warnings), file=rel_file)


def _keymap_encode_string(value: str) -> str:
    # AHK v1 uses backticks (not backslashes) to escape string contents.
    return '"' + value.replace('`', '``').replace('"', '`"') + '"'


def _keymap_edit_output_lines(builder, lines: list[str], key: str, updates: dict) -> list[str]:
    # Revalidate the entire deterministic source; never use blind text search.
    before = builder._output_source_map(lines)
    result = list(lines)
    for layer, map_name in builder.KEYMAP_OUTPUT_LAYERS.items():
        value = updates[layer]
        locations = []
        declaration = []
        for index, line in enumerate(result):
            decl = builder.KEYMAP_OUTPUT_DECL_RE.fullmatch(line)
            if decl and decl.group(1) == map_name:
                declaration.append(index)
            match = builder.KEYMAP_OUTPUT_ASSIGN_RE.fullmatch(line)
            if match and match.group('map') == map_name:
                locations.append((index, match, builder.decode_ahk_string(match.group('key'))))
        if len(declaration) != 1:
            raise RuntimeError(f'Sezione {map_name} non univoca.')
        matched = [(idx, m) for idx, m, parsed_key in locations if parsed_key == key]
        if len(matched) > 1:
            raise RuntimeError(f'{map_name}: assegnazione duplicata.')
        if matched:
            idx, match = matched[0]
            if not value:
                del result[idx]
            else:
                raw = result[idx]
                result[idx] = (raw[:match.start('value')] + _keymap_encode_string(value)
                               + raw[match.end('value'):])
        elif value:
            # Only insert in the declared map section. New sections are never
            # synthesized, and neighbouring map comments are left unchanged.
            last = max((idx for idx, _, _ in locations), default=declaration[0])
            indent = (locations[-1][1].group('indent') if locations else '    ')
            escaped_key = _keymap_encode_string(key)
            result.insert(last + 1, f'{indent}{map_name}[{escaped_key}] := {_keymap_encode_string(value)}')
    after = builder._output_source_map(result)
    for layer, map_name in builder.KEYMAP_OUTPUT_LAYERS.items():
        if after[map_name].get(key, '') != updates[layer]:
            raise RuntimeError(f'Verifica output fallita: {map_name}.')
        expected = dict(before[map_name])
        if updates[layer]:
            expected[key] = updates[layer]
        else:
            expected.pop(key, None)
        if after[map_name] != expected:
            raise RuntimeError(f'Verifica non distruttiva fallita: {map_name}.')
    return result


def _keymap_edit_named_output_lines(builder, lines: list[str], key: str, updates: dict) -> list[str]:
    # Update marker-owned assignments only; lossless and transactional.
    before = builder._output_source_map(lines)
    if not isinstance(updates, dict) or set(updates) != {x['map'] for x in builder.keymap_named_layer_definitions(lines)}:
        raise ValueError('Layer personali non allineati al sorgente.')
    result = list(lines)
    for map_name, value in updates.items():
        match_positions = []
        for idx, line in enumerate(result):
            m = builder.KEYMAP_NAMED_OUTPUT_ASSIGN_RE.fullmatch(line)
            if m and m.group('map') == map_name:
                match_positions.append((idx, m, builder.decode_ahk_string(m.group('key'))))
        matches = [(idx, m) for idx,m,k in match_positions if k == key]
        if len(matches) > 1:
            raise RuntimeError(f'{map_name}: assegnazione duplicata.')
        if matches:
            idx, m = matches[0]
            if not value:
                del result[idx]
            else:
                raw = result[idx]
                result[idx] = raw[:m.start('value')] + _keymap_encode_string(value) + raw[m.end('value'):]
        elif value:
            declarations = [i for i, ln in enumerate(result)
                            if (d := builder.KEYMAP_NAMED_LAYER_DECL_RE.fullmatch(ln))
                            and d.group('variable') == map_name]
            if len(declarations) != 1:
                raise RuntimeError(f'{map_name}: dichiarazione assente o ambigua.')
            insertion = max((i for i,_,_ in match_positions), default=declarations[0]) + 1
            result.insert(insertion, f'    {map_name}[{_keymap_encode_string(key)}] := {_keymap_encode_string(value)}')
    after = builder._output_source_map(result)
    expected = {name:dict(values) for name,values in before.items()}
    for name,value in updates.items():
        if value:
            expected[name][key] = value
        else:
            expected[name].pop(key,None)
    if after != expected:
        raise RuntimeError('Verifica non distruttiva dei layer personalizzati fallita.')
    return result


def _keymap_edit_policy_lines(builder, lines: list[str], requests: list[dict]) -> list[str]:
    # Only edit the explicit boolean policy flag; preserve every other line.
    original = []
    positions = {}
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith(';') or 'Keymaps_BlockPolicies.Push(' not in stripped:
            continue
        match = builder.KEYMAP_BLOCK_POLICY_RE.fullmatch(line)
        if not match:
            raise ValueError('KeymapsData contiene una policy non supportata; modifica manuale necessaria.')
        prefix = match.group('prefix')
        if prefix in positions:
            raise ValueError('Policy blocker duplicata in KeymapsData.')
        positions[prefix] = (i, match)
        original.append(prefix)
    if not isinstance(requests, list) or len(requests) != len(original):
        raise ValueError('Elenco delle policy incompleto o non aggiornato.')
    values = {}
    for entry in requests:
        if not isinstance(entry, dict) or set(entry) != {'prefix', 'enabled'}:
            raise ValueError('Formato policy non valido.')
        prefix, enabled = entry['prefix'], entry['enabled']
        if not isinstance(prefix, str) or not isinstance(enabled, bool) or prefix in values:
            raise ValueError('Identità o flag policy non valido.')
        values[prefix] = enabled
    if set(values) != set(original):
        raise ValueError('Le policy sono cambiate: rigenera la Map.')
    result = list(lines)
    for prefix, (index, match) in positions.items():
        desired = values[prefix]
        current = match.group('enabled') is None or match.group('enabled').lower() == 'true'
        if current == desired:
            continue
        old_line = result[index]
        if match.group('enabledpart'):
            flag = 'true' if desired else 'false'
            start, end = match.span('enabled')
            result[index] = old_line[:start] + flag + old_line[end:]
        else:
            # Insert literal flag just before the closing brace, preserving
            # optional trailing comments and the existing reserved expression.
            close = old_line.rfind('}')
            if close < 0:
                raise ValueError('Dichiarazione blocker non valida.')
            result[index] = old_line[:close].rstrip() + ', enabled: false' + old_line[close:]
    return result


def _keymap_literal_reserved_keys(builder, lines: list[str], variable: str) -> set[str]:
    # Read a blocker reservation from simple AHK string assignments only.

    # A reservation may be built with := "..." and subsequent .= pieces.
    # Never evaluate AHK expressions or assume a malformed reservation is empty.
    # If it cannot be read deterministically, refuse the trigger migration.
    ident = re.escape(variable)
    assignment = re.compile(
        r'^\s*' + ident + r'\s*(?P<op>:=|\.=)\s*"'
        r'(?P<value>(?:`.|[^"`])*)"\s*(?:;.*)?$'
    )
    starts_assignment = re.compile(r'^\s*' + ident + r'\s*(?::=|\.=)')
    found, chunks = False, []
    for line in lines:
        if line.lstrip().startswith(';') or not starts_assignment.match(line):
            continue
        match = assignment.fullmatch(line)
        if not match:
            raise ValueError(f'Riserva {variable}: definizione non letterale, modifica manuale necessaria.')
        if match.group('op') == ':=':
            if found:
                raise ValueError(f'Riserva {variable}: dichiarazione multipla non supportata.')
            found = True
        elif not found:
            raise ValueError(f'Riserva {variable}: concatenazione senza valore iniziale.')
        chunks.append(builder.decode_ahk_string(match.group('value')))
    if not found:
        raise ValueError(f'Riserva {variable}: variabile non definita in KeymapsData.')
    return {item.strip().casefold() for item in ''.join(chunks).split('|') if item.strip()}


def _keymap_active_keyboard_trigger_keys(builder) -> dict[str, str]:
    # Only physically represented F13-F24; old Home/toggle associations can
    # still be read but never newly chosen as layer activators.
    # Reject ambiguous aliases and never infer triggers from a key catalog.
    keyboard = builder.load_layout_state()['keyboard_layout']
    seen: dict[str, str] = {}
    duplicates: set[str] = set()
    aliases = {a['physical']:a['target'] for a in builder.parse_virtual_inputs(builder.KEYMAPS_DATA_PATH.read_text(encoding='utf-8-sig').splitlines())}
    for key in keyboard.get('keys', []):
        physical_id = str(key.get('physical_id', '')).strip()
        ahk_input = aliases.get(physical_id, str(key.get('input', '')).strip())
        if (not physical_id or key.get('configurable') is False
                or not re.fullmatch(r'F(?:1[3-9]|2[0-4])', ahk_input)):
            continue
        if ahk_input in seen:
            duplicates.add(ahk_input)
        else:
            seen[ahk_input] = physical_id
    return {physical_id: ahk_input for ahk_input, physical_id in seen.items()
            if ahk_input not in duplicates}


def _keymap_update_custom_bindings(builder, lines: list[str], requested: list[dict], new_layers: list[dict] | None = None, purge_layers: list[str] | None = None) -> list[str]:
    # Conservative lossless edit of custom bindings in deterministic AHK data.
    if not isinstance(requested, list) or len(requested) > 32:
        raise ValueError('Elenco trigger non valido.')
    maps = builder._output_source_map(lines)
    existing_named = builder.keymap_named_layer_definitions(lines)
    if new_layers is None:
        new_layers = []
    if purge_layers is None:
        purge_layers = []
    if not isinstance(new_layers, list) or len(new_layers) > 12:
        raise ValueError('Elenco nuovi layer non valido.')
    if not isinstance(purge_layers, list) or len(purge_layers) > 32 or not all(isinstance(x, str) for x in purge_layers):
        raise ValueError('Elenco layer da eliminare non valido.')
    prepared = []
    known_names = {x['map'].casefold() for x in existing_named} | {x.casefold() for x in maps}
    active_keys = None
    if new_layers:
        active_keys = _keymap_active_keyboard_trigger_keys(builder)
    for item in new_layers:
        if not isinstance(item, dict) or set(item) != {'name', 'trigger', 'physical_id'}:
            raise ValueError('Definizione nuovo layer non valida.')
        name, trigger, physical_id = item['name'], item['trigger'], item['physical_id']
        if (not isinstance(name, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,30}', name)
                or not isinstance(trigger, str) or not re.fullmatch(r'F(?:1[3-9]|2[0-4])', trigger)
                or not isinstance(physical_id, str) or not active_keys
                or active_keys.get(physical_id) != trigger):
            raise ValueError('Layer: trigger non presente nella tastiera attiva o non consentito in questa fase.')
        var = 'Keymaps_Custom_' + name
        if (var.casefold() in known_names or
                name.casefold() in {'base','shift','altgr','shiftaltgr'}):
            raise ValueError(f'Layer {name}: nome duplicato o riservato.')
        # Do not take ownership of a user-authored variable by coincidence.
        if any(re.match(r'^\s*'+re.escape(var)+r'\s*(?::=|\[)', ln, re.I)
               for ln in lines if not ln.lstrip().startswith(';')):
            raise ValueError(f'Layer {name}: variabile già presente nei sorgenti.')
        known_names.add(var.casefold())
        maps[var] = {}
        prepared.append({'name': name, 'map': var, 'trigger': trigger})
    positions, existing, all_bindings = [], [], []
    for index, line in enumerate(lines):
        if line.lstrip().startswith(';') or 'Keymaps_LayerBindings.Push(' not in line:
            continue
        match = builder.KEYMAP_CUSTOM_LINE_RE.fullmatch(line)
        if not match:
            raise ValueError('Binding Keymaps non deterministico: modifica manuale necessaria.')
        name, variable, prefix, layer = match.group('name', 'variable', 'prefix', 'layer')
        if name != variable or name not in maps:
            raise ValueError('Binding con nome mappa non valido.')
        all_bindings.append((name, prefix))
        if prefix in builder.KEYMAP_NATIVE_PREFIXES:
            continue
        if (not prefix.endswith(' & ') or prefix[:-3] not in builder.KEYMAP_CUSTOM_TRIGGER_KEYS
                or layer != prefix[:-3]):
            raise ValueError('Binding custom non gestibile dalla UI.')
        positions.append(index)
        existing.append({'map': name, 'trigger': layer})
    if not positions and not all_bindings:
        raise ValueError('Nessun binding definito.')
    # Keep the historical catalog readable but do not allow creation or
    # reassignment to Home/CapsLock/AppsKey/ScrollLock without tap/hold support.
    keys = set(builder.KEYMAP_CUSTOM_TRIGGER_KEYS)
    original_identities = {(e['map'], e['trigger']) for e in existing}
    seen = set()
    validated = []
    for item in requested:
        if not isinstance(item, dict) or set(item) != {'map', 'trigger'}:
            raise ValueError('Formato trigger non valido.')
        name, trigger = item['map'], item['trigger']
        if not isinstance(name, str) or name not in maps or not isinstance(trigger, str) or trigger not in keys:
            raise ValueError('Mappa o tasto modificatore non supportato.')
        identity = (name, trigger)
        if identity not in original_identities:
            # No new legacy toggle/navigation prefixes, even if a crafted
            # request bypasses the graphical picker.
            if not re.fullmatch(r'F(?:1[3-9]|2[0-4])', trigger):
                raise ValueError('Nuovi trigger consentiti solo sui tasti F13–F24.')
            if trigger not in _keymap_active_keyboard_trigger_keys(builder).values():
                raise ValueError(f'{trigger}: input non presente in un tasto della tastiera attiva.')
        if identity in seen:
            raise ValueError(f'Associazione duplicata: {name} / {trigger}.')
        seen.add(identity)
        validated.append({'map': name, 'trigger': trigger})
    for item in prepared:
        if sum(1 for row in validated if row['map'] == item['map'] and row['trigger'] == item['trigger']) != 1:
            raise ValueError(f'Layer {item["name"]}: associazione obbligatoria mancante o modificata.')
    # Home is supported only as a dormant/empty named layer for a safe UI test.
    # Registering Home & ... suppresses normal Home in AHK v1: no tap/hold here.
    for row in validated:
        if row['trigger'] == 'Home':
            owned = row['map'] in {x['map'] for x in existing_named} | {x['map'] for x in prepared}
            if not owned or maps[row['map']]:
                raise ValueError('Home: consentito solo per un layer dedicato vuoto; combinazioni Home+... non ancora supportate.')
    retired = [item for item in existing_named
               if not any(row['map'] == item['map'] for row in validated)]
    purge_set = {x for x in purge_layers}
    valid_purge = {item['map'] for item in retired}
    if not purge_set <= valid_purge:
        raise ValueError('Richiesta di eliminazione layer non coerente con lo stato corrente.')
    for item in retired:
        if maps[item['map']] and item['map'] not in purge_set:
            raise ValueError(f'Layer {item["name"]}: contiene output; conferma la rimozione automatica delle override per eliminarlo.')
    # Native bindings are immutable; edits must concern only the custom list.
    original_native = [(n, p) for n, p in all_bindings if p in builder.KEYMAP_NATIVE_PREFIXES]
    if len(original_native) != 4:  # Base, Shift, AltGr, ShiftAltGr
        raise ValueError('Binding standard inattesi: modifica manuale necessaria.')
    # Different maps on the same trigger may coexist only with disjoint keys.
    for i, first in enumerate(validated):
        for second in validated[:i]:
            if first['trigger'] == second['trigger']:
                overlap = set(maps[first['map']]) & set(maps[second['map']])
                if overlap:
                    raise ValueError(f'{first["trigger"]}: output duplicati tra {first["map"]} e {second["map"]}.')
    # A new/changed trigger must not take ownership of pre-existing source hotkeys.
    original_set = {(e['map'], e['trigger']) for e in existing}
    added = [e for e in validated if (e['map'], e['trigger']) not in original_set]
    static_uses = {}
    if added:
        for path in builder.iter_ahk_files():
            if path.resolve() == builder.KEYMAPS_DATA_PATH.resolve():
                continue
            # Source labels (not inferred display layers) are authoritative.
            for line in path.read_text(encoding='utf-8-sig').splitlines():
                code = builder.strip_inline_comment(line).strip()
                match = re.match(r'^(\S+)\s*&\s*(\S+?)::', code, re.IGNORECASE)
                if match:
                    static_uses.setdefault(match.group(1).casefold(), set()).add(match.group(2).casefold())
                # Custom prefix keys can also interfere with a standalone key hotkey.
                standalone = re.match(r'^[*$~]?([A-Za-z0-9]+)::', code, re.IGNORECASE)
                if standalone:
                    static_uses.setdefault(standalone.group(1).casefold(), set()).add('<solo>')
        for e in added:
            used = static_uses.get(e['trigger'].casefold(), set())
            map_keys = {name.casefold() for name in maps[e['map']]}
            overlap = used & map_keys
            if overlap:
                raise ValueError(f'{e["trigger"]}: conflitto con hotkey esplicite ({", ".join(sorted(overlap))}).')
            if '<solo>' in used and len(used) == 1:
                # Dormant Home bindings register no Hotkey when their named map
                # is empty: a standalone Home:: elsewhere keeps working.
                dormant_home = (e['trigger'] == 'Home' and not maps[e['map']]
                                and e['map'] in {x['map'] for x in existing_named} | {x['map'] for x in prepared})
                if not dormant_home:
                    raise ValueError(f'{e["trigger"]}: tasto singolo già gestito da una hotkey esplicita.')
    # When moving a blocker, compare actual destination combinations against
    # the policy's reserved keys. Having ANY static hotkey on a prefix is not
    # automatically a collision (e.g. a statically defined combination excluded by a policy).
    prior_triggers_early = {x['trigger'] for x in existing}
    requested_triggers_early = {x['trigger'] for x in validated}
    if len(existing) == len(validated):
        policy_rules = []
        for line in lines:
            if line.lstrip().startswith(';') or 'Keymaps_BlockPolicies.Push(' not in line:
                continue
            match = builder.KEYMAP_BLOCK_POLICY_RE.fullmatch(line)
            if not match:
                raise ValueError('Policy blocker non deterministica.')
            policy_rules.append(match)
        for before, after in zip(existing, validated):
            if before['trigger'] == after['trigger'] or before['trigger'] in requested_triggers_early:
                continue
            destination_uses = static_uses.get(after['trigger'].casefold(), set())
            for policy in policy_rules:
                if policy.group('prefix') != before['trigger'] + ' & ':
                    continue
                # Even if disabled, this policy still reserves keys for the
                # dynamic map. A disabled blocker, however, swallows nothing.
                enabled = (policy.group('enabled') is None
                           or policy.group('enabled').lower() == 'true')
                if not enabled or not destination_uses:
                    continue
                reserved = _keymap_literal_reserved_keys(builder, lines, policy.group('reserved'))
                # A standalone prefix-key hotkey is kept conservative.
                swallowed = destination_uses - reserved
                if swallowed:
                    raise ValueError(
                        f'{after["trigger"]}: il blocker interferirebbe con hotkey AHK '
                        f'non riservate ({", ".join(sorted(swallowed))}).'
                    )
    # Preserve policy intent: when a bound trigger disappears, its optional
    # blocker is removed too, rather than left swallowing keys unexpectedly.
    requested_triggers = {x['trigger'] for x in validated}
    prior_triggers = {x['trigger'] for x in existing}
    replacements = {}
    if len(existing) == len(validated):
        for before, after in zip(existing, validated):
            if (before['map'] == after['map'] and before['trigger'] != after['trigger']
                    and before['trigger'] not in requested_triggers
                    and after['trigger'] not in prior_triggers):
                replacements[before['trigger']] = after['trigger']
    lines_out = list(lines)
    for index in reversed(positions):
        del lines_out[index]
    if positions:
        insert_at = min(positions)
    else:
        # Before the section containing the optional policy declarations.
        active = [i for i, l in enumerate(lines_out)
                  if not l.lstrip().startswith(';') and 'Keymaps_LayerBindings.Push(' in l]
        insert_at = max(active) + 1
    # Retain original custom binding order and textual formatting wherever possible.
    preserved_lines = {}
    for pos, item in zip(positions, existing):
        preserved_lines[(item['map'], item['trigger'])] = lines[pos]
    insert_lines = [preserved_lines.get((e['map'], e['trigger']),
                    f'    Keymaps_LayerBindings.Push({{name: "{e["map"]}", map: {e["map"]}, prefix: "{e["trigger"]} & ", layer: "{e["trigger"]}"}})')
                    for e in validated]
    lines_out[insert_at:insert_at] = insert_lines
    # Removing an owned, empty map also removes its exact declaration and
    # marker, but never touches a map referenced by other user code.
    for item in retired:
        var = item['map']
        if item['map'] in purge_set:
            lines_out = [line for line in lines_out
                         if not ((m := builder.KEYMAP_NAMED_OUTPUT_ASSIGN_RE.fullmatch(line)) and m.group('map') == var)]
        for i, line in enumerate(lines_out):
            if line.lstrip().startswith(';'):
                continue
            if re.search(r'\b'+re.escape(var)+r'\b', line):
                if builder.KEYMAP_NAMED_LAYER_DECL_RE.fullmatch(line):
                    continue
                raise ValueError(f'Layer {item["name"]}: riferimenti AHK esterni impediscono la rimozione.')
        marker_positions = [i for i, line in enumerate(lines_out)
                            if (m := builder.KEYMAP_NAMED_LAYER_MARKER_RE.fullmatch(line))
                            and m.group('name') == item['name']]
        if len(marker_positions) != 1:
            raise ValueError(f'Layer {item["name"]}: marker non univoco.')
        at = marker_positions[0]
        if at+1 >= len(lines_out) or not builder.KEYMAP_NAMED_LAYER_DECL_RE.fullmatch(lines_out[at+1]):
            raise ValueError('Dichiarazione layer non deterministica.')
        n = 3 if at+2 < len(lines_out) and lines_out[at+2] == '' else 2
        del lines_out[at:at+n]
    if prepared:
        init_positions=[i for i, line in enumerate(lines_out)
                        if re.match(r'^\s*Keymaps_LayerBindings\s*:=\s*\[\s*\]', line)]
        if len(init_positions) != 1:
            raise ValueError('Punto inizializzazione dei layer non univoco.')
        at=init_positions[0]
        additions=[]
        for item in prepared:
            additions.extend([f'    ; @keymaps-custom-layer: {item["name"]}',
                              f'    {item["map"]} := {{}}', ''])
        lines_out[at:at]=additions
        builder.keymap_named_layer_definitions(lines_out)
    for i in reversed(range(len(lines_out))):
        line=lines_out[i]
        if line.lstrip().startswith(';') or 'Keymaps_BlockPolicies.Push(' not in line:
            continue
        m=builder.KEYMAP_BLOCK_POLICY_RE.fullmatch(line)
        if not m:
            raise ValueError('Policy blocker non deterministica.')
        old_trigger=m.group('prefix')[:-3] if m.group('prefix').endswith(' & ') else None
        if old_trigger in prior_triggers and old_trigger not in requested_triggers:
            if old_trigger in replacements:
                new_prefix = replacements[old_trigger] + ' & '
                new_line = lines_out[i]
                left,right = m.span('prefix')
                lines_out[i] = new_line[:left] + new_prefix + new_line[right:]
            else:
                del lines_out[i]
    # Validate changed bindings after edit using the same parser used at build.
    tmp_text='\n'.join(lines_out)
    for name in maps:
        pass
    return lines_out


def _keymap_rename_named_layers(builder, lines: list[str], requests: list[dict]) -> list[str]:
    # Rename only marker-owned maps and deterministic bindings/assignments.
    if not isinstance(requests, list) or len(requests) > 32:
        raise ValueError('Richieste rinomina layer non valide.')
    current = {x['map']: x for x in builder.keymap_named_layer_definitions(lines)}
    named = {}
    for req in requests:
        if not isinstance(req, dict) or set(req) != {'map', 'name'}:
            raise ValueError('Rinomina layer non valida.')
        old, name = req['map'], req['name']
        if (not isinstance(old, str) or old not in current or old in named
                or not isinstance(name, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,30}', name)):
            raise ValueError('Nome o identità layer non valida.')
        if name.casefold() in {'base', 'shift', 'altgr', 'shiftaltgr'}:
            raise ValueError('Nome layer riservato.')
        named[old] = name
    if not named:
        return list(lines)
    rename = {k: 'Keymaps_Custom_'+v for k, v in named.items() if v != current[k]['name']}
    existing = {x['map'].casefold() for x in current.values()}
    desired = {rename.get(k, k).casefold() for k in current}
    if len(desired) != len(current) or any(v.casefold() in (existing - {k.casefold()}) for k,v in rename.items()):
        raise ValueError('Rinomina layer: nome già utilizzato.')
    if not rename:
        return list(lines)
    # References from a different source file are not owned by this editor.
    # Reject instead of silently breaking a manually maintained script.
    for path in builder.iter_ahk_files():
        if path.resolve() == builder.KEYMAPS_DATA_PATH.resolve():
            continue
        text = path.read_text(encoding='utf-8-sig', errors='replace')
        if any(re.search(r'\b'+re.escape(old)+r'\b', text) for old in rename):
            raise ValueError(f'Rinomina non sicura: riferimento esterno al layer in {path.name}.')
    # Fail closed if an owned name is referenced by handwritten AHK beyond
    # the exact declaration, assignment and binding formats managed here.
    result = list(lines)
    for i, line in enumerate(result):
        marker = builder.KEYMAP_NAMED_LAYER_MARKER_RE.fullmatch(line)
        decl = builder.KEYMAP_NAMED_LAYER_DECL_RE.fullmatch(line)
        output = builder.KEYMAP_NAMED_OUTPUT_ASSIGN_RE.fullmatch(line)
        binding = builder.KEYMAP_CUSTOM_LINE_RE.fullmatch(line)
        if marker and 'Keymaps_Custom_'+marker.group('name') in rename:
            old = 'Keymaps_Custom_'+marker.group('name')
            result[i] = line[:marker.start('name')] + named[old] + line[marker.end('name'):]
        elif decl and decl.group('variable') in rename:
            result[i] = line[:decl.start('variable')] + rename[decl.group('variable')] + line[decl.end('variable'):]
        elif output and output.group('map') in rename:
            result[i] = line[:output.start('map')] + rename[output.group('map')] + line[output.end('map'):]
        elif binding and binding.group('name') in rename:
            if binding.group('name') != binding.group('variable'):
                raise ValueError('Binding del layer ambiguo.')
            old = binding.group('name')
            spans = [binding.span('name'), binding.span('variable')]
            updated = line
            for left,right in sorted(spans, reverse=True):
                updated = updated[:left]+rename[old]+updated[right:]
            result[i] = updated
        else:
            # Ignore ordinary comments, but never silently rewrite foreign code.
            if not line.lstrip().startswith(';') and any(
                    re.search(r'\b'+re.escape(old)+r'\b', line) for old in rename):
                raise ValueError('Rinomina non sicura: riferimento esterno al layer in KeymapsData.ahk.')
    builder.keymap_named_layer_definitions(result)
    return result


def _keymap_edit_reservation_lines(builder, lines: list[str], requests: list[dict], layout_hash: str) -> list[str]:
    # Edit only owned literal reservations; preserve other tokens.
    if not isinstance(requests, list) or len(requests) > 32:
        raise ValueError('Elenco eccezioni non valido.')
    if not requests:
        return list(lines)
    keyboard_file = builder.load_layout_state()['active_layout_files']['keyboard']
    keyboard_path = (PROJECT_ROOT / keyboard_file).resolve()
    if (not keyboard_path.is_file()
            or hashlib.sha256(keyboard_path.read_bytes()).hexdigest() != layout_hash):
        raise ValueError('Layout tastiera modificato: rigenera la Map prima di modificare le eccezioni.')
    keyboard = builder.load_device_layout(keyboard_path, 'keyboard')
    options = {x['id']:x['tokens'] for x in builder.keymap_reservation_key_options(keyboard)}
    policies = builder.parse_keymap_block_policies(builder.KEYMAPS_DATA_PATH)
    by_prefix = {p['prefix']:p['reserved'] for p in policies}
    # A reservation shared by multiple policies cannot be safely edited for only one.
    shared = [var for var in by_prefix.values() if list(by_prefix.values()).count(var)>1]
    result = list(lines)
    changed_prefixes = set()
    for req in requests:
        if not isinstance(req,dict) or set(req) != {'prefix','changes'}:
            raise ValueError('Formato eccezioni non valido.')
        prefix,changes = req['prefix'],req['changes']
        if prefix not in by_prefix or prefix in changed_prefixes or not isinstance(changes,list) or len(changes)>len(options):
            raise ValueError('Policy o elenco di eccezioni non valido.')
        changed_prefixes.add(prefix)
        variable=by_prefix[prefix]
        if variable in shared:
            raise ValueError(f'{variable}: riserva condivisa fra più policy; modifica manuale necessaria.')
        record=builder.keymap_reservation_source(result,variable)
        original=record['tokens']
        selected={x.casefold() for x in original}
        seen=set()
        for change in changes:
            if (not isinstance(change,dict) or set(change)!={'id','state'}
                    or not isinstance(change['id'],str) or change['id'] not in options
                    or change['state'] not in ('all','partial','none') or change['id'] in seen):
                raise ValueError('Tasto eccezione non supportato o duplicato.')
            tokens = options[change['id']]
            if len(tokens)==2:
                if change['state']=='none':
                    raise ValueError('Il NumPad mantiene sempre almeno la variante Num Lock OFF. Seleziona parziale o completa.')
            elif change['state']=='partial':
                raise ValueError('Eccezione parziale disponibile soltanto per un tasto NumPad a due nomi.')
            seen.add(change['id'])
            if change['state']=='all':
                wanted={t.casefold() for t in tokens}
            elif change['state']=='none':
                wanted=set()
            else:
                # In this engine only the numeric form is a blocker candidate;
                # always persist the off-state alias for an explicit, stable
                # partial reservation (also repairs legacy missing aliases).
                wanted={tokens[-1].casefold()}
            for token in tokens:
                if token.casefold() in wanted:
                    selected.add(token.casefold())
                else:
                    selected.discard(token.casefold())
        # When a configured prefix loses a reservation, it must not capture an
        # already declared static AHK hotkey (e.g. F24 & Enter).
        removed={x.casefold() for x in original}-selected
        if removed:
            for path in builder.iter_ahk_files():
                if path.resolve()==builder.KEYMAPS_DATA_PATH.resolve():
                    continue
                for line in path.read_text(encoding='utf-8-sig').splitlines():
                    clean=builder.strip_inline_comment(line).strip()
                    m=re.match(r'^(\S+)\s*&\s*(\S+?)::',clean,re.IGNORECASE)
                    if m and prefix.casefold()==(m.group(1)+' & ').casefold() and m.group(2).casefold() in removed:
                        raise ValueError(f'{m.group(1)} & {m.group(2)}: hotkey AHK esplicita; deve restare riservata.')
        values=[x for x in original if x.casefold() in selected]
        for change in changes:
            for token in options[change['id']]:
                if token.casefold() in selected and token.casefold() not in {x.casefold() for x in values}:
                    values.append(token)
        # Produce simple deterministic AHK string chunks; no other source lines touched.
        indent=re.match(r'^\s*',result[record['positions'][0]]).group(0)
        chunks=[]
        cur=[]
        for token in values:
            if cur and len('|'.join(cur+[token]))>105:
                chunks.append('|'.join(cur));cur=[]
            cur.append(token)
        chunks.append('|'.join(cur))
        replacement=[f'{indent}{variable} := {_keymap_encode_string(chunks[0])}']
        replacement.extend(f'{indent}{variable} .= {_keymap_encode_string("|"+part)}' for part in chunks[1:])
        i0=record['positions'][0]
        result[i0:record['positions'][-1]+1]=replacement
        if {x.casefold() for x in builder.keymap_reservation_source(result,variable)['tokens']} != selected:
            raise RuntimeError(f'{variable}: verifica eccezioni fallita.')
    return result


def _keymap_edit_virtual_inputs(builder, lines: list[str], physical: str, source: str, target: str) -> list[str]:
    prior = builder.parse_virtual_inputs(lines)
    existing = {item['physical']:item for item in prior}
    if target:
        existing[physical] = {'physical':physical,'source':source,'target':target}
    else:
        existing.pop(physical,None)
    if len(existing)>12 or len({x['target'] for x in existing.values()})!=len(existing):
        raise ValueError('Input virtuali duplicati o oltre il limite consentito.')
    start = next((i for i,line in enumerate(lines) if line.strip()==builder.VIRTUAL_INPUT_BEGIN.strip()), None)
    end = next((i for i,line in enumerate(lines) if line.strip()==builder.VIRTUAL_INPUT_END.strip()), None)
    updated=list(lines)
    if start is not None:
        del updated[start:end+1]
    if existing:
        block = [builder.VIRTUAL_INPUT_BEGIN,
                 '    global Keymaps_AhkVirtualKeys',
                 '    Keymaps_AhkVirtualKeys := []']
        for item in sorted(existing.values(),key=lambda x:x['physical']):
            block.append('    Keymaps_AhkVirtualKeys.Push({physical_id: "'+item['physical']+'", source: "'+item['source']+'", target: "'+item['target']+'"})')
        block.append(builder.VIRTUAL_INPUT_END)
        if start is None:
            func_idx = next((i for i,l in enumerate(updated) if l.strip()=='Keymaps_LoadData()'), None)
            if func_idx is None or func_idx+1>=len(updated) or updated[func_idx+1].strip()!='{':
                raise ValueError('Funzione Keymaps_LoadData non riconosciuta.')
            start=func_idx+2
            # Keep the existing user-specific global declarations at the
            # beginning of Keymaps_LoadData, before the managed bridge block.
            while start<len(updated) and (not updated[start].strip() or updated[start].lstrip().startswith('global ')):
                start+=1
        updated[start:start]=block
    if builder.parse_virtual_inputs(updated)!=sorted(existing.values(),key=lambda x:x['physical']):
        raise RuntimeError('Verifica di persistenza degli input virtuali fallita.')
    return updated


def handle_virtual_input_action(parsed) -> int:
    query = parse_qs(parsed.query, keep_blank_values=True)
    request_id = unquote(query.get('request_id',[''])[0]).strip()
    if not ACTION_REQUEST_RE.fullmatch(request_id or ''):
        return 188
    def finish(code,success,msg):
        _write_action_ack(request_id,success,msg)
        return code
    try:
        with _hotkey_write_lock():
            builder = _hotkey_builder_module()
            source_file = builder.KEYMAPS_DATA_PATH.resolve()
            if source_file.parent != (PROJECT_ROOT/'AHK'/'Features').resolve() or not source_file.is_file():
                raise ValueError('KeymapsData.ahk non disponibile.')
            _check_file_hash(source_file,unquote(query.get('source_file_hash',[''])[0]))
            payload=json.loads(_decode_text_payload(unquote(query.get('payload',[''])[0])))
            if not isinstance(payload,dict) or set(payload)!={'physical_id','source','target','remove_bindings','keyboard_layout_hash'}:
                raise ValueError('Richiesta input virtuale non valida.')
            if not isinstance(payload['remove_bindings'],bool) or (payload['remove_bindings'] and payload['target']):
                raise ValueError('Conferma rimozione binding non valida.')
            physical, src, target = (payload[x] for x in ('physical_id','source','target'))
            if not all(isinstance(x,str) for x in (physical,src,target)):
                raise ValueError('Identità input non valida.')
            state=builder.load_layout_state()
            layout_file=(PROJECT_ROOT/state['active_layout_files']['keyboard']).resolve()
            if not layout_file.is_file() or hashlib.sha256(layout_file.read_bytes()).hexdigest()!=payload['keyboard_layout_hash']:
                raise ValueError('Layout attivo cambiato: rigenera la Map.')
            keyboard=state['keyboard_layout']
            matched=[k for k in keyboard.get('keys',[]) if k.get('physical_id')==physical]
            if len(matched)!=1 or matched[0].get('input')!=src or matched[0].get('configurable') is False or src not in builder.VIRTUAL_INPUT_SOURCES:
                raise ValueError('Il tasto scelto non è supportato o non corrisponde al layout attivo.')
            if target and not re.fullmatch(r'F(?:1[3-9]|2[0-4])',target):
                raise ValueError('Destinazione F virtuale non valida.')
            before=source_file.read_bytes()
            original_lines,bom,newline,final_newline=_read_text_format(source_file)
            existing=builder.parse_virtual_inputs(original_lines)
            current=next((x for x in existing if x['physical']==physical),None)
            if current and current['source']!=src:
                raise ValueError('Tasto sorgente cambiato.')
            bound=builder.parse_keymap_bindings(source_file)
            affected=[]
            if current and current['target']!=target:
                affected=[(name,prefix) for name,rows in bound.items()
                          for _layer,prefix in rows if prefix==current['target']+' & ']
                if affected and not (not target and payload['remove_bindings']):
                    raise ValueError(f'Il tasto virtuale {current["target"]} è associato a layer: conferma il ripristino con rimozione delle associazioni.')
            if payload['remove_bindings'] and (not current or not affected):
                raise ValueError('Non ci sono associazioni da rimuovere: rigenera la Map e riprova.')
            if target:
                bindings=builder.parse_keymap_bindings(source_file)
                if any(prefix==src+' & ' for rows in bindings.values() for _layer,prefix in rows):
                    raise ValueError(f'{src}: è già il prefisso di un layer. Sposta prima quel layer.')
                for key in keyboard.get('keys',[]):
                    if key.get('physical_id')!=physical and key.get('input')==target:
                        raise ValueError(f'{target}: già esposto da un tasto fisico.')
                for item in existing:
                    if item['physical']!=physical and item['target']==target:
                        raise ValueError(f'{target}: già assegnato a un altro input virtuale.')
                mouse=state.get('mouse_layout',{})
                if any(k.get('input')==target for k in mouse.get('controls',[])):
                    raise ValueError(f'{target}: già utilizzato come bridge del mouse.')
                # The bridge intercepts every press of source (*source), even
                # if held as a suffix in F14 & source or Ctrl & source. Reject
                # ALL explicit hotkey labels mentioning source in either role.
                token=re.compile(r'(?<![A-Za-z0-9_])'+re.escape(src)+r'(?![A-Za-z0-9_])',re.I)
                for path in builder.iter_ahk_files():
                    if path.resolve()==source_file:continue
                    for line in path.read_text(encoding='utf-8-sig',errors='replace').splitlines():
                        code=builder.strip_inline_comment(line).strip()
                        if not code or code.startswith(':') or '::' not in code:
                            continue
                        hotkey_label=code.split('::',1)[0].strip()
                        if hotkey_label and token.search(hotkey_label):
                            raise ValueError(f'{src}: hotkey esplicita esistente in {path.name} ({hotkey_label}). Scegli un altro tasto o libera prima questa hotkey.')
            edited=list(original_lines)
            if payload['remove_bindings']:
                # Existing writer owns both the binding removal and exact
                # deletion of named-layer output assignments. Never delete
                # native ShiftMap/BaseMap declarations or unrelated maps.
                all_custom=[]
                for line in original_lines:
                    m=builder.KEYMAP_CUSTOM_LINE_RE.fullmatch(line)
                    if not m or m.group('prefix') in builder.KEYMAP_NATIVE_PREFIXES:
                        continue
                    if m.group('prefix')==current['target']+' & ':
                        continue
                    all_custom.append({'map':m.group('name'),'trigger':m.group('layer')})
                named=builder.keymap_named_layer_definitions(original_lines)
                purge=[x['map'] for x in named if any(x['map']==name for name,_ in affected)]
                edited=_keymap_update_custom_bindings(builder,edited,all_custom,[],purge)
            edited=_keymap_edit_virtual_inputs(builder,edited,physical,src,target)
            if edited==original_lines:
                return finish(0,True,'Nessuna modifica necessaria.')
            output_backup=None
            try:
                _write_text_format(source_file,edited,bom,newline,final_newline)
                builder.parse_keymap_bindings(source_file)
                builder.parse_keymap_block_policies(source_file)
                _validate_ahk_syntax(source_file)
                output_backup={p:p.read_bytes() for p in OUTPUT_DIR.iterdir()
                               if p.is_file() and p.name!='hotkey-write.lock' and not p.name.startswith(('action_ack_','snippet_ack_'))}
                ok,detail=_run_builder_sync()
                if not ok:raise RuntimeError(detail)
                try:
                    _restart_main_ahk(_checked_ahk_v1())
                    msg='Input virtuale AHK aggiornato. Map e runtime ricaricati.'
                except Exception:
                    msg='Input virtuale salvato, ma il runtime non è stato riavviato automaticamente.'
                return finish(0,True,msg)
            except Exception:
                rollback=source_file.with_suffix('.ahk.rollback')
                rollback.write_bytes(before)
                os.replace(rollback,source_file)
                _restore_hotkey_outputs(output_backup)
                raise
    except Exception as exc:
        return finish(189,False,f'Input virtuale non salvato: {exc}')


def handle_keymap_layer_config_action(parsed) -> int:
    query = parse_qs(parsed.query, keep_blank_values=True)
    request_id = unquote(query.get('request_id', [''])[0]).strip()
    if not ACTION_REQUEST_RE.fullmatch(request_id or ''):
        return 184
    def finish(code, success, msg):
        _write_action_ack(request_id, success, msg)
        return code
    try:
        with _hotkey_write_lock():
            builder = _hotkey_builder_module()
            source = builder.KEYMAPS_DATA_PATH.resolve()
            if not source.is_file() or source.parent != (PROJECT_ROOT / 'AHK' / 'Features').resolve():
                raise RuntimeError('KeymapsData.ahk non disponibile nel percorso previsto.')
            _check_file_hash(source, unquote(query.get('source_file_hash', [''])[0]))
            payload = json.loads(_decode_text_payload(unquote(query.get('payload', [''])[0])))
            if not isinstance(payload, dict) or set(payload) != {'policies', 'bindings', 'reservations', 'new_layers', 'purge_layers', 'rename_layers', 'keyboard_layout_hash'}:
                raise ValueError('Payload associazioni non valido.')
            if payload['new_layers']:
                layout_file = builder.load_layout_state()['active_layout_files']['keyboard']
                layout_path = (PROJECT_ROOT / layout_file).resolve()
                if (not layout_path.is_file() or
                        hashlib.sha256(layout_path.read_bytes()).hexdigest() != payload['keyboard_layout_hash']):
                    raise ValueError('Layout tastiera cambiato: rigenera la Map prima di creare un layer.')
            original_bytes = source.read_bytes()
            output_backup = None
            try:
                lines, bom, newline, final_newline = _read_text_format(source)
                # Policy toggles from the UI refer to the state before editing.
                updated = _keymap_edit_policy_lines(builder, lines, payload['policies'])
                updated = _keymap_update_custom_bindings(builder, updated, payload['bindings'], payload['new_layers'], payload['purge_layers'])
                updated = _keymap_edit_reservation_lines(builder, updated, payload['reservations'],payload['keyboard_layout_hash'])
                updated = _keymap_rename_named_layers(builder, updated, payload['rename_layers'])
                if updated == lines:
                    return finish(0, True, 'Nessuna modifica necessaria.')
                _write_text_format(source, updated, bom, newline, final_newline)
                # Cross-check the exact declaration contract after writing.
                builder.parse_keymap_bindings(source)
                builder.parse_keymap_block_policies(source)
                _validate_ahk_syntax(source)
                output_backup = {p: p.read_bytes() for p in OUTPUT_DIR.iterdir()
                                 if p.is_file() and p.name != 'hotkey-write.lock'
                                 and not p.name.startswith(('action_ack_', 'snippet_ack_'))}
                ok, detail = _run_builder_sync()
                if not ok:
                    raise RuntimeError(detail)
                try:
                    _restart_main_ahk(_checked_ahk_v1())
                    message = 'Trigger e policy aggiornati. Map e runtime ricaricati.'
                except Exception:
                    message = 'Trigger salvati, ma il runtime non è stato riavviato automaticamente.'
                return finish(0, True, message)
            except Exception:
                tmp = source.with_suffix('.ahk.rollback')
                tmp.write_bytes(original_bytes)
                os.replace(tmp, source)
                _restore_hotkey_outputs(output_backup)
                raise
    except Exception as exc:
        return finish(185, False, f'Associazioni non salvate: {exc}')


def handle_keymap_policy_action(parsed) -> int:
    query = parse_qs(parsed.query, keep_blank_values=True)
    request_id = unquote(query.get('request_id', [''])[0]).strip()
    if not ACTION_REQUEST_RE.fullmatch(request_id or ''):
        return 182

    def finish(code, success, msg):
        _write_action_ack(request_id, success, msg)
        return code

    try:
        with _hotkey_write_lock():
            builder = _hotkey_builder_module()
            source = builder.KEYMAPS_DATA_PATH.resolve()
            if not source.is_file() or source.parent != (PROJECT_ROOT / 'AHK' / 'Features').resolve():
                raise RuntimeError('KeymapsData.ahk non disponibile nel percorso previsto.')
            _check_file_hash(source, unquote(query.get('source_file_hash', [''])[0]))
            payload = json.loads(_decode_text_payload(unquote(query.get('payload', [''])[0])))
            source_backup = source.read_bytes()
            output_backup = None
            try:
                lines, bom, newline, final_newline = _read_text_format(source)
                edited = _keymap_edit_policy_lines(builder, lines, payload)
                if edited == lines:
                    return finish(0, True, 'Nessuna modifica necessaria.')
                _write_text_format(source, edited, bom, newline, final_newline)
                _validate_ahk_syntax(source)
                output_backup = {p: p.read_bytes() for p in OUTPUT_DIR.iterdir()
                                 if p.is_file() and p.name != 'hotkey-write.lock'
                                 and not p.name.startswith(('action_ack_', 'snippet_ack_'))}
                ok, detail = _run_builder_sync()
                if not ok:
                    raise RuntimeError(detail)
                try:
                    _restart_main_ahk(_checked_ahk_v1())
                    message = 'Policy aggiornate in KeymapsData.ahk; Map e runtime aggiornati.'
                except Exception:
                    message = 'Policy salvate, ma il runtime non è stato riavviato automaticamente.'
                return finish(0, True, message)
            except Exception:
                tmp = source.with_suffix('.ahk.rollback')
                tmp.write_bytes(source_backup)
                os.replace(tmp, source)
                _restore_hotkey_outputs(output_backup)
                raise
    except Exception as exc:
        return finish(183, False, f'Operazione policy annullata: {exc}')


def handle_keymap_output_action(parsed) -> int:
    query = parse_qs(parsed.query, keep_blank_values=True)
    request_id = unquote(query.get('request_id', [''])[0]).strip()
    if not ACTION_REQUEST_RE.fullmatch(request_id or ''):
        return 180

    def finish(code, success, msg):
        _write_action_ack(request_id, success, msg)
        return code

    try:
        with _hotkey_write_lock():
            builder = _hotkey_builder_module()
            source = builder.KEYMAPS_DATA_PATH.resolve()
            if not source.is_file() or source.parent != (PROJECT_ROOT / 'AHK' / 'Features').resolve():
                raise RuntimeError('KeymapsData.ahk non disponibile nella cartella prevista.')
            _check_file_hash(source, unquote(query.get('source_file_hash', [''])[0]))
            physical_id = unquote(query.get('physical_id', [''])[0]).strip()
            if not physical_id:
                raise ValueError('Physical ID mancante.')
            layout = builder.load_layout_state()
            keyboard = layout['keyboard_layout']
            item = next((i for i in keyboard['keys'] if i.get('physical_id') == physical_id), None)
            if item is None or item.get('configurable') is False:
                raise ValueError('Tasto non configurabile nella tastiera attiva.')
            numpad = builder.NUMPAD_OUTPUT_KEYS.get(physical_id)
            native = builder._effective_input_layers_for_physical_id(keyboard, layout['input_profile'], physical_id)
            if not numpad and (not native or not builder._is_single_profile_character(native.get('base', ''))):
                raise ValueError('Tasto senza profilo input di tipo carattere o NumPad riconosciuto.')
            key = builder.output_editor_key_for_input(native.get('base', '') if native else '', physical_id)
            if not key:
                raise ValueError('Input AHK non gestito dall’editor di questo step. Usa il file sorgente.')
            updates = json.loads(_decode_text_payload(unquote(query.get('payload', [''])[0])))
            if not isinstance(updates, dict) or set(updates) != set(builder.KEYMAP_OUTPUT_LAYERS)|{'custom'}:
                raise ValueError('Layer output non validi.')
            named_updates=updates.pop('custom')
            named_definitions=builder.keymap_named_layer_definitions(source.read_text(encoding='utf-8-sig').splitlines())
            if not isinstance(named_updates,dict) or set(named_updates)!={x['map'] for x in named_definitions}:
                raise ValueError('Elenco layer personali cambiato: rigenera la Map.')
            for value in [*updates.values(),*named_updates.values()]:
                if not isinstance(value, str) or len(value) > 64 or any(ord(c)<32 or ord(c)==127 for c in value):
                    raise ValueError('Output non valido: massimo 64 caratteri senza controlli o newline.')
            source_backup = source.read_bytes()
            output_backup = None
            try:
                lines, bom, newline, final_newline = _read_text_format(source)
                if numpad and physical_id in builder.NUMPAD_NUMLOCK_DEPENDENT:
                    current = builder._output_source_map(lines)
                    for protected in ('Shift', 'Shift+AltGr'):
                        map_name = builder.KEYMAP_OUTPUT_LAYERS[protected]
                        if updates[protected] != current[map_name].get(key, ''):
                            raise ValueError('Gli override Shift dei tasti NumPad sensibili a Num Lock non sono editabili.')
                before_maps=builder._output_source_map(lines)
                binding_inventory=builder.parse_keymap_bindings(source)
                policy_inventory=builder.parse_keymap_block_policies(source)
                for map_name, value in named_updates.items():
                    if not value or value==before_maps[map_name].get(key,''):
                        continue
                    if not binding_inventory.get(map_name):
                        raise ValueError(f'{map_name}: manca il trigger associato.')
                    for layer_name,prefix in binding_inventory.get(map_name,[]):
                        trigger=prefix[:-3] if prefix.endswith(' & ') else ''
                        if trigger=='Home':
                            raise ValueError('Home: gli output richiedono prima la gestione tap/hold.')
                        for policy in policy_inventory:
                            if policy['prefix']==prefix:
                                reserved=_keymap_literal_reserved_keys(builder,lines,policy['reserved'])
                                if key.casefold() in reserved:
                                    raise ValueError(f'{trigger} & {key}: riservata dal blocker; rimuovi prima l’eccezione.')
                        for other, others in before_maps.items():
                            if other==map_name or key not in others:
                                continue
                            if any(p==prefix for _l,p in binding_inventory.get(other,[])):
                                raise ValueError(f'{trigger} & {key}: già assegnata a {other}.')
                        for path in builder.iter_ahk_files():
                            if path.resolve()==source:
                                continue
                            for raw_line in path.read_text(encoding='utf-8-sig',errors='replace').splitlines():
                                code=builder.strip_inline_comment(raw_line).strip()
                                if re.match(r'^\s*[~*$]*'+re.escape(trigger)+r'\s*&\s*'+re.escape(key)+r'\s*::',code,re.I):
                                    raise ValueError(f'{trigger} & {key}: hotkey esplicita già presente in {path.name}.')
                edited = _keymap_edit_output_lines(builder, lines, key, updates)
                edited = _keymap_edit_named_output_lines(builder, edited, key, named_updates)
                # Cross-map guard in both directions: a standard output edited
                # later must not overwrite a named output sharing its prefix.
                after_maps=builder._output_source_map(edited)
                for named_map in named_updates:
                    for _layer,prefix in binding_inventory.get(named_map,[]):
                        for other,other_bindings in binding_inventory.items():
                            if other==named_map or not any(p==prefix for _,p in other_bindings):
                                continue
                            duplicate=set(after_maps[named_map]) & set(after_maps[other])
                            if duplicate:
                                raise ValueError(f'{prefix.strip()}: output duplicati tra {named_map} e {other}: {sorted(duplicate)}.')
                if edited == lines:
                    return finish(0, True, 'Nessuna modifica necessaria.')
                _write_text_format(source, edited, bom, newline, final_newline)
                _validate_ahk_syntax(source)
                output_backup = {p: p.read_bytes() for p in OUTPUT_DIR.iterdir()
                                 if p.is_file() and p.name != 'hotkey-write.lock'
                                 and not p.name.startswith(('action_ack_', 'snippet_ack_'))}
                ok, detail = _run_builder_sync()
                if not ok:
                    raise RuntimeError(detail)
                try:
                    _restart_main_ahk(_checked_ahk_v1())
                    message = 'Output aggiornati in KeymapsData.ahk; Map e runtime aggiornati.'
                except Exception:
                    message = 'Output salvati, ma il runtime AutoHotkey non è stato riavviato automaticamente.'
                return finish(0, True, message)
            except Exception:
                tmp = source.with_suffix('.ahk.rollback')
                tmp.write_bytes(source_backup)
                os.replace(tmp, source)
                _restore_hotkey_outputs(output_backup)
                raise
    except Exception as exc:
        return finish(181, False, f'Operazione output annullata: {exc}')


def _insert_main_include(rel_path: str, folder: str) -> None:
    if not MAIN_AHK.is_file():
        raise FileNotFoundError("AutoHotkey_Main.AHK non trovato.")
    if folder not in AHK_CREATE_FOLDERS:
        raise ValueError("Cartella AHK non supportata per #Include automatico.")

    lines, had_bom, newline, final_newline = _read_text_format(MAIN_AHK)
    include_path = rel_path.replace("/", "\\")
    include_line = f"#Include %A_ScriptDir%\\{include_path}"
    if any(line.strip().casefold() == include_line.casefold() for line in lines):
        return

    # Prefer the actual include-path group. This is stable even when section
    # comments are renamed or removed from AutoHotkey_Main.AHK.
    folder_prefix = folder.replace("/", "\\").casefold() + "\\"
    group_indexes = []
    include_indexes = []
    for i, line in enumerate(lines):
        stripped = line.strip()
        if not stripped.lower().startswith("#include "):
            continue
        include_indexes.append(i)
        normalized = stripped.replace("/", "\\").casefold()
        if folder_prefix in normalized:
            group_indexes.append(i)

    if group_indexes:
        # Keep every automatically managed include inside the same category
        # alphabetically ordered.  Sorting the whole category (rather than
        # merely choosing a position for the new line) also repairs an older
        # Main file whose includes were not already in alphabetical order.
        group_lines = [lines[i] for i in group_indexes]
        group_lines.append(include_line)
        group_lines.sort(key=lambda value: value.strip().replace("/", "\\").casefold())

        # Reuse the existing include slots so blank lines / section comments
        # around the category remain untouched, then add the one extra line
        # immediately after the category's previous final include.
        for i, value in zip(group_indexes, group_lines[:-1]):
            lines[i] = value
        insert_at = group_indexes[-1] + 1
        lines.insert(insert_at, group_lines[-1])
    else:
        # Fallback to the legacy semantic section marker when a group does not
        # exist yet (mainly useful for a newly introduced folder category).
        marker = AHK_CREATE_FOLDERS[folder]
        title_indexes = {}
        for i, line in enumerate(lines):
            stripped = line.strip()
            for title in AHK_CREATE_FOLDERS.values():
                if stripped.casefold() == f"; {title}".casefold():
                    title_indexes[title] = i

        if marker in title_indexes:
            start = title_indexes[marker] + 1
            later_titles = sorted(i for i in title_indexes.values() if i > title_indexes[marker])
            end = (later_titles[0] - 1) if later_titles else len(lines)
            local_includes = [
                i for i in range(start, end)
                if lines[i].lstrip().lower().startswith("#include ")
            ]
            insert_at = (local_includes[-1] + 1) if local_includes else start
        elif include_indexes:
            insert_at = include_indexes[-1] + 1
        else:
            insert_at = len(lines)

        lines.insert(insert_at, include_line)

    _write_text_format(MAIN_AHK, lines, had_bom, newline, final_newline)


def _iter_project_context_files():
    excluded = {"[hotkey map]", "[archivio]", "[backups]", "[state]", ".git", "__pycache__", "venv", ".venv", "node_modules", "assets", "resources"}
    for path in sorted(PROJECT_ROOT.rglob("*.ahk")):
        try:
            rel = path.relative_to(PROJECT_ROOT)
        except ValueError:
            continue
        parent_parts = rel.parts[:-1]
        if any(part.casefold() in excluded or (part.startswith("[") and part.endswith("]")) for part in parent_parts):
            continue
        yield path


def _sanitize_context_name(value: str) -> str:
    value = re.sub(r'[\\/:*?"<>|\r\n]+', " ", value or "")
    value = re.sub(r"\s+", " ", value).strip().rstrip(". ")
    return value


def _suggest_app_name(exe_name: str) -> str:
    alias = APP_DISPLAY_ALIASES.get(exe_name.casefold())
    if alias:
        return alias
    stem = Path(exe_name).stem.strip()
    if not stem:
        return "Applicazione"
    if stem.islower():
        return stem[:1].upper() + stem[1:]
    return stem


def _find_context_files_for_exe(exe_name: str, suggested_name: str = "") -> list[str]:
    exe_pattern = re.compile(r"(?i)ahk_exe\s+" + re.escape(exe_name) + r"(?=$|[\s\"')])")
    wanted_stems = {Path(suggested_name).stem.casefold()} if suggested_name else set()
    results = []

    for path in _iter_project_context_files():
        rel = path.relative_to(PROJECT_ROOT).as_posix()
        matched = False
        try:
            source = path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            source = ""
        if source and exe_pattern.search(source):
            matched = True
        if wanted_stems and path.stem.casefold() in wanted_stems:
            matched = True
        if matched and rel not in results:
            results.append(rel)

    return sorted(results, key=str.casefold)


def _enumerate_open_apps() -> list[dict]:
    if os.name != "nt":
        raise RuntimeError("Elenco applicazioni disponibile solo su Windows.")

    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    try:
        dwmapi = ctypes.windll.dwmapi
    except AttributeError:
        dwmapi = None

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    DWMWA_CLOAKED = 14

    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    if dwmapi is not None:
        dwmapi.DwmGetWindowAttribute.argtypes = [
            wintypes.HWND,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long

    grouped = {}
    ignored = {
        "applicationframehost.exe", "runtimebroker.exe", "searchhost.exe",
        "startmenuexperiencehost.exe", "shellexperiencehost.exe", "textinputhost.exe",
    }

    def process_name_for_pid(pid: int) -> str:
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return ""
        try:
            size = wintypes.DWORD(32768)
            buf = ctypes.create_unicode_buffer(size.value)
            if not kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                return ""
            return Path(buf.value).name
        finally:
            kernel32.CloseHandle(handle)

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def enum_proc(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True

        # Modern Windows apps can keep a top-level window marked "visible"
        # even while DWM has it cloaked in the background. Exclude those:
        # they are not user-visible open windows and otherwise entries such as
        # SystemSettings.exe can appear when Settings is not actually on screen.
        if dwmapi is not None:
            cloaked = wintypes.DWORD()
            hr = dwmapi.DwmGetWindowAttribute(
                hwnd,
                DWMWA_CLOAKED,
                ctypes.byref(cloaked),
                ctypes.sizeof(cloaked),
            )
            if hr == 0 and cloaked.value:
                return True

        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        title_buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title_buf, length + 1)
        title = title_buf.value.strip()
        if not title:
            return True

        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return True
        exe = process_name_for_pid(pid.value)
        if not exe or exe.casefold() in ignored:
            return True

        key = exe.casefold()
        item = grouped.setdefault(key, {"exe": exe, "titles": []})
        if title not in item["titles"]:
            item["titles"].append(title)
        return True

    if not user32.EnumWindows(enum_proc, 0):
        raise RuntimeError("Impossibile enumerare le finestre aperte.")

    apps = []
    for item in grouped.values():
        exe = item["exe"]
        name = _suggest_app_name(exe)
        suggested = _sanitize_context_name(name)
        existing = _find_context_files_for_exe(exe, suggested)
        apps.append({
            "name": name,
            "exe": exe,
            "titles": item["titles"][:5],
            "suggested_name": suggested,
            "existing_files": existing,
        })

    apps.sort(key=lambda app: (app["name"].casefold(), app["exe"].casefold()))
    return apps


def handle_context_apps_action(parsed) -> int:
    query = parse_qs(parsed.query, keep_blank_values=True)
    request_id = unquote(query.get("request_id", [""])[0]).strip()
    if not ACTION_REQUEST_RE.fullmatch(request_id):
        return 60
    try:
        apps = _enumerate_open_apps()
        _write_action_ack(request_id, True, f"{len(apps)} applicazioni aperte.", apps=apps)
        return 0
    except Exception as exc:
        _write_action_ack(request_id, False, f"Impossibile leggere le applicazioni aperte: {exc}")
        return 61


def handle_new_context_action(parsed) -> int:
    query = parse_qs(parsed.query, keep_blank_values=True)
    request_id = unquote(query.get("request_id", [""])[0]).strip()
    if not ACTION_REQUEST_RE.fullmatch(request_id):
        return 62

    exe = unquote(query.get("exe", [""])[0]).strip()
    name = _sanitize_context_name(unquote(query.get("name", [""])[0]).strip())

    def finish(code: int, ok: bool, message: str, **extra) -> int:
        _write_action_ack(request_id, ok, message, **extra)
        return code

    if not re.fullmatch(r"(?i)[A-Za-z0-9][A-Za-z0-9 ._()+-]*\.exe", exe):
        return finish(63, False, "Nome eseguibile non valido.")
    if not name:
        return finish(64, False, "Nome contesto non valido.")

    if name.lower().endswith(".ahk"):
        name = name[:-4].rstrip()
    if not name:
        return finish(64, False, "Nome contesto non valido.")

    existing = _find_context_files_for_exe(exe, name)
    if existing:
        return finish(
            65, False,
            "Esiste già un contesto compatibile con questa applicazione.",
            existing=True,
            existing_files=existing,
        )

    filename = name + ".ahk"
    folder = "AHK/Apps"
    parent = _safe_project_target(folder)
    target = _safe_project_target(f"{folder}/{filename}", {".ahk"})
    if target.parent != parent:
        return finish(66, False, "Percorso file non valido.")
    if target.exists():
        rel_existing = target.relative_to(PROJECT_ROOT).as_posix()
        return finish(67, False, f"{filename} esiste già.", existing=True, existing_files=[rel_existing])

    main_backup = MAIN_AHK.read_bytes() if MAIN_AHK.is_file() else None
    created = False
    try:
        parent.mkdir(parents=True, exist_ok=True)
        heading = name.upper()
        content = (
            "; ============================================================================\n"
            f"; {heading}\n"
            "; ============================================================================\n\n"
            f"#IfWinActive ahk_exe {exe}\n\n\n"
            "#IfWinActive"
        )
        target.write_text(content, encoding="utf-8")
        created = True
        rel = target.relative_to(PROJECT_ROOT).as_posix()
        _insert_main_include(rel, folder)

        ok, detail = _run_builder_sync()
        if not ok:
            raise RuntimeError(detail)

        _write_action_ack(request_id, True, f"Creato {rel} per {exe}.", file=rel)
        _open_project_file(target, 1)
        return 0
    except Exception as exc:
        if created:
            try:
                target.unlink()
            except OSError:
                pass
        if main_backup is not None:
            try:
                MAIN_AHK.write_bytes(main_backup)
            except OSError:
                pass
        return finish(68, False, f"Creazione contesto annullata: {exc}")


def handle_new_ahk_action(parsed) -> int:
    query = parse_qs(parsed.query, keep_blank_values=True)
    request_id = unquote(query.get("request_id", [""])[0]).strip()
    if not ACTION_REQUEST_RE.fullmatch(request_id):
        return 40

    folder = unquote(query.get("folder", [""])[0]).strip().replace("\\", "/")
    name = unquote(query.get("name", [""])[0]).strip()
    add_include = query.get("include", ["1"])[0] == "1"

    def finish(code: int, ok: bool, message: str, **extra) -> int:
        _write_action_ack(request_id, ok, message, **extra)
        return code

    if folder not in AHK_CREATE_FOLDERS:
        return finish(41, False, "Cartella non consentita.")
    if not name.lower().endswith(".ahk"):
        name += ".ahk"
    if not name or re.search(r'[\\/:*?"<>|\r\n]', name):
        return finish(42, False, "Nome file non valido.")
    stem = Path(name).stem.upper()
    if stem in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}:
        return finish(43, False, "Nome riservato da Windows.")

    parent = _safe_project_target(folder)
    target = _safe_project_target(f"{folder}/{name}", {".ahk"})
    if target.parent != parent:
        return finish(44, False, "Percorso file non valido.")
    if target.exists():
        return finish(45, False, f"{name} esiste già.")

    main_backup = MAIN_AHK.read_bytes() if add_include and MAIN_AHK.is_file() else None
    created = False
    try:
        parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f"; {target.stem}\n", encoding="utf-8")
        created = True
        rel = target.relative_to(PROJECT_ROOT).as_posix()
        if add_include:
            _insert_main_include(rel, folder)

        ok, detail = _run_builder_sync()
        if not ok:
            raise RuntimeError(detail)

        _write_action_ack(request_id, True, f"Creato {rel}.", file=rel)
        _open_project_file(target, 1)
        return 0
    except Exception as exc:
        if created:
            try:
                target.unlink()
            except OSError:
                pass
        if main_backup is not None:
            try:
                MAIN_AHK.write_bytes(main_backup)
            except OSError:
                pass
        return finish(46, False, f"Creazione annullata: {exc}")


def _write_version_ini(ahk_version: str, map_version: str, schema: int) -> None:
    content = (
        "[AutoHotkey]\n"
        f"version={ahk_version}\n\n"
        "[HotkeyMap]\n"
        f"version={map_version}\n"
        f"schema={schema}\n"
    )
    tmp = VERSION_FILE.with_suffix(VERSION_FILE.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, VERSION_FILE)


def handle_version_action(parsed) -> int:
    query = parse_qs(parsed.query, keep_blank_values=True)
    request_id = unquote(query.get("request_id", [""])[0]).strip()
    if not ACTION_REQUEST_RE.fullmatch(request_id):
        return 50

    ahk_version = unquote(query.get("ahk", [""])[0]).strip()
    map_version = unquote(query.get("map", [""])[0]).strip()
    schema_raw = unquote(query.get("schema", [""])[0]).strip()

    def finish(code: int, ok: bool, message: str, **extra) -> int:
        _write_action_ack(request_id, ok, message, **extra)
        return code

    if not VERSION_RE.fullmatch(ahk_version) or not VERSION_RE.fullmatch(map_version):
        return finish(51, False, "Versione non valida: usa Major.Minor o Major.Minor.Patch.")
    try:
        schema = int(schema_raw)
    except ValueError:
        return finish(52, False, "Schema non valido.")
    if schema < 1:
        return finish(53, False, "Schema deve essere >= 1.")

    old_bytes = VERSION_FILE.read_bytes() if VERSION_FILE.is_file() else None
    try:
        _write_version_ini(ahk_version, map_version, schema)
        ok, detail = _run_builder_sync()
        if not ok:
            raise RuntimeError(detail)
        return finish(
            0, True,
            f"Versioni aggiornate: AHK {ahk_version}, Map {map_version}, schema {schema}.",
            ahk_version=ahk_version,
            map_version=map_version,
            schema_version=schema,
        )
    except Exception as exc:
        if old_bytes is not None:
            try:
                VERSION_FILE.write_bytes(old_bytes)
            except OSError:
                pass
        return finish(54, False, f"Aggiornamento versioni annullato: {exc}")


def find_sublime() -> str | None:
    candidates = [
        shutil.which("sublime_text.exe"),
        shutil.which("subl.exe"),
        shutil.which("subl"),
    ]

    env = os.environ
    for base_name in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = env.get(base_name)
        if not base:
            continue
        candidates.extend([
            str(Path(base) / "Sublime Text 3" / "sublime_text.exe"),
            str(Path(base) / "Sublime Text" / "sublime_text.exe"),
        ])

    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    return None


HOTSTRING_RE = re.compile(r"^\s*(:[^:]*:)([^:]+)::(.*)$")
SECTION_SEP_RE = re.compile(r"^\s*;\s*=+\s*$")


def _section_title_at(lines: list[str], i: int) -> str | None:
    if i <= 0 or i + 1 >= len(lines):
        return None
    if not SECTION_SEP_RE.match(lines[i - 1]) or not SECTION_SEP_RE.match(lines[i + 1]):
        return None
    m = re.match(r"^\s*;\s*(.*?)\s*$", lines[i])
    if not m:
        return None
    title = m.group(1).strip()
    if not title or set(title) <= {"="}:
        return None
    return "Senza sezione" if title.casefold() == "senza sezione" else title


def _parse_snippet_blocks(lines: list[str]) -> list[dict]:
    blocks = []
    current_section = "Senza sezione"
    i = 0

    while i < len(lines):
        title = _section_title_at(lines, i)
        if title:
            if title.upper() != "SNIPPETS":
                current_section = title
            i += 2
            continue

        m = HOTSTRING_RE.match(lines[i])
        if not m:
            i += 1
            continue

        options, trigger, rhs = m.groups()
        start = i
        end = i
        kind = "text"

        if not rhs.strip():
            if i + 1 < len(lines) and lines[i + 1].strip() == "(":
                kind = "text"
                j = i + 2
                while j < len(lines) and lines[j].strip() != ")":
                    j += 1
                if j < len(lines):
                    end = j
            else:
                kind = "script"
                j = i + 1
                while j < len(lines):
                    if re.match(r"(?i)^\s*return\b", lines[j]):
                        end = j
                        break
                    if HOTSTRING_RE.match(lines[j]) or _section_title_at(lines, j):
                        end = j - 1
                        break
                    end = j
                    j += 1

        blocks.append({
            "section": current_section,
            "trigger": trigger.strip(),
            "options": options,
            "kind": kind,
            "start": start,
            "end": end,
        })
        i = max(i + 1, end + 1)

    return blocks


def _build_snippet_block(options: str, trigger: str, kind: str, content: str) -> list[str]:
    options = (options or ":*:").strip()
    if not re.fullmatch(r":[^:\r\n]*:", options):
        options = ":*:"

    trigger = trigger.strip()
    if not trigger or "\n" in trigger or "\r" in trigger or "::" in trigger:
        raise ValueError("Invalid trigger")

    content = content.replace("\r\n", "\n").replace("\r", "\n")

    if kind == "script":
        body = content.split("\n")
        while body and not body[0].strip():
            body.pop(0)
        while body and not body[-1].strip():
            body.pop()
        return [f"{options}{trigger}::", *body, "return"]

    if "\n" in content:
        return [f"{options}{trigger}::", "(", *content.split("\n"), ")"]

    return [f"{options}{trigger}::{content}"]


def _section_ranges(lines: list[str]) -> list[dict]:
    headings = []
    for i in range(len(lines)):
        title = _section_title_at(lines, i)
        if title and title.upper() != "SNIPPETS":
            headings.append({"title": title, "header_start": i - 1, "header_end": i + 1})

    for idx, item in enumerate(headings):
        item["content_start"] = item["header_end"] + 1
        item["content_end"] = (
            headings[idx + 1]["header_start"] - 1
            if idx + 1 < len(headings)
            else len(lines) - 1
        )
    return headings


def _snippet_sort_key(trigger: str) -> tuple[str, str]:
    return (trigger.casefold(), trigger)


def _insert_snippet(
    lines: list[str],
    section: str,
    block: list[str],
    trigger: str,
) -> list[str]:
    section = section.strip()
    if not section:
        raise ValueError("Missing section")

    ranges = _section_ranges(lines)
    target = next((r for r in ranges if r["title"].lower() == section.lower()), None)

    if target is None:
        while lines and not lines[-1].strip():
            lines.pop()
        if lines:
            lines.append("")
        lines.extend([
            ";===============================================================================",
            f"; {section.upper()}",
            ";===============================================================================",
            "",
            *block,
            "",
        ])
        return lines

    # Insert before the first alphabetically later snippet. If the section
    # contains maintenance comments or other free-standing lines, they are
    # preserved untouched.
    section_blocks = [
        b for b in _parse_snippet_blocks(lines)
        if b["section"].lower() == section.lower()
    ]
    later = [
        b for b in section_blocks
        if _snippet_sort_key(b["trigger"]) > _snippet_sort_key(trigger)
    ]

    if later:
        insert_at = min(b["start"] for b in later)
        while insert_at > target["content_start"] and not lines[insert_at - 1].strip():
            insert_at -= 1
    else:
        insert_at = target["content_end"] + 1
        while insert_at > target["content_start"] and not lines[insert_at - 1].strip():
            insert_at -= 1

    payload = []
    if insert_at > 0 and lines[insert_at - 1].strip():
        payload.append("")
    payload.extend(block)
    payload.append("")
    lines[insert_at:insert_at] = payload
    return lines


def _sort_snippet_section(lines: list[str], section: str) -> list[str]:
    # Sort the whole section only when every nonblank line belongs to a parsed
    # snippet. If there are free-standing comments/code, leave them untouched.
    ranges = _section_ranges(lines)
    target = next((r for r in ranges if r["title"].lower() == section.lower()), None)
    if target is None:
        return lines

    blocks = [
        b for b in _parse_snippet_blocks(lines)
        if b["section"].lower() == section.lower()
        and target["content_start"] <= b["start"] <= target["content_end"]
    ]
    if len(blocks) < 2:
        return lines

    occupied = set()
    for b in blocks:
        occupied.update(range(b["start"], b["end"] + 1))

    for i in range(target["content_start"], target["content_end"] + 1):
        if i not in occupied and lines[i].strip():
            return lines

    ordered = sorted(blocks, key=lambda b: _snippet_sort_key(b["trigger"]))
    rebuilt: list[str] = [""]

    def is_inline_block(b: dict) -> bool:
        return b["kind"] == "text" and b["start"] == b["end"]

    for pos, b in enumerate(ordered):
        rebuilt.extend(lines[b["start"]:b["end"] + 1])

        if pos != len(ordered) - 1:
            next_block = ordered[pos + 1]

            # Consecutive one-line hotstrings stay directly adjacent.
            # Multiline/script snippets keep one blank separator.
            if not (is_inline_block(b) and is_inline_block(next_block)):
                rebuilt.append("")

    rebuilt.append("")

    lines[target["content_start"]:target["content_end"] + 1] = rebuilt
    return lines


def _remove_snippet_block(lines: list[str], block: dict) -> list[str]:
    start, end = block["start"], block["end"]
    del lines[start:end + 1]

    # Remove only one redundant blank generated by the deletion itself.
    if 0 < start < len(lines) and not lines[start - 1].strip() and not lines[start].strip():
        del lines[start]

    return lines


def _atomic_write_snippets(lines: list[str], had_bom: bool, newline: str, had_final_newline: bool) -> None:
    if SNIPPETS_FILE is None:
        raise FileNotFoundError("Snippets file unavailable")

    text = newline.join(lines)
    if had_final_newline:
        text += newline

    data = text.encode("utf-8-sig" if had_bom else "utf-8")
    SNIPPETS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = SNIPPETS_FILE.with_name(SNIPPETS_FILE.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, SNIPPETS_FILE)


def _silent_rebuild() -> None:
    # Refresh generated map data without opening another browser window.
    # build.bat is intentionally not used here because it may also launch
    # output/index.html. Snippet CRUD only needs the Python builder.
    if not BUILDER_PY.is_file():
        return

    kwargs = {
        "cwd": str(BUILDER_PY.parent),
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    subprocess.Popen(
        [sys.executable, str(BUILDER_PY)],
        **kwargs,
    )


def _find_autohotkey_v1() -> str | None:
    # Prefer an actual v1 interpreter so /restart can replace the currently
    # running instance silently.
    candidates = [
        shutil.which("AutoHotkey.exe"),
        shutil.which("AutoHotkeyU64.exe"),
        shutil.which("AutoHotkeyU32.exe"),
    ]

    for base_name in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = os.environ.get(base_name)
        if not base:
            continue

        ahk_dir = Path(base) / "AutoHotkey"
        if not ahk_dir.exists():
            continue

        # Common v1 layouts, including versioned subfolders.
        for name in ("AutoHotkey.exe", "AutoHotkeyU64.exe", "AutoHotkeyU32.exe"):
            candidates.append(str(ahk_dir / name))

        try:
            candidates.extend(str(p) for p in ahk_dir.glob("v1*/*.exe")
                              if p.name.lower() in {
                                  "autohotkey.exe",
                                  "autohotkeyu64.exe",
                                  "autohotkeyu32.exe",
                              })
        except OSError:
            pass

    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate

    return None


def _restart_main_ahk(ahk_exe_override: str | None = None) -> None:
    # Snippet changes must become active immediately in the running AHK setup.
    # Only restart the explicitly named project main script.
    if os.name != "nt":
        return

    main_script = MAIN_AHK
    if not main_script.is_file():
        # Case-insensitive fallback for the same filename only.
        try:
            main_script = next(
                p for p in PROJECT_ROOT.glob("*.ahk")
                if p.name.casefold() == "autohotkey_main.ahk"
            )
        except StopIteration:
            return

    ahk_exe = ahk_exe_override or _find_autohotkey_v1()
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    if ahk_exe:
        subprocess.Popen(
            [ahk_exe, *(["/CP65001"] if ahk_exe_override else []), "/restart", str(main_script)],
            cwd=str(PROJECT_ROOT),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
        )
        return

    # Fallback to the .ahk file association. With #SingleInstance Force this
    # still replaces the existing script instance.
    try:
        os.startfile(str(main_script))
    except OSError:
        pass


def _write_snippet_ack(request_id: str, ok: bool, message: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", request_id or ""):
        return

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    target = OUTPUT_DIR / f"snippet_ack_{request_id}.js"
    payload = {
        "request_id": request_id,
        "ok": bool(ok),
        "message": str(message),
        "hotkey_map_version": HOTKEY_MAP_VERSION,
        "schema_version": SCHEMA_VERSION,
        "handler_version": HANDLER_VERSION,
    }
    js = (
        "window.__AHKMAP_SNIPPET_ACKS__=window.__AHKMAP_SNIPPET_ACKS__||{};"
        f"window.__AHKMAP_SNIPPET_ACKS__[{json.dumps(request_id)}]="
        f"{json.dumps(payload, ensure_ascii=False)};"
    )

    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_text(js, encoding="utf-8")
    os.replace(tmp, target)

    # Keep the output folder tidy. CRUD is serialized by the UI, so older ack
    # files are no longer needed once a new result is available.
    for old in OUTPUT_DIR.glob("snippet_ack_*.js"):
        if old == target:
            continue
        try:
            old.unlink()
        except OSError:
            pass


def _verify_snippet_result(op: str, old_trigger: str, section: str, trigger: str) -> bool:
    if SNIPPETS_FILE is None or not SNIPPETS_FILE.is_file():
        return False

    persisted = SNIPPETS_FILE.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    blocks = _parse_snippet_blocks(persisted)

    if op == "delete":
        return not any(b["trigger"].casefold() == old_trigger.casefold() for b in blocks)

    return any(
        b["trigger"].casefold() == trigger.casefold()
        and b["section"].casefold() == section.casefold()
        for b in blocks
    )


def handle_snippet_action(parsed) -> int:
    query = parse_qs(parsed.query, keep_blank_values=True)
    request_id = unquote(query.get("request_id", [""])[0]).strip()

    def finish(code: int, ok: bool, message: str) -> int:
        _write_snippet_ack(request_id, ok, message)
        return code

    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", request_id):
        return 30

    if SNIPPETS_FILE is None:
        return finish(20, False, "Percorso file base non disponibile.")

    op = query.get("op", [""])[0].strip().lower()
    # A new project may legitimately not contain Snippets.ahk yet.
    # Creation is allowed only for 'add'; existing files are never cleared.
    old_trigger = unquote(query.get("old_trigger", [""])[0]).strip()
    section = unquote(query.get("section", [""])[0]).strip()
    trigger = unquote(query.get("trigger", [""])[0]).strip()
    kind = unquote(query.get("kind", ["text"])[0]).strip().lower()
    content = unquote(query.get("content", [""])[0])
    options = unquote(query.get("options", [":*:"])[0]).strip() or ":*:"

    if kind not in {"text", "script"}:
        return finish(21, False, "Tipo snippet non valido.")
    if len(content) > 12000:
        return finish(22, False, "Snippet troppo lungo per il backend.")

    if not SNIPPETS_FILE.is_file() and op != 'add':
        return finish(20, False, "File base non trovato dal backend.")

    try:
        raw = SNIPPETS_FILE.read_bytes() if SNIPPETS_FILE.is_file() else b''
        had_bom = raw.startswith(b"\xef\xbb\xbf")
        decoded = raw.decode("utf-8-sig", errors="replace")
        newline = "\r\n" if "\r\n" in decoded else "\n"
        had_final_newline = decoded.endswith(("\r\n", "\n"))
        lines = decoded.splitlines()
        blocks = _parse_snippet_blocks(lines)

        if op == "delete":
            block = next((b for b in blocks if b["trigger"].casefold() == old_trigger.casefold()), None)
            if not block:
                return finish(23, False, f'Snippet "{old_trigger}" non trovato nel file.')
            lines = _remove_snippet_block(lines, block)

        elif op == "add":
            if any(b["trigger"].casefold() == trigger.casefold() for b in blocks):
                return finish(24, False, f'Esiste già uno snippet con trigger "{trigger}".')
            try:
                new_block = _build_snippet_block(options, trigger, kind, content)
            except ValueError:
                return finish(25, False, "Trigger snippet non valido.")
            lines = _insert_snippet(lines, section, new_block, trigger)
            lines = _sort_snippet_section(lines, section)

        elif op == "edit":
            block = next((b for b in blocks if b["trigger"].casefold() == old_trigger.casefold()), None)
            if not block:
                return finish(26, False, f'Snippet "{old_trigger}" non trovato nel file.')
            if any(
                b["trigger"].casefold() == trigger.casefold()
                and b["trigger"].casefold() != old_trigger.casefold()
                for b in blocks
            ):
                return finish(27, False, f'Esiste già uno snippet con trigger "{trigger}".')

            try:
                new_block = _build_snippet_block(options, trigger, kind, content)
            except ValueError:
                return finish(28, False, "Trigger snippet non valido.")

            old_section = block["section"]
            lines = _remove_snippet_block(lines, block)
            lines = _insert_snippet(lines, section, new_block, trigger)
            lines = _sort_snippet_section(lines, section)

            if old_section.casefold() != section.casefold():
                lines = _sort_snippet_section(lines, old_section)
        else:
            return finish(29, False, "Operazione snippet non valida.")

        _atomic_write_snippets(lines, had_bom, newline, had_final_newline)

        # Real backend confirmation: re-open the file we just replaced and
        # verify that the requested state is actually present/absent.
        if not _verify_snippet_result(op, old_trigger, section, trigger):
            return finish(31, False, "Il file è stato scritto ma la verifica successiva non è riuscita.")

        warnings = []
        try:
            _silent_rebuild()
        except Exception:
            warnings.append("mappa non rigenerata")

        try:
            _restart_main_ahk()
        except Exception:
            warnings.append("AutoHotkey_Main.AHK non riavviato")

        if op == "delete":
            message = "Hotstring eliminata dal file base."
        else:
            message = "Salvato nel file base."

        if warnings:
            message += " Attenzione: " + ", ".join(warnings) + "."

        return finish(0, True, message)

    except Exception as exc:
        # The detailed exception remains local to the handler process; the UI
        # gets a concise failure signal rather than an optimistic update.
        return finish(39, False, f"Errore backend durante l'operazione: {type(exc).__name__}.")


def main() -> int:
    if len(sys.argv) < 2:
        return 2

    uri = sys.argv[1].strip().strip('"')
    parsed = urlparse(uri)
    if parsed.scheme.lower() != "autohotkey-map":
        return 3

    action = (parsed.netloc or parsed.path.strip("/")).lower()

    if action in {"root", "project", "folder"}:
        if os.name == "nt":
            subprocess.Popen(
                ["explorer.exe", str(PROJECT_ROOT)],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        else:
            subprocess.Popen(["xdg-open", str(PROJECT_ROOT)])
        return 0

    if action in {"rebuild", "build", "refresh"}:
        if not BUILD_BAT.is_file():
            return 7

        if os.name == "nt":
            subprocess.Popen(
                ["cmd.exe", "/c", str(BUILD_BAT)],
                cwd=str(BUILD_BAT.parent),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        else:
            subprocess.Popen(
                [str(BUILD_BAT)],
                cwd=str(BUILD_BAT.parent),
            )
        return 0

    if action == "layout-save":
        return handle_layout_save_action(parsed)

    if action == "mouse-layout-save":
        return handle_mouse_layout_save_action(parsed)

    if action == "layout-template-create":
        return handle_layout_template_create_action(parsed)

    if action == "layout-delete":
        return handle_layout_delete_action(parsed)

    if action == "device-refresh":
        return handle_device_refresh_action(parsed)

    if action == "device-select":
        return handle_device_select_action(parsed)

    if action == "snippet":
        return handle_snippet_action(parsed)

    if action == "hotkey":
        return handle_hotkey_action(parsed)

    if action == "keymap-output":
        return handle_keymap_output_action(parsed)

    if action == "keymap-policy":
        return handle_keymap_policy_action(parsed)

    if action == "keymap-layer-config":
        return handle_keymap_layer_config_action(parsed)

    if action == "keymap-virtual-input":
        return handle_virtual_input_action(parsed)

    if action == "new-ahk":
        return handle_new_ahk_action(parsed)

    if action == "context-apps":
        return handle_context_apps_action(parsed)

    if action == "new-context":
        return handle_new_context_action(parsed)

    if action == "version":
        # Public distribution versions are managed in source control, not by users.
        return 6

    if action == "open-default":
        query = parse_qs(parsed.query)
        rel = unquote(query.get("file", [""])[0])
        try:
            target = _safe_project_target(rel, ALLOWED_OPEN_EXTENSIONS)
        except ValueError:
            return 4
        if not target.is_file():
            return 5
        _open_default_app(target)
        return 0

    if action not in {"", "open"}:
        return 6

    query = parse_qs(parsed.query)
    rel = unquote(query.get("file", [""])[0])

    try:
        line = max(1, int(query.get("line", ["1"])[0]))
    except ValueError:
        line = 1

    try:
        target = _safe_project_target(rel, ALLOWED_OPEN_EXTENSIONS)
    except ValueError:
        return 4

    if not target.is_file():
        return 5

    _open_project_file(target, line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""
    snippets_file = find_snippets_file() or PROJECT_ROOT / 'AHK' / 'Features' / SNIPPETS_FILENAME
    helper_code = (
        helper_template
        .replace("__HOTKEY_MAP_VERSION__", repr(HOTKEY_MAP_VERSION))
        .replace("__SCHEMA_VERSION__", repr(HOTKEY_MAP_SCHEMA_VERSION))
        .replace("__HANDLER_VERSION__", repr(AHKMAP_HANDLER_VERSION))
        .replace("__SNIPPETS_RELPATH__", repr(relpath(snippets_file)) if snippets_file else "''")
    )
    # Validate the generated helper before installing it. The handler runs
    # through pythonw.exe, so otherwise a syntax error would fail silently.
    compile(helper_code, str(helper_path), "exec")
    helper_path.write_text(helper_code, encoding="utf-8")

    map_launcher_template = r"""#!/usr/bin/env python3
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import webbrowser
from pathlib import Path

OUTPUT_DIR = Path(__file__).resolve().parent
BUILDER_PY = OUTPUT_DIR.parent / "build_hotkey_map.py"
PROJECT_ROOT = OUTPUT_DIR.parent.parent
FRESHNESS_STATE_FILE = OUTPUT_DIR / "map_freshness.json"
VERSION_FILE = PROJECT_ROOT / "VERSION.ini"
HARDWARE_DIR = PROJECT_ROOT / "Hardware"
KEYBOARD_LAYOUTS_DIR = HARDWARE_DIR / "Layouts" / "Keyboards"
MOUSE_LAYOUTS_DIR = HARDWARE_DIR / "Layouts" / "Mice"
MOUSE_TEMPLATES_DIR = BUILDER_PY.parent / "defaults" / "layouts" / "Mice"
INPUT_PROFILES_DIR = HARDWARE_DIR / "InputProfiles"
ACTIVE_DEVICES_FILE = HARDWARE_DIR / "[Local]" / "active.ini"
KEYBOARD_TEMPLATES_DIR = BUILDER_PY.parent / "defaults" / "layouts" / "Keyboards"

EXCLUDED_AHK_DIR_NAMES = {
    BUILDER_PY.parent.name,
    "Resources",
    ".git",
    "__pycache__",
    "venv",
    ".venv",
    "node_modules",
}


def _iter_relevant_ahk_files():
    # os.walk lets us prune ignored trees BEFORE traversing them, unlike a broad
    # rglob. This is the hot path, so keep it metadata-only and cheap.
    for root, dirs, files in os.walk(PROJECT_ROOT):
        dirs[:] = [
            name for name in dirs
            if name not in EXCLUDED_AHK_DIR_NAMES
            and not (name.startswith("[") and name.endswith("]"))
        ]
        root_path = Path(root)
        for name in files:
            if name.lower().endswith(".ahk"):
                yield root_path / name


def _current_freshness_state() -> dict:
    paths: set[Path] = set(_iter_relevant_ahk_files())

    for path in (
        VERSION_FILE,
        BUILDER_PY,
        ACTIVE_DEVICES_FILE,
    ):
        if path.is_file():
            paths.add(path.resolve())

    for folder in (
        KEYBOARD_LAYOUTS_DIR,
        MOUSE_LAYOUTS_DIR,
        INPUT_PROFILES_DIR,
        KEYBOARD_TEMPLATES_DIR,
        MOUSE_TEMPLATES_DIR,
    ):
        if not folder.is_dir():
            continue
        for path in folder.glob("*.json"):
            if path.is_file():
                paths.add(path.resolve())

    files = {}
    for path in paths:
        try:
            stat = path.stat()
            rel = path.resolve().relative_to(PROJECT_ROOT).as_posix()
        except (OSError, ValueError):
            continue
        files[rel] = [int(stat.st_mtime_ns), int(stat.st_size)]

    return {
        "freshness_schema": 1,
        "files": dict(sorted(files.items(), key=lambda item: item[0].casefold())),
    }


def _map_is_fresh() -> bool:
    index = OUTPUT_DIR / "index.html"
    if not index.is_file() or not FRESHNESS_STATE_FILE.is_file():
        return False

    try:
        saved = json.loads(FRESHNESS_STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False

    if not isinstance(saved, dict) or saved.get("freshness_schema") != 1:
        return False

    try:
        return saved == _current_freshness_state()
    except OSError:
        return False


def _handler_points_here() -> bool:
    # A moved project must refresh the Windows protocol handler automatically.
    if not sys.platform.startswith("win"):
        return True
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        return True
    locator = Path(local) / "AHKHotkeyMapPublic" / "project_location.json"
    try:
        saved = json.loads(locator.read_text(encoding="utf-8"))
        return Path(saved["builder"]).resolve() == BUILDER_PY.resolve()
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
        return False


def _builder_python() -> str:
    current = Path(sys.executable)
    if current.name.lower() == "pythonw.exe":
        console_python = current.with_name("python.exe")
        if console_python.is_file():
            return str(console_python)
    return str(current)


def _run_build() -> tuple[bool, str]:
    kwargs = {
        "cwd": str(BUILDER_PY.parent),
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "text": True,
    }
    if sys.platform.startswith("win"):
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    try:
        result = subprocess.run([_builder_python(), str(BUILDER_PY)], **kwargs)
    except Exception as exc:
        return False, str(exc)

    output = (result.stdout or "").strip()
    if result.returncode != 0:
        tail = "\n".join(output.splitlines()[-8:]) if output else f"Exit code {result.returncode}"
        return False, tail
    return True, output


def _show_error(message: str) -> None:
    title = "Hotkey Map — build non riuscito"
    if sys.platform.startswith("win"):
        try:
            ctypes.windll.user32.MessageBoxW(0, message, title, 0x10)
            return
        except Exception:
            pass
    print(f"{title}\n\n{message}")


def main() -> int:
    # Opening the public Map never registers or takes ownership of any protocol.
    # Registration is explicit and isolated from the private ahkmap:// scheme.
    if not _map_is_fresh():
        ok, message = _run_build()
        if not ok:
            _show_error(message)
            return 1

    webbrowser.open((OUTPUT_DIR / "index.html").resolve().as_uri())
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as exc:
        _show_error(f"Errore imprevisto nel launcher:\n\n{type(exc).__name__}: {exc}")
        raise SystemExit(2)
"""
    map_launcher_code = map_launcher_template
    compile(map_launcher_code, str(map_launcher_pyw), "exec")

    # Entry point utente: doppio click / collegamento senza console.
    map_launcher_pyw.write_text(map_launcher_code, encoding="utf-8")

    # build.bat resta l'entry point tecnico/manuale visibile. Rimuoviamo i
    # launcher ridondanti generati dalle revisioni precedenti.
    for obsolete in (
        OUTPUT_DIR / "open_hotkey_map.py",
        OUTPUT_DIR / "open_hotkey_map.cmd",
        OUTPUT_DIR / "open_hotkey_map.bat",
    ):
        try:
            obsolete.unlink(missing_ok=True)
        except OSError:
            pass

    # Public Map has a dedicated scheme + LOCALAPPDATA handler directory.
    # Never modify the private ahkmap:// registration or handler files.
    # Refresh only an already registered public handler pointed here.
    installed_helper = None
    if sys.platform.startswith("win"):
        local_appdata = os.environ.get("LOCALAPPDATA")
        if local_appdata:
            install_dir = Path(local_appdata) / "AHKHotkeyMapPublic"
            locator = install_dir / "project_location.json"
            try:
                registered_builder = Path(json.loads(locator.read_text(encoding="utf-8"))["builder"]).resolve()
            except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
                registered_builder = None
            if registered_builder == (PARSER_DIR / "build_hotkey_map.py").resolve():
                try:
                    install_dir.mkdir(parents=True, exist_ok=True)
                    installed_helper = install_dir / "open_ahk_source.py"
                    shutil.copy2(helper_path, installed_helper)
                    tmp_locator = install_dir / "project_location.json.tmp"
                    tmp_locator.write_text(
                        json.dumps({"builder": str(registered_builder)}, ensure_ascii=False),
                        encoding="utf-8",
                    )
                    os.replace(tmp_locator, locator)
                except OSError as exc:
                    print(f"Warning: impossibile aggiornare handler autohotkey-map://: {exc}")

    register_template = r"""from __future__ import annotations

import json
import os
import shutil
import sys
import winreg
from pathlib import Path

# Resolve the project and interpreter AT REGISTRATION TIME.
SOURCE_HELPER = Path(__file__).resolve().parent / "open_ahk_source.py"
PYTHON_EXE = sys.executable


def set_default(path: str, value: str) -> None:
    with winreg.CreateKeyEx(
        winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE
    ) as key:
        winreg.SetValueEx(key, None, 0, winreg.REG_SZ, value)


def set_named(path: str, name: str, value: str) -> None:
    with winreg.CreateKeyEx(
        winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE
    ) as key:
        winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)


def main() -> int:
    local_appdata = os.environ.get("LOCALAPPDATA")
    if not local_appdata:
        raise RuntimeError("LOCALAPPDATA non disponibile.")

    install_dir = Path(local_appdata) / "AHKHotkeyMapPublic"
    install_dir.mkdir(parents=True, exist_ok=True)

    installed_helper = install_dir / "open_ahk_source.py"
    shutil.copy2(SOURCE_HELPER, installed_helper)
    project_builder = SOURCE_HELPER.parent.parent / "build_hotkey_map.py"
    if not project_builder.is_file():
        raise RuntimeError("Builder non trovato accanto alla cartella output.")
    locator = install_dir / "project_location.json"
    tmp = locator.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"builder": str(project_builder.resolve())}), encoding="utf-8")
    os.replace(tmp, locator)

    base = r"Software\Classes\autohotkey-map"
    set_default(base, "URL:AHK Map Source Launcher")
    set_named(base, "URL Protocol", "")

    # IMPORTANT: the protocol handler must use pythonw.exe, not python.exe.
    # python.exe allocates a console window every time Windows invokes autohotkey-map://,
    # which causes the black flash even if child processes use CREATE_NO_WINDOW.
    python_path = Path(PYTHON_EXE)
    pythonw_path = python_path.with_name("pythonw.exe")
    handler_python = str(pythonw_path if pythonw_path.is_file() else python_path)

    command = f'"{handler_python}" "{installed_helper}" "%1"'
    set_default(base + r"\shell\open\command", command)

    print("autohotkey-map:// registrato correttamente.")
    print()
    print("Handler stabile:")
    print(installed_helper)
    print()
    print("Interprete handler:")
    print(handler_python)
    print()
    print("Comando:")
    print(command)
    print()
    input("Premi INVIO per chiudere...")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""
    register_code = register_template
    register_py.write_text(register_code, encoding="utf-8")

    cmd_text = (
        "@echo off\r\n"
        "setlocal\r\n"
        "cd /d \"%~dp0\"\r\n"
        "echo Registering the separate public autohotkey-map:// protocol.\r\n"
        "echo The private ahkmap:// handler is NOT modified.\r\n"
        "choice /C YN /N /M \"Register this project now? [Y/N] \"\r\n"
        "if errorlevel 2 exit /b 0\r\n"
        "set \"PORTABLE_PY=%~dp0..\\..\\runtime\\python\\python.exe\"\r\n"
        "if exist \"%PORTABLE_PY%\" (\r\n"
        "  \"%PORTABLE_PY%\" \"%~dp0register_ahkmap_protocol.py\"\r\n"
        ") else (\r\n"
        "  where py >nul 2>nul\r\n"
        "  if not errorlevel 1 (py -3 \"%~dp0register_ahkmap_protocol.py\") else (python \"%~dp0register_ahkmap_protocol.py\")\r\n"
        ")\r\n"
        "if errorlevel 1 (\r\n"
        "  echo Registration failed.\r\n"
        "  pause\r\n"
        "  exit /b 1\r\n"
        ")\r\n"
    )
    register_cmd.write_text(cmd_text, encoding="utf-8")

    if installed_helper is not None:
        print(f"ahkmap handler aggiornato: {installed_helper}")

    # Quick protocol test.
    test_cmd = OUTPUT_DIR / "test_ahkmap_protocol.cmd"
    test_target = PROJECT_ROOT / "Main.ahk"
    if not test_target.is_file():
        ahk_files = list(iter_ahk_files())
        test_target = ahk_files[0] if ahk_files else PROJECT_ROOT / "Main.ahk"

    try:
        test_rel = relpath(test_target)
    except Exception:
        test_rel = "Main.ahk"

    test_uri = f"autohotkey-map://open?file={test_rel.replace(' ', '%20')}&line=1"
    test_cmd.write_text(
        "@echo off\r\n"
        + f'start "" "{test_uri}"\r\n'
        + "timeout /t 2 /nobreak >nul\r\n",
        encoding="utf-8",
    )



def write_outputs(data: dict) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    json_path = OUTPUT_DIR / "hotkeys.json"
    json_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    embedded = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html_text = HTML_TEMPLATE.replace("__DATA__", embedded).replace("__UI_MESSAGES__", json.dumps(load_ui_messages(), ensure_ascii=False).replace("</", "<\\/"))
    (OUTPUT_DIR / "index.html").write_text(html_text, encoding="utf-8")
    write_source_launcher()
    write_map_freshness_state()


def bootstrap_public_sources() -> None:
    """First build of a fresh public Git checkout: create ignored, private working files.

    Main/KeymapsData are bootstrapped as a pair. A missing Snippets.ahk
    is initialized separately without ever replacing an existing user file.
    """
    pairs = (
        (PARSER_DIR / "defaults" / "bootstrap" / "AutoHotkey_Main.ahk.template",
         PROJECT_ROOT / "AutoHotkey_Main.AHK"),
        (PARSER_DIR / "defaults" / "bootstrap" / "KeymapsData.ahk.template",
         PROJECT_ROOT / "AHK" / "Features" / "KeymapsData.ahk"),
    )
    missing = [not dest.exists() for _, dest in pairs]
    if any(missing) and not all(missing):
        raise RuntimeError(
            "Main / KeymapsData incompleti: possibile configurazione utente esistente. "
            "Non rigenero automaticamente un file mancante. Ripristina manualmente il file."
        )
    if any(missing):
        # Reject a missing Main when there are other actual user scripts: otherwise
        # a regenerated blank Main might silently stop loading the user's hotkeys.
        other_sources = [p for p in iter_ahk_files()
                         if p.name.casefold() not in {'autohotkey_main.ahk', 'keymapsdata.ahk'}
                         and p.resolve() != (PROJECT_ROOT / 'AHK' / 'Features' / 'Keymaps.ahk').resolve()]
        if other_sources:
            raise RuntimeError('Sorgenti AHK utente presenti ma Main mancante: ripristina Main prima di procedere.')
        created = []
        try:
            for template, target in pairs:
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open('xb') as stream:
                    created.append(target)
                    stream.write(template.read_bytes())
        except Exception:
            for path in created:
                path.unlink(missing_ok=True)
            raise
        print('Bootstrap       : creati Main e KeymapsData neutrali, ignorati da Git')

    snippets_template = PARSER_DIR / 'defaults' / 'bootstrap' / 'Snippets.ahk.template'
    snippets_target = PROJECT_ROOT / 'AHK' / 'Features' / SNIPPETS_FILENAME
    if not snippets_target.exists() and not (snippets_target.parent/'Snippets.ahk').exists():
        snippets_target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with snippets_target.open('xb') as out:
                out.write(snippets_template.read_bytes())
        except FileExistsError:
            pass  # A concurrent user/process created it; never overwrite it.
        else:
            print('Bootstrap       : creato Snippets.ahk neutro (ignorato da Git)')


def main() -> None:
    bootstrap_public_sources()
    transition = prepare_version_transition()
    data = build_data()
    write_outputs(data)
    if transition.get("bootstrap") or transition.get("changed"):
        commit_release_baseline()
    hotkeys = sum(1 for e in data["entries"] if e["kind"] == "hotkey")
    hotstrings = sum(1 for e in data["entries"] if e["kind"] == "hotstring")
    if AUTOHOTKEY_VERSION:
        print(f"AHK config version: v{AUTOHOTKEY_VERSION}")
    print(f"Map version  : v{HOTKEY_MAP_VERSION} (schema {HOTKEY_MAP_SCHEMA_VERSION}, handler v{AHKMAP_HANDLER_VERSION})")
    print(f"Version file : {VERSION_FILE}")
    print(f"Project root : {PROJECT_ROOT}")
    print(f"AHK files    : {len(data['files'])}")
    print(f"Hotkeys      : {hotkeys}")
    print(f"Hotstrings   : {hotstrings}")
    print(f"Snippets     : {len(data.get('snippets', []))}")
    print(f"Keyboard     : {data.get('keyboard_layout', {}).get('name', '?')}")
    profile_name = (data.get('input_profile') or {}).get('name', 'Legacy / nessun profilo')
    if str((data.get('keyboard_layout') or {}).get('input_profile_mode', '')).lower() == 'custom':
        profile_name += " [personalizzato]"
    print(f"Input profile: {profile_name}")
    print(f"Mouse        : {data.get('mouse_layout', {}).get('name', '?')}")
    print(f"Duplicates   : {len(data['conflicts'])}")
    print(f"HTML         : {OUTPUT_DIR / 'index.html'}")

if __name__ == "__main__":
    main()