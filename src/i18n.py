"""Локализация интерфейса.

Языки хранятся в отдельных JSON-файлах в папке ``locales/`` (например
``locales/ru.json``, ``locales/en.json``). Любой пользователь может добавить
свою локаль, положив рядом файл ``<код>.json`` с той же структурой ключей.

Файл локали — плоский JSON с точечными ключами:

    {
        "meta": {"code": "en", "name": "English"},
        "menu.file": "File",
        "msg.folder_exists": "Folder \"{path}\" already exists."
    }

Плейсхолдеры вида ``{name}`` подставляются через kwargs функции :func:`t`.

Выбранный язык сохраняется в настройках приложения (config/settings.ini,
ключ ``app/language``) и применяется при следующем запуске.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from src.ui.settings import get_settings

LOCALES_DIR = Path(__file__).resolve().parent.parent / "locales"
REFERENCE_LANGUAGE = "ru"
DEFAULT_LANGUAGE = "ru"
LANGUAGE_SETTING_KEY = "app/language"

_PLACEHOLDER_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")

_cache: dict[str, dict[str, str]] = {}
_current_code = DEFAULT_LANGUAGE


def _read(locale_code: str) -> dict[str, str]:
    path = LOCALES_DIR / f"{locale_code}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    meta = data.pop("meta", None)
    if isinstance(meta, dict):
        # извлекаем переопределения кода/имени, если они заданы
        pass
    return {str(k): v for k, v in data.items() if isinstance(v, str)}


def _load(locale_code: str) -> dict[str, str]:
    if locale_code not in _cache:
        _cache[locale_code] = _read(locale_code)
    return _cache[locale_code]


def _format(text: str, kwargs: dict[str, object]) -> str:
    if not kwargs:
        return text
    return _PLACEHOLDER_RE.sub(lambda m: str(kwargs.get(m.group(1), m.group(0))), text)


def available_languages() -> list[dict[str, str]]:
    """Список доступных локалей: [{code, name, path}]."""
    result = []
    for path in sorted(LOCALES_DIR.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        meta = data.get("meta") or {}
        code = str(meta.get("code") or path.stem)
        result.append(
            {
                "code": code,
                "name": str(meta.get("name") or path.stem),
                "path": str(path),
            }
        )
    return result


def get_language() -> str:
    """Код текущего языка интерфейса."""
    return _current_code


def set_language(locale_code: str) -> None:
    """Загрузить локаль и сохранить выбор в настройках приложения."""
    globals()["_current_code"] = locale_code
    _load(locale_code)
    get_settings().setValue(LANGUAGE_SETTING_KEY, locale_code)


def load_saved_language() -> str:
    """Загрузить язык, сохранённый в настройках. Возвращает код языка."""
    saved = str(get_settings().value(LANGUAGE_SETTING_KEY, DEFAULT_LANGUAGE))
    if saved not in {lang["code"] for lang in available_languages()}:
        saved = DEFAULT_LANGUAGE
    globals()["_current_code"] = saved
    _load(saved)
    return saved


def t(key: str, **kwargs: object) -> str:
    """Перевод строки по ключу. При отсутствии — fallback на ``ru``, затем ключ."""
    if not key:
        return ""
    text = _load(_current_code).get(key)
    if text is None and _current_code != REFERENCE_LANGUAGE:
        text = _load(REFERENCE_LANGUAGE).get(key)
    if text is None:
        text = key
    if kwargs:
        text = _format(text, kwargs)
    return text
