"""Статистика использования автодополнения при обращении к членам таблицы
(`obj.метод`) — как в PyCharm: чем чаще выбран конкретный метод конкретного
объекта из попапа подсказок, тем выше он поднимается в списке в следующий
раз, а его иконка помечается зелёной стрелкой вверх; менее используемые (но
хоть раз выбранные) методы того же объекта — красной стрелкой вниз (рисует
`CompletionItemDelegate`, см. `lua_completion_delegate.py`).

Хранится machine-wide (не привязано к конкретному проекту) — как список
включённых библиотек (`MainWindow.LIBRARIES_ENABLED_SETTING`), поскольку это
личная привычка использования IDE, а не свойство конкретного скрипта.

Ключ статистики — то, как объект был НАПИСАН в коде на момент вызова
автодополнения (`math`, `screen`, но и, например, пользовательский алиас
`s`, если через него вызывали `s.drawText`) — алиасы друг с другом не
объединяются: это самый простой и предсказуемый вариант, не требующий
разрешения алиасов в момент подсчёта."""

import json

from src.ui.settings import get_settings

MEMBER_USAGE_SETTING = "Completion/memberUsage"

_cache: dict[str, dict[str, int]] | None = None


def _load() -> dict[str, dict[str, int]]:
    global _cache
    if _cache is not None:
        return _cache

    raw = get_settings().value(MEMBER_USAGE_SETTING, "")
    data: dict[str, dict[str, int]] = {}
    if isinstance(raw, str) and raw:
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            parsed = None
        if isinstance(parsed, dict):
            for member_of, counts in parsed.items():
                if not isinstance(counts, dict):
                    continue
                data[str(member_of)] = {
                    str(name): int(count)
                    for name, count in counts.items()
                    # Только настоящие целые: необработанное исключение при
                    # чтении настроек роняло автонабор (int() бросается и на
                    # NaN, который json.loads принимает).
                    if isinstance(count, int) and count > 0
                }
    _cache = data
    return data


def _save() -> None:
    if _cache is None:
        return
    get_settings().setValue(MEMBER_USAGE_SETTING, json.dumps(_cache))


def record_usage(member_of: str, name: str) -> None:
    """Увеличивает счётчик использования `member_of.name` на единицу —
    вызывается при принятии подсказки из попапа автодополнения для члена
    таблицы (см. `CodeEditor._insert_completion`)."""
    if not member_of or not name:
        return
    data = _load()
    counts = data.setdefault(member_of, {})
    counts[name] = counts.get(name, 0) + 1
    _save()


def usage_counts(member_of: str) -> dict[str, int]:
    """Счётчики использования всех членов `member_of`, выбиравшихся раньше
    из автодополнения. Пустой словарь, если этот объект ещё ни разу не
    использовался через автонабор."""
    return dict(_load().get(member_of, {}))


def reset() -> None:
    """Только для тестов — сбрасывает статистику и внутренний кэш модуля."""
    global _cache
    _cache = {}
    get_settings().remove(MEMBER_USAGE_SETTING)
