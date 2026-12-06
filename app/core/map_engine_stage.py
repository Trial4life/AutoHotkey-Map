"""Stage the trusted Map engine and its source assets in a disposable workspace."""
from pathlib import Path
import shutil

ENGINE_FILES = (
    "build_hotkey_map.py",
    "project_parser.py",
    "map_rendering.py",
    "frontend/map.html",
    "frontend/map.css",
    "frontend/map.js",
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


def stage_parser(builder: Path, destination: Path) -> None:
    """Stage just the parser, without HTML, scripts or launcher templates."""
    shutil.copyfile(builder.parent / "project_parser.py", destination / "project_parser.py")
