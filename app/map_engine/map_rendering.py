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


def load_html_template(engine_dir: Path) -> str:
    """Assemble the historical inline document from trusted engine assets.

    Keep the exact inline markup required by the worker's existing patches and
    the preview's sandbox/CSP. These are build-time slots, not user input.
    """
    frontend = engine_dir / "frontend"
    template = (frontend / "map.html").read_text(encoding="utf-8")
    for marker, filename in (("<!-- MAP_INLINE_CSS -->", "map.css"),
                             ("<!-- MAP_INLINE_JS -->", "map.js")):
        if template.count(marker) != 1:
            raise RuntimeError(f"Invalid map template slot: {marker}")
        template = template.replace(marker, (frontend / filename).read_text(encoding="utf-8"), 1)
    return template
