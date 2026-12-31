"""Load the trusted frontend assets for the existing self-contained Map."""
from pathlib import Path
import json
import re

SUPPORTED_UI_LANGUAGES = ("en-US", "it-IT", "es-ES", "de-DE", "fr-FR", "pt-BR", "zh-CN", "ja-JP", "ru-RU", "ko-KR", "pl-PL")


def load_ui_messages(engine_dir: Path) -> dict[str, dict[str, str]]:
    dictionaries: dict[str, dict[str, str]] = {}
    for language in SUPPORTED_UI_LANGUAGES:
        path = (engine_dir / "localization") / f"{language}.json"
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


# These explicit source-level alternatives preserve the standalone document.
# Select them before inserting project DATA or localization, never by searching
# the generated document for fragments of JavaScript or markup.
_VARIANT_MARKERS = {
    "html": ("<!-- MAP_VARIANT_MANAGED -->", "<!-- MAP_VARIANT_STANDALONE ", " MAP_VARIANT_END -->"),
    "js": ("/* MAP_VARIANT_MANAGED */", "/* MAP_VARIANT_STANDALONE ", " MAP_VARIANT_END */"),
}


def select_frontend_variant(source: str, *, kind: str, managed: bool) -> str:
    """Resolve non-nested, explicit managed/standalone source alternatives."""
    start, middle, end = _VARIANT_MARKERS[kind]
    pattern = re.compile(re.escape(start) + r"(.*?)" + re.escape(middle) + r"(.*?)" + re.escape(end), re.S)

    def select(match):
        if (any("MAP_VARIANT_" in part for part in match.groups())
                or ("*/" if kind == "js" else "-->") in match.group(2)):
            raise RuntimeError("Nested or malformed Map frontend variant")
        return match.group(1 if managed else 2)

    result = pattern.sub(select, source)
    if "MAP_VARIANT_" in result:
        raise RuntimeError("Unresolved Map frontend variant")
    return result


_SCRIPT_FRAGMENTS = (
    ("/* MAP_INLINE_COMMAND_PRESETS */", "command_presets.js"),
    ("/* MAP_INLINE_KEYBOARD_CONFIGURATOR */", "keyboard_configurator.js"),
    ("/* MAP_INLINE_MOUSE_CONFIGURATOR */", "mouse_configurator.js"),
)


def _preset_data(engine: Path) -> str:
    """Load trusted body templates in a source checkout or staged engine."""
    folder = engine / "presets"
    if not folder.is_dir():
        folder = engine.parent / "templates" / "presets"
    catalog = json.loads((folder / "catalog.json").read_text("utf-8"))
    seen = set()
    for item in catalog:
        name = item["id"]
        if not re.fullmatch("[a-z][a-z0-9_]*", name) or name in seen:
            raise ValueError("Invalid preset ID")
        seen.add(name)
        fields = set()
        for spec in item["parameters"]:
            key, kind = spec["id"], spec["type"]
            if not re.fullmatch("[a-z][a-z0-9_]*", key) or key in fields:
                raise ValueError("Invalid preset field")
            fields.add(key)
            if kind not in {"text", "integer", "enum", "sequence", "app", "file", "folder", "web", "maproot"}:
                raise ValueError("Unknown preset type")
            if kind == "enum" and spec["default"] not in spec["options"]:
                raise ValueError("Invalid preset option")
            if kind == "integer" and not spec["min"] <= int(spec["default"]) <= spec["max"]:
                raise ValueError("Invalid preset bounds")
        for family in ("v1", "v2"):
            body = (folder / family / (name + ".ahk.template")).read_text("utf-8").rstrip("\n")
            slots = re.findall(r"{{([a-z][a-z0-9_]*)}}", body)
            if not body.strip() or set(slots) != fields or body.count("{{") != len(slots) or body.count("}}") != len(slots):
                raise ValueError(f"Preset fields differ in {family}/{name}")
            item[family] = body
    return json.dumps(catalog, separators=(",", ":")).replace("<", r"\u003c")


def load_frontend_script(frontend: Path, *, managed: bool) -> str:
    """Assemble classic-script sources in their historical execution order."""
    source = (frontend / "map.js").read_text(encoding="utf-8")
    for slot, filename in _SCRIPT_FRAGMENTS:
        if source.count(slot) != 1:
            raise RuntimeError(f"Invalid Map script slot: {slot}")
        fragment = (frontend / filename).read_text(encoding="utf-8")
        if any(marker in fragment for marker, _ in _SCRIPT_FRAGMENTS):
            raise RuntimeError(f"Nested Map script slot in {filename}")
        source = source.replace(slot, fragment, 1)
    script = select_frontend_variant(source, kind="js", managed=managed)
    if managed:
        marker = "/* MAP_PRESET_DATA */"
        if script.count(marker) != 1:
            raise RuntimeError("Missing or repeated preset catalog slot")
        script = script.replace(marker, _preset_data(frontend.parent))
    return script


def load_html_template(engine_dir: Path, *, managed: bool = False) -> str:
    """Assemble the self-contained document using trusted source assets.

    The managed preview selects its explicit alternatives before data insertion.
    Remaining worker patches still receive the same inline document contract.
    The standalone caller uses the historical alternatives by default.
    """
    frontend = engine_dir / "frontend"
    template = select_frontend_variant((frontend / "map.html").read_text(encoding="utf-8"), kind="html", managed=managed)
    for marker, filename in (("<!-- MAP_INLINE_CSS -->", "map.css"),
                             ("<!-- MAP_INLINE_JS -->", "map.js")):
        if template.count(marker) != 1:
            raise RuntimeError(f"Invalid map template slot: {marker}")
        content = (load_frontend_script(frontend, managed=managed) if filename == "map.js"
                   else (frontend / filename).read_text(encoding="utf-8"))
        template = template.replace(marker, content, 1)
    return template
