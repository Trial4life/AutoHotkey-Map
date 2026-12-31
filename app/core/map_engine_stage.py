"""Stage the trusted Map engine and its source assets in a disposable workspace."""
from pathlib import Path
import json
import re
import shutil

ENGINE_FILES = (
    "build_hotkey_map.py",
    "project_parser.py",
    "map_rendering.py",
    "frontend/map.html",
    "frontend/map.css",
    "frontend/map.js",
    "frontend/command_presets.js",
    "frontend/keyboard_configurator.js",
    "frontend/mouse_configurator.js",
    "hotstring_source.py",
    "keymap_source.py",
    "helpers/open_ahk_source.py.in",
    "helpers/open_hotkey_map.pyw.in",
    "helpers/register_ahkmap_protocol.py.in",
)


def stage_engine(builder: Path, destination: Path) -> None:
    """Copy only the engine's fixed source inventory, not arbitrary directories."""
    for relative in ENGINE_FILES:
        source = builder if relative == "build_hotkey_map.py" else builder.parent / relative
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)

    # Only bundled assets enter the disposable engine. Never copy a project catalog.
    presets = builder.parent.parent / "templates" / "presets"
    target = destination / "presets"
    target.mkdir(exist_ok=True)
    shutil.copyfile(presets / "catalog.json", target / "catalog.json")
    catalog = json.loads((target / "catalog.json").read_text("utf-8"))
    for family in ("v1", "v2"):
        (target / family).mkdir(exist_ok=True)
        for item in catalog:
            action = item["id"]
            if not re.fullmatch("[a-z][a-z0-9_]*", action):
                raise ValueError("Invalid preset ID")
            name = action + ".ahk.template"
            shutil.copyfile(presets / family / name, target / family / name)


def stage_parser(builder: Path, destination: Path) -> None:
    """Stage just the parser, without HTML, scripts or launcher templates."""
    shutil.copyfile(builder.parent / "project_parser.py", destination / "project_parser.py")
