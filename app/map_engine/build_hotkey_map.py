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
# The standalone engine retains its historical literal grammar. Managed
# analysis/writes select the corrected v1 grammar explicitly on each isolated
# parser instance, rather than rewriting the functions' source at runtime.
_LEGACY_OUTPUT_BODY = r'(?:``|`[nrt"`;]|[^"])*'


def _output_patterns(body: str):
    standard = re.compile(
        r'^(?P<indent>\s*)(?P<map>BaseMap|ShiftMap|AltGrMap|ShiftAltGrMap)'
        r'\["(?P<key>' + body + r')"\]'
        r'(?P<separator>\s*:=\s*)'
        r'(?P<value>"' + body + r'"|Chr\(\d+\))'
        r'(?P<tail>\s*(?:;[^\r\n]*)?)$'
    )
    named = re.compile(
        r'^(?P<indent>\s*)(?P<map>Keymaps_Custom_[A-Za-z][A-Za-z0-9_]{0,30})'
        r'\["(?P<key>' + body + r')"\]'
        r'(?P<separator>\s*:=\s*)'
        r'(?P<value>"' + body + r'"|Chr\(\d+\))'
        r'(?P<tail>\s*(?:;[^\r\n]*)?)$'
    )
    entries = re.compile(
        r'^\s*([A-Za-z_]\w*)\["(' + body + r')"\]\s*:=\s*(?:"(' + body + r')"|Chr\((\d+)\))'
    )
    return standard, named, entries


KEYMAP_OUTPUT_ASSIGN_RE, KEYMAP_NAMED_OUTPUT_ASSIGN_RE, _MAP_ASSIGNMENT_RE = (
    _output_patterns(_LEGACY_OUTPUT_BODY)
)


def configure_output_literals(body: str, decoder) -> None:
    """Select a trusted literal grammar for this isolated engine instance."""
    global KEYMAP_OUTPUT_ASSIGN_RE, KEYMAP_NAMED_OUTPUT_ASSIGN_RE
    global _MAP_ASSIGNMENT_RE, _decode_output_literal
    patterns = _output_patterns(body)
    KEYMAP_OUTPUT_ASSIGN_RE, KEYMAP_NAMED_OUTPUT_ASSIGN_RE, _MAP_ASSIGNMENT_RE = patterns
    _decode_output_literal = decoder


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
            key = _decode_output_literal(m.group('key'))
            expression = m.group('value')
            value = chr(int(expression[4:-1])) if expression.startswith('Chr(') else _decode_output_literal(expression[1:-1])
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


# Default decoder for direct use of the historical standalone engine.
_decode_output_literal = decode_ahk_string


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
    for idx, original in enumerate(lines, 1):
        code = strip_inline_comment(original)
        m = _MAP_ASSIGNMENT_RE.match(code)
        if not m:
            continue
        map_name, key_raw, str_value, chr_value = m.groups()
        if map_name not in bindings:
            continue
        key_raw = _decode_output_literal(key_raw)
        output = chr(int(chr_value)) if chr_value else _decode_output_literal(str_value or "")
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


def _load_html_template() -> str:
    """Assemble the historical inline document from trusted engine assets.

    Keep the exact inline markup required by the worker's existing patches and
    the preview's sandbox/CSP. These are build-time slots, not user input.
    """
    frontend = PARSER_DIR / "frontend"
    template = (frontend / "map.html").read_text(encoding="utf-8")
    for marker, filename in (("<!-- MAP_INLINE_CSS -->", "map.css"),
                             ("<!-- MAP_INLINE_JS -->", "map.js")):
        if template.count(marker) != 1:
            raise RuntimeError(f"Invalid map template slot: {marker}")
        template = template.replace(marker, (frontend / filename).read_text(encoding="utf-8"), 1)
    return template


HTML_TEMPLATE = _load_html_template()


def _load_source_helper_template() -> str:
    """Inline shared source transformations into the relocatable helper."""
    template = (PARSER_DIR / "helpers/open_ahk_source.py.in").read_text(encoding="utf-8")
    source = (PARSER_DIR / "hotstring_source.py").read_text(encoding="utf-8")
    marker = "# AHKMAP_INLINE_HOTSTRING_SOURCE\n"
    boundary = "# BEGIN SHARED HOTSTRING SOURCE\n"
    if template.count(marker) != 1 or source.count(boundary) != 1:
        raise RuntimeError("Invalid shared hotstring source slot")
    block = source.split(boundary, 1)[1]
    template = template.replace(marker, block.rstrip("\n") + "\n\n\n", 1)
    source = (PARSER_DIR / "keymap_source.py").read_text(encoding="utf-8")
    edits = "# BEGIN SHARED KEYMAP EDITS\n"
    reserved = "# BEGIN SHARED KEYMAP RESERVED KEYS\n"
    if source.count(edits) != 1 or source.count(reserved) != 1:
        raise RuntimeError("Invalid shared Keymaps source boundaries")
    _, shared = source.split(edits, 1)
    edit_block, reserved_block = shared.split(reserved, 1)
    for marker, block in (("# AHKMAP_INLINE_KEYMAP_EDITS\n", edit_block),
                          ("# AHKMAP_INLINE_KEYMAP_RESERVED_KEYS\n", reserved_block.rstrip("\n") + "\n\n\n")):
        if template.count(marker) != 1:
            raise RuntimeError(f"Invalid shared Keymaps source slot: {marker}")
        template = template.replace(marker, block, 1)
    return template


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

    helper_template = _load_source_helper_template()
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

    map_launcher_template = (PARSER_DIR / "helpers/open_hotkey_map.pyw.in").read_text(encoding="utf-8")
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

    register_template = (PARSER_DIR / "helpers/register_ahkmap_protocol.py.in").read_text(encoding="utf-8")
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