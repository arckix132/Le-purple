"""Emplacements et réglages. Tout vit dans un seul dossier, ~/JedusorOS par défaut."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

HOME = Path(os.environ.get("JOS_HOME", Path.home() / "JedusorOS")).expanduser()
DB_PATH = HOME / "jedusor.db"
SETTINGS_PATH = HOME / "settings.json"


def ensure_home() -> Path:
    HOME.mkdir(parents=True, exist_ok=True)
    return HOME


def module_dir(slug: str) -> Path:
    """Dossier de fichiers propre à un module (téléchargements, PDF, exports...)."""
    path = ensure_home() / slug
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_settings() -> dict[str, Any]:
    try:
        return json.loads(SETTINGS_PATH.read_text("utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def get_setting(section: str, key: str, default: Any = None) -> Any:
    return load_settings().get(section, {}).get(key, default)


def save_settings(section: str, values: dict[str, Any]) -> dict[str, Any]:
    ensure_home()
    data = load_settings()
    data.setdefault(section, {}).update(values)
    tmp = SETTINGS_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
    tmp.replace(SETTINGS_PATH)
    return data[section]
